"""lint4 — script lint v4 (engine v6; bible STORYTELLING.md §17, §23, §27c). Deterministic, CPU only, ~10-50 ms.

Three layers:
  failures()      GATE: the calibrated text checks of §27c + the tense rule S8 for story shapes. Passes 11/15 reference
                  transcripts (fails y04 mean 18.9 + long, y07/y08 presenter dialogue, y10 8 sentences > 30 words),
                  exactly as the bible's prototype; v3's lint passes 0/15.
  scores()        SHOULD: hook concreteness (H1), a roadmap promise (L1), cold-open callback (E3), questions as doors
                  (T8), the v3 restraint blocklist (D13, kept as taste). Reported, never gating (refs break them).
  plan_failures() the v4 PLAN against the draft (needs the outline): SHAPE, PROMISE, LOOPS, PAYOFFS (named twice),
                  MOTIF, BOOKEND, per-beat TAGS + EVIDENCE. A v3 outline fails here by design (§27b: v3 forces one
                  shape, plans 2-3 payoffs, no loops, no tags).
CLI:
  python lint4.py --refs                          calibration table on ~/frontier_refs/jobs/y01..y15
  python lint4.py JOB|script.txt [--outline F] [--title T] [--shape S] [--minutes M]
"""
import json
import math
import re
import sys
from pathlib import Path

import scriptdoctor as sd
import storyshape

REFS = Path.home() / "frontier_refs" / "jobs"
REF_SHAPES = dict(y01="ESSAY", y02="QUESTION", y03="LIST", y04="IRONY", y05="QUESTION", y06="EVENT", y07="IRONY",
                  y08="JOURNEY", y09="EVENT", y10="SYSTEM", y11="RANKING", y12="QUESTION", y13="LENS", y14="MYSTERY",
                  y15="MYSTERY")                    # the bible's §18 map of the 15 long references
STORY_SHAPES = {"EVENT", "MYSTERY", "IRONY"}        # past-tense story (S8); JOURNEY refs are presenter hypotheticals
TURNLINE = re.compile(r"^(but|yet|then|so|now|still|instead|meanwhile|until|even|in reality|in practice|officially|"
                      r"that's why|for every|remember|after|by \d{4}|in \d{4}|on |ale|pak|tak|teď|mezitím|dokud|"
                      r"potem|więc|teraz|tymczasem|aż|aber|dann|also|jetzt|inzwischen|bis|"
                      r"jenže|však|tehdy|později|když|v roce|ve |o \w+ později|po |přesto|nakonec|"   # CZ time/turn openers
                      r"jednak|wtedy|później|kiedy|w roku|mimo to|w końcu|"                          # PL
                      r"doch|jedoch|damals|später|als |im jahr|nach |trotzdem|schließlich)", re.I)   # DE
PRES = re.compile(r"\b(is|are|am|isn't|aren't|has|hasn't|does|doesn't|can|can't|will|won't|it's|he's|she's|that's|"
                  r"there's|goes|comes|takes|makes|says|leaves|sinks|sees|finds|knows|tells|begins|becomes|gives|gets|"
                  r"holds|keeps|loses|meets|runs|sends|stands|thinks|wins|writes|looks|turns|opens|starts|moves|calls|"
                  r"asks|tries|wants|needs|seems|means|sits|waits|walks|pulls|reaches|arrives|watches|signs|orders|"
                  r"sails|flies|carries|drops|falls|kills|dies|rises|shows|decides|refuses|returns|leads|pays|sells|"
                  r"buys|brings|follows|plays|works|lives|believes|remains|stays|happens|ends|hears|feels|speaks|"
                  r"breaks|crosses|enters|fires|lands)\b", re.I)
PAST = re.compile(r"\b(was|were|wasn't|weren't|had|hadn't|did|didn't|went|came|took|made|said|left|sank|saw|found|"
                  r"knew|told|began|became|built|gave|got|held|kept|lost|met|ran|sent|stood|thought|won|wrote|brought|"
                  r"bought|broke|chose|drove|fell|felt|fought|flew|grew|hid|led|meant|paid|rose|shot|sold|spoke|spent|"
                  r"struck|threw|understood|woke|wore|sat|heard|caught|taught|forgot)\b", re.I)
