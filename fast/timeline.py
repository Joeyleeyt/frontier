# -*- coding: utf-8 -*-
"""fast/timeline.py — the FAST ("SURGE") cut engine: RHYTHM-FIRST cut list + frame-exact picture assembly.

The refs (frontier_refs/bibles/FAST_STYLE.md, NOTES_fast_build.md) cut every 0.4-0.7 s wherever the cut falls; noun
onsets do NOT attract cuts. So: the rhythm places the cuts, each shot then shows the most concrete noun spoken inside
its span (or <= 0.3 s after its first frame). Only REVEAL words (names, money figures, records, eras, the thesis word)
are hard-placed at word_start - 3 f with a sub hit. Holds (1.3-2.9 s) <= 6/min and semantic; the hook is 24-31 images
of 1-7 f under the first sentence; punctuation transitions only on idea turns.

API
  plan(words, sentences=None, reveals=None, family="glow", **knobs) -> {"items": [cut...], "reveals", "caption", ...}
      words      whisper clock [{w, s, e}] | [(w, s, e)]          sentences  script sentences (strings), optional
      reveals    director's [{i | t | word, kind}] (name|money|record|era|count|thesis); None = rule-based
      knobs      seed, soundbites [(t0, t1)], beats [kick s], kick_from s, cruise bool, chapters [s], tail_s,
                 clarity bool (default True, r3 10-14: see CLARITY; False = the 10-14 pace bit for bit)
      cut = {id, f0, f1, t0, t1, kind: hook|body|hold|burst|reveal|breath, device, noun, query (= desc), words,
             src, class, frames (burst image lengths), n, treatment {move, rate, scale, step_fps, speed, shake},
             transition, sfx [{t, kind}], caption_mute, reveal}
             clarity adds: entity_first + label {entity, f0, f1, t0, t1} (the entity chip's >= 1.2 s), clarity="burst"
             + burst_was (a burst turned into one held picture)
  resolve_nounless(plan, words) -> the plan after surge.apply_director (folds, same-noun runs, the CLARITY pass)
  caption_plan(plan) -> {mute, wash, paper, hero} for fast/captions.build_captions(plan=...)
  stats(plan, words) / validate(plan, words) -> the bible §15 numbers, pass/fail rows
  render_cuts(cutlist, media, out, audio=, grade=glow|paper, label=, chunk_s=) -> {"frames", "out", "bright",
      "missing"}  RGB frames piped into ONE x264 (frame-exact); chunk_s = cached parts joined by stream copy
  Tests: frontier_refs/fast/rhythm/ (validate_refs.py, sweep.py, test_knobs.py, test_render.py, LOG.md)

CLI  /usr/bin/python3 fast/timeline.py plan words.json [--family glow|paper] [--out cuts.json]
     /usr/bin/python3 fast/timeline.py validate words.json [--family ...]
"""
from __future__ import annotations

import json
import math
import random
import re
import statistics
import subprocess
import sys
from pathlib import Path

FPS = 30
LEAD = 3                     # a placed picture lands 3 f before its word (bible §2.3, §5.1)
W, H = 1920, 1080
TAIL_S = 0.4                 # picture after the last word (Frontier adds its own outro)

# t1 hook, frame-stepped f0-78: (frames, device); "" = a plain premise image. Exit: 1 black breath frame, then the
# landing shot enters with x1_whiteburn (burn 3 f + whip 2 f) and settles exactly on sentence 2's lead frame.
HOOK_GLOW = [(2, "open"), (1, "x8_zoomburst"), (1, ""), (4, ""), (2, ""), (4, ""), (3, ""), (3, ""), (2, ""), (1, ""),
             (1, "x8_slab"), (1, ""), (2, "g1_negative"), (1, "g1_negative"), (2, "art_plate"), (3, ""), (2, ""),
             (4, ""), (4, ""), (4, ""), (1, ""), (4, ""), (2, ""), (1, ""), (3, ""), (1, ""), (1, ""), (4, ""),
             (1, ""), (3, "money_macro"), (2, ""), (9, "collage")]
# t2 hook texture burst f0-41; then the first readable proof (document, 21 f), a flipbook (2-3 f), a push shot (22 f)
HOOK_PAPER = [(2, "open"), (2, "x3_smear"), (7, "x9_block"), (7, "x9_block"), (3, ""), (3, "x3_whip"),
              (3, "x1_bleach"), (4, "energy"), (1, "energy"), (2, "x8_white"), (1, "energy"), (7, "code")]
SAME_PREV = {"x8_slab", "x8_white", "x1_bleach", "x3_smear"}   # flash / smear frames drawn over the previous picture
OWN_FX = {"x8_zoomburst", "x9_block", "x3_whip"}                 # hook devices drawn over the item's own picture

FAMILY = {   # body rhythm per knob; swept on the refs' own word clocks (fewest validate() fails over 30 seeds)
    # fix-rhythm 10-14: shots are DRAWN one by one (no per-span normalising: the sample's body was a flat run of 13-20 f),
    # sig/hi give t1's held tail (p90 1.2 s, 30-38 f ~6/min), `micro` = chance of a 2-4 f insert run after a held shot
    # (t1: 1-6 f images are half of all image events), `hold` = chance a line-final shot lands as a 1.3-1.7 s hold
    "glow": dict(med=15, sig=0.62, lo=7, hi=38, micro=0.2, micro10=5, hold=0.6, end_med=17, breath_max=10,
                 canvas="#0A0C0C", push=2.5, step_fps=10, spec_gap=1.2),
    "paper": dict(med=14, sig=0.55, lo=9, hi=36, micro=0.12, end_med=24, breath_max=36, canvas="#FEFEFE",
                  push=8.0, step_fps=12, spec_gap=2.5, norm=True),   # PAPER keeps its 10-13 fill (t2 passes with it)
}
MICRO_RUN = ((1, 0.55), (2, 0.3), (3, 0.15))     # images per micro run (each 2-4 f: no two cuts < 2 f outside a burst)
SPECIAL_GAP = {"g1_negative": 12.0, "x1_whiteburn": 8.0, "x9_glitch": 8.0, "x3_whip": 4.0}   # s, same id again (§7b G1)
CRUISE = dict(med=40, sig=0.25, lo=27, hi=48, micro=0.0)   # 'cruise' body for videos > 5 min (~60-80 changes/min)
CRUISE_BURST_S = 14.0                                       # + a cheap still burst every ~14 s while cruising
REF_PER10 = {"glow": [47, 28, 24, 21, 17, 25, 16], "paper": [44, 17, 19, 19, 17, 15, 16]}   # bible §0

STOP = set("""a an the and or but so of to in on at by for with from into onto over under as is are was were be been
being it its it's this that these those he she they them his her their we you your i me my our us not no yes do does did
done have has had will would can could should may might must just only also very more most than then there here what
which who whom whose when where why how all any some every each one about up out if because while again ever never
there's that's he's she's it's they're you're we're i'm isn't aren't wasn't don't doesn't didn't can't couldn't won't
now even still really actually almost roughly about around like just know think get got make made said says say told
someone something anything everything nothing anyone everyone thing things way part him himself herself itself
themselves ourselves yourself mine yours ours theirs whoever whatever lot lots kind sort bit else""".split())
WEAK = set("""take took taken start started starts finish finished ask asked know knew get got make made build built
run runs ran spend spent spending say says said tell told call called come came go goes went see saw look looked want
wanted need needed help helped keep kept give gave put pay paid play played bear land fly decided chasing watched
promised compete stands depends handed thinks leaves holding watches belongs manages means happened become became
long new single whole real great last same own entire other less many much few big small good bad high higher low
better best true certain possible able sure damn hell cost costs""".split())
NUMWORD = set("one two three four five six seven eight nine ten eleven twelve twenty thirty forty fifty hundred "
              "thousand million billion trillion dozen half".split())
MONEYW = re.compile(r"^(dollars?|bucks|euros?|pounds?|yen|yuan|korun[ay]?|korun|złotych|zlotys?|crowns?|"
                    r"cents?|usd|eur|czk|pln)$", re.I)
UNITW = re.compile(r"^(million|billion|trillion|thousand|hundred|percent|%|times|square|feet|ft|miles?|km|"
                   r"kilometers?|meters?|tons?|tonnes|people|years?|days?|hours?|acres?|barrels?|units?)$", re.I)
SUPER = set("biggest largest richest most fastest highest greatest tallest deadliest longest oldest youngest worst "
            "best first only last record strongest smallest".split())
LIFETIME = re.compile(r"\b(whole|entire) life\b|\ball (his|her|their) li(fe|ves)\b|\blifetime\b|"
                      r"\bsince (he|she|they) (was|were)\b|\bevery single time\b")
YEAR = re.compile(r"^(1[5-9]\d\d|20\d\d)s?$")
# §6 picture classes: what the literal picture of a word is (a hint for the search description)
PICTURE = [
    (r"money|dollar|cash|fortune|wealth|billion|trillion|million|banknote|\$", "banknote macro close-up", "money"),
    (r"chip|semiconductor|fab\b|silicon|wafer", "microchip macro, chip fab cleanroom", "tech"),
    (r"expert|analyst|pundit|critic", "wall of TV news pundits", "people"),
    (r"planet|world|earth|globe", "Earth from orbit, slow pull-back", "nature"),
    (r"rocket|launch|space", "rocket launch", "object"),
    (r"factory|plant|building|campus", "aerial of a huge factory building", "object"),
    (r"compan|firm|bank|government|reserve|corporat|institution", "headquarters facade, low angle", "company"),
    (r"software|system|computer|algorithm|code|\bai\b|data", "code on a screen, terminal UI", "tech"),
    (r"stock|bond|market|trad|invest", "stock ticker wall, trading floor", "money"),
    (r"econom|crisis|collaps|recession", "financial crisis news footage", "era"),
    (r"robot", "humanoid robot", "tech"),
    (r"\bcar\b|cars|vehicle", "car on a road", "object"),
]


# ── the word clock, sentences, nouns ────────────────────────────────────────────────────────────────────────────────
def _f(t: float) -> int:
    return int(round(t * FPS))


def _clean(w: str) -> str:
    c = re.sub(r"^[^\w$€£]+|[^\w%]+$", "", w)
    return re.sub(r"['’]s$", "", c)


def norm_words(words) -> list:
    """[{w, s, e, i, c}] — whisper's split tokens ("11" ".5", "U" ".S.") joined back"""
    if isinstance(words, (str, Path)):
        words = json.loads(Path(words).read_text(encoding="utf-8"))
    out = []
    for x in words:
        w, s, e = (x.get("w") or x.get("word"), x["s"] if "s" in x else x.get("start"),
                   x["e"] if "e" in x else x.get("end")) if isinstance(x, dict) else (x[0], x[1], x[2])
        w = str(w or "").strip()
        if not w:
            continue
        if out and re.match(r"^\.[\w.]", w) and re.search(r"\w$", out[-1]["w"]):
            out[-1]["w"] += w
            out[-1]["e"] = float(e)
            continue
        out.append({"w": w, "s": float(s), "e": float(e)})
    for i, x in enumerate(out):
        x["i"], x["c"] = i, _clean(x["w"])
    return out


def _ends_sentence(words: list, i: int) -> bool:
    w = words[i]["w"]
    if not re.search(r"[.!?][\"'”’)\]]*$", w):
        return False
    if re.fullmatch(r"(?:[A-Z]\.){2,}", w) and i + 1 < len(words) and not words[i + 1]["w"][:1].isupper():
        return False                                               # "U.S. government"
    return True


def _ends_clause(words: list, i: int) -> bool:
    return _ends_sentence(words, i) or bool(re.search(r"[,;:—–][\"'”’)]*$", words[i]["w"]))


def sentences(words: list, script_sentences=None) -> list:
    """[(i0, i1)] word ranges of the sentences (the script's own when its word count matches the clock)"""
    if script_sentences:
        counts = [len(str(s).split()) for s in script_sentences]
        if sum(counts) == len(words):
            out, i = [], 0
            for n in counts:
                if n:
                    out.append((i, i + n))
                    i += n
            return out
    out, i0 = [], 0
    for i in range(len(words)):
        if _ends_sentence(words, i) or i == len(words) - 1:
            out.append((i0, i + 1))
            i0 = i + 1
    return out


def _is_num(c: str) -> bool:
    return bool(re.search(r"\d", c)) or c.lower() in NUMWORD


def _proper(words: list, i: int, starts: set) -> bool:
    w = words[i]["c"]
    if not w or not w[:1].isupper() or w.lower() in STOP or w == "I" or _is_num(w):
        return False
    if i not in starts or (len(w) > 1 and w.isupper()):
        return True
    nx = words[i + 1]["c"] if i + 1 < len(words) else ""
    if nx[:1].isupper() and nx.lower() not in STOP and not _ends_clause(words, i):
        return True                                                # "Elon Musk ..." at a sentence start
    return any(x["c"] == w for j, x in enumerate(words) if j not in starts)    # capitalised mid-sentence too


def score(words: list, i: int, starts: set) -> float:
    """how concrete / picturable a word is (0 = never a picture)"""
    c = words[i]["c"]
    if not c:
        return 0.0
    if _is_num(c) or c.startswith(("$", "€", "£")):
        return 8.0
    if _proper(words, i, starts):
        return 7.0
    lo = c.lower()
    if lo in STOP or len(lo) < 3:
        return 0.0
    if lo in WEAK:
        return 1.0
    s = 3.0 + min(len(lo), 10) / 10.0
    if lo.endswith("ly"):
        s -= 2.0
    elif lo.endswith(("ing", "ed")):
        s -= 1.0
    if lo.endswith(("ness", "ity", "tion", "ment", "ism", "ance", "ence")):
        s -= 0.8
    if any(re.search(p, lo) for p, _, _ in PICTURE):
        s += 1.5
    return max(s, 0.5)


def phrase(words: list, i: int, starts: set) -> tuple:
    """(i0, i1, text): the full name / figure / compound around word i"""
    n = len(words)
    if _proper(words, i, starts):
        a = i
        while a > 0 and not _ends_clause(words, a - 1) and _proper(words, a - 1, starts):
            a -= 1
        b = i + 1
        while b < n and not _ends_clause(words, b - 1) and _proper(words, b, starts):
            b += 1
    elif _is_num(words[i]["c"]) or words[i]["c"].startswith(("$", "€", "£")) or MONEYW.match(words[i]["c"]):
        a, b = i, i + 1
        while a > 0 and i - a < 3 and not _ends_clause(words, a - 1) and (
                _numish(words[a - 1]["c"]) or words[a - 1]["c"].startswith(("$", "€", "£"))):
            a -= 1                                                 # "11.5 trillion dollars" from any of its words
        while b < n and b - i < 4 and not _ends_clause(words, b - 1) and (
                _is_num(words[b]["c"]) or MONEYW.match(words[b]["c"]) or UNITW.match(words[b]["c"])):
            b += 1
    else:
        a, b = i, i + 1
        pv = words[i - 1]["c"].lower() if i > 0 else ""
        if i > 0 and not _ends_clause(words, i - 1) and score(words, i, starts) >= 3 and pv not in STOP and \
                len(pv) >= 3 and not pv.endswith(("ly", "ing", "ed")) and not _proper(words, i - 1, starts) and \
                not _is_num(pv) and (pv not in WEAK or pv in ("single", "whole", "new", "entire", "real", "big")):
            a = i - 1                                              # "single building", "chip fab", "new chip"
    return a, b, " ".join(_clean(words[k]["w"]) for k in range(a, b))


# ── what the script asks for: reveals, bursts, holds ────────────────────────────────────────────────────────────────
def _numish(c: str) -> bool:
    return _is_num(c) or c.lower().rstrip("s") in NUMWORD


def _money_at(words: list, i: int) -> bool:
    c = words[i]["c"]
    if c.startswith(("$", "€", "£")):
        return True
    if not _numish(c):
        return False
    for k in range(i + 1, min(i + 5, len(words))):
        if _ends_clause(words, k - 1):
            break
        ck = words[k]["c"]
        if MONEYW.match(ck):
            return True
        if not (_numish(ck) or ck.lower() == "of"):
            break
    return False


def _word_at(words: list, g) -> int:
    if isinstance(g, int):
        return g if 0 <= g < len(words) else -1
    if "i" in g:
        return int(g["i"])
    t = float(g.get("t", 0.0))
    want = _clean(str(g.get("word", ""))).lower()
    pool = [x for x in words if not want or x["c"].lower() == want] or words
    return min(pool, key=lambda x: abs(x["s"] - t))["i"]


def find_reveals(words: list, sents: list, given=None, after_t: float = 0.0) -> list:
    """[{i, at (cut word), kind, pri}] — hard-placed words, >= 2.5 s apart, none inside the hook"""
    starts = {a for a, _ in sents}
    cand = []
    if given is not None:
        for g in given:
            i = _word_at(words, g)
            if i >= 0:
                cand.append({"i": i, "at": i, "kind": (g.get("kind") if isinstance(g, dict) else "") or "thesis",
                             "pri": 9, "hero": bool(isinstance(g, dict) and g.get("hero"))})
    else:
        seen = set()
        for i, x in enumerate(words):
            c, lo = x["c"], x["c"].lower()
            prev = words[i - 1] if i else None
            cont = prev is not None and not _ends_clause(words, i - 1) and (_numish(prev["c"]) or
                                                                            prev["c"].startswith("$"))
            nxt = words[i + 1]["c"].lower() if i + 1 < len(words) else ""
            at = i
            if YEAR.match(c):
                kind, pri = "era", 3
            elif _money_at(words, i) and not cont:
                kind, pri = "money", 5
            elif re.search(r"\d", c) and not cont and nxt == "times":
                kind, pri = "count", 4
            elif re.search(r"\d", c) and not cont:
                kind, pri = "record", 4
            elif lo in SUPER and prev is not None and prev["c"].lower() == "the":
                k, clause = i, []
                while k < len(words):
                    clause.append(words[k]["c"].lower())
                    if _ends_clause(words, k):
                        break
                    k += 1
                if not set(clause) & {"earth", "ever", "history", "world", "planet", "anyone"}:
                    continue
                kind, pri, at = "record", 3, i - 1
            elif _proper(words, i, starts) and not (prev is not None and _proper(words, i - 1, starts)
                                                    and not _ends_clause(words, i - 1)):
                key = phrase(words, i, starts)[2].lower()
                if key in seen:
                    continue
                seen.add(key)
                kind, pri = "name", 4
            else:
                continue
            cand.append({"i": i, "at": at, "kind": kind, "pri": pri})
    out = []
    for r in sorted(cand, key=lambda r: (-r["pri"], words[r["at"]]["s"])):
        t = words[r["at"]]["s"]
        if t >= after_t and all(abs(t - words[o["at"]]["s"]) >= 2.5 for o in out):
            out.append(r)
    out.sort(key=lambda r: words[r["at"]]["s"])
    if any(r.get("hero") for r in out):             # the director named it
        return out
    for r in out:                                   # the hook's named reveal (~6-9 s) = the hero word + sub drop
        if r["kind"] in ("name", "thesis", "record") and 4.5 <= words[r["at"]]["s"] <= 10.5:
            r["hero"] = True
            return out
    if given is None:                               # none named: sentence 3's last strong word (§11 beat 3)
        for a, b in sents[1:4]:
            if 4.5 <= words[a]["s"] <= 10.5:
                k = next((k for k in range(b - 1, a - 1, -1) if score(words, k, starts) >= 3), None)
                if k is not None and all(abs(words[k]["s"] - words[o["at"]]["s"]) >= 2.5 for o in out):
                    out.append({"i": k, "at": k, "kind": "thesis", "pri": 9, "hero": True})
                    out.sort(key=lambda r: words[r["at"]]["s"])
                    break
    return out