ED = re.compile(r"\b(\w{3,}ed)\b", re.I)
ED_STOP = set("need speed seed hundred indeed united red bed feed weed breed sacred naked wicked kindred proceed "
              "exceed succeed shed bleed creed greed tweed steed".split())
AUX_BEFORE = re.compile(r"\b(has|have|is|are|be|been|being|get|gets|am)\s+(\w+\s+)?$", re.I)
PROMISE_RX = re.compile(
    r"this is (the|that) story|here'?s (how|why|what)|let me show|by the end|we'?ll (come back|find out|see|look|"
    r"get|follow|start)|let'?s (find out|start|look)|to (find out|understand)|start with|we (have|need) to go back|"
    r"you'?ll (see|understand|learn)|(what|how) (really )?happened|the answer|this is how|comes? down to|"
    r"\b(two|three|four|five|six|seven|eight|nine|ten|\d+) (\w+ )?(things|ways|reasons|decisions|ideas|questions|"
    r"steps|mistakes|secrets|layers|rules|lessons|clues|conspiracies|theories|chapters|parts|cases|files)\b|"
    r"\?\s*$", re.I)
MONTH = r"january|february|march|april|may|june|july|august|september|october|november|december"


def _tense(s: str) -> str:
    """'P' present, 'A' past, 'N' neither, by a vote of auxiliaries, common irregular verbs and -ed forms (English)."""
    p, a = len(PRES.findall(s)), len(PAST.findall(s))
    for m in ED.finditer(s):
        if m.group(1).lower() in ED_STOP:
            continue
        if AUX_BEFORE.search(s[:m.start()]):
            p += 0.5
        else:
            a += 1
    return "P" if p > a else ("A" if a > p else "N")


def _runs(tags: list, k: int = 4) -> list:
    out, cur = [], 0
    for t in tags + ["A"]:
        if t == "P":
            cur += 1
        elif t == "A":
            if cur >= k:
                out.append(cur)
            cur = 0
    return out


def metrics(script: str, minutes: float = None, wpm: float = 140.0) -> dict:
    """Everything the gate and the scores read. minutes: the spoken length (None = words / wpm)."""
    sents = sd.sentences(sd.spoken(script))
    L = [len(s.split()) for s in sents] or [0]
    words = sum(L)
    minutes = float(minutes) if minutes else max(0.5, words / wpm)
    # where the cold open ends: storyshape's paragraph rule on a written script, 8 % of the words on a transcript
    nar = storyshape.narration(script)
    paras = len({s["para"] for s in nar})
    cold_w = (sum(s["n"] for s in nar[:storyshape._cold_open_end(nar, {}) + 1]) if paras >= 3
              else int(0.08 * words))
    acc, cold_i = 0, 0
    for i, n in enumerate(L):
        acc += n
        if acc <= cold_w:
            cold_i = i
    qs = [i for i, s in enumerate(sents) if s.rstrip("\"'”“)").endswith("?")]
    run = best = 0
    for n in L:
        run = run + 1 if n > 18 else 0
        best = max(best, run)
    tags = [_tense(s) for s in sents[cold_i + 1:]]
    P, A = tags.count("P"), tags.count("A")
    english = len(re.findall(r"\b(the|and|of|to)\b", script, re.I)) > words * 0.05
    nums = sum(1 for k, _ in sd._number_runs(sd.spoken(script)) if not sd._is_year(k))
    m = sd.lint(script)
    return {
        "words": words, "sentences": len(sents), "minutes": round(minutes, 2),
        "mean": round(sum(L) / max(1, len(sents)), 1), "max": max(L),
        "q": len(qs), "q_first": 0 in qs,
        "q_runs3": sum(1 for i in qs if i + 1 in qs and i + 2 in qs),
        "long30_per_k": round(sum(1 for n in L if n > 30) * 1000 / max(1, words), 2),
        "short3_per_k": round(sum(1 for i in range(len(L) - 2) if L[i] <= 5 and L[i + 1] <= 5 and L[i + 2] <= 5)
                              * 1000 / max(1, words), 2),
        "long_run": best,
        "turn_share": round(sum(1 for s in sents if TURNLINE.match(s)) / max(1, len(sents)), 3),
        "short_share": round(sum(1 for n in L if n <= 5) / max(1, len(sents)), 3),
        "numbers_per_100": round(nums * 100 / max(1, words), 2),
        "present_share": round(P / max(1, P + A), 2) if english and P + A >= 6 else None,
        "present_runs": len(_runs(tags)) if english else None,
        "cold_open_words": cold_w,
        "pause_markers": m["pause_markers"], "little_did": m["little_did"],
        "blocklist": m["blocklist"], "devices": m["devices"], "exclamations": m["exclamations"],
        "_sents": sents, "_qs": qs, "_cold_i": cold_i,
    }


def failures(m: dict, shape: str = "") -> list:
    """GATE (MUST): [(check, reason)] — the calibrated §27c table + S8 for story shapes."""
    f = []
    cap = math.ceil(m["minutes"])
    if m["q"] > cap:
        f.append(("D23", f"{m['q']} questions in {m['minutes']} min (cap 1 per minute)"))
    if m["q_first"]:
        f.append(("D23", "the first sentence is a question"))
    if m["q_runs3"] > 1:
        f.append(("D23", f"{m['q_runs3']} runs of three questions in a row (max 1)"))
    if not 9 <= m["mean"] <= 17:
        f.append(("D12", f"mean sentence {m['mean']} words (9-17)"))
    if m["long30_per_k"] > 4.0:
        f.append(("D12", f"{m['long30_per_k']} sentences over 30 words per 1,000 (max 4; longest {m['max']})"))
    if m["short3_per_k"] > 2.0:
        f.append(("D20", f"{m['short3_per_k']} runs of three short lines per 1,000 words (max 2)"))
    if m["long_run"] >= 6:
        f.append(("D20", f"{m['long_run']} sentences over 18 words in a row (max 5: long-long-short)"))
    if m["turn_share"] < 0.08:
        f.append(("D5", f"{m['turn_share']:.0%} of sentences open on a turn/time word or turn line (>= 8 %)"))
    if not 0.03 <= m["short_share"] <= 0.26:
        f.append(("D20", f"{m['short_share']:.0%} of sentences are five words or fewer (3-26 %)"))
    if m["numbers_per_100"] > 5:
        f.append(("D10", f"{m['numbers_per_100']} numbers per 100 words (max 5, scene years excluded)"))
    if m["pause_markers"]:
        f.append(("D15", f"{m['pause_markers']} pause/hold marker(s) the voice would read"))
    if m["little_did"]:
        f.append(("D13", "'little did they know'"))
    if shape in STORY_SHAPES and m["present_share"] is not None:
        if m["present_share"] > 0.45:
            f.append(("D12", f"{shape}: the story after the cold open is {m['present_share']:.0%} present tense "
                             f"(story refs 4-26 %; past tense, present only for 2-3 set-piece runs — S8)"))
        elif (m["present_runs"] or 0) > 4:
            f.append(("D12", f"{shape}: {m['present_runs']} present-tense runs (max 4: the cold open + 2-3 set pieces)"))
    return f


def _concrete(s: str) -> bool:
    if re.search(r"\d|\b(one|two|three|four|five|six|seven|eight|nine|ten|twelve|twenty|thirty|forty|fifty|hundred|"
                 r"thousand|million|billion)\b|\b(" + MONTH + r")\b", s, re.I):
        return True
    return any(re.match(r"^[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽŁŚŻ][a-zà-ž]", t.strip("\"“(")) for t in s.split()[1:])


def scores(m: dict) -> list:
    """SHOULD-level notes [(check, note)] — reported to the doctor, never gating."""
    out, sents, qs = [], m["_sents"], m["_qs"]
    if sents and not (_concrete(sents[0]) or (len(sents) > 1 and _concrete(sents[1]))):
        out.append(("H1", "the first two sentences name no place, date, person or number"))
    first15 = sents[:max(2, int(len(sents) * 0.15))]
    if not any(PROMISE_RX.search(s) for s in first15):
        out.append(("L1", "no roadmap promise or open question in the first 15 %"))
    cold = storyshape._cw(" ".join(sents[:m["_cold_i"] + 1]))
    late = storyshape._cw(" ".join(sents[int(len(sents) * 0.75):]))
    need = 2 if m["minutes"] < 5 else 3
    if len(cold & late) < need:
        out.append(("E3", f"{len(cold & late)} cold-open words return in the last quarter (>= {need})"))
    for i in qs:
        nxt = sents[i + 1] if i + 1 < len(sents) else ""
        if sents[i][:1] in "\"“„'«":
            continue                                   # a quoted line of dialogue, not the narrator's door
        if i > m["_cold_i"] and nxt and (nxt.endswith("?") or len(nxt.split()) > len(sents[i].split())):
            out.append(("T8", f"question not answered by a shorter next sentence: \"{sents[i][:70]}\""))
    if len(qs) > max(1, math.ceil(m["minutes"] / 2)) + 1:
        out.append(("T8", f"{len(qs)} questions (target <= 1 per 2 min outside the hook)"))
    if m["blocklist"] or m["devices"]:
        out.append(("D13", "taste blocklist: " + ", ".join(m["blocklist"] + m["devices"])))
    if m["exclamations"]:
        out.append(("D13", f"{m['exclamations']} exclamation mark(s)"))
    return out