def _clause_end(words: list, i: int) -> int:
    while i < len(words) - 1 and not _ends_clause(words, i):
        i += 1
    return i


def find_bursts(words: list, sents: list, reveals: list, family: str) -> list:
    """[{i, device, dur, img (min, max f)}] — lists, 'every X', lifetimes, counts, money (bible §5.4, §9)"""
    starts = {a for a, _ in sents}
    n, out = len(words), []
    for r in reveals:
        if r["kind"] == "money":
            out.append({"i": r["at"], "device": "flipbook", "dur": 0.8, "img": (2, 3), "reveal": True})
        elif r["kind"] == "count":
            out.append({"i": r["at"], "device": "count_card" if family == "glow" else "card_montage",
                        "dur": 1.2, "img": (2, 4), "reveal": True})
    for i, x in enumerate(words):
        lo = x["c"].lower()
        span = words[_clause_end(words, i)]["e"] - x["s"]
        if lo in ("every", "each") and i + 1 < n and max(score(words, k, starts)
                                                         for k in range(i + 1, min(i + 3, n))) >= 3:
            out.append({"i": i, "device": "card_montage", "dur": min(1.4, max(0.6, span)), "img": (2, 4)})
        elif family == "glow" and lo in ("this", "these") and x["s"] > 3.5 and i + 1 < n and \
                max(score(words, k, starts) for k in range(i + 1, min(i + 3, n))) >= 3:
            out.append({"i": i, "device": "g3_strobe", "dur": 0.5, "pattern": [1, 3, 1, 1, 3, 5, 1]})
    low = ""
    pos = []
    for x in words:
        pos.append(len(low))
        low += x["c"].lower() + " "
    for m in LIFETIME.finditer(low):
        i = max(k for k, p in enumerate(pos) if p <= m.start())
        out.append({"i": i, "device": "life_stack" if family == "glow" else "photo_deck", "dur": 0.8, "img": (1, 3)})
    for a, b in sents:                              # tight lists: >= 3 short clauses with no pause between
        run, k = [], a
        while k < b:
            e = _clause_end(words, k)
            run.append((k, e))
            k = e + 1
        items = [(p, q) for p, q in run if q - p < 3]
        for j in range(len(items) - 2):
            trio = items[j:j + 3]
            if all(trio[m + 1][0] == trio[m][1] + 1 and words[trio[m + 1][0]]["s"] - words[trio[m][1]]["e"] < 0.25
                   for m in range(2)):
                dur = words[trio[-1][1]]["e"] - words[trio[0][0]]["s"]
                out.append({"i": trio[0][0], "device": "card_montage", "dur": min(1.4, max(0.6, dur)), "img": (2, 4)})
                break
    return sorted(out, key=lambda d: words[d["i"]]["s"])


def find_holds(words: list, sents: list, soundbites, end_f: int) -> list:
    """[{f0, f1, why, pri}] — the only shots > 1.3 s: last line, soundbites, section-turn lines (bible §5.5)"""
    out = []
    a, _ = sents[-1]
    f0 = max(_f(words[a]["s"]) - LEAD, end_f - 57)
    out.append({"f0": min(f0, end_f - 39), "f1": end_f, "why": "last_line", "pri": 9})
    for t0, t1 in soundbites or []:
        out.append({"f0": _f(t0) - LEAD, "f1": _f(t1), "why": "soundbite", "pri": 8})
    for i in range(1, len(words)):
        if words[i]["s"] - words[i - 1]["e"] >= 0.45 and _ends_clause(words, i - 1):
            e = _clause_end(words, i)
            f0 = _f(words[i]["s"]) - LEAD
            f1 = min(f0 + 57, _f(words[e + 1]["s"]) - LEAD if e + 1 < len(words) else end_f)
            if e - i <= 7 and f1 - f0 >= 39:
                out.append({"f0": f0, "f1": f1, "why": "section", "pri": 5})
        if words[i]["c"].lower() in ("earth", "planet", "world", "globe"):
            f0 = _f(words[i]["s"]) - LEAD
            out.append({"f0": f0, "f1": f0 + 42, "why": "earth", "pri": 6})
    return out


# ── the track: fixed segments first, the rhythm fills the rest ──────────────────────────────────────────────────────
def _it(f0: int, f1: int, kind: str, **kw) -> dict:
    d = {"f0": int(f0), "f1": int(f1), "kind": kind, "device": "", "noun": "", "query": "", "src": "footage",
         "treatment": {"move": "static"}, "transition": "cut", "sfx": [], "caption_mute": False, "reveal": False}
    d.update(kw)
    return d