def plan_failures(outline: str, script: str, minutes: float, title: str = "") -> list:
    """The v4 plan against the draft. [] when there is no outline."""
    if not str(outline or "").strip():
        return []
    plan = storyshape.parse_plan(outline)
    f, low = [], " ".join(sd.spoken(script).split()).lower()
    shape = storyshape._shape_word(plan.get("SHAPE", ""))
    if not shape:
        f.append(("D16", "no SHAPE plan line (the v3 craft plans every title as one EVENT shape)"))
    elif title:
        want = storyshape.pick_shape(title)["shape"]
        if want != shape and "turned out true" in title.lower() and shape != "LIST":
            f.append(("D16", f"SHAPE {shape} for a '...turned out true' title (LIST)"))
    if not plan.get("PROMISE") or re.fullmatch(r"\s*none\.?\s*", plan.get("PROMISE", ""), re.I):
        f.append(("D18", "no PROMISE (roadmap) plan line"))
    loops = storyshape.plan_items(plan.get("LOOPS", ""))
    if len(loops) < 2:
        f.append(("D18", f"{len(loops)} planned open loops (>= 2)"))
    pays = storyshape.plan_items(plan.get("PAYOFFS", ""))
    need = max(2 if minutes <= 4 else 3, min(14, round(minutes / 3)))
    if len(pays) < need:
        f.append(("D21", f"{len(pays)} planned payoffs (>= {need}: one per 3 min)"))
    named, n_low = 0, max(1, len(low))
    for p in pays:
        head = re.sub(r"\((?:beat|b)\s*\d[^)]*\)|\bbeat\s*\d+\b|^\s*plant\s*[:=-]?", " ", re.split(r"->|→", p)[0], flags=re.I)
        keys = [w for w in storyshape._cw(head) if len(w) >= 4 and w not in ("plant", "payoff")]
        for k in keys:                       # planted early, named again late: first use in the first 60 %, last in the back half
            hits = [mm.start() / n_low for mm in re.finditer(r"\b" + re.escape(k), low)]
            if len(hits) >= 2 and hits[0] <= 0.6 and hits[-1] >= 0.5:
                named += 1
                break
    if pays and named < math.ceil(0.6 * len(pays)):
        f.append(("D21", f"only {named} of {len(pays)} planned plants appear twice in the script"))
    mo = re.search(r"[A-Za-zÀ-ž][A-Za-zÀ-ž'-]+", plan.get("MOTIF", "") or "")
    motif = mo.group(0).lower().strip("'") if mo else ""
    if motif == "the":
        mo2 = re.findall(r"[A-Za-zÀ-ž][A-Za-zÀ-ž'-]+", plan.get("MOTIF", ""))
        motif = mo2[1].lower() if len(mo2) > 1 else motif
    if not motif or motif in ("none", "n/a"):
        f.append(("D22", "no MOTIF plan line"))
    elif low.count(motif.rstrip("s")) < 2:
        f.append(("D22", f"the motif '{motif}' is said {low.count(motif.rstrip('s'))}x (>= 2)"))
    if not plan.get("BOOKEND"):
        f.append(("D21", "no BOOKEND plan line"))
    beats = plan.get("beats") or []
    tagged = [b for b in beats if b["tags"]]
    if not beats or len(tagged) < 0.5 * len(beats) or not any("HOOK_END" in b["tags"] for b in beats):
        f.append(("§25", f"{len(tagged)} of {len(beats)} beats carry TAGS (>= half, HOOK_END on the cold open)"))
    if beats and sum(1 for b in beats if b["evidence"]) < 0.5 * len(beats):
        f.append(("G5", "EVIDENCE public|secret|hypothetical missing on most beats"))
    return f


def check(script: str, outline: str = "", minutes: float = None, shape: str = "", title: str = "") -> dict:
    """{metrics, shape, fail, score, plan, ok} — ok = no gate failure and no plan failure."""
    shape = shape or storyshape.pick_shape(title, outline=outline)["shape"] if (title or outline) else shape
    m = metrics(script, minutes)
    fail, plan = failures(m, shape), plan_failures(outline, script, m["minutes"], title)
    return {"metrics": {k: v for k, v in m.items() if not k.startswith("_")}, "shape": shape, "fail": fail,
            "score": scores(m), "plan": plan, "ok": not fail and not plan}


def guard_failures(script: str, outline: str = "", minutes: float = None, title: str = "", shape: str = "") -> list:
    """For scriptdoctor.guard on a v4 job: the gate + plan failures as (id, reason). A rewrite must not fail more."""
    r = check(script, outline, minutes, shape, title)
    return r["fail"] + r["plan"]


def report(res: dict) -> str:
    """Lines for a doctor prompt (same spirit as scriptdoctor.lint_report)."""
    m = res["metrics"]
    lines = [f"shape {res['shape'] or '?'}; {m['words']} words, ~{m['minutes']} min; mean sentence {m['mean']}, "
             f"longest {m['max']}; short lines {m['short_share']:.0%}; turn openers {m['turn_share']:.0%}; "
             f"questions {m['q']}; numbers per 100 words {m['numbers_per_100']}"
             + (f"; present tense after the cold open {m['present_share']:.0%}" if m["present_share"] is not None else "")]
    lines += [f"FAILS {c}: {w}" for c, w in res["fail"] + res["plan"]] or ["no lint v4 failures"]
    lines += [f"NOTE {c}: {w}" for c, w in res["score"][:10]]
    return "\n".join("- " + x for x in lines)


def _ref_words(key: str):
    d = next(p for p in sorted(REFS.iterdir()) if p.name.startswith(key + "_"))
    w = [x for x in json.loads((d / "ref" / "words.json").read_text()) if x.get("src") != "gapfill"]
    return d.name, " ".join(x["w"] for x in w), (w[-1]["e"] - w[0]["s"]) / 60


def calibrate() -> int:
    """The 15 long references through the gate (shape from the bible's §18 map). Returns the pass count."""
    n = 0
    for key in sorted(REF_SHAPES):
        name, text, mins = _ref_words(key)
        r = check(text, minutes=mins, shape=REF_SHAPES[key])
        n += not r["fail"]
        m = r["metrics"]
        print(f"{name:<20} {REF_SHAPES[key]:<9} {'PASS' if not r['fail'] else 'FAIL'}  pres "
              f"{m['present_share'] if m['present_share'] is not None else '-'}  "
              + "; ".join(w for _, w in r["fail"])[:150])
    print(f"lint v4 gate: {n}/15 references pass (bible target >= 11)")
    return n


def main(argv=None) -> int:
    a = list(sys.argv[1:] if argv is None else argv)
    if not a or a[0] in ("-h", "--help"):
        print(__doc__)
        return 1
    if a[0] == "--refs":
        return 0 if calibrate() >= 11 else 2
    opt = lambda k: a[a.index(k) + 1] if k in a else ""
    p = Path(a[0])
    job = p if p.is_dir() else p.parent
    src = p if p.is_file() else (job / "script.txt")
    outline = Path(opt("--outline")).read_text() if opt("--outline") else (
        (job / "outline.txt").read_text() if (job / "outline.txt").exists() and p.is_dir() else "")
    title = opt("--title") or ((job / "title.txt").read_text().splitlines()[0] if (job / "title.txt").exists() else "")
    words = storyshape.load_words(job) if p.is_dir() else []
    minutes = float(opt("--minutes")) if opt("--minutes") else ((words[-1]["e"] - words[0]["s"]) / 60 if words else None)
    res = check(src.read_text(encoding="utf-8"), outline, minutes, opt("--shape").upper(), title)
    print(report(res))
    return 0 if res["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