class _Track:
    def __init__(self, total: int):
        self.total, self.segs = total, []

    def room(self, f0: int, f1: int) -> int:
        """the end of the free run [f0, x) with x <= f1 (== f0 when f0 is taken)"""
        if not 0 <= f0 < self.total or any(a <= f0 < b for a, b, _ in self.segs):
            return f0
        return min([a for a, _, _ in self.segs if a > f0] + [f1, self.total])

    def add(self, items: list) -> None:
        self.segs.append((items[0]["f0"], items[-1]["f1"], items))
        self.segs.sort(key=lambda s: s[0])

    def holds_ok(self, f0: int, f1: int, skip: tuple = ()) -> bool:
        """<= 5 holds per minute bin (bible: <= 6), >= 5 s apart (holds whose device is in skip don't space)"""
        hs = [it for _, _, its in self.segs for it in its if it["f1"] - it["f0"] >= 39 and it["kind"] != "burst"]
        if any(abs(it["f0"] - f0) < 5 * FPS for it in hs if it.get("device") not in skip):
            return False
        return sum(1 for it in hs if it["f0"] // (60 * FPS) == f0 // (60 * FPS)) < 5


def _fit(pairs: list, L: int, cap: int = 9) -> list:
    """stretch / squeeze a measured (frames, device) list to L frames: 1-f flashes stay 1 f, images <= cap"""
    pairs = [list(p) for p in pairs]
    while sum(p[0] for p in pairs) > L and pairs:
        big = max(range(len(pairs)), key=lambda j: pairs[j][0])
        if pairs[big][0] > 1:
            pairs[big][0] -= 1
        else:
            plain = [j for j, p in enumerate(pairs) if not p[1]] or [len(pairs) - 1]
            pairs.pop(plain[len(plain) // 2])
    k = 0
    while sum(p[0] for p in pairs) < L:
        grow = [j for j, p in enumerate(pairs) if 2 <= p[0] < (cap if p[1] == "collage" else 7)]
        if not grow:
            pairs.append([min(3, L - sum(p[0] for p in pairs)), ""])
            continue
        pairs[grow[k % len(grow)]][0] += 1
        k += 1
    return [tuple(p) for p in pairs]


def _flip(L: int, lo: int, hi: int, rng) -> list:
    """burst image lengths (lo..hi f) summing to L"""
    out = []
    while L - sum(out) > hi:
        out.append(rng.randint(lo, hi))
    if L - sum(out) > 0:
        out.append(L - sum(out))
    return out


def _hook_end(words: list, sents: list, family: str) -> int:
    hi = 3.9 if family == "glow" else 4.0
    for a, _ in sents[1:]:
        if 1.4 <= words[a]["s"] <= hi:
            return _f(words[a]["s"]) - LEAD
        if words[a]["s"] > hi:
            break
    aim = 2.8 if family == "glow" else 3.4
    cl = [words[i]["s"] for i in range(1, len(words)) if _ends_clause(words, i - 1) and 1.4 <= words[i]["s"] <= hi]
    ws = cl or [x["s"] for x in words if 1.4 <= x["s"] <= hi] or [aim]
    return _f(min(ws, key=lambda s: abs(s - aim))) - LEAD


TEXTURE = ["hands typing on a glowing screen, close-up", "macro human eye", "company sign, low angle",
           "nebula fly-through", "city lights from orbit", "server room lights", "crowd timelapse"]


def _hook(words: list, sents: list, family: str, rng, starts: set, fast_max: int = 0) -> tuple:
    """(items, body_from): 24-31 images of 1-7 f under sentence 1, exits on sentence 2's lead frame (bible §11)"""
    end = _hook_end(words, sents, family)
    a, b = sents[0]
    s1 = [i for i in range(a, b) if words[i]["s"] < end / FPS + 0.2]
    names = [i for i in s1 if _proper(words, i, starts)]
    person = phrase(words, names[0], starts)[2] if names else ""
    nouns = []
    for i in s1:
        p = phrase(words, i, starts)[2]
        if score(words, i, starts) >= 3 and p not in nouns:
            nouns.append(p)
    money = next((i for i in s1 if _money_at(words, i)), None)
    n_plain = sum(1 for _, d in (HOOK_GLOW if family == "glow" else HOOK_PAPER) if not d)

    def img(f0: int, n: int, dev: str, k: int) -> dict:
        it = _it(f0, f0 + n, "hook", device=dev)
        if dev in SAME_PREV:
            it.update(src="fx")
        elif dev in ("open", "energy", "code"):
            it.update(src="owned:" + ("code" if dev == "code" else "energy"),
                      query="green code rain on black" if dev == "code" else "abstract light tunnel / film burn")
        elif dev == "art_plate":
            it.update(noun="art plate", query="public-domain Renaissance sketch, two hands", src="still")
        elif dev == "money_macro":
            it.update(noun="banknote", query="banknote macro close-up", src="still", **{"class": "money"})
        elif dev == "collage":
            it.update(noun=person or (nouns[0] if nouns else ""), src="kit:collage",
                      query=f"dark collage of cut-outs about {person or (nouns[0] if nouns else 'the subject')}")
        elif person:
            age = 2 + round(k * 48 / max(1, n_plain - 1))
            it.update(noun=person, query=f"{person} photo at age {age}", src="photo", entity=person,
                      **{"class": "person"})
        else:
            noun = nouns[k % len(nouns)] if nouns else ""
            it.update(noun=noun, query=f"{noun}: {TEXTURE[k % len(TEXTURE)]}", src="footage")
        if dev == "g1_negative":
            it["treatment"] = {"move": "static", "neg": True}
        return it

    items, f, k = [], 0, 0
    if family == "glow":
        burst = end - 6 if end <= 114 else 80          # sample 10-14: sentence 1 may run to 3.8 s (t2's hook 3.0-3.8 s)
        L = max(burst, 10)
        pairs = _fit(HOOK_GLOW, min(L, fast_max) if fast_max else L)
        if fast_max and L > fast_max and pairs and pairs[-1][1] == "collage":
            pairs[-1] = (pairs[-1][0] + L - fast_max, "collage")   # r3 10-14: the fast part ends by 3.0 s, the
        for n, dev in pairs:                                       # collage card holds the rest (a readable plate)
            items.append(img(f, n, dev, k))
            k += 0 if dev else 1
            f += n
        items.append(_it(f, f + 1, "breath", device="x4_breath", src="canvas", canvas=FAMILY["glow"]["canvas"]))
        land1 = end + 17 if end <= 114 else f + 23
        items.append(_it(f + 1, land1, "body", device="landing", transition="x1_whiteburn",
                         sfx=[{"t": round(min(end, land1 - 1) / FPS, 3), "kind": "low_hit"}]))
        body_from = land1
    else:
        tex, proof, push = max(8, round(end * 0.365)), max(12, round(end * 0.18)), max(10, round(end * 0.19))
        flip = end - tex - proof - push
        if flip < 8:
            flip, push = 0, end - tex - proof
        for n, dev in _fit(HOOK_PAPER, tex):
            items.append(img(f, n, dev, k))
            k += 0 if dev else 1
            f += n
        fig = phrase(words, money, starts)[2] if money is not None else (nouns[0] if nouns else "")
        ev = [{"t": round(words[money]["s"] - LEAD / FPS, 3), "what": "highlight"}] if money is not None else []
        items.append(_it(f, f + proof, "hook", device="proof", noun=fig, src="doc", events=ev,
                         query=f"real headline or article about {fig}, the figure highlighted",
                         treatment={"move": "push", "rate": FAMILY["paper"]["push"]}))
        f += proof
        if flip:
            fr = _flip(flip, 2, 3, rng)
            noun = "banknote" if money is not None else (nouns[1] if len(nouns) > 1 else fig)
            items.append(_it(f, f + flip, "burst", device="flipbook" if money is not None else "card_montage",
                             frames=fr, n=len(fr), noun=noun, src="still",
                             query=f"{noun} macro, identically framed" if money is not None else f"{noun} examples",
                             **({"class": "money"} if money is not None else {})))
            f += flip
        nx = nouns[2] if len(nouns) > 2 else (nouns[-1] if nouns else "")
        items.append(_it(f, end, "hook", device="push", noun=nx, query=f"{nx}, dutch angle",
                         treatment={"move": "push", "rate": 15.0}))
        body_from = end
    items[0]["sfx"] = [{"t": 0.0, "kind": "sub_hit"}]
    return items, body_from


def _soundbite(f0: int, f1: int, rng, clear: bool = False) -> list:
    """the subject's own words: a home-base composite, 3-8 f inserts every 0.5-1.3 s, each return punched in tighter
    (clarity: 12-15 f inserts, each with room for a 12 f return)"""
    out, f, k = [], f0, 0
    while f < f1:
        base = min(f1 - f, rng.randint(16, 40))
        if clear and 0 < f1 - f - base < 12:
            base = f1 - f
        out.append(_it(f, f + base, "hold", device="soundbite", src="composite", transition="x5_punch" if k else "cut",
                       treatment={"move": "punch", "scale": (1.0, 1.2, 1.5)[min(k, 2)]}))
        f, k = f + base, k + 1
        if f1 - f >= (28 if clear else 12):
            ins = rng.randint(12, 15) if clear else rng.randint(3, 8)
            out.append(_it(f, f + ins, "body", device="insert"))
            f += ins
    return out


def _place_reveal(tr: _Track, words: list, r: dict, bursts: list, starts: set, family: str, rng,
                  used: dict, clear: bool = False) -> None:
    cut = _f(words[r["at"]]["s"]) - LEAD
    noun = phrase(words, r["i"], starts)[2]
    if words[r["i"]]["c"].lower() in SUPER:          # "the biggest money manager", "the most powerful government"
        k, ph = r["i"], []
        while k < len(words) and len(ph) < 4 and (k == r["i"] or words[k]["c"].lower() not in STOP or
                                                   words[k]["c"].lower() in ("thing", "one")):
            ph.append(_clean(words[k]["w"]))
            if _ends_clause(words, k):
                break
            k += 1
        noun = " ".join(ph)
    hit = {"t": round(cut / FPS + 0.033, 3), "kind": "sub_drop" if r.get("hero") else "sub_hit"}
    quiet = {"t": round(cut / FPS - 0.18, 3), "kind": "micro_silence", "dur": 0.15}
    b = next((d for d in bursts if d.get("reveal") and d["i"] == r["at"]), None)
    if b and cut - used.get(b["device"], -10 ** 9) < 20 * FPS:
        b = None                                    # never the same device twice within 20 s
    if b:
        used[b["device"]] = cut                                           # money flipbook / count card on the figure
        end = tr.room(cut, cut + round(b["dur"] * FPS))
        if end - cut < 8:
            return
        fr = _flip(end - cut, b["img"][0], b["img"][1], rng)
        it = _it(cut, end, "burst", device=b["device"], frames=fr, n=len(fr), noun=noun, src="still",
                 query=f"{noun}: banknote macro, identically framed" if r["kind"] == "money" else f"{noun}, one per card")
        if r["kind"] == "money":
            it["class"] = "money"
    else:
        L, dev = {"name": 20, "thesis": 20, "era": 21, "record": 24}.get(r["kind"], 20), ""
        if clear:                                   # r3 10-14: a reveal is a proof shot (a name carries its label)
            L = CLAR_REVEAL.get(r["kind"], 30)
        if r.get("hero"):
            L, dev = (16, "hero_word") if family == "glow" else (32, "name_screen")
        elif r["kind"] == "record":
            ce = _clause_end(words, r["i"])
            nx = _f(words[ce + 1]["s"]) - LEAD if ce + 1 < len(words) else _f(words[ce]["e"]) + 2
            hl = min(60, nx - cut)
            # final 10-14: the record's scale shot is not spaced off the last-line hold (a 205 wpm voice put "more
            # than the entire German stock market" 4.9 s before it -> the slabs device never came)
            if hl >= 39 and tr.holds_ok(cut, cut + hl, skip=("last_line",)) and tr.room(cut, cut + hl) - cut >= hl:
                L, dev = hl, "scale"
        end = tr.room(cut, cut + L)
        if end - cut < 6:
            return
        it = _it(cut, end, "reveal", device=dev, noun=noun)
        if dev == "hero_word":
            it.update(src="kit:hero_word")
        elif dev == "name_screen":
            it.update(src="composite", caption_mute=True, query=f"retro CRT screen in a dark room spelling {noun}")
        elif dev == "scale":
            it.update(treatment={"move": "push", "rate": FAMILY[family]["push"]}, query=f"{noun}: scale shot")
        if r["kind"] == "era":
            it["class"] = "era"
    it.update(reveal=True, rkind=r["kind"], word_i=r["at"], sfx=[quiet, hit] + ([{"t": round(end / FPS, 3), "kind": "gate"}]
                                                                 if r.get("hero") else []))
    if r["kind"] == "name":
        it["entity"] = noun
    tr.add([it])


def _place_burst(tr: _Track, words: list, d: dict, starts: set, last: dict, rng) -> None:
    cut = _f(words[d["i"]]["s"]) - LEAD
    if any(abs(cut - a) < 4 * FPS for a, _, its in tr.segs if its[0]["kind"] == "burst") or \
            cut - last.get(d["device"], -10 ** 9) < 20 * FPS:
        return
    pat = d.get("pattern")
    end = tr.room(cut, cut + (sum(pat) if pat else round(d["dur"] * FPS)))
    if end - cut < (len(pat) if pat else 8):
        return
    k = next((k for k in range(d["i"], min(d["i"] + 4, len(words))) if score(words, k, starts) >= 3), d["i"])
    noun = phrase(words, k, starts)[2]
    if pat:
        fr, acc = [], cut
        for n in pat:
            n = min(n, end - acc)
            if n > 0:
                fr.append(n)
                acc += n
        it = _it(cut, end, "burst", device="g3_strobe", frames=fr, n=(len(fr) + 1) // 2, noun=noun, src="still",
                 black=[j % 2 == 1 for j in range(len(fr))], query=f"{noun}, macro close-up")
    else:
        fr = _flip(end - cut, d["img"][0], d["img"][1], rng)
        it = _it(cut, end, "burst", device=d["device"], frames=fr, n=len(fr), noun=noun, src="still",
                 query=f"{noun}: {len(fr)} different examples" if d["device"] != "life_stack" else
                 f"{noun}: photos stepping back in age")
    tr.add([it])
    last[d["device"]] = cut


def _cap_on_f(words: list, i: int) -> int:
    """fix-rhythm 10-14: the first frame on which word i's caption page is up when a pause > 0.35 s comes before it
    (fast/captions.pages: on = min(word - 2 f, prev_end + 0.15 s); the screen is blank from prev_end + 0.05 s)"""
    if i <= 0 or words[i]["s"] - words[i - 1]["e"] <= 0.35:
        return 0
    return int(math.ceil(min(words[i]["s"] - 2.0 / FPS, words[i - 1]["e"] + 0.15) * FPS + 0.2))


def _cap_blanks(words: list) -> list:
    """[(f0, f1)] frames with no caption page (the pauses > 0.35 s), as fast/captions.pages times them"""
    out = []
    for i in range(1, len(words)):
        on = _cap_on_f(words, i)
        if on:
            out.append((int(math.floor((words[i - 1]["e"] + 0.05) * FPS)), on))
    return out


def _place_breaths(tr: _Track, words: list, starts: set, family: str, body_from: int, kn=None) -> None:
    """GLOW: a pause after a clause = 1-10 f of black holding only the caption. PAPER: a short connective phrase
    ("Now," "and it is." "It isn't.") = a white paper page, 3-36 f, the sentence becomes the shot."""
    P, last = FAMILY[family], -10 ** 9
    for i in range(1, len(words)):
        gap = words[i]["s"] - words[i - 1]["e"]
        nxt = _f(words[i]["s"]) - LEAD
        if nxt < body_from + 2:
            continue
        if family == "glow":
            if gap < 0.3 or not _ends_clause(words, i - 1) or \
                    nxt - last < (8 if _cruising(nxt, tr.total, kn or {}) else 3) * FPS:
                continue
            # fix-rhythm 10-14: law 7 — a breath frame CARRIES the caption. fast/captions.pages blanks the page in a
            # pause > 0.35 s from prev_end + 0.05 s until the next page loads (prev_end + 0.15 s): start after that
            b0 = max(_f(words[i - 1]["e"]) + 1, nxt - P["breath_max"], _cap_on_f(words, i))
            if nxt - b0 < 2:
                continue
            if nxt - b0 >= 1 and tr.room(b0, nxt) == nxt:
                tr.add([_it(b0, nxt, "breath", device="x4_breath", src="canvas", canvas=P["canvas"])])
                last = nxt
            continue
        if not (i in starts or _ends_clause(words, i - 1)):
            continue
        e = _clause_end(words, i)
        if e - i > 3 or any(score(words, k, starts) >= 3 for k in range(i, e + 1)):
            continue
        p0 = max(_f(words[i - 1]["e"]) + 1, nxt - 8)
        p0 = max([p0] + [b for a, b, _ in tr.segs if a <= p0 < b and b <= nxt + 2])   # after a hold ending here
        end = tr.room(p0, min(_f(words[e]["e"]) + 3, p0 + P["breath_max"]))
        if end - p0 >= 3:
            tr.add([_it(p0, end, "breath", device="paper_page", src="canvas", canvas=P["canvas"],
                        text=" ".join(words[k]["w"] for k in range(i, e + 1)),
                        sfx=[{"t": round(p0 / FPS, 3), "kind": "sub_hit"}])])


def _fill(G: int, p: dict, rng) -> list:
    """G frames of rhythm, shot by shot: lognormal lengths around p['med'] clipped to p['lo']..p['hi'], the last one
    takes the rest (fix-rhythm 10-14: the old per-span normalising below squeezed every pause-to-pause span into
    near-equal shots — the sample's body was 13-20 f almost everywhere, held p90 0.93 s vs the refs' 1.13-1.17 s)"""
    if G <= 0:
        return []
    if p.get("norm"):
        return _fill_norm(G, p, rng)
    lo, hi = min(p["lo"], G), p["hi"]
    out, rem = [], G
    while rem > 0:
        L = max(lo, min(hi, int(round(p["med"] * math.exp(rng.gauss(0, p["sig"]))))))
        if rem - L < lo:                            # nothing fits after it: this shot takes the rest
            L = rem if rem <= hi else max(lo, min(rem - lo, rem // 2 + rng.randint(-3, 3)))
        out.append(L)
        rem -= L
    rng.shuffle(out)
    return out


def _fill_norm(G: int, p: dict, rng) -> list:
    """(the pre-10-14 fill) lognormal shot lengths normalised to G, each within p['lo']..p['hi'] when possible"""
    if G <= 0:
        return []
    mu = p["med"] * math.exp(p["sig"] ** 2 / 2)
    n = max(1, round(G / mu))
    while n > 1 and G / n < p["lo"]:
        n -= 1
    while G / n > p["hi"]:
        n += 1
    ws = [math.exp(rng.gauss(0, p["sig"])) for _ in range(n)]
    raw = [G * w / sum(ws) for w in ws]
    out = [int(r) for r in raw]
    for j in sorted(range(n), key=lambda j: raw[j] - out[j], reverse=True)[:G - sum(out)]:
        out[j] += 1
    lo, hi = min(p["lo"], G), p["hi"]
    for _ in range(4 * n):                          # keep every shot inside lo..hi
        big, small = max(range(n), key=lambda x: out[x]), min(range(n), key=lambda x: out[x])
        if out[big] > hi and out[small] < hi:
            give = min(out[big] - hi, hi - out[small])
        elif out[small] < lo and out[big] > lo:
            give = min(lo - out[small], out[big] - lo)
        else:
            break
        out[big] -= give
        out[small] += give
    return [o for o in out if o > 0]


def _params(f: int, total: int, family: str, kn: dict, chapters: list) -> dict:
    p = dict(FAMILY[family])
    if clarity_on(kn):                              # r3 10-14: no micro inserts, shots 12-40 f around 19 f
        p.update(CLARITY[family])
    if family == "paper" and f >= total - 12 * FPS:
        p["med"] = p["end_med"]                     # PAPER breathes out: ~0.8 s shots at the end
    if kn.get("beats") and f >= _f(kn.get("kick_from", 10 ** 9)):
        p["micro"] = 0.0                            # GLOW kick section: one shot per beat
    if _cruising(f, total, kn, chapters):
        p.update(CRUISE)
    return p


def _cruising(f: int, total: int, kn: dict, chapters=None) -> bool:
    """FAST cruise: videos > 5 min, after the first 75 s, outside the first 15 s of each chapter"""
    chapters = (kn.get("chapters") or []) if chapters is None else chapters
    return bool(kn.get("cruise")) and total > 300 * FPS and f > 75 * FPS and \
        not any(c * FPS <= f < (c + 15) * FPS for c in chapters)


def _cruise_bursts(tr: _Track, words: list, starts: set, kn: dict, rng) -> None:
    """FAST cruise (bible §13.10): between full-pace stretches, one cheap 0.4 s still burst every ~14 s"""
    t = 75.0
    while t < tr.total / FPS - 10:
        a, b = _f(t), _f(t + CRUISE_BURST_S)
        busy = any(its[0]["kind"] == "burst" and a - _f(10) <= s0 < b for s0, _, its in tr.segs)
        if not busy and _params(a, tr.total, "glow", kn, kn["chapters"]).get("med") == CRUISE["med"]:
            cand = sorted((i for i, x in enumerate(words) if t + 2 <= x["s"] < t + CRUISE_BURST_S - 2
                           and score(words, i, starts) >= 3), key=lambda i: -score(words, i, starts))
            for i in cand[:6]:
                cut = _f(words[i]["s"]) - LEAD
                if tr.room(cut, cut + 12) == cut + 12:
                    noun = phrase(words, i, starts)[2]
                    fr = _flip(12, 2, 3, rng)
                    tr.add([_it(cut, cut + 12, "burst", device="flipbook", frames=fr, n=len(fr), noun=noun,
                                src="still", query=f"{noun}: {len(fr)} identically framed stills")])
                    break
        t += CRUISE_BURST_S


def _gaps(tr: _Track) -> list:
    out, f = [], 0
    for a, b, _ in tr.segs:
        if a > f:
            out.append((f, a))
        f = max(f, b)
    if f < tr.total:
        out.append((f, tr.total))
    return out


def _micro(n: int, p: dict, rng, room: int = 99) -> list:
    """[(frames, device)] of one held shot: with p['micro'] a run of 1-3 inserts of 2-4 f before or after it
    (t1's flicker layer past the hook: half of its image events are <= 6 f); the held part keeps >= p['lo'];
    `room` = inserts still allowed in this 10 s window (§15: 16-28 changes per 10 s)"""
    if p.get("norm"):                               # the 10-13 single insert (PAPER)
        if n >= p["lo"] + 5 and rng.random() < p["micro"]:
            ins = rng.choice((2, 3, 3, 4, 4, 5))
            return [(ins, "insert"), (n - ins, "")] if rng.random() < 0.5 else [(n - ins, ""), (ins, "insert")]
        return [(n, "")]
    if n < p["lo"] + 4 or room <= 0 or rng.random() >= p["micro"]:
        return [(n, "")]
    k = min(room, rng.choices([a for a, _ in MICRO_RUN], [w for _, w in MICRO_RUN])[0])
    run = [rng.choice((2, 2, 3, 3, 4)) for _ in range(k)]
    while run and sum(run) > n - p["lo"]:
        run.pop()
    if not run:
        return [(n, "")]
    ins = [(m, "insert") for m in run]
    return ins + [(n - sum(run), "")] if rng.random() < 0.45 else [(n - sum(run), "")] + ins


def _fill_track(tr: _Track, words: list, family: str, kn: dict, rng) -> None:
    anchors = {_f(words[i]["s"]) - LEAD for i in range(1, len(words)) if words[i]["s"] - words[i - 1]["e"] >=
               (0.5 if _cruising(_f(words[i]["s"]), tr.total, kn) else 0.25)}
    # GLOW kick section: every cut on a kick (-2 f), but not every kick gets a cut — t1's 12 snapped cuts in ~9-12 s
    # leave some shots 2 beats long (fix-rhythm 10-14: one shot per beat made the ending a flat run of 17 f shots)
    beats, drop = [], False
    for b in sorted(_f(b) - 2 for b in kn.get("beats") or [] if b >= kn.get("kick_from", 10 ** 9)):
        drop = (not drop) and bool(beats) and rng.random() < 0.3
        if not drop:
            beats.append(b)
    beat_f = set(beats)
    anchors |= beat_f
    chapters = kn.get("chapters") or []
    # line holds: the shot that lands a line before a pause may hold 1.3-1.7 s (t1 7.8, t2 5.9 holds/min; the sample
    # had 2 in 37 s) — ~5 / min with every hold of the plan counted (bible: <= 6 / min), >= 5 s apart, longest spans first
    micro_n = {}
    holds = [it["f0"] for _, _, its in tr.segs for it in its if it["kind"] != "burst" and it["f1"] - it["f0"] >= 39]
    mins = tr.total / (60.0 * FPS)
    budget = min(int(6.0 * mins), max(len(holds), int(round(5.0 * mins))))
    spans = []
    mn = CLAR_MIN if clarity_on(kn) else 6          # r3 10-14: no anchor makes a shot < 12 f
    for g0, g1 in _gaps(tr):
        pts = [g0]
        for a in sorted(x for x in anchors if g0 + mn <= x <= g1 - mn):
            if a - pts[-1] >= mn:
                pts.append(a)
        pts.append(g1)
        spans.append(list(zip(pts, pts[1:])))
    cand = [(x0, x1) for sp in spans for x0, x1 in sp
            if x1 in anchors and x1 not in beat_f and x1 - x0 >= 39 + FAMILY[family]["lo"]]
    rng.shuffle(cand)
    cand.sort(key=lambda c: -((c[1] - c[0]) // FPS))
    hold_at = {}
    for x0, x1 in cand:
        p = _params(x0, tr.total, family, kn, chapters)
        if len(holds) >= budget:
            break
        if rng.random() < p.get("hold", 0) and all(abs(x1 - 45 - h) >= 5 * FPS for h in holds):
            hold_at[(x0, x1)] = min(x1 - x0 - p["lo"], rng.randint(39, 50))
            holds.append(x1 - hold_at[(x0, x1)])
    for sp in spans:
        items = []
        for x0, x1 in sp:
            p = _params(x0, tr.total, family, kn, chapters)
            f, G = x0, x1 - x0
            tail = 0
            if x0 in beat_f and x1 - x0 <= 40:          # a kick-to-kick span: ONE shot
                lens = [G]
            else:
                tail = hold_at.get((x0, x1), 0)
                lens = _fill(G - tail, p, rng)
            for n in lens:
                w10 = f // (10 * FPS)
                tail_ins = 0                            # inserts already ending the list: a run stays <= 3 images
                while tail_ins < len(items) and items[-1 - tail_ins]["device"] == "insert":
                    tail_ins += 1
                for m, dev in _micro(n, p, rng, min(p.get("micro10", 99) - micro_n.get(w10, 0), 3 - tail_ins)):
                    items.append(_it(f, f + m, "body", device=dev))
                    if dev == "insert":
                        micro_n[w10] = micro_n.get(w10, 0) + 1
                    f += m
            if tail:
                items.append(_it(f, f + tail, "body", device="line_hold"))
                f += tail
        if items:
            tr.add(items)


# ── each shot's picture: the most concrete noun said inside its span ────────────────────────────────────────────────
def _hint(noun: str) -> tuple:
    if YEAR.match(noun.strip()):
        return f"archival news footage of {noun}", "era"
    lo = noun.lower()
    for pat, hint, cls in PICTURE:
        if re.search(pat, lo):
            return hint, cls
    return "", ""


def _assign_nouns(items: list, words: list, sents: list, starts: set) -> None:
    sc = [score(words, i, starts) for i in range(len(words))]
    sent_of = {i: k for k, (a, b) in enumerate(sents) for i in range(a, b)}
    recent = []
    for it in items:
        t0, t1 = it["f0"] / FPS, it["f1"] / FPS
        said = [i for i, x in enumerate(words) if t0 - 0.1 <= x["s"] < t1]
        it["words"] = " ".join(words[i]["w"] for i in said)
        if it["src"] in ("canvas", "fx") or it["src"].startswith("owned:"):
            continue
        if not it["noun"]:
            span = [i for i, x in enumerate(words) if t0 - 0.1 <= x["s"] < max(t1, t0 + 0.3)]
            cand = sorted((i for i in span if sc[i] > 0), key=lambda i: (-sc[i], words[i]["s"]))
            pick = next((i for i in cand if phrase(words, i, starts)[2] not in recent[-2:]), cand[0] if cand else None)
            if pick is None or sc[pick] < 3:        # nothing picturable said here: the sentence's strongest noun
                k = sent_of.get(min(span) if span else max(0, next((i for i, x in enumerate(words)
                                                                     if x["s"] >= t0), len(words) - 1)), 0)
                a, b = sents[k]
                pool = [i for i in range(a, b) if sc[i] >= 3] or \
                       [i for i, x in enumerate(words) if sc[i] >= 3 and t0 - 4.0 <= x["s"] < t1]
                fresh = [i for i in pool if phrase(words, i, starts)[2] not in recent[-2:]] or pool
                if fresh:
                    pick = max(fresh, key=lambda i: (words[i]["s"] < t1, sc[i], -abs(words[i]["s"] - t0)))
            if pick is None:
                continue
            it["noun"], it["word_i"] = phrase(words, pick, starts)[2], pick
            if _proper(words, pick, starts):
                it["entity"] = it["noun"]
        noun = it["noun"]
        variant = recent.count(noun)
        recent.append(noun)
        if it["query"]:
            continue
        hint, cls = _hint(noun)
        k = sent_of.get(it.get("word_i", said[0] if said else 0), 0)
        a, b = sents[k]
        ctx = []
        for i in range(a, b):
            p = phrase(words, i, starts)[2]
            if sc[i] >= 3.5 and p != noun and p not in noun and noun not in p and p not in ctx:
                ctx.append(p)
        q = noun + (f" archival photo or interview" if it.get("entity") else (f": {hint}" if hint else ""))
        q += (", " + ", ".join(ctx[:3])) if ctx else ""
        if variant:
            q += ", " + ("close-up", "wide shot", "different angle", "detail")[variant % 4]
        it["query"] = " ".join(q.split()[:14])
        if cls and "class" not in it:
            it["class"] = cls


# ── punctuation: specials only on idea turns, never twice in a row (bible §7) ───────────────────────────────────────
POOL = {"glow": [("g1_negative", 4), ("x1_whiteburn", 3), ("x3_whip", 3), ("x9_glitch", 3), ("x1_flashout", 2),
                 ("x7_dip", 2), ("g5_beam", 2), ("x6_mix", 1), ("x3_smear", 1)],
        "paper": [("x3_smear", 3), ("x9_block", 2), ("x1_flashout", 2), ("x7_dip", 2), ("x3_whip", 1)]}


def _transitions(items: list, words: list, sents: list, family: str, rng, clear: bool = False) -> None:
    P = dict(FAMILY[family], **(CLARITY[family] if clear else {}))   # r3 10-14: clarity spaces the specials
    sent_f = [_f(words[a]["s"]) - LEAD for a, _ in sents]
    turn_s = 0.5 if family == "glow" else 0.3
    pause_f = {_f(words[a]["s"]) - LEAD for a, _ in sents[1:] if words[a]["s"] - words[a - 1]["e"] >= turn_s}
    clause_f = [_f(words[i]["s"]) - LEAD for i in range(1, len(words)) if _ends_clause(words, i - 1)]
    # fix-rhythm 10-14: the sentence-final punch word is a punctuation place too (bible §7: "reveals, sentence-final
    # punch words, chapter turns") — with the specials' own spacing the GLOW cadence stays at 1 per ~1.6-2.4 s
    punch_f = [_f(words[b - 1]["s"]) - LEAD for a, b in sents if b - a >= 3 and score(words, b - 1, {a}) >= 3]
    last_t, last_id, last_neg, leak = -10.0, "", -99.0, False
    used = {}                                       # fix-rhythm 10-14: id -> last time (SPECIAL_GAP; the hook counts)
    for k, it in enumerate(items):
        t = it["f0"] / FPS
        if it.get("device") == "g1_negative":
            used["g1_negative"] = last_neg = t
        if it["kind"] == "breath" or it["transition"] != "cut":
            if it["kind"] == "breath" or k:
                last_t, last_id = t, (it["transition"] if it["transition"] != "cut" else "x4_breath")
                used[last_id] = t
            continue
        if k == 0 or it["kind"] == "hook" or (it["kind"] == "burst" and not it.get("reveal")):
            continue
        prev = items[k - 1]
        # a breath is itself a special: the cut after it takes a second one only every other time (the sample paired
        # every breath with a burn / whip / negative -> a special every 1.56 s, 81 % hard cuts)
        after_breath = prev["kind"] == "breath" and prev["device"] == "x4_breath" and rng.random() < 0.5
        s = 3 if (it.get("reveal") or after_breath) else 0
        sent = any(abs(it["f0"] - f) <= 6 for f in sent_f)
        if sent:
            s = max(s, 2)
        elif any(abs(it["f0"] - f) <= 4 for f in clause_f) or \
                family == "glow" and any(abs(it["f0"] - f) <= 4 for f in punch_f):
            s = max(s, 1)
        turn = any(abs(it["f0"] - f) <= 6 for f in pause_f)
        if s == 0 or (family == "paper" and not (turn or it.get("reveal"))):
            continue
        if t - last_t < P["spec_gap"] and not after_breath:
            continue
        n_in, n_prev = it["f1"] - it["f0"], prev["f1"] - prev["f0"]
        if it.get("rkind") == "era" and last_id != "x1_flashout":
            tid = "x1_flashout"
        elif not leak and turn and 0.3 < it["f0"] / items[-1]["f1"] < 0.7:
            tid, leak = "x2_leak", True
        else:
            pool = [(x, w) for x, w in POOL[family] if x != last_id
                    and not (x == "x7_dip" and not (sent and n_in >= 12 and n_prev >= 12))
                    and not (x == "x6_mix" and (n_in > 10 or n_prev > 10))
                    and not (x == "g1_negative" and t - last_neg < 10.0)
                    and t - used.get(x, -99.0) >= SPECIAL_GAP.get(x, 0.0)]
            if after_breath:
                pool = [(x, w) for x, w in pool if x in ("x1_whiteburn", "x3_whip", "g1_negative")] or pool
            if not pool:
                continue
            tid = rng.choices([x for x, _ in pool], [w for _, w in pool])[0]
        it["transition"] = tid
        last_t, last_id = t, tid
        used[tid] = t
        if tid == "g1_negative":
            last_neg = t


CARD_DEVICES = {"card_montage", "count_card", "life_stack", "photo_deck"}
KIT_DEVICES = {"card_montage", "count_card", "life_stack", "photo_deck", "collage", "hero_word"}


def _treat_and_sfx(items: list, family: str, rng) -> None:
    P = FAMILY[family]
    for it in items:
        n, tr = it["f1"] - it["f0"], dict(it.get("treatment") or {"move": "static"})
        if it["src"].startswith("kit:") or it["device"] in KIT_DEVICES:
            tr["step_fps"] = P["step_fps"]                    # stepped graphics law (§2.8)
        elif tr["move"] == "static" and not tr.get("neg") and n >= 10 and it["src"] != "canvas" and \
                it["kind"] in ("body", "hold", "reveal"):
            if family == "glow":
                tr = {"move": "pull" if rng.random() < 0.3 else "push", "rate": round(rng.uniform(2.0, 3.0), 2)}
            else:
                tr = {"move": "push", "rate": round(rng.uniform(4.0, 13.0), 1)}
        it["treatment"] = tr
        sfx = list(it.get("sfx") or [])
        if it["transition"] in ("x9_glitch", "x9_block"):
            sfx.append({"t": round(it["f0"] / FPS, 3), "kind": "glitch"})
        if it["device"] == "g3_strobe":
            f = it["f0"]
            for m, blk in zip(it["frames"], it.get("black") or []):
                if not blk:
                    sfx.append({"t": round(f / FPS, 3), "kind": "tick"})
                f += m
        if it["device"] == "last_line":
            sfx.append({"t": round(it["f0"] / FPS + 0.033, 3), "kind": "boom"})
        it["sfx"] = sfx


RUN_ON = ("", "landing", "insert")              # shots a nounless shot may run on from (plain pictures)


def _resolve_nounless(items: list, words: list, family: str, cap: int = 38) -> list:
    """fix-rhythm 10-14: a shot the picker marked 'nounless' (nothing said in it but an older sentence's noun, a money
    figure already past, or a reveal still to come) gets no new picture: the plain shot before it runs on over it
    (<= cap f = 1.27 s: the refs' 1.0-1.3 s shots the sample lacked), what is left becomes a GLOW breath frame
    (<= breath_max f, only under a caption page — law 7) or keeps the picker's fallback picture"""
    blanks = _cap_blanks(words)
    P = FAMILY[family]
    total = max([it["f1"] for it in items] + [1])
    holds = sum(1 for it in items if it["kind"] != "burst" and it["f1"] - it["f0"] >= 39)
    budget = int(6.0 * total / (60 * FPS))          # bible: <= 6 holds > 1.3 s a minute, all of them counted
    out = []
    for it in items:
        if not it.get("nounless") or not out:
            out.append(it)
            continue
        prev, f0, f1 = out[-1], it["f0"], it["f1"]
        if (prev["kind"] == "body" and prev.get("device", "") in RUN_ON or
                prev["kind"] == "reveal" and not prev.get("device")) and not prev.get("nounless"):
            n0 = prev["f1"] - prev["f0"]
            take = max(0, min(f1 - f0, cap - n0))
            rest = f1 - f0 - take
            if rest > P["breath_max"] and n0 + f1 - f0 <= 57 and n0 < 39 and holds < budget:
                take, holds = f1 - f0, holds + 1     # the shot before holds 1.3-1.9 s (a line / pre-reveal hold)
            prev["f1"] += take
            f0 += take
            if prev.get("device") == "insert" and prev["f1"] - prev["f0"] > 6:
                prev["device"] = ""                 # a micro image that ran on is a held shot now
        if f0 >= f1:
            continue
        nxt_breath = False
        if family == "glow" and f1 - f0 <= P["breath_max"] and prev["kind"] != "breath" and \
                not any(a < f1 and f0 < b for a, b in blanks):
            out.append(_it(f0, f1, "breath", device="x4_breath", src="canvas", canvas=P["canvas"], id=it.get("id"),
                           desc=""))
            nxt_breath = True
        if nxt_breath:
            continue
        if f1 - f0 < 2:
            prev["f1"] = f1                         # no two cuts < 2 f apart
            continue
        it["f0"] = f0
        out.append(it)
    for it in out:                                  # the words said under each (changed) shot
        it["words"] = " ".join(x["w"] for x in words if it["f0"] / FPS - 0.1 <= x["s"] < it["f1"] / FPS)
    return out


PLAIN = ("", "line_hold")                        # plain held pictures (no device drawn on them)


def _same_runs(items: list, family: str, top_up: bool = True) -> list:
    """fix-rhythm 10-14: after the pictures are known — (1) no more than 3 plain shots of one noun in a row (the
    sample cut "thirty days from going broke" into 5 pieces in 2.8 s): the shortest neighbours merge (<= 38 f);
    (2) holds topped up to ~5 / min (<= 6, >= 5 s apart) by merging two plain shots of one noun into a 1.3-1.9 s
    shot that ends on a clause (the line lands) — the refs hold 4.8-7.5 times a minute, the sample twice in 37 s"""
    plain = lambda it: it["kind"] == "body" and it.get("device", "") in PLAIN and not it.get("nounless") and \
        not (it.get("overlay") or {}).get("giant")                         # noqa: E731 - a G4 flash stays on its frame
    same = lambda a, b: plain(a) and plain(b) and a.get("noun") and a.get("noun") == b.get("noun")      # noqa: E731
    out = list(items)
    changed = True
    while changed:
        changed = False
        k = 0
        while k < len(out):
            j = k
            while j + 1 < len(out) and same(out[j], out[j + 1]):
                j += 1
            if j - k + 1 > 3:                       # a run of 4+: merge the shortest pair that fits
                pairs = [(out[m]["f1"] - out[m]["f0"] + out[m + 1]["f1"] - out[m + 1]["f0"], m) for m in range(k, j)]
                n, m = min(pairs)
                if n <= 38:
                    out[m]["f1"] = out[m + 1]["f1"]
                    del out[m + 1]
                    changed = True
                    break
            k = j + 1
    total = max([it["f1"] for it in out] + [1])
    mins = total / (60.0 * FPS)
    holds = [it["f0"] for it in out if it["kind"] != "burst" and it["f1"] - it["f0"] >= 39]
    want = min(int(6.0 * mins), int(round(5.0 * mins))) if top_up else 0   # clarity: labels / proofs hold instead
    cand = [(out[m]["f1"] - out[m]["f0"] + out[m + 1]["f1"] - out[m + 1]["f0"], m, out[m], out[m + 1])
            for m in range(len(out) - 1)
            if same(out[m], out[m + 1]) and re.search(r"[.,;:!?]['\"”’)]*$", out[m + 1].get("words") or "")]
    for n, _m, a, b in sorted(cand, key=lambda c: (-c[0], c[1])):
        if len(holds) >= want:
            break
        k = next((k for k, it in enumerate(out) if it is a), -1)
        if 39 <= n <= 57 and k >= 0 and k + 1 < len(out) and out[k + 1] is b and \
                all(abs(a["f0"] - h) >= 5 * FPS for h in holds):
            a["f1"] = b["f1"]
            del out[k + 1]
            a["device"] = "line_hold"
            holds.append(a["f0"])
    return out


def _special_gaps(items: list, words: list, rng, gap_s: float = 3.4) -> None:
    """GLOW: after the folds / noun cuts (made after the punctuation pass) a stretch of > gap_s s without a special
    gets one on its best idea-turn cut (sentence start > clause start > sentence-final punch word, >= 1.2 s from the
    specials around it), from the pool with the per-id gaps — the bible's 1 per 1.6-2.4 s, clustered on punch words"""
    sents = sentences(words)
    sent_f = [_f(words[a]["s"]) - LEAD for a, _ in sents]
    clause_f = [_f(words[i]["s"]) - LEAD for i in range(1, len(words)) if _ends_clause(words, i - 1)]
    punch_f = [_f(words[b - 1]["s"]) - LEAD for a, b in sents if b - a >= 3 and score(words, b - 1, {a}) >= 3]
    hook_f = max([it["f1"] for it in items if it["kind"] == "hook"] + [0])
    spec = lambda it: it["transition"] != "cut" or it["kind"] == "breath"      # noqa: E731
    sid = lambda it: it["transition"] if it["transition"] != "cut" else "x4_breath"   # noqa: E731
    for _ in range(64):
        marks = [k for k, it in enumerate(items) if spec(it) and it["f0"] >= hook_f - 2]
        best = None
        for k0, k1 in zip(marks, marks[1:]):
            if (items[k1]["f0"] - items[k0]["f0"]) / FPS <= gap_s:
                continue
            for k in range(k0 + 2, k1 - 1):
                it, f = items[k], items[k]["f0"]
                if it["kind"] not in ("body", "hold") or it.get("device") == "insert" or \
                        min(f - items[k0]["f0"], items[k1]["f0"] - f) < 1.2 * FPS:
                    continue
                w = 3 if any(abs(f - x) <= 6 for x in sent_f) else 2 if any(abs(f - x) <= 4 for x in clause_f) \
                    else 1 if any(abs(f - x) <= 4 for x in punch_f) else 0
                if w and (best is None or (w, -abs(f - (items[k0]["f0"] + items[k1]["f0"]) / 2)) > best[0]):
                    best = ((w, -abs(f - (items[k0]["f0"] + items[k1]["f0"]) / 2)), k, sid(items[k0]), sid(items[k1]))
            if best:
                break
        if not best:
            return
        _, k, before, after = best
        t = items[k]["f0"] / FPS
        near = {sid(x): x["f0"] / FPS for x in items if spec(x) and x["f0"] < items[k]["f0"]}
        n_in, n_prev = items[k]["f1"] - items[k]["f0"], items[k - 1]["f1"] - items[k - 1]["f0"]
        pool = [(x, wt) for x, wt in POOL["glow"] if x not in (before, after, "x2_leak", "x7_dip")
                and not (x == "x6_mix" and (n_in > 10 or n_prev > 10))
                and t - near.get(x, -99.0) >= max(SPECIAL_GAP.get(x, 0.0), 10.0 if x == "g1_negative" else 0.0)]
        if not pool:
            return
        tid = rng.choices([x for x, _ in pool], [wt for _, wt in pool])[0]
        items[k]["transition"] = tid
        if tid in ("x9_glitch", "x9_block"):
            items[k]["sfx"] = list(items[k].get("sfx") or []) + [{"t": round(t, 3), "kind": "glitch"}]


# ── CLARITY (r3 10-14) ──────────────────────────────────────────────────────────────────────────────────────────────
# Robin on SURGE v2: "sometimes it is confusing, I don't know what is on screen" (v2: 194 changes/min, held median
# 0.43 s, 25 body shots < 0.4 s, 4 body bursts). The knob (default ON; plan(clarity=False) = the 10-14 rhythm): body
# ~110-130 changes / min, no held body shot < 12 f outside a burst, held median >= 0.55 s, the first appearance of a
# named person / company / place held >= 1.2 s (its label chip), reveal / proof shots >= 0.9 s, bursts only in the hook
# (fast part <= 3 s) and at <= 2 idea turns a minute (the others become one held picture of their noun)
CLARITY = {"glow": dict(med=17, sig=0.15, lo=15, hi=26, micro=0.0, hold=0.3, spec_gap=2.0),
           "paper": dict(med=16.5, sig=0.12, lo=15, hi=22, micro=0.0, norm=False)}   # t2 clock: ~93/min, med 0.57 s
CLAR_MIN, CLAR_ENTITY, CLAR_PROOF, CLAR_HOOK, CLAR_MAX = 12, 36, 27, 90, 38      # frames
CLAR_BURSTS = 2                                   # body bursts per started minute, each on an idea turn
CLAR_SPECIAL_GAP = 4.0                            # s: a stretch without a special gets one (resolve_nounless)
CLAR_REVEAL = {"name": 36, "thesis": 30, "era": 30, "record": 30}
BURST_PRI = {"count_card": 2, "card_montage": 2, "flipbook": 2, "life_stack": 1, "photo_deck": 1, "g3_strobe": 1}


def clarity_on(kn) -> bool:
    return (kn or {}).get("clarity", True) is not False


def _ekey(s) -> str:
    return " ".join(re.sub(r"[^\w ]", " ", str(s or "").lower()).split())


def _flex(it: dict) -> bool:
    """a plain picture whose edges may move: no device drawn on it, not a kit / canvas / owned / composite frame"""
    return it["kind"] in ("body", "reveal", "hold") and (it.get("device") or "") in ("", "insert", "line_hold",
                                                                                      "landing") and \
        not str(it.get("src") or "").startswith(("kit:", "owned:")) and it.get("src") not in ("canvas", "fx", "composite")


def _noun_word(it: dict, words: list, tail: int = 0):
    """index of the first word of the shot's own noun said from 12 f before it to `tail` f before its end (lead
    frames; None = not said there)"""
    raw = re.findall(r"[\w$%]+", str(it.get("noun") or "").lower())
    toks = [t for t in raw if t not in STOP and len(t) >= 2]
    for x in words:
        lf = _f(x["s"]) - LEAD
        if lf < it["f0"] - 12:
            continue
        if lf >= it["f1"] - tail:
            break
        c = x["c"].lower()
        if any(c[:4] == t[:4] for t in toks):
            return x["i"]
        if raw and c[:4] == raw[0][:4] and (len(raw) == 1 or x["i"] + 1 < len(words) and       # the phrase's own
                                            words[x["i"] + 1]["c"].lower()[:4] == raw[1][:4]):   # first word ("One
            return x["i"]                                                                       # server rack")
    return None


def _slack(it: dict, words: list, late_max: int = 1) -> tuple:
    """(earlier, later): frames its first frame may move — a picture leads its noun by <= 10 f and lands <= late_max f
    after it (bible §5.1 accept -10..+1 f, 'never > 3 f after'); reveals, bursts, breaths, the landing, G4 flashes: 0"""
    if it["kind"] in ("reveal", "hook", "burst", "breath") or it.get("device") == "landing" or \
            (it.get("overlay") or {}).get("giant"):
        return 0, 0
    w = _noun_word(it, words)
    if w is None:
        return 99, 99
    wf = _f(words[w]["s"])
    return max(0, it["f0"] - (wf - 10)), max(0, wf + late_max - it["f0"])


def _holds_left(items: list) -> int:
    total = max([it["f1"] for it in items] + [1])
    return int(6.0 * total / (60 * FPS)) - sum(1 for it in items if it["kind"] != "burst" and it["f1"] - it["f0"] >= 39)


def _room(items: list, f0: int) -> int:
    """the longest a merged shot may get: 38 f, or 57 f while the hold budget (<= 6/min, >= 5 s apart) has room"""
    hs = [it["f0"] for it in items if it["kind"] != "burst" and it["f1"] - it["f0"] >= 39]
    return 57 if _holds_left(items) > 0 and all(abs(h - f0) >= 5 * FPS for h in hs) else CLAR_MAX


def _cut_sfx(sfx) -> list:
    """the sfx hints a cut carries (they go with the cut when its shot is merged away)"""
    return [s for s in sfx or [] if s.get("kind") in ("glitch", "whoosh", "swish", "tick")]


def _absorb(items: list, a: int, b: int) -> None:
    """items[a] and its neighbour items[b] (b = a +- 1) become one shot that keeps items[a]'s picture"""
    A, B = items[a], items[b]
    if b > a:                                       # the cut at B.f0 goes
        A["f1"] = B["f1"]
    else:                                           # the cut at B.f0 stays and now opens A
        A["f0"] = B["f0"]
        A["transition"] = B["transition"]
        A["sfx"] = _cut_sfx(B.get("sfx")) + [s for s in A.get("sfx") or [] if s not in _cut_sfx(A.get("sfx"))]
        if (B.get("overlay") or {}).get("giant"):   # a G4 flash sits on the first frame: it stays where it was
            A["overlay"] = dict(A.get("overlay") or {}, giant=B["overlay"]["giant"],
                                **({"fx_v": B["overlay"]["fx_v"]} if "fx_v" in B["overlay"] else {}))
    if A.get("device") == "insert":
        A["device"] = ""
    if B.get("entity_first"):
        A["entity_first"] = True
    del items[b]


def _turn_frames(words: list) -> set:
    """lead frames of the idea turns: sentence starts and clause starts (after , ; : or a pause >= 0.3 s)"""
    return {_f(words[i]["s"]) - LEAD for i in range(1, len(words))
            if _ends_clause(words, i - 1) or words[i]["s"] - words[i - 1]["e"] >= 0.3} | {0}


def _clar_bursts(items: list, words: list, family: str = "glow") -> list:
    """bursts only at idea turns, <= CLAR_BURSTS per started minute of body: a reveal's burst first, then counts /
    lists, then strobes / stacks; the rest become one held picture of their noun (two of one noun when > 38 f)"""
    hook_f = max([it["f1"] for it in items if it["kind"] == "hook"] + [0])
    body = [it for it in items if it["kind"] == "burst" and it["f0"] >= hook_f]
    turns = _turn_frames(words)
    mins = (max(it["f1"] for it in items) - hook_f) / (60.0 * FPS)
    budget = CLAR_BURSTS * max(1, math.ceil(mins - 0.05))
    ok = [it for it in body if it.get("reveal") or any(abs(it["f0"] - f) <= 6 for f in turns)]
    pri = lambda it: (3 if it.get("reveal") else BURST_PRI.get(it.get("device"), 0))     # noqa: E731
    keep = {id(it) for it in sorted((it for it in ok if pri(it) > 0), key=lambda it: (-pri(it), it["f0"]))[:budget]}
    out = []
    for it in items:
        if it["kind"] != "burst" or it["f0"] < hook_f or id(it) in keep:
            out.append(it)
            continue
        q = re.sub(r",? *(a different (one|view) in each picture|identically framed|one per card)|"
                   r": \d+ (different examples|identically framed stills)|photos stepping back in age", "",
                   str(it.get("query") or it.get("desc") or ""))
        q = re.sub(r"photos at different ages", "photo", q).strip(" ,:") or str(it.get("noun") or "")
        it = dict(it, kind="reveal" if it.get("reveal") else "body", device="", query=q, desc=q, clarity="burst",
                  burst_was=it.get("device"), sfx=[s for s in it.get("sfx") or [] if s.get("kind") != "tick"],
                  treatment={"move": "push", "rate": FAMILY[family]["push"]})
        for k in ("frames", "n", "black", "count"):
            it.pop(k, None)
        n = it["f1"] - it["f0"]
        if n > CLAR_MAX and not it.get("reveal"):   # one noun, two pictures (a hold would eat the 6/min budget)
            m = it["f0"] + n // 2
            out += [dict(it, f1=m), dict(it, f0=m, id=f"{it.get('id', 'c')}k", transition="cut", sfx=[],
                                         query=f"{q}, different angle", desc=f"{q}, different angle")]
        else:
            out.append(it)
    return out


def _clar_fix(items: list, k: int, words: list) -> bool:
    """one held body shot < CLAR_MIN: a same-noun neighbour absorbs it, else it borrows frames from the plain shots
    around it (within their noun-lead slack), else the plain shot before (or after) runs over it — merges stay
    <= 38 f, a 1.3-1.9 s hold only while the hold budget has room"""
    X = items[k]
    P = items[k - 1] if k > 0 else None
    N = items[k + 1] if k + 1 < len(items) else None
    n, need = X["f1"] - X["f0"], CLAR_MIN - (X["f1"] - X["f0"])
    ln = lambda it: it["f1"] - it["f0"]                                       # noqa: E731
    same = lambda a, b: bool(a.get("noun") and a.get("noun") == b.get("noun") or   # noqa: E731
                             a.get("entity") and _ekey(a.get("entity")) == _ekey(b.get("entity")))
    fixed_x = X.get("reveal") or not _flex(X) or (X.get("overlay") or {}).get("giant") or X.get("entity_first")
    n_ok = N is not None and _flex(N) and not N.get("reveal") and not (N.get("overlay") or {}).get("giant")
    p_ok = P is not None and _flex(P) and not fixed_x
    pic_p = P is not None and not fixed_x and P["kind"] in ("reveal", "hold", "body") and \
        not str(P.get("src") or "").startswith(("kit:", "owned:")) and P.get("src") not in ("canvas", "fx", "composite")
    # (a footage reveal / hold before it — the scale push — may run on over a sliver; a kit keeps its own length)
    # borrow: X starts earlier (into a plain shot or a breath before it) / ends later (the next plain shot starts later)
    e_x = 0 if fixed_x and not X.get("entity_first") else _slack(X, words)[0]
    bp = min(need, ln(P) - (1 if P["kind"] == "breath" else _floor(P)), e_x) \
        if P is not None and (P["kind"] == "breath" or _flex(P)) else 0
    bp = max(0, bp)
    bn = max(0, min(need - bp, ln(N) - _floor(N), _slack(N, words)[1])) if n_ok else 0
    if bp + bn >= need:                             # 1 borrow (the cut count stays)
        X["f0"] -= bp
        if P is not None:
            P["f1"] = X["f0"]
        X["f1"] += bn
        if N is not None:
            N["f0"] = X["f1"]
        return True
    for lim in (CLAR_MAX, _room(items, X["f0"])):
        # 2 a same-noun neighbour: one shot (the earlier keeps the picture and the cut)
        if n_ok and same(X, N) and n + ln(N) <= lim:
            _absorb(items, k, k + 1)
            return True
        if p_ok and same(P, X) and n + ln(P) <= lim:
            _absorb(items, k - 1, k)
            return True
        # 3 run over: the plain shot before takes X's frames, else X takes the next plain shot's
        if (p_ok or pic_p) and (n + ln(P) <= lim or ln(P) >= 39 and n <= 6 and n + ln(P) <= 87):   # a hold +sliver
            _absorb(items, k - 1, k)
            return True
        if n_ok and n + ln(N) <= lim and (fixed_x or _slack(N, words)[0] >= n):
            if fixed_x:
                _absorb(items, k, k + 1)            # X (a reveal / G4 flash / label shot) keeps its cut, runs over N
            else:
                _absorb(items, k + 1, k)            # N's picture opens at X's cut (<= 10 f ahead of its noun)
            return True
    return False


def _clar_min(items: list, words: list) -> None:
    hook_f = max([it["f1"] for it in items if it["kind"] == "hook"] + [0])
    stuck = set()
    for _ in range(4 * len(items)):
        cand = [k for k, it in enumerate(items) if it["f0"] >= hook_f and it["kind"] not in ("burst", "breath", "hook")
                and it["f1"] - it["f0"] < CLAR_MIN and id(it) not in stuck]
        if not cand:
            return
        k = min(cand, key=lambda k: (items[k]["f1"] - items[k]["f0"], k))
        if not _clar_fix(items, k, words):
            stuck.add(id(items[k]))


def _floor(it: dict) -> int:
    """the shortest a neighbour may be cut to while another shot borrows its frames"""
    if it.get("entity_first"):
        return CLAR_ENTITY
    if it["kind"] == "reveal" and _flex(it) or it.get("device") == "landing":
        return min(CLAR_PROOF, it["f1"] - it["f0"])
    return CLAR_MIN


def _same(a: dict, b: dict) -> bool:
    """one subject: the same noun, or the same named entity"""
    return bool(a.get("noun") and a.get("noun") == b.get("noun") or
                a.get("entity") and _ekey(a.get("entity")) == _ekey(b.get("entity")))


def _giant(it: dict) -> bool:
    return bool((it.get("overlay") or {}).get("giant"))


def _give(items: list, m: int, b: int, side: str, depth: int = 3) -> int:
    """the plain shot items[m] gives up to b frames at its 'start' (its first frame moves later) or 'end' (its last
    frame moves earlier), kept >= its floor — first by pulling its other edge into a run of same-subject neighbours
    (up to `depth` shots on); returns the frames given (the caller moves the shared edge)"""
    it = items[m]
    if b <= 0:
        return 0
    spare = it["f1"] - it["f0"] - _floor(it)
    o = m + 1 if side == "start" else m - 1
    if spare < b and depth > 0 and 0 <= o < len(items) and not (side == "end" and _giant(it)):
        nb = items[o]
        if _flex(nb) and not nb.get("reveal") and not nb.get("entity_first") and _same(it, nb) and \
                not (side == "start" and _giant(nb)) and nb.get("device") != "landing":
            d = _give(items, o, b - spare, side, depth - 1)
            if side == "start":
                it["f1"] = nb["f0"]
            else:
                it["f0"] = nb["f1"]
            spare += d
            if spare < b and it["f1"] - it["f0"] + nb["f1"] - nb["f0"] <= CLAR_MAX:
                spare += nb["f1"] - nb["f0"]        # two short pieces of one subject become one shot
                _absorb(items, m, o)
    g = max(0, min(b, spare))
    if side == "start":
        it["f0"] += g
    else:
        it["f1"] -= g
    return g


def _grow(items: list, k: int, target: int, words: list, late_max: int = 3) -> int:
    """items[k] held >= target f: the next plain shot starts later (its noun lands <= late_max f after it, the
    bible's 'never > 3 f'; a later piece of its own subject is free) and it starts earlier (<= 10 f before its own
    noun), each neighbour left >= its floor; then same-subject / nothing-of-its-own plain shots join it (<= 38 f, or
    1.3-1.9 s for a label when the hold budget has room or a generic hold gives way); returns its length"""
    ln = lambda it: it["f1"] - it["f0"]                                       # noqa: E731
    plain_n = lambda m: m < len(items) and _flex(items[m]) and not items[m].get("reveal") and \
        not _giant(items[m]) and not items[m].get("entity_first")                # noqa: E731
    plain_p = lambda m: m >= 0 and _flex(items[m]) and not items[m].get("reveal") and \
        not items[m].get("entity_first") and items[m]["kind"] != "hook" and items[m].get("device") != "landing"  # noqa
    X = items[k]
    open_x = _flex(X) and not X.get("reveal") and X.get("device") != "landing" and not _giant(X)
    cap = max(target, CLAR_MAX) if target >= CLAR_ENTITY else target + 6
    for _ in range(8):
        was = ln(X)
        need = target - was
        if need <= 0:
            break
        if plain_n(k + 1):
            N = items[k + 1]
            need -= _give(items, k + 1, min(need, 99 if _same(X, N) else _slack(N, words, late_max)[1]), "start")
            X["f1"] = N["f0"]
        if need > 0 and k > 0 and open_x:
            P = items[k - 1]
            b = min(need, 99 if _same(P, X) and _flex(P) else _slack(X, words)[0])
            if P["kind"] == "breath":
                P["f1"] -= max(0, min(b, ln(P) - 1))
            elif _flex(P) and P.get("device") != "landing" or P.get("device") == "landing" and ln(P) > CLAR_PROOF:
                _give(items, k - 1, b, "end")
            X["f0"] = P["f1"]
            k = next(m for m, it in enumerate(items) if it is X)
            need = target - ln(X)
        fwd = need > 0 and plain_n(k + 1) and (_same(X, items[k + 1]) or _noun_word(items[k + 1], words) is None)
        bwd = need > 0 and k > 0 and open_x and plain_p(k - 1) and _same(items[k - 1], X)
        lim = max(cap, _room(items, X["f0"])) if target >= CLAR_ENTITY else cap
        nb = items[k + 1] if fwd else (items[k - 1] if bwd else None)
        if nb is not None and target >= CLAR_ENTITY and lim < ln(X) + ln(nb) <= 57:
            freed = _free_hold(items, X)             # a generic hold gives its place to the label
            k = next(m for m, it in enumerate(items) if it is X)
            lim = max(cap, _room(items, X["f0"])) if freed else lim
            fwd = fwd and k + 1 < len(items) and items[k + 1] is nb
            bwd = bwd and items[k - 1] is nb
        if fwd and ln(X) + ln(items[k + 1]) <= lim:
            _absorb(items, k, k + 1)                # one more piece of its subject, or a shot with nothing of its own
        elif bwd and ln(X) + ln(items[k - 1]) <= lim:
            _absorb(items, k, k - 1)                # it opens on the earlier piece of its subject (+ its G4 flash)
            k -= 1
        if ln(X) == was:
            break
    return ln(X)


def _free_hold(items: list, X: dict) -> bool:
    """an entity's label shot needs 1.3-1.9 s but the hold budget (<= 6/min, >= 5 s apart) is spent: the plain
    generic holds (a line hold / a merged run: no label, no reveal) within 5 s of it — and, if the budget is still
    spent, the longest other one — are cut into two pictures of their noun (the second 'different angle'). Splits
    nothing unless that lets X hold; True when X may now hold"""
    if _room(items, X["f0"]) > CLAR_MAX:
        return True
    hs = [m for m, it in enumerate(items) if it is not X and it["kind"] != "burst" and it["f1"] - it["f0"] >= 39]
    gen = [m for m in hs if items[m]["kind"] == "body" and _flex(items[m]) and not items[m].get("entity_first") and
           (items[m].get("device") or "") in ("", "line_hold") and not items[m].get("reveal")]
    near = [m for m in hs if abs(items[m]["f0"] - X["f0"]) < 5 * FPS]
    if any(m not in gen for m in near):
        return False
    split = list(near)
    if _holds_left(items) + len(split) <= 0:
        rest = sorted((m for m in gen if m not in split), key=lambda m: items[m]["f0"] - items[m]["f1"])
        if not rest:
            return False
        split.append(rest[0])
    for m in sorted(split, reverse=True):
        H = items[m]
        mid = H["f0"] + (H["f1"] - H["f0"]) // 2
        q = str(H.get("query") or H.get("desc") or H.get("noun") or "")
        items.insert(m + 1, dict(H, f0=mid, id=f"{H.get('id', 'c')}h", transition="cut", sfx=[], device="",
                                 query=q + ", different angle", desc=q + ", different angle",
                                 overlay={a: v for a, v in (H.get("overlay") or {}).items() if a != "giant"}))
        H.update(f1=mid, device="")
    return _room(items, X["f0"]) > CLAR_MAX


NAME_KITS = ("hero_word", "name_screen", "title_polarity")      # kits that put the name itself on screen


def _clar_entities(items: list, words: list) -> list:
    """the first held appearance of each named person / company / place (its 'entity') — a plain shot whose own noun
    is said under it — is held >= CLAR_ENTITY and marked it["entity_first"] (the label chip: name + one fact); a kit
    that spells the name counts as its first appearance, a burst or a picture running ahead of its words does not.
    Returns [(entity, t0, frames)]"""
    hook_f = max([it["f1"] for it in items if it["kind"] == "hook"] + [0])
    labelable = lambda it: _flex(it) and (it.get("device") or "") in ("", "line_hold") or \
        it["kind"] == "hold" and it.get("device") in ("last_line", "section", "earth")          # noqa: E731
    seen, out, k = set(), [], 0
    while k < len(items):
        it = items[k]
        e = _ekey(it.get("entity"))
        if e and e not in seen and it["kind"] not in ("hook", "burst") and it["f0"] >= hook_f:
            if it.get("device") in NAME_KITS or str(it.get("src") or "")[4:] in NAME_KITS:
                seen.add(e)
            elif labelable(it) and _noun_word(it, words) is not None:
                seen.add(e)
                nm = it["entity"].split(",")[0]          # the shot of its run that SAYS the name ("Jensen Huang
                says = lambda x: _noun_word(dict(x, noun=nm), words, 6) is not None   # once" after "the man in")
                m = k
                while not says(items[m]) and m + 1 < len(items) and _ekey(items[m + 1].get("entity")) == e:
                    m += 1
                if m != k and says(items[m]) and labelable(items[m]):
                    k, it = m, items[m]
                it["entity_first"] = True
                out.append((it["entity"], round(it["f0"] / FPS, 3), _grow(items, k, CLAR_ENTITY, words)))
        k += 1
    return out


def _label_spans(items: list, words: list) -> None:
    """it["label"] = {entity, f0, f1, t0, t1} on every entity_first shot: the chip's time on screen = the shot, run on
    over the same entity's neighbouring shots until >= CLAR_ENTITY (back no earlier than 0.5 s before the name is
    said: "the man in the leather jacket?" + G4 "JE" + "Jensen Huang once")"""
    for k, it in enumerate(items):
        if not it.get("entity_first"):
            continue
        e = _ekey(it.get("entity"))
        same_e = lambda x: _ekey(x.get("entity")) == e and x["kind"] not in ("burst", "hook", "breath")   # noqa: E731
        a, b = it["f0"], it["f1"]
        m = k + 1
        while b - a < CLAR_ENTITY and m < len(items) and same_e(items[m]):
            b, m = items[m]["f1"], m + 1
        w = _noun_word(dict(it, noun=str(it.get("entity") or "").split(",")[0]), words)
        lf = _f(words[w]["s"]) - LEAD if w is not None else it["f0"]
        m = k - 1
        while b - a < CLAR_ENTITY and m >= 0 and same_e(items[m]) and items[m]["f0"] >= lf - 15:
            a, m = items[m]["f0"], m - 1
        it["label"] = {"entity": it.get("entity"), "f0": a, "f1": b, "t0": round(a / FPS, 3), "t1": round(b / FPS, 3)}


def _clar_snap(items: list, words: list) -> None:
    """a plain picture whose own noun starts > 4 f into it (the rhythm cut before the phrase did) opens on its noun
    instead (bible §5.1: the cut lands 3 f before the word): the plain shot before runs on, each kept within its
    floor / 38 f — a picture 0.5 s ahead of what is said reads as the wrong thing"""
    hook_f = max([it["f1"] for it in items if it["kind"] == "hook"] + [0])
    for k in range(1, len(items)):
        X, P = items[k], items[k - 1]
        if X["f0"] < hook_f or not _flex(X) or X.get("reveal") or _giant(X) or X.get("device") == "landing" or \
                not _flex(P) or P.get("entity_first") or _same(P, X) or P["kind"] == "hook":
            continue
        w = _noun_word(X, words)
        if w is None:
            continue
        sh = min(_f(words[w]["s"]) - LEAD - X["f0"], X["f1"] - X["f0"] - _floor(X), CLAR_MAX - (P["f1"] - P["f0"]))
        if sh > 4 - LEAD + 1 and _f(words[w]["s"]) - LEAD - X["f0"] > 4:
            X["f0"] += sh
            P["f1"] = X["f0"]


def _clarity(items: list, words: list, family: str = "glow") -> list:
    """the CLARITY pass on a cut list whose pictures are known (plan() after _assign_nouns, resolve_nounless after
    the director): burst cap -> no short shots -> entity first appearances -> reveal / proof shots -> no short shots"""
    items = _clar_bursts(items, words, family)
    for it in items:                                # a split / re-picked shot may carry a stale flag
        it.pop("entity_first", None)
    _clar_snap(items, words)
    _clar_min(items, words)
    _clar_entities(items, words)
    k = 0
    while k < len(items):
        it = items[k]
        if it["kind"] == "reveal" and _flex(it) or it.get("device") == "landing":
            _grow(items, k, CLAR_PROOF, words, late_max=1)
        k += 1
    _clar_min(items, words)
    for a, b in zip(items, items[1:]):
        if a["f1"] != b["f0"] or a["f1"] <= a["f0"]:
            raise RuntimeError(f"fast.timeline: clarity broke the cut list at frame {a['f1']} vs {b['f0']}")
    for it in items:
        it.pop("label", None)
    _label_spans(items, words)
    return items


def resolve_nounless(pl: dict, words) -> dict:
    """the plan after a picture pass (surge.apply_director) marked shots it["nounless"]: folds them away (see
    _resolve_nounless), merges over-long same-noun runs and tops up the holds (_same_runs), keeps every id (a breath
    made of a nounless shot takes its id), re-times t0/t1, rebuilds the sfx hints and the caption plan."""
    words = norm_words(words)
    clear = clarity_on(pl.get("knobs"))
    items = _resolve_nounless(pl["items"], words, pl.get("family", "glow"))
    items = _same_runs(items, pl.get("family", "glow"), top_up=not clear)
    if clear:                                       # r3 10-14: the CLARITY pass on the director's pictures
        items = _clarity(items, words, pl.get("family", "glow"))
    for it in items:
        it["words"] = " ".join(x["w"] for x in words if it["f0"] / FPS - 0.1 <= x["s"] < it["f1"] / FPS)
    for a, b in zip(items, items[1:]):
        if a["f1"] != b["f0"]:
            raise RuntimeError(f"fast.timeline: gap/overlap at frame {a['f1']} vs {b['f0']} (nounless)")
    last = ""
    for it in items:
        it["t0"], it["t1"] = round(it["f0"] / FPS, 3), round(it["f1"] / FPS, 3)
        if it["kind"] == "breath":
            it.update(transition="cut", sfx=[s for s in it.get("sfx") or [] if s.get("kind") != "glitch"])
        sp = it["transition"] if it["transition"] != "cut" else ("x4_breath" if it["kind"] == "breath" else "")
        if sp and sp == last and sp != "x4_breath" and it["kind"] not in ("hook",):
            it["transition"] = "cut"                # a fold put two of the same special next to each other
            it["sfx"] = [s for s in it.get("sfx") or [] if s.get("kind") != "glitch"]
            continue
        last = sp or last
    if pl.get("family", "glow") == "glow":
        _special_gaps(items, words, random.Random(int((pl.get("knobs") or {}).get("seed") or 0) + 7),
                      gap_s=CLAR_SPECIAL_GAP if clear else 3.4)
    pl["items"] = items
    pl["caption"] = caption_plan(pl)
    pl["sfx"] = sorted((dict(s, item=it["id"]) for it in items for s in it.get("sfx") or []), key=lambda s: s["t"])
    return pl


def plan(words, sentences_=None, reveals=None, family: str = "glow", **kn) -> dict:
    """the FAST cut list for one narration (see the module doc)"""
    family = "paper" if str(family).lower() in ("paper", "b", "shadow", "cap-b") else "glow"
    words = norm_words(words)
    if not words:
        raise ValueError("fast.timeline.plan: no words")
    sents = sentences(words, sentences_)
    starts = {a for a, _ in sents}
    seed = kn.get("seed")
    rng = random.Random(seed if seed is not None else int(sum(x["s"] for x in words) * 1000) % 2 ** 31)
    total = _f(words[-1]["e"] + float(kn.get("tail_s", TAIL_S)))
    kn = dict(kn, clarity=clarity_on(kn))         # r3 10-14: the CLARITY knob (default ON), kept in pl["knobs"]
    clear = kn["clarity"]
    tr = _Track(total)
    hook, body_from = _hook(words, sents, family, rng, starts, fast_max=CLAR_HOOK if clear else 0)
    tr.add(hook)
    holds = find_holds(words, sents, kn.get("soundbites"), total)
    last = next(h for h in holds if h["why"] == "last_line")
    if tr.room(last["f0"], last["f1"]) == last["f1"]:
        tr.add([_it(last["f0"], last["f1"], "hold", device="last_line",
                    treatment={"move": "push", "rate": FAMILY[family]["push"]})])
    rv = find_reveals(words, sents, reveals, after_t=(body_from + LEAD) / FPS)
    bursts = find_bursts(words, sents, rv, family)
    used = {it["device"]: it["f0"] for it in hook if it["kind"] == "burst"}
    for r in rv:
        _place_reveal(tr, words, r, bursts, starts, family, rng, used, clear)
    kn = dict(kn, chapters=kn.get("chapters") or [words[i]["s"] for i in range(1, len(words))
                                                  if words[i]["s"] - words[i - 1]["e"] >= 0.9])
    _place_breaths(tr, words, starts, family, body_from, kn)
    for h in sorted(holds, key=lambda h: -h["pri"]):
        if h["why"] == "last_line" or h["f0"] < body_from or not tr.holds_ok(h["f0"], h["f1"]):
            continue
        end = tr.room(h["f0"], h["f1"])
        if end - h["f0"] >= 39:
            tr.add(_soundbite(h["f0"], end, rng, clear) if h["why"] == "soundbite" else
                   [_it(h["f0"], end, "hold", device=h["why"], treatment={"move": "push", "rate": FAMILY[family]["push"]})])
    for d in bursts:
        if not d.get("reveal") and _f(words[d["i"]]["s"]) - LEAD >= body_from:
            _place_burst(tr, words, d, starts, used, rng)
    if kn.get("cruise") and total > 300 * FPS:
        _cruise_bursts(tr, words, starts, kn, rng)
    _fill_track(tr, words, family, kn, rng)
    items = sorted((it for _, _, its in tr.segs for it in its), key=lambda it: it["f0"])
    flat = []
    for it in items:                                # no two cuts < 2 f apart outside a burst
        if flat and it["kind"] == "body" and it["f1"] - it["f0"] < 2 and flat[-1]["kind"] != "breath":
            flat[-1]["f1"] = it["f1"]
            continue
        flat.append(it)
    items = flat
    for a, b in zip(items, items[1:]):
        if a["f1"] != b["f0"]:
            raise RuntimeError(f"fast.timeline: gap/overlap at frame {a['f1']} vs {b['f0']}")
    _assign_nouns(items, words, sents, starts)
    if clear:
        items = _clarity(items, words, family)
        for it in items:
            it["words"] = " ".join(x["w"] for x in words if it["f0"] / FPS - 0.1 <= x["s"] < it["f1"] / FPS)
    _transitions(items, words, sents, family, rng, clear)
    _treat_and_sfx(items, family, rng)
    for k, it in enumerate(items):
        it["id"] = f"c{k:04d}"
        it["t0"], it["t1"] = round(it["f0"] / FPS, 3), round(it["f1"] / FPS, 3)
        it["desc"] = it["query"]
        if it["kind"] == "burst":
            it.setdefault("frames", [it["f1"] - it["f0"]])
            it.setdefault("n", len(it["frames"]))
    out = {"version": 1, "fps": FPS, "family": family, "total_f": total, "total_s": round(total / FPS, 3),
           "knobs": {k: v for k, v in kn.items() if k != "beats"}, "items": items,
           "reveals": [{"i": r["i"], "word": words[r["i"]]["w"], "t": words[r["at"]]["s"], "kind": r["kind"],
                        "hero": bool(r.get("hero"))} for r in rv],
           "sentences": [[a, b] for a, b in sents]}
    out["caption"] = caption_plan(out)
    out["sfx"] = sorted((dict(s, item=it["id"]) for it in items for s in it["sfx"]), key=lambda s: s["t"])
    return out


def caption_plan(pl: dict) -> dict:
    """what fast/captions.build_captions(plan=...) needs from the picture: mute / wash / paper / hero spans"""
    mute, wash, paper, hero, breath = [], [], [], [], []
    for it in pl["items"]:
        t0, t1, f = it["t0"], it["t1"], 1.0 / FPS
        if it.get("caption_mute"):
            mute.append([t0, t1])
        if it["kind"] == "breath" and it.get("device") == "x4_breath":
            breath.append([t0, t1])                 # fix-rhythm 10-14: law 7 spans (a page must be up on them)
        if it["transition"] == "x1_whiteburn":
            wash.append([t0, round(t0 + 3 * f, 3)])
        elif it["transition"] == "x1_flashout":
            wash.append([round(t0 - 2 * f, 3), round(t0 + f, 3)])
        elif it["transition"] == "x2_leak":
            wash.append([round(t0 - 6 * f, 3), t0])
        if it["device"] in ("x8_slab", "x8_white", "x1_bleach", "x8_zoomburst"):
            wash.append([t0, t1])
        if it["device"] == "paper_page":
            paper.append({"t0": t0, "t1": t1, "kind": "K3" if len(it.get("text", "").split()) == 1 else "K1",
                          "canvas": "none", "text": it.get("text", "")})
        if it["device"] == "hero_word":
            hero.append({"t0": t0, "t1": t1})
    return {"mute": mute, "wash": wash, "paper": paper, "hero": hero, "breath": breath}


# ── the bible's numbers (§0, §5, §15) on a plan ─────────────────────────────────────────────────────────────────────
def _changes(items: list, cards: bool = False) -> list:
    """the frame of every picture change: flipbook / strobe images, the burn/whip steps of a white burn. A card
    montage (one card, its picture swapping inside) counts as ONE change unless cards=True (the bible's own count
    missed most in-card swaps: §0 per-10 vs the frame-stepped tables)"""
    out = []
    for it in items:
        if it.get("frames") and len(it["frames"]) > 1 and (cards or it["device"] not in CARD_DEVICES):
            f, blk = it["f0"], it.get("black") or []
            for j, m in enumerate(it["frames"]):
                if not (j < len(blk) and blk[j]):       # strobe blacks are not pictures
                    out.append(f)
                f += m
            continue
        out.append(it["f0"])
        n = it["f1"] - it["f0"]
        if it["transition"] == "x1_whiteburn" and n > 6:
            out += [it["f0"] + 3, it["f0"] + 5]
        elif it["transition"] == "g1_negative" and n > 4:
            out.append(it["f0"] + 2)
    return sorted(set(out))


def stats(pl: dict, words=None) -> dict:
    items, fam = pl["items"], pl["family"]
    words = norm_words(words) if words is not None else None
    total = pl["total_f"]
    ch = _changes(items)
    images = len(_changes(items, cards=True))
    hook_f = max([it["f1"] for it in items if it["kind"] == "hook"] + [0])
    held = [it for it in items if (it["kind"] in ("body", "hold", "reveal") or it["device"] in CARD_DEVICES)
            and it["f1"] - it["f0"] >= 6 and it["f0"] >= hook_f]          # a card montage = one editorial shot
    hl = sorted((it["f1"] - it["f0"]) / FPS for it in held)
    nwin = max(1, int(math.ceil(total / (10 * FPS))))
    per10 = [sum(1 for f in ch if w * 300 <= f < (w + 1) * 300) for w in range(nwin)]
    per10h = [sum(1 for it in held if w * 300 <= it["f0"] < (w + 1) * 300) for w in range(nwin)]
    burstwin = [any(it["kind"] == "burst" and w * 300 <= it["f0"] < (w + 1) * 300 for it in items)
                for w in range(nwin)]
    hook_imgs = [m for it in items if it["f0"] < hook_f
                 for m in (it["frames"] if it.get("frames") else [it["f1"] - it["f0"]])]
    longs = [it for it in items if it["kind"] != "burst" and it["f1"] - it["f0"] >= 39]
    specials = [it for it in items if (it["transition"] != "cut" or it["kind"] == "breath") and it["f0"] >= hook_f]
    sp_ids = [it["transition"] if it["transition"] != "cut" else it["device"] for it in specials]
    joins = max(1, len(ch) - 1)
    out = {"family": fam, "secs": round(total / FPS, 2), "changes": len(ch),
           "changes_per_min": round(len(ch) / (total / FPS / 60), 1),
           "images_per_min": round(images / (total / FPS / 60), 1), "per10_all": per10, "per10_held": per10h,
           "held_n": len(hl), "held_median_s": round(statistics.median(hl), 3) if hl else 0,
           "held_p90_s": round(hl[int(0.9 * len(hl))], 3) if hl else 0,
           "burst_windows": burstwin, "hook_changes_3s": sum(1 for f in ch if f < 90), "hook_images": len(hook_imgs),
           "hook_median_f": statistics.median(hook_imgs) if hook_imgs else 0, "hook_end_s": round(hook_f / FPS, 3),
           "holds_per_min": round(len(longs) / (total / FPS / 60), 2), "max_shot_s": round(max(
               (it["f1"] - it["f0"]) / FPS for it in items if it["kind"] != "burst"), 3),
           "cuts_lt2f": sum(1 for it in items if it["kind"] not in ("burst", "hook", "breath")
                            and it["f1"] - it["f0"] < 2),
           "hard_pct": round(100 * (1 - len(specials) / joins), 1),
           "special_gap_s": round((specials[-1]["f0"] - specials[0]["f0"]) / FPS / max(1, len(specials) - 1), 2)
           if len(specials) > 1 else 0.0,
           "special_repeats": sum(1 for a, b in zip(sp_ids, sp_ids[1:]) if a == b and a not in ("x4_breath",
                                                                                                    "paper_page")),
           "specials": dict(sorted({x: sp_ids.count(x) for x in set(sp_ids)}.items())),
           "bursts": [(it["t0"], it["device"], len(it.get("frames") or [])) for it in items if it["kind"] == "burst"],
           "holds": [(it["t0"], it["device"] or it["kind"], round((it["f1"] - it["f0"]) / FPS, 2)) for it in longs]}
    if words:
        lead = [(it["f0"] - words[it["word_i"]]["s"] * FPS) / FPS for it in items
                if it.get("reveal") and it.get("word_i") is not None]
        if not lead:
            lead = [it["f0"] / FPS - r["t"] for r in pl["reveals"] for it in items
                    if it.get("reveal") and abs(it["f0"] / FPS - r["t"]) < 0.4]
        out["reveal_lead_median_s"] = round(statistics.median(lead), 3) if lead else None
        out["reveal_lead_in_window"] = round(sum(1 for x in lead if -0.33 <= x <= 0.10) / len(lead), 2) if lead else None
        sents = [tuple(s) for s in pl["sentences"]]
        s2 = next((words[a]["s"] for a, _ in sents[1:] if words[a]["s"] >= 1.4), None)
        land = next((it for it in items if it["device"] == "landing"), None)
        settle = (land["f0"] + 5) if land else hook_f
        out["hook_exit_vs_s2_f"] = (settle - (_f(s2) - LEAD)) if s2 is not None and s2 <= 4.0 else None
    # r3 10-14 CLARITY numbers: body = after the hook; held = every body picture but bursts and breath frames
    body_h = sorted(it["f1"] - it["f0"] for it in items if it["f0"] >= hook_f and it["kind"] not in
                    ("burst", "breath", "hook"))
    labels = [it["label"] for it in items if it.get("label")]
    out["clarity"] = {
        "on": clarity_on(pl.get("knobs")),
        "hook_fast_s": round(next((it["f0"] for it in items if it["kind"] == "hook" and it["device"] in
                                   ("collage", "push")), hook_f) / FPS, 3),      # GLOW collage card / PAPER push
        "body_changes_per_min": round(sum(1 for f in ch if f >= hook_f) / max(1e-6, (total - hook_f) / (60.0 * FPS)), 1),
        "body_held_median_s": round(statistics.median(body_h) / FPS, 3) if body_h else 0,
        "body_shots_lt12f": sum(1 for x in body_h if x < CLAR_MIN),
        "body_bursts": sum(1 for it in items if it["kind"] == "burst" and it["f0"] >= hook_f),
        "burst_budget": CLAR_BURSTS * max(1, math.ceil((total - hook_f) / (60.0 * FPS) - 0.05)),
        "labels": [(lb.get("entity"), lb.get("t0"), round((lb["f1"] - lb["f0"]) / FPS, 2)) for lb in labels],
        "labels_short": sum(1 for lb in labels if lb["f1"] - lb["f0"] < CLAR_ENTITY)}
    return out


def _validate_clarity(s: dict, fam: str, cruise: bool = False) -> list:
    """r3 10-14: the CLARITY targets (Robin: 'I don't know what is on screen') instead of the refs' raw pace"""
    c = s["clarity"]
    # PAPER has no flash steps (white burns / negatives count 2-3 changes in GLOW): at a held median >= 0.55 s its
    # body tops out near 95 / min on t2's clock, so its band starts lower
    lo_hi = (110, 130) if fam == "glow" else (88, 130)
    lo10 = 14 if fam == "glow" else 12
    body10 = s["per10_all"][1:-1] if len(s["per10_all"]) > 2 else s["per10_all"]
    bw = s["burst_windows"][1:-1] if len(s["per10_all"]) > 2 else s["burst_windows"]
    held10 = s["per10_held"][1:-1] if len(s["per10_held"]) > 2 else s["per10_held"]
    rows = [("hook changes in 3.0 s", s["hook_changes_3s"], ">= 24", s["hook_changes_3s"] >= 24),
            ("hook median image f", s["hook_median_f"], "<= 3", s["hook_median_f"] <= 3),
            ("hook fast part s", c["hook_fast_s"], "<= 3.0", c["hook_fast_s"] <= 3.0),
            ("hook exit vs sentence 2 (f)", s.get("hook_exit_vs_s2_f"), "-1..+1",
             s.get("hook_exit_vs_s2_f") is None or abs(s["hook_exit_vs_s2_f"]) <= 1),
            ("body changes / min", c["body_changes_per_min"], lo_hi, lo_hi[0] <= c["body_changes_per_min"] <= lo_hi[1]),
            ("body changes / 10 s", body10, f"{lo10}-28 (<= 36 w/ burst)", all(lo10 <= x <= (36 if b else 28)
                                                                               for x, b in zip(body10, bw))),
            ("body held shots / 10 s", held10, "11-19", sum(1 for x in held10 if not 11 <= x <= 19) <= 1),
            ("body held median s", c["body_held_median_s"], "0.55-0.85", 0.55 <= c["body_held_median_s"] <= 0.85),
            ("body shots < 12 f (no burst)", c["body_shots_lt12f"], "0", c["body_shots_lt12f"] == 0),
            ("body bursts", c["body_bursts"], f"<= {c['burst_budget']}", c["body_bursts"] <= c["burst_budget"]),
            ("entity labels < 1.2 s", c["labels_short"], "0", c["labels_short"] == 0),
            ("holds > 1.3 s per min", s["holds_per_min"], "<= 6", s["holds_per_min"] <= 6),
            ("longest shot s", s["max_shot_s"], "<= 2.9", s["max_shot_s"] <= 2.9),
            ("cuts < 2 f apart", s["cuts_lt2f"], "0", s["cuts_lt2f"] == 0),
            ("hard cuts %", s["hard_pct"], ">= 80", s["hard_pct"] >= 80),
            ("same special twice in a row", s["special_repeats"], "0", s["special_repeats"] == 0)]
    if s.get("reveal_lead_median_s") is not None:
        rows += [("reveal lead median s", s["reveal_lead_median_s"], "-0.12..0.00",
                  -0.12 <= s["reveal_lead_median_s"] <= 0.0),
                 ("reveal lead in -0.33..+0.10", s["reveal_lead_in_window"], ">= 0.9", s["reveal_lead_in_window"] >= 0.9)]
    if fam == "glow":
        rows.append(("special every s", s["special_gap_s"], "1.8-3.4", 1.8 <= s["special_gap_s"] <= 3.4))
    if cruise:                                      # the opt-in calm body of long videos sets its own pace
        pace = ("body changes / min", "body changes / 10 s", "body held shots / 10 s", "body held median s",
                "holds > 1.3 s per min", "hard cuts %", "special every s")
        rows = [r for r in rows if r[0] not in pace]
    return rows


def validate(pl: dict, words=None) -> list:
    """[(test, value, target, ok)] — FAST_STYLE.md §15 on this plan"""
    s, fam = stats(pl, words), pl["family"]
    if clarity_on(pl.get("knobs")):
        return _validate_clarity(s, fam, cruise=bool((pl.get("knobs") or {}).get("cruise")) and pl["total_f"] > 300 * FPS)
    body10 = s["per10_all"][1:-1] if len(s["per10_all"]) > 2 else s["per10_all"]
    bw = s["burst_windows"][1:-1] if len(s["per10_all"]) > 2 else s["burst_windows"]
    lo10 = 16 if fam == "glow" else 15             # bible §15 says 16; t2 itself has 15 in its 50-60 s window
    held10 = s["per10_held"][1:-1] if len(s["per10_held"]) > 2 else s["per10_held"]
    rows = [("hook changes in 3.0 s", s["hook_changes_3s"], ">= 24", s["hook_changes_3s"] >= 24),
            ("hook median image f", s["hook_median_f"], "<= 3", s["hook_median_f"] <= 3),
            ("hook exit vs sentence 2 (f)", s.get("hook_exit_vs_s2_f"), "-1..+1",
             s.get("hook_exit_vs_s2_f") is None or abs(s["hook_exit_vs_s2_f"]) <= 1),
            ("body changes / 10 s", body10, f"{lo10}-28 (<= 36 w/ flipbook)",
             all(lo10 <= x <= (36 if b else 28) for x, b in zip(body10, bw))),
            ("body held shots / 10 s", held10, "14-19", sum(1 for x in held10 if not 14 <= x <= 19) <= 1),
            ("median held shot s", s["held_median_s"], "0.45-0.65", 0.45 <= s["held_median_s"] <= 0.65),
            ("p90 held shot s", s["held_p90_s"], "1.0-1.4", 1.0 <= s["held_p90_s"] <= 1.4),
            ("holds > 1.3 s per min", s["holds_per_min"], "<= 6", s["holds_per_min"] <= 6),
            ("longest shot s", s["max_shot_s"], "<= 2.9", s["max_shot_s"] <= 2.9),
            ("cuts < 2 f apart", s["cuts_lt2f"], "0", s["cuts_lt2f"] == 0),
            ("hard cuts %", s["hard_pct"], ">= 80", s["hard_pct"] >= 80),
            ("same special twice in a row", s["special_repeats"], "0", s["special_repeats"] == 0)]
    if s.get("reveal_lead_median_s") is not None:
        rows += [("reveal lead median s", s["reveal_lead_median_s"], "-0.12..0.00",
                  -0.12 <= s["reveal_lead_median_s"] <= 0.0),
                 ("reveal lead in -0.33..+0.10", s["reveal_lead_in_window"], ">= 0.9", s["reveal_lead_in_window"] >= 0.9)]
    if fam == "glow":
        rows.append(("special every s", s["special_gap_s"], "1.6-2.4", 1.6 <= s["special_gap_s"] <= 2.4))
    ref = {"glow": (151, 0.2), "paper": (120, 0.2)}[fam]
    rows.append(("changes per min", s["changes_per_min"], f"{ref[0]} +-20 %",
                 abs(s["changes_per_min"] - ref[0]) <= ref[0] * ref[1]))
    return rows


# ── render: frame-exact assembly (RGB frames from Python straight into ONE x264, so 1-f items stay 1 f) ────────────
def _rgb(c: str) -> tuple:
    c = c.lstrip("#")
    return tuple(int(c[k:k + 2], 16) for k in (0, 2, 4))


def _np():
    import numpy as np
    return np


def _hblur(a, r: int):
    """horizontal box blur, radius r px (the whip / smear settle)"""
    np = _np()
    r = int(r)
    if r < 1:
        return a
    x = np.pad(a.astype(np.float32), ((0, 0), (r + 1, r), (0, 0)), mode="edge")
    c = np.cumsum(x, axis=1)
    return ((c[:, 2 * r + 1:] - c[:, :-2 * r - 1]) / (2 * r + 1)).clip(0, 255).astype(np.uint8)


def _add(a, v: float):
    np = _np()
    return (a.astype(np.int16) + int(v)).clip(0, 255).astype(np.uint8)


def _toward(a, rgb, alpha: float):
    np = _np()
    return (a.astype(np.float32) * (1 - alpha) + np.array(rgb, np.float32) * alpha).clip(0, 255).astype(np.uint8)


def _burn(a):
    """over-exposed to ~#F8F8F8, only the darkest shapes left (X1b white burn)"""
    np = _np()
    x = (255.0 - a.astype(np.float32)) / 255.0
    return (255.0 - (x ** 2.2) * 115.0).clip(0, 255).astype(np.uint8)


def _negative(a):
    """G1: inverted, cyan/blue cast"""
    np = _np()
    x = 255.0 - a.astype(np.float32)
    x[..., 0] *= 0.85
    x[..., 1] = x[..., 1] * 0.95 + 10
    x[..., 2] += 25
    return x.clip(0, 255).astype(np.uint8)


def _rowsmear(a, rng, strength: float = 1.0):
    """t2 ROW-SMEAR: every pixel row dragged sideways 40-400 px, bright rows further"""
    np = _np()
    h, w = a.shape[:2]
    lum = a.mean(axis=(1, 2)) / 255.0
    shift = ((40 + 360 * lum * np.array([rng.random() for _ in range(h)])) * strength).astype(np.int64)
    idx = np.clip(np.arange(w)[None, :] - shift[:, None], 0, w - 1)
    return np.take_along_axis(a, np.repeat(idx[:, :, None], 3, axis=2), axis=1)


def _zoomburst(a):
    """X8: 1 f radial zoom blur, over-exposed"""
    np = _np()
    from PIL import Image
    im, acc = Image.fromarray(a), np.zeros(a.shape, np.float32)
    h, w = a.shape[:2]
    for s in (1.0, 1.05, 1.1, 1.16, 1.22, 1.3):
        big = im.resize((int(w * s), int(h * s)), Image.BILINEAR)
        x0, y0 = (big.width - w) // 2, (big.height - h) // 2
        acc += np.asarray(big.crop((x0, y0, x0 + w, y0 + h)), np.float32)
    return _toward((acc / 6).clip(0, 255).astype(np.uint8), (255, 255, 255), 0.55)


_MASKS = {}


def _mask(kind: str, h: int, w: int):
    """soft masks: 'slab' (white slab from the right, edge at 55 % W), 'beam' (diagonal light beam ~30 % W)"""
    np = _np()
    key = (kind, h, w)
    if key not in _MASKS:
        x = np.arange(w, dtype=np.float32)[None, :]
        y = np.arange(h, dtype=np.float32)[:, None]
        if kind == "slab":
            m = np.clip((x - 0.55 * w) / 120.0 + 0.5, 0, 1) * np.ones((h, 1), np.float32)
        else:
            d = (x - 0.78 * w) * math.cos(0.5) + y * math.sin(0.5)
            m = np.exp(-(d / (0.15 * w)) ** 2) * np.clip(1.2 - y / h, 0, 1)
        _MASKS[key] = m[..., None]
    return _MASKS[key]


def _glitch_shrink(a, rng):
    """X9 t1: the frame shrinks to ~96.5 % inside smeared copies of itself, RGB split +-6 px"""
    np = _np()
    from PIL import Image
    h, w = a.shape[:2]
    bg = _hblur(a, 60)
    sm = np.asarray(Image.fromarray(a).resize((int(w * 0.965), int(h * 0.965)), Image.BILINEAR))
    y0, x0 = (h - sm.shape[0]) // 2, (w - sm.shape[1]) // 2
    out = bg.copy()
    out[y0:y0 + sm.shape[0], x0:x0 + sm.shape[1]] = sm
    out[..., 0] = np.roll(out[..., 0], 6, axis=1)
    out[..., 2] = np.roll(out[..., 2], -6, axis=1)
    out[int(h * 0.48):int(h * 0.48) + 22, int(w * 0.55):int(w * 0.62)] = _rgb("#DA9CA2")
    return out


def _block(a):
    """X9 t2: a solid block 435x188 at (545,177) @1080 in the opposite tone"""
    h, w = a.shape[:2]
    out = a.copy()
    sx, sy = w / 1920.0, h / 1080.0
    tone = "#0F1927" if a.mean() > 128 else "#D9D6D8"
    out[int(177 * sy):int((177 + 188) * sy), int(545 * sx):int((545 + 435) * sx)] = _rgb(tone)
    return out


def _outgoing(tid: str, tail: list, first, rng) -> None:
    """effects on the last frames of the outgoing shot (in place on the tail buffer)"""
    m = len(tail)
    if tid == "x1_flashout":                         # luma ramps up over 5 f, ease-in, cut on the brightest
        for j, v in zip(range(max(0, m - 5), m), (6, 23, 42, 58, 67)[-min(5, m):]):
            tail[j] = _add(tail[j], v)
    elif tid == "x2_leak":                           # 2 f warm burn, then flat paper-white
        for j, k in zip(range(max(0, m - 6), m), range(6)):
            tail[j] = _toward(tail[j], (252, 249, 242), (0.5, 0.85, 1, 1, 1, 1)[k])
    elif tid == "x3_smear":
        for j, k in zip(range(max(0, m - 3), m), range(3)):
            tail[j] = _rowsmear(tail[j], rng, (0.4, 0.7, 1.0)[k])
        if m:
            tail[-1] = _toward(tail[-1], tuple(int(x) for x in first.reshape(-1, 3).mean(axis=0)), 0.35)
    elif tid == "x7_dip":
        for j, k in zip(range(max(0, m - 6), m), range(6)):
            tail[j] = (tail[j] * (1 - (k + 1) / 6.0)).astype(tail[j].dtype)
    elif tid == "x9_glitch":
        for j in range(max(0, m - 3), m):
            tail[j] = _glitch_shrink(tail[j], rng)
    elif tid == "g5_beam":
        for j in range(max(0, m - 2), m):
            tail[j] = (tail[j] + 0.7 * 255 * _mask("beam", *tail[j].shape[:2])).clip(0, 255).astype("uint8")


def _incoming(tid: str, a, j: int, n: int, prev_last):
    """effects on the first frames of the incoming shot"""
    if tid == "x1_whiteburn":                        # burn 3 f, then 2 f horizontal blur (~90 px @1080)
        return _burn(a) if j < 3 else (_hblur(a, 45 if j == 3 else 22) if j < 5 else a)
    if tid == "x1_flashout":
        return _add(a, (25, 17, 9, 3)[j]) if j < 4 else a
    if tid == "x3_whip":
        return _hblur(a, (45, 30, 15)[j]) if j < 3 else a
    if tid == "x6_mix" and j == 0 and prev_last is not None:
        return ((a.astype("uint16") + prev_last) // 2).astype("uint8")
    if tid == "x7_dip" and j < 10:
        return (a * ((j + 1) / 10.0)).astype("uint8")
    if tid == "x9_glitch" and j == 0:
        return _hblur(a, 20)
    if tid == "x9_block" and j < 2:
        return _block(a)
    if tid == "g1_negative" and j < max(1, min(3, n // 3)):
        return _negative(a)
    if tid == "g5_beam" and j < 2:
        return (a + 0.7 * 255 * _mask("beam", *a.shape[:2])).clip(0, 255).astype("uint8")
    return a


def _device_fx(dev: str, a, j: int):
    """flash frames drawn over a picture (hook devices)"""
    if dev == "x8_slab":
        m = _mask("slab", *a.shape[:2])
        return (a * (1 - m) + 250 * m).astype("uint8")
    if dev == "x8_white":
        return _toward(_hblur(a, 30), (255, 255, 255), 0.8)
    if dev == "x1_bleach":
        return _hblur(_toward(a, (255, 255, 255), 0.75), 40)
    if dev == "x8_zoomburst":
        return _zoomburst(a)
    if dev == "x3_smear":
        return _rowsmear(a, random.Random(j), (0.6, 1.0, 1.0, 1.0)[min(j, 3)])
    if dev == "x9_block" and j < 2:
        return _block(a)
    if dev == "x3_whip" and j < 3:
        return _hblur(a, (45, 30, 15)[j])
    return a


def _grade(a, kind: str):
    """§8b grade knob on footage/photos: 'glow' lifted plum blacks + sat 0.8; 'paper' crushed neutral"""
    np = _np()
    x = a.astype(np.float32)
    if kind == "glow":                              # sample 10-14: the flat lift (16..224, sat 0.8, no vignette) read
        xs, ys = zip(*GLOW_CURVE)                     # p1 19 / p99 193 / sat 0.17 / vignette 0.96 on the film vs t1's
        x = np.interp(x / 255.0, xs, ys) * 255.0      # 11 / 228 / 0.23 / 0.71: a soft S, plum shadows, a vignette
        x[..., 0] += 2 * (1 - x[..., 0] / 255.0)
        x[..., 2] += 1.5 * (1 - x[..., 2] / 255.0)
        hh, ww = x.shape[:2]
        yy, xx = np.mgrid[0:hh, 0:ww].astype(np.float32)
        d = np.hypot(xx - ww / 2, yy - hh / 2) / np.hypot(ww / 2, hh / 2)
        x *= (np.cos(d * np.pi / 6.6) ** 4)[..., None]
    elif kind == "paper":
        x = (x - 6) * 255.0 / 249.0
    return x.clip(0, 255).astype(np.uint8)


IMG_EXT = (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".heic")


def _spec(media, it: dict, j=None):
    if callable(media):
        m = media(it, j)
    else:
        m = media.get(it["id"] if j is None else f"{it['id']}.{j}")
        if m is None and j is not None:
            m = media.get(it["id"])
    if isinstance(m, (list, tuple)):
        m = m[(j or 0) % len(m)] if m else None
    if isinstance(m, (str, Path)):
        m = {"path": str(m)}
    if isinstance(m, dict) and m.get("path") and not m.get("type"):
        m = dict(m, type="image" if str(m["path"]).lower().endswith(IMG_EXT) else "video")
    return m


def _cover(im, w: int, h: int, k: float):
    """the still scaled to cover (w*k, h*k), centre-cropped"""
    from PIL import Image
    im = im.convert("RGB")
    s = max(w * k / im.width, h * k / im.height)
    im = im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS)
    x0, y0 = (im.width - round(w * k)) // 2, (im.height - round(h * k)) // 2
    return im.crop((x0, y0, x0 + round(w * k), y0 + round(h * k)))


def _zoom_of(tr: dict, t: float, dur: float) -> tuple:
    """(zoom, ox, oy) of a move at t: push / pull linear (no ease, §8c), punch constant, shake +-amp px"""
    mv, rate = tr.get("move", "static"), float(tr.get("rate", 0) or 0) / 100.0
    z = {"push": 1 + rate * t, "pull": 1 + rate * max(0.0, dur - t), "punch": float(tr.get("scale", 1.0) or 1.0)
         }.get(mv, 1.0)
    amp = float(tr.get("shake", 0) or 0)
    if amp:
        z += 2.4 * amp / W
        ph = t * 31.0
        return z, amp * (math.sin(ph * 1.7) + 0.5 * math.sin(ph * 4.3)), amp * (math.cos(ph * 1.3) + 0.5 * math.sin(ph * 3.7))
    return z, 0.0, 0.0


def _affine(base, z: float, ox: float, oy: float, k: float, w: int, h: int):
    """jitter-free sub-pixel zoom (bicubic affine; never zoompan, memory 'ffmpeg zoompan jitter')"""
    np = _np()
    from PIL import Image
    a = k / z
    c = base.width / 2 - (w / 2 + ox) * a
    f = base.height / 2 - (h / 2 + oy) * a
    return np.asarray(base.transform((w, h), Image.AFFINE, (a, 0, c, 0, a, f), resample=Image.BICUBIC))


def _placeholder(it: dict, j, w: int, h: int, k: float):
    """a labelled gradient card when an item has no media (dry runs, dummy tests)"""
    from PIL import Image, ImageDraw
    rnd = random.Random(f"{it.get('id')}.{j}.{it.get('noun')}")
    c1 = tuple(rnd.randint(20, 200) for _ in range(3))
    c2 = tuple(min(255, v + rnd.randint(30, 80)) for v in c1)
    im = Image.new("RGB", (round(w * k), round(h * k)), c1)
    d = ImageDraw.Draw(im)
    for y in range(0, im.height, 8):
        t = y / im.height
        d.rectangle((0, y, im.width, y + 8), fill=tuple(int(a * (1 - t) + b * t) for a, b in zip(c1, c2)))
    for _ in range(14):
        x, y, r = rnd.randint(0, im.width), rnd.randint(0, im.height), rnd.randint(40, 260)
        d.ellipse((x - r, y - r, x + r, y + r), outline=(255, 255, 255), width=6)
    return im


GLOW_CURVE = ((0.0, 0.035), (0.25, 0.245), (0.5, 0.5), (0.85, 0.88), (1.0, 0.92))
GRADE_VF = {"glow": "curves=all='" + " ".join(f"{a:g}/{b:g}" for a, b in GLOW_CURVE) + "',"
                    "colorbalance=rs=0.02:bs=0.015,vignette=PI/7",
            "paper": "curves=all='0.0235/0 1/1'"}


def _stream_video(spec: dict, n: int, w: int, h: int, step: float = 0, speed: float = 1.0, grade=None):
    """n RGB frames of a clip from spec['ss'] at 30 fps (a short clip holds its last frame)"""
    np = _np()
    vf = ([f"setpts=PTS/{speed:g}"] if speed and speed != 1.0 else []) + [
        f"fps={FPS}", f"scale={w}:{h}:force_original_aspect_ratio=increase:flags=bicubic", f"crop={w}:{h}", "setsar=1"]
    if grade in GRADE_VF:
        vf.append(GRADE_VF[grade])
    if step:
        vf += [f"fps={step:g}", f"fps={FPS}"]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{float(spec.get('ss', 0) or 0):.3f}",
           "-i", str(spec["path"]), "-an", "-vf", ",".join(vf), "-frames:v", str(n), "-f", "rawvideo",
           "-pix_fmt", "rgb24", "-"]
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    fs, last, got = w * h * 3, None, 0
    try:
        while got < n:
            buf = p.stdout.read(fs)
            if len(buf) < fs:
                break
            last = np.frombuffer(buf, np.uint8).reshape(h, w, 3)
            got += 1
            yield last
    finally:
        p.stdout.close()
        p.wait()
    if last is None and float(spec.get("ss", 0) or 0) > 0:      # fix-graphics 10-14: a one-clip burst (G3 strobe)
        yield from _stream_video(dict(spec, ss=0.0), n, w, h, step, speed, grade)   # seeks +0.5 s an image and ran
        return                                                                  # past a short piece: its start
    if last is None:
        raise RuntimeError(f"no frames from {spec['path']}")
    for _ in range(n - got):
        yield last


HI_TARGET = {"glow": 232.0}      # fix-rhythm 10-14: footage luma p99 pulled 3/4 of the way here (law 13: median 223-228)


def _hi_lut(a, kind):
    """per-shot highlight stretch (GLOW): the graded picture's luma p99 moved 3/4 of the way to HI_TARGET (shots keep
    their own brightness order) by a gain <= 1.3 above a knee at 45 % of it — blacks, the plum lift and the vignette
    stay; the top is rolled past 236, never clipped. The v6 stock/YouTube clips read muddy next to t1 (p99 median 205
    vs 226, 32 % of frames >= 220 vs 60 %)."""
    t = HI_TARGET.get(str(kind or ""))
    if not t or a is None:
        return None
    np = _np()
    y = 0.2126 * a[::4, ::4, 0] + 0.7152 * a[::4, ::4, 1] + 0.0722 * a[::4, ::4, 2]
    if float(y.std()) < 6:
        return None
    p99 = float(np.percentile(y, 99))
    if p99 < 60 or p99 >= t - 1.5:
        return None
    knee = 0.45 * p99
    g = min(1.3, (p99 + 0.75 * (t - p99) - knee) / max(1.0, p99 - knee))
    x = np.arange(256, dtype=np.float32)
    lut = np.where(x <= knee, x, knee + (x - knee) * g)
    lut = np.where(lut > 236, 236 + (lut - 236) * 0.5, lut)
    return lut.clip(0, 255).astype(np.uint8)


def _clip(spec, it: dict, j, n: int, w: int, h: int, tr: dict, grade=None):
    """n frames of one picture with its treatment (stills move by affine; footage plays, moved only if asked)"""
    from PIL import Image
    step = float(tr.get("step_fps") or 0)
    moving = tr.get("move", "static") != "static" or tr.get("shake")
    dur = n / FPS
    if spec and spec.get("type") == "color":
        a = _np().full((h, w, 3), _rgb(spec.get("color", "#000000")), _np().uint8)
        for _ in range(n):
            yield a
        return
    if spec and spec.get("type") in ("video", "graphic"):
        sv = step or (10.0 if spec.get("type") == "graphic" else 0.0)    # graphics are stepped (§2.8)
        lut = None
        for f, a in enumerate(_stream_video(spec, n, w, h, sv, float(tr.get("speed", 1.0) or 1.0), grade)):
            if f == 0 and spec.get("type") == "video":
                lut = _hi_lut(a, grade)             # one gain per shot (no flicker), from its first frame
            if lut is not None:
                a = lut[a]
            if moving:
                t = f / FPS if not step else math.floor(f / FPS * step) / step
                z, ox, oy = _zoom_of(tr, t, dur)
                a = _affine(Image.fromarray(a), max(1.0, z), ox, oy, 1.0, w, h)
            yield a
        return
    k = 1.0 + (0.35 if moving else 0.0)
    try:
        base = _cover(Image.open(spec["path"]), w, h, k) if spec and spec.get("path") else None
    except OSError:
        base = None
    if base is None:
        base = _placeholder(it, j, w, h, k)
    if grade:                                       # graded once per still, not per frame
        base = Image.fromarray(_grade(_np().asarray(base), grade))
        lut = _hi_lut(_np().asarray(base), grade) if spec and spec.get("path") else None
        if lut is not None:
            base = Image.fromarray(lut[_np().asarray(base)])
    if not moving or n <= 4:
        a = _affine(base, 1.0, 0, 0, k, w, h) if k != 1.0 else _np().asarray(base)
        for _ in range(n):
            yield a
        return
    prev = None
    for f in range(n):
        t = f / FPS if not step else math.floor(f / FPS * step) / step
        key = round(t, 4)
        if prev is None or key != prev[0]:
            z, ox, oy = _zoom_of(tr, t, dur)
            prev = (key, _affine(base, z, ox, oy, k, w, h))
        yield prev[1]


def _item_frames(it: dict, media, ctx: dict, w: int, h: int):
    n, tr = it["f1"] - it["f0"], dict(it.get("treatment") or {})
    np = _np()
    if it["kind"] == "breath" or it["src"] == "canvas":
        spec = _spec(media, it) if it["device"] in ("hero_word", "name_screen") else None
        if not spec:
            a = np.full((h, w, 3), _rgb(it.get("canvas") or ("#FEFEFE" if it["device"] == "paper_page" else "#0A0C0C")),
                        np.uint8)
            for _ in range(n):
                yield a
            return
    if it["device"] in SAME_PREV and ctx.get("last") is not None:
        for f in range(n):
            yield _device_fx(it["device"], ctx["last"], f)
        return
    frames = it.get("frames") or []
    if len(frames) > 1:
        whole = _spec(media, it)
        if whole and whole.get("type") == "graphic" and not callable(media) and f"{it['id']}.0" not in media:
            yield from _clip(whole, it, None, n, w, h, dict(tr, step_fps=tr.get("step_fps") or 10), ctx.get("grade"))
            return
        blk = it.get("black") or []
        for jj, m in enumerate(frames):
            if jj < len(blk) and blk[jj]:
                a = np.zeros((h, w, 3), np.uint8)
                for _ in range(m):
                    yield a
                continue
            ji = sum(1 for q in range(jj) if not (q < len(blk) and blk[q]))   # fix-graphics 10-14: a G3 strobe's
            spec = _spec(media, it, ji)                  # k-th image run shows supplied image k (blacks are not images)
            if spec and spec.get("type") in ("video", "graphic") and not callable(media) and \
                    f"{it['id']}.{ji}" not in media:     # one clip for the whole burst: a new moment per image
                spec = dict(spec, ss=float(spec.get("ss", 0) or 0) + 0.5 * ji)
            if spec is None:
                ctx["missing"].add(it["id"])
            yield from _clip(spec, it, jj, m, w, h, {"move": "static"}, ctx.get("grade"))
        return
    spec = _spec(media, it)
    if spec is None:
        ctx["missing"].add(it["id"])
    for f, a in enumerate(_clip(spec, it, None, n, w, h, tr, ctx.get("grade"))):
        yield _device_fx(it["device"], a, f) if it["device"] in OWN_FX else a


def _label(a, it: dict, j: int):
    """debug overlay: id, kind, device, transition, noun, length"""
    from PIL import Image, ImageDraw, ImageFont
    im = Image.fromarray(a)
    d = ImageDraw.Draw(im)
    key = ("font", a.shape[0])
    if key not in _MASKS:
        try:
            _MASKS[key] = ImageFont.truetype(str(Path(__file__).resolve().parent.parent / "assets" / "fonts" /
                                                 "Inter-Bold.ttf"), int(30 * a.shape[0] / 1080))
        except OSError:
            _MASKS[key] = ImageFont.load_default()
    font = _MASKS[key]
    txt = f"{it['id']} {it['kind']} {it['device']} {it['transition'] if it['transition'] != 'cut' else ''}".strip()
    txt2 = f"{it['noun'][:38]}  {j + 1}/{it['f1'] - it['f0']}f"
    for k, t in enumerate((txt, txt2)):
        y = int(a.shape[0] * (0.03 + 0.045 * k))
        d.text((int(a.shape[1] * 0.02) + 2, y + 2), t, fill=(0, 0, 0), font=font)
        d.text((int(a.shape[1] * 0.02), y), t, fill=(255, 230, 80), font=font)
    return _np().asarray(im)


def render_cuts(cutlist, media, out, audio=None, grade=None, label: bool = False, w: int = W, h: int = H,
                crf: int = 18, preset: str = "medium", log=print, chunk_s: float = 0, workdir=None) -> dict:
    """the cut list's picture track, frame-exact at 30 fps.
    media: {item id: spec} | {f"{id}.{j}": spec per burst image} | callable(item, j) -> spec
           spec = path | {path, type: image|video|graphic|color, ss, color}; graphic = stepped (fps 10 default)
    Missing media renders a labelled placeholder (listed in the result). Returns {out, frames, expected, bright,
    missing}; bright = caption-box spans with median luma > 200 (CAP-A flips to dark type there)."""
    np = _np()
    items = cutlist["items"] if isinstance(cutlist, dict) else list(cutlist)
    items = [_norm_item(it, k) for k, it in enumerate(items)]
    total = items[-1]["f1"] - items[0]["f0"]
    for a, b in zip(items, items[1:]):
        if a["f1"] != b["f0"]:
            raise ValueError(f"render_cuts: cut list not contiguous at frame {a['f1']}")
    if chunk_s and total > chunk_s * FPS * 1.5:
        return _render_chunks(items, media, Path(out), audio, grade, label, w, h, crf, preset, log, chunk_s, workdir)
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{w}x{h}", "-r", str(FPS), "-i", "-"]
    if audio:
        cmd += ["-ss", f"{items[0]['f0'] / FPS:.3f}", "-t", f"{total / FPS:.3f}", "-i", str(audio), "-map", "0:v",
                "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
    cmd += ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", preset,
            "-crf", str(crf), "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
            "-color_range", "tv", "-movflags", "+faststart", str(out)]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    ctx, rng, tail, bright, written = {"last": None, "missing": set(), "grade": grade}, random.Random(7), [], [], 0
    box = (slice(int(h * 0.44), int(h * 0.56)), slice(int(w * 0.35), int(w * 0.65)))

    def put(a):
        nonlocal written
        proc.stdin.write(np.ascontiguousarray(a, dtype=np.uint8).tobytes())
        written += 1

    try:
        for it in items:
            n, tid = it["f1"] - it["f0"], it["transition"]
            gen = _item_frames(it, media, ctx, w, h)
            first = next(gen)
            prev_last = tail[-1].copy() if tail else None
            _outgoing(tid, tail, first, rng)
            for a in tail:
                put(a)
            tail = []
            j, a = 0, first
            while True:
                if (it.get("treatment") or {}).get("neg"):
                    a = _negative(a)
                a = _incoming(tid, a, j, n, prev_last)
                if it.get("overlay"):                  # fix-graphics 10-14: G-HUD / G4 drawn over (fast/devices.py)
                    from fast import devices as _DV
                    a = _DV.overlay(it, a, j, n)
                if j == n // 2:
                    lum = float(np.median(a[box].mean(axis=2)))
                    if lum > 200:
                        bright.append([it["t0"], it["t1"]])
                ctx["last"] = a
                tail.append(_label(a, it, j) if label else a)
                if len(tail) > 6:
                    put(tail.pop(0))
                j += 1
                if j >= n:
                    break
                a = next(gen, None)
                if a is None:
                    a = ctx["last"]
            gen.close()
        for a in tail:
            put(a)
    finally:
        proc.stdin.close()
        proc.wait()
    got = _frames_of(out)
    if proc.returncode or got != total:
        log(f"render_cuts: ffmpeg rc={proc.returncode}, frames {got} != {total} (written {written})")
    return {"out": str(out), "frames": got, "expected": total, "written": written, "bright": bright,
            "missing": sorted(ctx["missing"])}


def _norm_item(it: dict, k: int) -> dict:
    """a cut from any producer (director edits, sources, hand-made lists): frames from t0/t1, every key present"""
    d = _it(it.get("f0", _f(float(it.get("t0", 0)))), it.get("f1", _f(float(it.get("t1", 0)))), it.get("kind", "body"))
    d.update({k2: v for k2, v in it.items() if v is not None})
    d["f0"], d["f1"] = int(d["f0"]), int(d["f1"])
    d.setdefault("id", f"c{k:04d}")
    d["t0"], d["t1"] = round(d["f0"] / FPS, 3), round(d["f1"] / FPS, 3)
    return d


def _render_chunks(items, media, out: Path, audio, grade, label, w, h, crf, preset, log, chunk_s, workdir) -> dict:
    """long films: ~chunk_s parts split on plain cuts (no transition crosses a seam), each part kept under a
    signature of its items + media + settings + this code, so a re-run renders only what changed; joined by stream
    copy and checked frame by frame count (memory: 'ffmpeg concat exits 0, truncated')"""
    import hashlib
    wd = Path(workdir or out.parent / (out.stem + "_parts"))
    wd.mkdir(parents=True, exist_ok=True)
    code = hashlib.sha1(Path(__file__).read_bytes()).hexdigest()[:8]
    parts, cur = [], [items[0]]
    for it in items[1:]:
        if (it["f0"] - cur[0]["f0"]) >= chunk_s * FPS and it["transition"] == "cut" and it["kind"] != "breath" \
                and it["device"] not in SAME_PREV and cur[-1]["kind"] != "breath":
            parts.append(cur)
            cur = []
        cur.append(it)
    parts.append(cur)
    files, bright, missing = [], [], []
    for k, part in enumerate(parts):
        med = {} if callable(media) else {i: v for i, v in media.items() if i.split(".")[0] in {x["id"] for x in part}}
        sig = hashlib.sha1(json.dumps([part, med, grade, label, w, h, crf, preset, code], sort_keys=True,
                                      default=str).encode()).hexdigest()[:12]
        f = wd / f"part_{k:03d}_{sig}.mp4"
        n = part[-1]["f1"] - part[0]["f0"]
        side = f.with_suffix(".json")
        if f.exists() and side.exists() and _frames_of(f) == n:
            r = json.loads(side.read_text(encoding="utf-8"))
        else:
            r = render_cuts(part, media, f, None, grade, label, w, h, crf, preset, log)
            if r["frames"] != n:
                raise RuntimeError(f"render_cuts: part {k} has {r['frames']} frames, expected {n}")
            side.write_text(json.dumps(r), encoding="utf-8")
            log(f"render_cuts: part {k + 1}/{len(parts)} {n} f -> {f.name}")
        bright += r["bright"]
        missing += r["missing"]
        files.append(f)
    lst = wd / "parts.txt"
    lst.write_text("".join(f"file '{f}'\n" for f in files), encoding="utf-8")
    total = items[-1]["f1"] - items[0]["f0"]
    cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(lst)]
    if audio:
        cmd += ["-t", f"{total / FPS:.3f}", "-i", str(audio), "-map", "0:v", "-map", "1:a", "-c:a", "aac", "-b:a", "192k"]
    subprocess.run(cmd + ["-c:v", "copy", "-movflags", "+faststart", str(out)], check=True, timeout=3600)
    got = _frames_of(out)
    if got != total:
        log(f"render_cuts: joined film has {got} frames, expected {total}")
    return {"out": str(out), "frames": got, "expected": total, "written": got, "bright": bright,
            "missing": sorted(set(missing)), "parts": len(files)}


def _frames_of(mp4) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "default=nw=1:nk=1", str(mp4)],
                       capture_output=True, text=True, timeout=600)
    try:
        return int(r.stdout.strip().splitlines()[0])
    except (ValueError, IndexError):
        return 0


# ── CLI ─────────────────────────────────────────────────────────────────────────────────────────────────────────────
def _main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(description="FAST rhythm-first cut engine")
    ap.add_argument("cmd", choices=("plan", "validate", "render"))
    ap.add_argument("words", help="words.json (whisper clock) — or, for render, a cut list json")
    ap.add_argument("--family", default="glow", choices=("glow", "paper"))
    ap.add_argument("--reveals", help="json list of {i|t|word, kind}")
    ap.add_argument("--seed", type=int)
    ap.add_argument("--cruise", action="store_true")
    ap.add_argument("--out")
    ap.add_argument("--media", help="render: json {id: spec}; missing = placeholders")
    ap.add_argument("--audio")
    ap.add_argument("--label", action="store_true")
    ap.add_argument("--grade", choices=("glow", "paper"))
    a = ap.parse_args(argv)
    if a.cmd == "render":
        cl = json.loads(Path(a.words).read_text(encoding="utf-8"))
        media = json.loads(Path(a.media).read_text(encoding="utf-8")) if a.media else {}
        print(json.dumps(render_cuts(cl, media, a.out or "fast_film.mp4", audio=a.audio, grade=a.grade,
                                     label=a.label), indent=1))
        return 0
    rv = json.loads(Path(a.reveals).read_text(encoding="utf-8")) if a.reveals else None
    words = json.loads(Path(a.words).read_text(encoding="utf-8"))
    pl = plan(words, reveals=rv, family=a.family, seed=a.seed, cruise=a.cruise)
    if a.cmd == "plan":
        text = json.dumps(pl, indent=1, ensure_ascii=False)
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"{len(pl['items'])} cuts, {pl['total_s']} s -> {a.out}")
        else:
            print(text)
        return 0
    ok = True
    for name, val, tgt, good in validate(pl, words):
        ok &= bool(good)
        print(f"{'ok  ' if good else 'FAIL'} {name:32s} {str(val):40s} {tgt}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(_main(sys.argv[1:]))
