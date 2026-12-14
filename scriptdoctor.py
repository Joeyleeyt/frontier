# -*- coding: utf-8 -*-
"""scriptdoctor.py — the script doctor (SCRIPT CRAFT v3, installed 2026-10-04).

One extra model call after the documentary draft is written and BEFORE the fact-check: it scores the draft on 15
checks (prompts.DOCTOR_CHECKLIST, D1–D15), rewrites it inside the length band without adding a fact, and a
plain-Python guard decides whether the rewrite is kept (no new number or name, no hedge dropped, no relative time
the texts do not give, marker lines unchanged, inside the band, fewer lint failures). One retry with the guard's
reasons; otherwise the draft stays. make_video._doctored() calls doctor(); the fact-check then reads what was kept.
Round 3 (2026-10-04 07:40): the guard also refuses a rewrite that ADDS a risky line (superlative, an outlet's words,
a thought or knowledge in a head, "still today"), a sentence whose words no text holds, or a weekday/weather word no
text gives; the prompt lists the draft's sentences the plan/sources do not support and those built from the plan's
picture notes ("the picture holds on…"), which are guesses for the editor, never sources.

Switches (read at call time):
  SCRIPT_DOCTOR=0            off everywhere (environment or .env)
  "script_doctor": false     off for one channel (styles/<name>.json)
  CLAUDE_DOCTOR_MODEL        the model (default: CLAUDE_SCRIPT_BODY_MODEL)
  DOCTOR_TIMEOUT / DOCTOR_BUDGET / DOCTOR_MAX_WORDS   600 s / 300 s / 3000 spoken words
  FRONTIER_FAST_DOCTOR_WATCH=0  the call is not cut at DOCTOR_TIMEOUT and a stalled call is not asked again (speed 10-24)
  DOCTOR_EFFORT=low…max      A/B: `--effort` / thinking adaptive at that effort (unset: today; speed 10-24)
  DOCTOR_KEEP_LENGTH=0       the band's floor as before: ±12 % of the target (default: also 97 % of the draft,
                             DOCTOR_KEEP_SHARE — the doctor never takes back the minutes; f2_length 10-24)
Off by itself for pasted scripts, cached scripts, channels without the documentary craft, and longer drafts.
Prompt text lives in prompts.py (DOC_DOCTOR, DOCTOR_CHECKLIST); the rules behind it in
~/.frontier-learn/autostyle2/script_craft/RULEBOOK.md (Robin's machine only).

    python scriptdoctor.py lint script.txt          # what a script can count (free)
    python scriptdoctor.py guard draft.txt new.txt [outline.txt]
"""
import hashlib
import json
import os
import re
import statistics
import threading
import time
import unicodedata
from pathlib import Path

import prompts

DOCTOR_CHECKLIST = prompts.DOCTOR_CHECKLIST       # the 15 checks as installed (kept here for the CLI and tests)

MARKER_RE = re.compile(r"^\s*(##\s|\[\[)")
PAUSE_RE = re.compile(r"\[\[\s*hold\b|\[pause\]|<#[\d.]+#>", re.I)
TURN_OPENERS = re.compile(
    r"^(but|then|so|now|and then|yet|still|instead|meanwhile|while|within|that night|the next|by \w+|after|"
    r"that same|the same (?:year|day|night|month)|\w+ (?:days?|weeks?|months?|years?|decades?) (?:later|earlier)|"
    r"(?:days|weeks|months|years|decades) (?:later|earlier)|in \d{4}|in (?:nineteen|twenty|two thousand)|"
    r"it'?s (?:\d{4}|nineteen|twenty|two thousand)|on (?:january|february|march|april|may|june|july|august|"
    r"september|october|november|december)|(?:january|february|march|april|may|june|july|august|september|"
    r"october|november|december) \w+|"
    r"before|at around|on the|in the (spring|summer|autumn|fall|winter|morning|evening|night)|today|"
    r"ale|pak|a pak|a tak|proto|teď|v tu chvíli|mezitím|zatímco|druhý den|o \w+ později|dnes|"
    r"potem|więc|teraz|tymczasem|dziś|aber|dann|also|jetzt|inzwischen|während|heute)\b", re.I)
GAP_RE = re.compile(
    r"\b(doesn't|does not|don't|do not|didn't|did not) (know|realise|realize|suspect|see)\b|\bhas no idea\b|"
    r"\bhave no idea\b|\b(?:faintest|slightest) idea\b|\bunaware\b|"
    r"\b(?:none of them|nobody|no one|no-one)(?: yet| here| on board| in the room)? (?:knows?|realises|realizes|suspects?)\b|"
    r"\b(?:not|never|without) (?:realising|realizing|knowing|suspecting)\b|\bhas no way of knowing\b|"
    r"\bnikdo(?: zatím)? (?:netuší|neví)\b|\bnikt(?: jeszcze)? nie wie\b|\bniemand (?:ahnt|weiß|weiss)\b|\bnetuší\b|\bnemá(?: ani)? tušení\b|\bnetuš\w*\b|\bnie wie\b|\bnie ma pojęcia\b|"
    r"\bahnt nicht\b|\bahnen nicht\b|\bkeine ahnung\b", re.I)
LITTLE_DID_RE = re.compile(r"little did (he|she|they|we|anyone)|netušil\w*,? co (ho|ji|je) čeká", re.I)
# Lines a fact-check most often throws out (the 2026-10-04 A/B: every judge's worst lines were these kinds):
# superlatives and absolutes, words pinned on an outlet, a thought in a head, "still today" claims. Reported to the
# doctor as RISK lines to check, never a lint failure (a documented superlative is fine).
RISK_RE = re.compile(
    r"\b(?:largest|biggest|first|only|worst|best|greatest|most \w+)\b[^.]{0,60}\bever\b|\bin (?:all of )?history\b|"
    r"\bnot (?:one|a single)\b|\bevery (?:paper|newspaper|headline|outlet|network|reporter|station)\b|"
    r"\b(?:Bloomberg|Reuters|the (?:New York |Wall Street |Financial )?(?:Times|Journal|Post)|CNN|BBC|AP|the press|"
    r"headlines?|prosecutors|officials)\b[^.]{0,40}\b(?:calls?|called|says|said|writes|wrote|reads?|describes?|"
    r"described)\b|"
    r"\b(?:knows?|doesn't know|does not know|didn't know|did not know) (?:if|whether)\b|"
    r"\b(?:wonders|wondered|hopes|hoped|thinks|thought|realizes|realises|realized|realised|is sure|was sure)\b|"
    r"\bstill (?:stands|standing|preserved|open|there|hangs|reads)\b|\bto this day\b|\bpreserved\b|"
    r"\bdodnes\b|\bnikdy předtím\b|\bdo dziś\b|\bbis heute\b", re.I)


def _is_year(k) -> bool:
    """A number that reads as a calendar year (1600–2100, whole): it dates a scene, so D10 does not count it."""
    return not isinstance(k, str) and float(k).is_integer() and 1600 <= k <= 2100

BLOCKLIST = [
    "shocking", "horrific", "tragic", "tragically", "devastating", "chilling", "heartbreaking", "terrifying",
    "incredible", "unbelievable", "evil", "monster", "sadly", "gruesome", "unimaginable", "ironically",
    "the irony", "of all places", "fate had other plans", "as luck would have it", "fate intervenes",
    "all hell breaks loose", "never again",
    "šokující", "otřesný", "otřesná", "otřesné", "tragický", "tragická", "tragické", "děsivý", "děsivá", "děsivé",
    "neuvěřitelný", "neuvěřitelná", "neuvěřitelné", "srdcervoucí", "zrůda", "ďábelský", "hrůzný", "hrůzná",
    "nepředstavitelný", "bestiální", "ironií osudu", "ironicky",
    "szokujący", "tragiczny", "przerażający", "niewiarygodny", "potwór", "jak na ironię",
    "schockierend", "tragisch", "erschreckend", "unglaublich", "ironischerweise"]
DEVICE_RE = re.compile(r"here'?s the (contradiction|twist|thing|catch|kicker)|\bthe twist\?|but that's not all|"
                       r"in this video|welcome back|have you ever wondered|this is the story of", re.I)
LABEL_RE = re.compile(r"(?:^|(?<=[.!?…]\s))([A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽ][\w'’-]{1,}(?: [\w'’-]+)?):\s", re.M)
NAME_LABEL_OK = re.compile(r"^(his|her|their) name$|^jmenuje se$|^jeho jméno$", re.I)

EN_NUM = ("two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen "
          "eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety hundred thousand million billion "
          "dozen dozens hundreds thousands millions billions half third fourth fifth sixth seventh eighth ninth "
          "tenth eleventh twelfth thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth nineteenth "
          "twentieth thirtieth").split()
NUM_WORD_RE = re.compile(
    r"\b(" + "|".join(EN_NUM) + r"|dv(?:a|e|ou|ema)|tr(?:i|ech|em|emi)|ctyr(?:i|ech|em|mi)?|(?:pet|sest|sedm|osm|"
    r"devet|deset|deviti|peti|sesti|sedmi|osmi|deseti)|(?:jede|dva|tri|ctr|pat|sest|sedm|osm|devate)nact(?:i)?|"
    r"(?:dvacet|tricet|ctyricet|padesat|sedesat|sedmdesat|osmdesat|devadesat)(?:i)?|sto|sta|ste|"
    r"tisic(?:e|u|i|ich|um)?|milion(?:u|y|ech|em)?|miliard(?:a|y|u|ach)?|dwa|dwie|trzy|cztery|piec|szesc|siedem|"
    r"osiem|dziewiec|dziesiec|dwadziescia|trzydziesci|tysiac\w*|tysiecy|zwei|drei|vier|funf|sechs|sieben|acht|"
    r"neun|zehn|zwolf|zwanzig|dreissig|hundert|tausend|millionen|milliarden?|dutzend)\b", re.I)
DIGIT_RE = re.compile(r"\d(?:[\d,.\u00a0\u202f]*\d)?")
EN_PRESENT = re.compile(r"\b(is|are|has|have|does|do|isn't|aren't|hasn't|haven't|doesn't|don't|can|can't|will|"
                        r"won't)\b", re.I)
EN_PAST = re.compile(r"\b(was|were|had|did|wasn't|weren't|hadn't|didn't|could|couldn't|would)\b", re.I)


def fold(s: str) -> str:
    """Lowercase without diacritics (Czech/Polish/German compare across inflection and spelling)."""
    s = unicodedata.normalize("NFKD", s or "").replace("ł", "l").replace("Ł", "L").replace("ß", "ss")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def spoken(script: str) -> str:
    """The narration as it is heard: marker lines ("## …", "[[…]]") taken out."""
    return "\n".join(ln for ln in (script or "").splitlines() if not MARKER_RE.match(ln))


def sentences(text: str) -> list:
    flat = " ".join(spoken(text).split())
    return [s.strip() for s in re.split(r"(?<=[.!?…])\s+(?=[\"'“„(]?[A-ZÁČĎÉĚÍŇÓŘŠŤÚŮÝŽŁŚŻŹĆŃÄÖÜ0-9])", flat) if s.strip()]


def paragraphs(script: str) -> list:
    return [p.strip() for p in re.split(r"\n\s*\n", spoken(script)) if p.strip()]


def lint(script: str) -> dict:
    """What a script can count on a finished narration (RULEBOOK §10). Free, deterministic, any language
    (present-tense share is estimated for English only)."""
    sp = spoken(script)
    sents = sentences(sp)
    lens = [len(s.split()) for s in sents] or [0]
    words = sum(lens)
    folded = fold(sp)
    nums = sum(1 for k, _ in _number_runs(sp) if not _is_year(k))     # phrases: "eight hundred twenty-eight" = 1
    labels = [m.group(1) for m in LABEL_RE.finditer(sp) if not NAME_LABEL_OK.match(m.group(1).strip())]
    short_runs, run = [], 0
    for s, n in zip(sents, lens):
        run = run + 1 if n <= 5 else 0
        if run == 3:
            short_runs.append(s)
    buts = [bool(re.match(r"^(but|ale|aber|ale przecież)\b", s, re.I)) for s in sents]
    pres, past = len(EN_PRESENT.findall(sp)), len(EN_PAST.findall(sp))
    english = len(re.findall(r"\b(the|and|of|to)\b", sp, re.I)) > words * 0.05
    return {
        "words": words,
        "sentences": len(sents),
        "mean_len": round(statistics.mean(lens), 1),
        "median_len": statistics.median(lens),
        "max_len": max(lens),
        "share_le10": round(sum(1 for n in lens if n <= 10) / max(1, len(sents)), 2),
        "numbers": nums,
        "numbers_per_100": round(nums * 100 / max(1, words), 1),
        "labels": labels,
        "questions": [s for s in sents if s.rstrip("\"'”“)").endswith("?")],
        "exclamations": sum(1 for s in sents if s.rstrip("\"'”“)").endswith("!")),
        "turn_share": round(sum(1 for s in sents if TURN_OPENERS.match(s)) / max(1, len(sents)), 2),
        "but_adjacent": sum(1 for a, b in zip(buts, buts[1:]) if a and b),
        "short_runs": short_runs,
        "gap_lines": [s for s in sents if GAP_RE.search(s)],
        "little_did": len(LITTLE_DID_RE.findall(sp)),
        "blocklist": sorted({w for w in BLOCKLIST if re.search(r"(?<!\w)" + re.escape(fold(w)) + r"(?!\w)", folded)}),
        "devices": [m.group(0) for m in DEVICE_RE.finditer(sp)],
        "pause_markers": len(PAUSE_RE.findall(script or "")),
        "present_share": round(pres / max(1, pres + past), 2) if english and pres + past >= 5 else None,
        "markers": [ln.strip() for ln in (script or "").splitlines() if MARKER_RE.match(ln)],
        "risk_lines": [s for s in sents if RISK_RE.search(s) or GAP_RE.search(s)],
    }


def lint_failures(m: dict) -> list:
    """The lint checks a script fails, as (check id, short reason). The guard compares these lists."""
    out = []
    if m["numbers_per_100"] > 5:
        out.append(("D10", f"{m['numbers_per_100']} numbers per 100 words (≤ 5)"))
    if m["labels"]:
        out.append(("D10", "label notes: " + ", ".join(f'"{x}:"' for x in m["labels"][:4])))
    if m["questions"]:
        out.append(("D4", f"{len(m['questions'])} question(s): \"{m['questions'][0][:60]}\""))
    if m["exclamations"]:
        out.append(("D12", f"{m['exclamations']} exclamation mark(s)"))
    if m["turn_share"] < 0.10:
        out.append(("D5", f"{int(m['turn_share'] * 100)} % of sentences open with a turn or time word (≥ 10 %)"))
    if m["but_adjacent"]:
        out.append(("D5", f"\"But\" twice in a row {m['but_adjacent']}×"))
    if m["short_runs"]:
        out.append(("D12", f"three short lines in a row at \"{m['short_runs'][0][:40]}\""))
    if m["little_did"] or m["blocklist"] or m["devices"]:
        out.append(("D13", "blocklist: " + ", ".join(m["blocklist"] + m["devices"]
                                                    + (["little did…"] if m["little_did"] else []))))
    if not 8.5 <= m["mean_len"] <= 13.5:
        out.append(("D12", f"mean sentence {m['mean_len']} words (9.5–12.5)"))
    if m["max_len"] > 30:
        out.append(("D12", f"a sentence of {m['max_len']} words (≤ 30)"))
    if m["present_share"] is not None and m["present_share"] < 0.6:
        out.append(("D12", f"present tense ~{int(m['present_share'] * 100)} % of auxiliaries (≥ 80 % in the story)"))
    if m["pause_markers"]:
        out.append(("D15", f"{m['pause_markers']} pause/hold marker(s) the voice would read"))
    return out


def band(minutes: float, target_words: int) -> tuple:
    """The doctor's length band in spoken words: ±10 % for a film of 3 minutes or less, ±12 % beyond."""
    tol = 0.10 if minutes <= 3 else 0.12
    return int(target_words * (1 - tol)), int(target_words * (1 + tol))


def keep_band(minutes: float, target_words: int, draft_words: int = 0) -> tuple:
    """The band the doctor is held to (f2_length 10-24, DOCTOR_KEEP_LENGTH, default on): band(), with its floor raised
    to 97 % (DOCTOR_KEEP_SHARE) of the draft — of the target, when the draft is longer. The doctor tightens; it never
    takes back the minutes the parts were written to fill (10-24 fresh runs: its six rewrites came back at 2057–2676
    spoken words for drafts of 2694–2913, 71–95 %; one inside the ±12 % band would have cut a 20-min film by up to
    two minutes). DOCTOR_KEEP_LENGTH=0: the band as before."""
    lo, hi = band(minutes, target_words)
    if os.environ.get("DOCTOR_KEEP_LENGTH", "1").strip().lower() in ("0", "off", "false", "no") or not draft_words:
        return lo, hi
    try:
        share = float(os.environ.get("DOCTOR_KEEP_SHARE", "") or 0.97)
    except ValueError:
        share = 0.97
    floor = int(min(int(draft_words), int(target_words)) * min(1.0, max(0.5, share)))
    return max(lo, min(floor, hi - 1)), hi


def lint_report(m: dict, lo: int = 0, hi: int = 0) -> str:
    """The lint as lines for the doctor's prompt."""
    lines = [f"spoken words: {m['words']}" + (f" (band {lo}–{hi})" if hi else ""),
             f"sentences: {m['sentences']}, mean {m['mean_len']} words, median {m['median_len']}, "
             f"{int(m['share_le10'] * 100)} % of 10 words or fewer, longest {m['max_len']}",
             f"numbers per 100 words: {m['numbers_per_100']} (target ≤ 5)",
             f"sentences opening with a turn or time word: {int(m['turn_share'] * 100)} % (target ≥ 10 %)",
             f"knowledge-gap lines: {len(m['gap_lines'])} (only where the texts record who knew what)"]
    if m["present_share"] is not None:
        lines.append(f"present-tense share of auxiliaries: {int(m['present_share'] * 100)} % (target ≥ 80 % in the story)")
    fails = lint_failures(m)
    lines += [f"FAILS {cid}: {why}" for cid, why in fails] or ["no lint failures"]
    lines += [f'RISK (cut or hedge unless the texts hold it): "{x[:140]}"' for x in m.get("risk_lines", [])[:8]]
    return "\n".join("- " + x for x in lines)


_EN_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                         "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_EN_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if i > 1}
_EN_ORD = {w: i + 3 for i, w in enumerate("third fourth fifth sixth seventh eighth ninth tenth eleventh twelfth "
                                           "thirteenth fourteenth fifteenth sixteenth seventeenth eighteenth "
                                           "nineteenth".split())}
_EN_ORD.update({"twentieth": 20, "thirtieth": 30})
_EN_SCALE = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9, "dozen": 12}


def _digit_value(d: str):
    """'1,200' -> 1200, '1.4' -> 1.4, '1.200.000' -> 1200000, '1,4' -> 1.4 (Czech decimal comma)."""
    d = d.replace("\u00a0", "").replace("\u202f", "")
    if re.fullmatch(r"\d{1,3}([,.]\d{3})+", d):
        return float(re.sub(r"[,.]", "", d))
    return float(d.replace(",", ".")) if re.fullmatch(r"\d+([.,]\d+)?", d) else None


def _en_run_value(run: list):
    """The value of an English number phrase ('nineteen seventy-nine' -> 1979, 'one point four million' ->
    1400000, 'two thousand one' -> 2001); digit tokens may stand inside a run ('1.4 million')."""
    total, cur, dec, in_dec = 0.0, 0.0, "", False
    for w in run:
        v = _digit_value(w) if w[0].isdigit() else None
        if w == "point":
            in_dec = True
        elif in_dec and w in _EN_UNITS and _EN_UNITS[w] < 10:
            dec += str(_EN_UNITS[w])
        elif w in _EN_SCALE:
            base = (cur or 1) + (float("0." + dec) if dec else 0)
            dec, in_dec = "", False
            if _EN_SCALE[w] == 100:
                cur = base * 100
            else:
                total, cur = total + base * _EN_SCALE[w], 0.0
        else:
            v = v if v is not None else _EN_UNITS.get(w, _EN_TENS.get(w, _EN_ORD.get(w)))
            if v is None:
                continue
            if cur and v >= 10 and 10 <= cur % 100 and cur < 100:      # year form: nineteen | seventy
                cur = cur * 100 + v
            else:
                cur += v
    return total + cur + (float("0." + dec) if dec else 0)


def _number_runs(text: str) -> list:
    """Every number phrase in a text as (key, before): key = its value for English words and digits ('nineteen
    seventy-nine' = 1979, '1.4 million' = 1400000) or the folded phrase in other languages; before = the two folded
    words in front of it (where a hedge such as 'around' sits). A phrase counts once: 'eight hundred twenty-eight'
    is one number, not four."""
    text = re.sub(r"(?<=\d)[\u00a0\u202f](?=\d{3})", "", spoken(text))       # 1\u00a0200 is one number
    toks = re.findall(r"\d(?:[\d,.\u00a0\u202f]*\d)?|[^\W\d_]+|[^\w\s]", fold(text).replace("-", " "))
    out, run, start = [], [], 0
    en_words = set(_EN_UNITS) | set(_EN_TENS) | set(_EN_ORD) | set(_EN_SCALE) | {"point", "and"}

    def flush():
        core = [w for w in run if w not in ("and", "point", "one")]
        if run and (core or any(t[0].isdigit() for t in run)):
            while run and run[-1] in ("and", "point"):
                run.pop()
            before = " ".join(w for w in toks[max(0, start - 2):start] if w[0].isalnum())
            if all(t[0].isdigit() or t in en_words for t in run):
                out.append((round(_en_run_value(run), 3), before))
            else:
                out.append((" ".join(run), before))
        run.clear()
    for i, t in enumerate(toks):
        if not (t[0].isalnum()):                                  # punctuation ends a number phrase
            flush()
        elif t[0].isdigit() or t in en_words or NUM_WORD_RE.fullmatch(t):
            if t[0].isdigit() and run and run[-1][0].isdigit():
                flush()                                           # "1942 3" are two numbers
            if t == "and" and not run:
                continue
            if not run:
                start = i
            run.append(t)
        else:
            flush()
    flush()
    return out


def number_values(text: str) -> tuple:
    """(values, phrases): every number in a text — English phrases and digits as values, phrases in other
    languages (not parsed) as folded strings. The guard compares these, not single words, so 'nine' in
    'nineteen seventy-nine' cannot hide an added 'nine million'."""
    runs = _number_runs(text)
    return ({k for k, _ in runs if not isinstance(k, str)}, {k for k, _ in runs if isinstance(k, str)})


HEDGE_RE = re.compile(r"(?:^|\s)(around|roughly|about|nearly|almost|approximately|some|over|more than|at least|up to|"
                      r"an estimated|close to|under|fewer than|less than|kolem|asi|zhruba|priblizne|temer|skoro|"
                      r"vice nez|pres|okolo|okolo|prawie|ponad|blisko|etwa|rund|fast|knapp|uber|mehr als)$")


def _fmt(k) -> str:
    """A number for a human or a model to read: 20000000000.0 -> '20,000,000,000', 1.4 -> '1.4'."""
    if isinstance(k, str):
        return k
    if float(k).is_integer():
        return str(int(k)) if 1000 <= k <= 2100 else f"{int(k):,}"     # a year reads as a year
    return f"{k:g}"


def hedged_dropped(draft: str, new: str) -> list:
    """Numbers the draft hedged ('roughly twenty billion') that the rewrite states flat ('twenty billion')."""
    hedged = {k for k, before in _number_runs(draft) if HEDGE_RE.search(before)}
    flat = {k for k, before in _number_runs(new) if not HEDGE_RE.search(before)}
    still = {k for k, before in _number_runs(new) if HEDGE_RE.search(before)}
    return sorted(_fmt(k) for k in (hedged & flat) - still)


REL_TIME_RE = re.compile(
    r"\b(?:that|the) same (?:year|month|week|day|night|morning|evening|spring|summer|autumn|winter)\b|"
    r"\b(?:a|one|two|three|four|five|six|seven|eight|nine|ten|\d+) (?:days?|weeks?|months?|years?|decades?) "
    r"(?:later|earlier|before|after)\b|\bthe (?:next|following) (?:day|morning|week|month|year)\b|"
    r"\bthe (?:day|week|year) (?:before|after)\b|\b(?:tehoz|stejneho) (?:roku|dne|mesice)\b|"
    r"\bo (?:rok|den|tyden|mesic) (?:pozdeji|drive)\b|\bw tym samym roku\b|\bim selben jahr\b", re.I)


def relative_times_added(draft: str, new: str, refs: str = "") -> list:
    """Relative times the rewrite wrote that neither the draft nor the plan holds ('that same year' in place of a
    date): each one is a computed fact, and the first doctor test got one wrong."""
    known = {m.group(0) for m in REL_TIME_RE.finditer(fold(spoken((draft or "") + "\n" + (refs or ""))))}
    return sorted({m.group(0) for m in REL_TIME_RE.finditer(fold(spoken(new)))} - known)


# ── honesty (2026-10-04 round 3): the doctor never adds a vivid detail or a risky line ──────────────────────────
# Round 1's worst lines were ADDED by the doctor itself ("the largest private round any AI startup has ever raised",
# "Nadella doesn't know if…", "its nursery preserved as it was", "Millions watching do not know…"), and the invented
# set dressing ("boxes by the door", "a man in white steps forward") came from picture notes in the plan. The guard
# now refuses a rewrite that adds a RISK line the draft did not have, or a sentence whose content words no text holds.
CONTENT_STOP = set("""
about above across after again against almost along already also although always among another anyone anything
around away back became because become becomes been before began begin begins behind being below beside besides
between beyond both brings brought came cannot comes could does doing done down during each either else enough even
ever every everyone everything except from further gets give given gives goes going gone have having here hers
herself himself into itself just keep keeps kept know knows knew known last later least less like made make makes
many might more most much must near never next none nothing once only onto other others ours over own past perhaps
quite rather really said same says seem seems shall should since some someone something soon still such take takes
taken than that their theirs them themselves then there these they thing things this those though through thus till
together took toward towards under until upon very want wants were what whatever when where whether which while who
whom whose will with within without would year years yet your first second third fourth fifth time times week weeks
month months today tonight whole ones
""".split())


def _content_words(s: str) -> list:
    return [w for w in (fold(t).strip("'’-") for t in re.findall(r"[^\W\d_][\w'’-]*", s))
            if len(w) >= 4 and w not in CONTENT_STOP and w not in EN_NUM]


def _word_pool(text: str) -> set:
    return {fold(t).strip("'’-") for t in re.findall(r"[^\W\d_][\w'’-]*", spoken(text or ""))}


def _word_known(w: str, pool: set) -> bool:
    """Known when a pool word shares its first five letters (door ~ doors, build ~ building, Praha ~ Praze)."""
    if w in pool:
        return True
    p = w[:max(4, min(5, len(w) - 1))]
    return any(r.startswith(p) for r in pool if len(r) >= 4)


def unsupported_sentences(text: str, pool: set, min_new: int = 2, share: float = 0.5) -> list:
    """[(sentence, [new words])]: sentences of `text` at least half of whose content words (and at least two) no
    pool text holds — the shape of invented texture ("Boxes by the door.", "A man in white steps forward.")."""
    out = []
    for s in sentences(text):
        c = _content_words(s)
        new = [w for w in c if not _word_known(w, pool)]
        if len(new) >= min_new and len(new) >= share * max(1, len(c)):
            out.append((s, new))
    return out


def texture_added(draft: str, new: str, refs: str = "") -> list:
    """Sentences the rewrite added whose words neither the draft nor the plan/sources hold."""
    return unsupported_sentences(new, _word_pool(draft) | _word_pool(refs))


TEXTURE_RE = re.compile(r"\b(?:monday|tuesday|wednesday|thursday|friday|saturday|sunday|rain(?:s|ing|y)?|snow(?:s|ing)?|"
                        r"fog(?:gy)?|drizzle|storm(?:y)?|thunder|overcast|sunset|sunrise|dusk|dawn|moonlight|"
                        r"pondělí|úterý|středa|čtvrtek|pátek|sobota|neděle|déšť|prší|sníh|mlha|soumrak|svítání)\b", re.I)


def texture_words_unsourced(text: str, refs: str = "") -> list:
    """Weekdays and weather in `text` that the reference texts never mention — the commonest invented texture."""
    known = {fold(m.group(0)) for m in TEXTURE_RE.finditer(spoken(refs or ""))}
    return sorted({fold(m.group(0)) for m in TEXTURE_RE.finditer(spoken(text or ""))} - known)


def risk_added(draft: str, new: str) -> list:
    """[(sentence, phrase)]: RISK or knowledge-gap phrases in the rewrite that the draft does not contain — a
    superlative, an outlet's or official's words, a thought or knowledge put in a head, a "still today" claim."""
    d = fold(spoken(draft))
    out = []
    for s in sentences(new):
        for m in list(RISK_RE.finditer(s)) + list(GAP_RE.finditer(s)) + list(LITTLE_DID_RE.finditer(s)):
            if fold(m.group(0)) not in d:
                out.append((s, m.group(0)))
    return out


def facts(text: str) -> tuple:
    """(values, phrases, names): the fact tokens of a text. Numbers as values (English phrases and digits) or as
    folded phrases (other languages); names = capitalised words that are not the first word of a sentence."""
    values, phrases = number_values(text)
    names = set()
    for s in sentences(spoken(text)):
        for tok in re.findall(r"[\w'’-]+", s)[1:]:
            if (tok[:1].isupper() and len(tok) > 1) or (tok.isupper() and tok.isalpha() and len(tok) >= 2):
                names.add(fold(tok.strip("'’-")))
    return values, phrases, names


def _known(tok: str, pool: set) -> bool:
    """A name counts as known when a pool word shares its stem (Czech/Polish inflection: Praha ~ Praze)."""
    if tok in pool:
        return True
    for r in pool:
        k = max(3, min(len(tok), len(r)) - 2)
        if len(tok) >= k and len(r) >= k and tok[:k] == r[:k]:
            return True
    return False


def guard(draft: str, new: str, refs: str = "", lo: int = 0, hi: int = 0, name_slack: int = 0,
          lang: str = "", v4: tuple = None) -> dict:
    """Is the doctored script safe to keep? It must add no number and no name (beyond name_slack) absent from the
    draft + plan + sources, keep every marker line in order, land inside the length band (or closer to it than the
    draft), and fail FEWER lint checks than the draft (none, if the draft failed none), with none of the hard ones
    getting worse, no hedge dropped from a figure and no relative time ("that same year") the texts do not give.
    lang: the channel's language. German capitalises every noun, so there only acronyms (FBI, KGB) count as names
    and the fact-check after the doctor is the net for new names."""
    reasons = []
    refs = re.sub(r"(?im)^[\s*#>_\-]*beat\s+\d+\s*", "", refs or "")          # "Beat 3." is not a fact
    refs = re.sub(r"\(\s*\d{1,2}:\d{2}\s*[–-]\s*\d{1,2}:\d{2}\s*\)", "", refs)       # nor "(2:00–3:00)"
    pool_text = (draft or "") + "\n" + refs
    v_old, p_old, names_old = facts(pool_text)
    pool_words = {fold(w) for w in re.findall(r"[\w'’-]+", spoken(pool_text))}
    v_new, p_new, names_new = facts(new)
    added_nums = sorted([_fmt(v) for v in v_new - v_old] + [p for p in p_new - p_old if not _known(p, p_old)])
    added_names = sorted(x for x in names_new if not _known(x, names_old | pool_words))
    if fold(lang).split("(")[0].strip() in ("german", "deutsch", "de", "nemcina", "nemecky"):
        caps = {fold(w) for w in re.findall(r"\b[A-ZÄÖÜ]{2,}\b", spoken(new))}
        added_names = [x for x in added_names if x in caps]
    if added_nums:
        reasons.append("added numbers: " + ", ".join(added_nums[:8]))
    if len(added_names) > name_slack:
        reasons.append("added names: " + ", ".join(added_names[:8]))
    unhedged = hedged_dropped(draft, new)
    if unhedged:
        reasons.append("a hedge was dropped (the draft said 'around'/'roughly'): " + ", ".join(unhedged[:6]))
    rel = relative_times_added(draft, new, refs)
    if rel:
        reasons.append("a relative time no text gives (keep the date): " + ", ".join(f'"{x}"' for x in rel[:6]))
    risky = risk_added(draft, new)
    if risky:
        reasons.append("added a risky line the draft did not have (a superlative or absolute, words pinned on an "
                       "outlet or official, a thought or knowledge put in a head, a 'still today' claim) — take it "
                       "out: " + "; ".join(f'"{p}" in "{s[:90]}"' for s, p in risky[:4]))
    texture = texture_added(draft, new, refs)
    tex_words = texture_words_unsourced(new, (draft or "") + "\n" + (refs or ""))
    if tex_words:
        reasons.append("added a weekday or the weather that no text gives — take it out: " + ", ".join(tex_words[:6]))
    if texture:
        reasons.append("added a sentence whose words no text holds (an invented detail) — take it out: "
                       + "; ".join(f'"{s[:90]}" (new: {", ".join(n[:4])})' for s, n in texture[:4]))
    m_old, m_new = lint(draft), lint(new)
    if m_new["markers"] != m_old["markers"]:
        reasons.append(f"marker lines changed ({len(m_old['markers'])} -> {len(m_new['markers'])})")
    w_old, w_new = m_old["words"], m_new["words"]
    if hi and not lo <= w_new <= hi:
        mid = (lo + hi) / 2
        if lo <= w_old <= hi or abs(w_new - mid) >= abs(w_old - mid):
            reasons.append(f"{w_new} spoken words, outside the band {lo}–{hi} (draft {w_old})")
    f_old, f_new = lint_failures(m_old), lint_failures(m_new)
    if v4:                                   # engine v6 story: a v4 draft is judged by lint v4, never pulled back to v3
        import lint4
        f_old, f_new = (lint4.guard_failures(draft, v4[0], v4[1], v4[2]), lint4.guard_failures(new, v4[0], v4[1], v4[2]))
    if len(f_new) > len(f_old) or (f_old and len(f_new) >= len(f_old)):     # a rewrite must earn its risk
        reasons.append(f"lint failures {len(f_old)} -> {len(f_new)} (must fall): " + "; ".join(w for _, w in f_new[:5]))
    for key in ("questions", "labels", "blocklist", "devices"):
        if len(m_new[key]) > len(m_old[key]):
            reasons.append(f"more {key} than the draft")
    if m_new["little_did"] > m_old["little_did"] or m_new["pause_markers"] > m_old["pause_markers"]:
        reasons.append("a banned phrase or a pause marker was added")
    if m_new["numbers_per_100"] > max(5.0, m_old["numbers_per_100"] + 0.5):
        reasons.append(f"numbers per 100 words rose to {m_new['numbers_per_100']}")
    return {"ok": not reasons, "reasons": reasons, "added_numbers": added_nums, "added_names": added_names,
            "hedges_dropped": unhedged, "relative_times": rel, "risk_added": [p for _, p in risky],
            "texture_added": [s for s, _ in texture] + tex_words,
            "words": [w_old, w_new], "lint_failures": [len(f_old), len(f_new)],
            "lint_old": {k: v for k, v in m_old.items() if k != "markers"},
            "lint_new": {k: v for k, v in m_new.items() if k != "markers"}}


HEDGE_SPAN_RE = re.compile(
    r"(?i)\b(around|roughly|about|nearly|almost|approximately|more than|at least|up to|an estimated|close to|"
    r"fewer than|less than|some|over|kolem|asi|zhruba|přibližně|téměř|skoro|více než|přes|okolo|około|prawie|"
    r"ponad|blisko|etwa|rund|fast|knapp|über|mehr als)\s+([^.,;:!?\n]{1,60}?)(?=[.,;:!?\n]|$)")


def hedged_phrases(script: str) -> list:
    """The draft's hedged figures as written ('around one point four million dollars'), for the doctor to keep."""
    out = []
    for m in HEDGE_SPAN_RE.finditer(spoken(script)):
        rest = m.group(2).split()
        en = set(_EN_UNITS) | set(_EN_TENS) | set(_EN_ORD) | set(_EN_SCALE)
        numlike = lambda w: w[:1].isdigit() or fold(w).strip("-") in en or bool(NUM_WORD_RE.fullmatch(fold(w)))
        if any(numlike(w) for w in rest[:2]):                         # the hedge sits right before its number
            out.append(" ".join([m.group(1)] + rest[:6]))
    return list(dict.fromkeys(out))


CALENDAR = set("monday tuesday wednesday thursday friday saturday sunday january february march april may june july "
               "august september october november december".split())
PICTURE_NOTE_RE = re.compile(r"\b(?:the picture|picture holds|camera|on screen|on-screen|we see|shot of|the frame|"
                             r"holds on|close-up|close on|cut to|b-roll)\b", re.I)


def honesty_lines(script: str, outline: str = "", sources: str = "") -> list:
    """Draft sentences for the doctor's truth sweep: those whose words neither the plan nor the sources hold, and
    those built from the plan's picture notes ("The picture holds on the empty office, boxes by the door") — a
    picture note is the plan writer's guess for the editor, never a source."""
    out = []
    refs_pool = _word_pool((outline or "") + "\n" + (sources or ""))
    for s, new in unsupported_sentences(script, refs_pool):
        out.append(f'NOT IN THE PLAN OR SOURCES: "{s[:140]}" — cut it if it is description; keep it only if it is '
                   f'a checkable fact (a name, date, number or event) the fact-checker will verify')
    o_sents = sentences(outline or "")
    pic = [x for x in o_sents if PICTURE_NOTE_RE.search(x)]
    plain_refs = "\n".join(x for x in o_sents if not PICTURE_NOTE_RE.search(x)) + "\n" + (sources or "")
    for w in texture_words_unsourced(script, plain_refs):
        out.append(f'"{w}" — a weekday or the weather that no source gives (a plan picture note is not a source): '
                   f'cut it')
    if pic:
        rest_pool = _word_pool(plain_refs)
        pic_only = {w for x in pic for w in _content_words(x) if not _word_known(w, rest_pool)}
        for s in sentences(script):
            c = _content_words(s)
            hit = [w for w in c if w in pic_only]
            names = [t for t in re.findall(r"[\w'’-]+", s)[1:] if t[:1].isupper() and fold(t) not in CALENDAR]
            # description, not a fact: mostly picture-note words, no figure, at most one name
            if (len(hit) >= 2 and len(hit) >= 0.6 * len(c) and len(names) <= 1
                    and not DIGIT_RE.search(s) and not NUM_WORD_RE.search(fold(s))):
                out.append(f'FROM A PICTURE NOTE OF THE PLAN, NOT A SOURCE: "{s[:140]}" ({", ".join(hit[:4])}) — '
                           f'cut the description, keep only what a real photo, film or document shows')
    return list(dict.fromkeys(out))[:10]


def doctor_prompt(title: str, minutes: float, target_words: int, script: str, outline: str = "",
                  sources: str = "", checklist: str = "", template: str = "", v4: bool = False,
                  lo_hi: tuple = None) -> str:
    """DOC_DOCTOR filled in. make_video wraps it in _lang_prompt(…, style) like every other script call. lo_hi: the
    band the guard holds the rewrite to (keep_band), so the prompt names the same numbers; band() when not given."""
    lo, hi = lo_hi or band(minutes, target_words)
    length = f"{minutes:g} minute" + ("" if minutes == 1 else "s")
    template = template or prompts.DOC_DOCTOR
    checklist = checklist or prompts.DOCTOR_CHECKLIST
    return (template.replace("[INSERT TITLE HERE]", title or "")
            .replace("[INSERT TARGET LENGTH]", length)
            .replace("[INSERT WORD BAND HERE]", f"{lo}–{hi}")
            .replace("[INSERT CHECKLIST HERE]", checklist)
            .replace("[INSERT LINT HERE]", (_lint4_report(script, outline, minutes, title) if v4
                                            else lint_report(lint(script), lo, hi)) + "".join(
                f'\n- hedged figure, keep the hedge in every version: "{h}"' for h in hedged_phrases(script))
                + "".join(f"\n- {x}" for x in honesty_lines(script, outline, sources)))
            .replace("[INSERT OUTLINE HERE]", (outline or "(none)")[:12000])
            .replace("[INSERT SOURCES HERE]", (sources or "(none)")[:20000])
            .replace("[INSERT SCRIPT HERE]", script))


def _is_v4(outline: str) -> bool:
    """engine v6 story: an outline written with DOC_CRAFT v4 carries a SHAPE line (storyshape.parse_plan)."""
    try:
        import storyshape
        return bool(storyshape.parse_plan(outline or "").get("SHAPE"))
    except Exception:                                            # noqa: BLE001 - v3 as before
        return False


def _lint4_report(script: str, outline: str, minutes: float, title: str) -> str:
    import lint4
    return lint4.report(lint4.check(script, outline, minutes, title=title))


def retry_prompt(first_prompt: str, rejected_script: str, reasons: list) -> str:
    """The one retry after the guard rejects a rewrite: the same brief, the rejected rewrite and the machine's
    reasons; the doctor fixes exactly those points and changes nothing else."""
    return (first_prompt + "\n\nYOUR FIRST REWRITE (below) WAS REJECTED BY THE MACHINE CHECK FOR:\n"
            + "\n".join(f"- {r}" for r in reasons)
            + "\nFix exactly these points in it — put back the dates, hedges, names and numbers the texts give, remove "
              "what they do not — and change nothing else. Answer in the same shape (SCORES of the DRAFT, PLAN, "
              "SCRIPT, AFTER, END).\n\nYOUR REJECTED REWRITE:\n" + (rejected_script or ""))


def parse_doctor(text: str) -> dict:
    """The doctor's answer, read tolerantly (a model may drop a delimiter or wrap the script in a fence):
    {"scores": {"D1": 2, …}, "notes": {"D2": "…"}, "na": ["D6"], "total": int|None, "after": {…},
    "after_total": int|None, "plan": str, "script": str|None}. "scores" grade the draft, "after" is the doctor's own
    grade of its rewrite; an "n/a" check (its facts are missing) counts as 2 and is listed in "na"."""
    t = (text or "").replace("\r\n", "\n")
    parts = {}
    marks = list(re.finditer(r"(?im)^\s*={2,}\s*(SCORES|PLAN|SCRIPT|AFTER|END)\s*={2,}\s*$", t))
    for i, mk in enumerate(marks):
        end = marks[i + 1].start() if i + 1 < len(marks) else len(t)
        parts.setdefault(mk.group(1).upper(), t[mk.end():end].strip())
    scores, notes = {}, {}
    na = []
    for ln in (parts.get("SCORES") or "").splitlines():
        mm = re.match(r"^\s*\**\s*(D\d{1,2})\b\**\s*[:\-–]?\s*([0-2]|n/?a)\b\s*\|?\s*(.*)$", ln, re.I)
        if mm:
            cid, val = mm.group(1).upper(), mm.group(2).lower()
            scores[cid] = 2 if val.startswith("n") else int(val)      # n/a = the facts are missing: left alone
            if val.startswith("n"):
                na.append(cid)
            if mm.group(3).strip():
                notes[cid] = mm.group(3).strip()
    script = parts.get("SCRIPT")
    if script:
        script = re.sub(r"^```[\w-]*\n|\n```$", "", script.strip()).strip()
    after = {k.upper(): (2 if v.lower().startswith("n") else int(v))
             for k, v in re.findall(r"\b(D\d{1,2})\s*[:=]?\s*([0-2]|n/?a)\b", parts.get("AFTER") or "", re.I)}
    return {"scores": scores, "notes": notes, "na": na, "total": sum(scores.values()) if len(scores) >= 10 else None,
            "after": after, "after_total": sum(after.values()) if len(after) >= 10 else None,
            "plan": parts.get("PLAN", ""), "script": script or None}


# ──────────────────────────────────────────────────────────────────────────
# 4) The pass itself, called by make_video._doctored() right after the draft
# ──────────────────────────────────────────────────────────────────────────

DOCTOR_TIMEOUT = int(os.environ.get("DOCTOR_TIMEOUT", "600"))      # seconds the doctor may take; then the draft stays
DOCTOR_BUDGET = int(os.environ.get("DOCTOR_BUDGET", "300"))        # API providers' retry budget per call
DOCTOR_MAX_WORDS = int(os.environ.get("DOCTOR_MAX_WORDS", "3000"))  # longer drafts are not doctored (yet)
SIGNOFF_RE = re.compile(r"subscribe|thanks for watching|see you|next time|in the comments|watch next|odebírej|"
                        r"odběr|subskryb|abonnier", re.I)
_LOGGED_OFF = set()


def _q(name: str, job, default):
    """One knob of this video's quality level (quality.py: 9-10 = more doctor tries, a second pass, a judged cold
    open); the default is today's behaviour, also when the dial is not there."""
    try:
        import quality
        return quality.knob(name, job, default)
    except Exception:                                            # noqa: BLE001 - level 7 = today's behaviour
        return default


def max_words(job) -> int:
    """The longest draft the doctor rewrites: DOCTOR_MAX_WORDS when it is set by hand, else the quality level's."""
    if os.environ.get("DOCTOR_MAX_WORDS"):
        return DOCTOR_MAX_WORDS
    return max(DOCTOR_MAX_WORDS, int(_q("doctor_max_words", job, DOCTOR_MAX_WORDS) or DOCTOR_MAX_WORDS))


def _off_reason(engine, style: str, job: Path, script: str) -> str:
    """Why the doctor does not run on this script ("" = it runs)."""
    if os.environ.get("SCRIPT_DOCTOR", "1").strip().lower() in ("0", "off", "false", "no"):
        return "SCRIPT_DOCTOR=0"
    info = (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}
    if info.get("script_doctor") is False:
        return f'"script_doctor": false in styles/{style}.json'
    if (job / "script.pasted").exists():
        return "a pasted script is the creator's own words"
    _o, craft_s = engine._script_craft(style)
    if not getattr(prompts, "DOC_CRAFT_SCRIPT", "") or prompts.DOC_CRAFT_SCRIPT not in craft_s:
        return "this channel does not use the documentary craft"
    n = len(spoken(script).split())
    if n > max_words(job):
        return f"{n} words is over DOCTOR_MAX_WORDS ({max_words(job)})"
    return ""


def enabled(engine, style: str, job: Path, script: str) -> bool:
    why = _off_reason(engine, style, job, script)
    if why and why not in _LOGGED_OFF:
        _LOGGED_OFF.add(why)
        engine.log(f"script doctor: off — {why}")
    return not why


def _restore_signoff(draft: str, new: str) -> str:
    """The draft's short sign-off paragraph, if the rewrite lost it."""
    paras = [p.strip() for p in re.split(r"\n\s*\n", (draft or "").strip()) if p.strip()]
    if not paras:
        return new
    last = paras[-1]
    if len(last.split()) <= 30 and SIGNOFF_RE.search(last) and fold(last)[:40] not in fold(new):
        return new.rstrip() + "\n\n" + last
    return new


def _watch_on(engine) -> bool:
    """speed 10-24, FRONTIER_FAST_DOCTOR_WATCH (default on; a strict fix): the doctor's call ends AT DOCTOR_TIMEOUT
    (before, the call ran on to CC_TIMEOUT in a thread nobody waited for, holding a place at the Claude door and spending
    the plan), and a call that stopped answering (the engine's watch: "stalled") is asked once more inside the same
    DOCTOR_TIMEOUT. =0: as before."""
    sp = getattr(engine, "_speed_on", None)
    if callable(sp):
        return bool(sp("DOCTOR_WATCH")) and callable(getattr(engine, "claude_deadline", None))
    return False


def _effort(engine):
    """DOCTOR_EFFORT=low|medium|high|xhigh|max (A/B lever, OFF unless set): how hard the doctor's model thinks —
    `--effort` on Claude Code, thinking adaptive at that effort on the Anthropic API (which takes no thinking budget on
    Sonnet 5: `budget_tokens` is a 400 there; the API route otherwise runs the doctor with thinking off). Unset: today.
    Mac mini A/B 10-23: low / medium put every rewrite under the length band — not a default before a gt.json eval."""
    import contextlib
    lv = (os.environ.get("DOCTOR_EFFORT") or "").strip().lower()
    if lv not in ("low", "medium", "high", "xhigh", "max"):
        return contextlib.nullcontext()
    stack = contextlib.ExitStack()
    for hook, arg in (("claude_cli_args", None), ("claude_effort", lv)):
        fn = getattr(engine, hook, None)
        if not callable(fn):
            continue
        try:
            if arg is None:
                cur = engine.current_cli_args() if callable(getattr(engine, "current_cli_args", None)) else []
                stack.enter_context(fn(list(cur) + ["--effort", lv]))
            else:
                stack.enter_context(fn(arg))
        except Exception:                                       # noqa: BLE001 - the call as today then
            pass
    return stack


def _ask(engine, model: str, prompt: str) -> str:
    """One doctor call. Never the paid fallback: _claude_try talks to the configured provider only (claude() would
    switch a failed claudecode call to the Anthropic API). Bounded by DOCTOR_TIMEOUT without touching the engine's
    CC_TIMEOUT, which other jobs in the same process share (speed 10-24, _watch_on: the call itself ends then too, and a
    stalled one is asked once more inside it)."""
    if getattr(engine, "_HANDOFF_DIR", ""):
        return engine.claude(prompt, model, max_tokens=16000, provider=engine.SCRIPT_PROVIDER)
    box = {}
    watch = _watch_on(engine)
    # watched: one deadline for both tries; a wait for a place at the Claude door moves it on (review 10-24: beside the
    # fact-check the doctor may queue behind a part, and that wait is not the call's time — at most DOCTOR_TIMEOUT more)
    dl = engine.claude_deadline(DOCTOR_TIMEOUT) if watch else None

    def once():
        return engine._claude_try(engine.SCRIPT_PROVIDER, model, prompt, 16000, DOCTOR_BUDGET)

    def run():
        try:
            with _effort(engine):
                if not watch:
                    box["out"] = once()
                    return
                for k in range(2):
                    with dl:
                        try:
                            box["out"] = once()
                            return
                        except engine._ClaudeError as e:
                            left = dl.until - time.time()
                            if k or "stalled" not in str(e) or "caller" in str(e) or left < 90:
                                raise
                            engine.log(f"script doctor: the call stopped answering ({str(e)[:120]}) — asking once "
                                       f"more ({left:.0f} s of DOCTOR_TIMEOUT left)")
        except BaseException as e:                              # noqa: BLE001 - reported below
            box["err"] = e
    t = threading.Thread(target=run, daemon=True, name="script-doctor")
    t.start()
    if dl is None:
        t.join(DOCTOR_TIMEOUT)
    else:                                                       # the call itself ends at its deadline (+15 s to report)
        while t.is_alive() and time.time() < dl.until + 15:
            t.join(max(0.05, min(1.0, dl.until + 15 - time.time())))
    if t.is_alive():
        raise engine._ClaudeError(f"no answer within DOCTOR_TIMEOUT ({DOCTOR_TIMEOUT}s)")
    if "err" in box:
        raise engine._ClaudeError(f"{type(box['err']).__name__}: {str(box['err'])[:160]}")
    return box.get("out") or ""


def _sha16(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8")).hexdigest()[:16]


CUT_RETRY = ("\n\nYOUR LAST ANSWER WAS CUT before its === SCRIPT === block. Keep the SCORES to one line each and the PLAN to "
             "at most 8 short lines, then the WHOLE script, then AFTER and END.")


def length_hint(words: list, lo: int, hi: int) -> str:
    """Quality 9-10: the retry names the length gap in words (the Concorde rewrite came back 400 words short twice)."""
    try:
        w_old, w_new = int(words[0]), int(words[1])
    except (TypeError, ValueError, IndexError):
        return ""
    if lo <= w_new <= hi:
        return ""
    if w_new < lo:
        need = lo - w_new + max(20, (hi - lo) // 4)
        return (f"\nLENGTH: your rewrite has {w_new} spoken words; the band is {lo}–{hi}. Put back about {need} words: "
                f"restore the draft's own sentences and details you cut (the scenes, the named people, the dated "
                f"steps) — from the draft only, never a new fact. Count before you answer.")
    need = w_new - hi + max(20, (hi - lo) // 4)
    return (f"\nLENGTH: your rewrite has {w_new} spoken words; the band is {lo}–{hi}. Cut about {need} words: "
            f"summary lines and repeats first, never a fact the story needs. Count before you answer.")


def split_hint(script: str, n: int = 6) -> str:
    """Quality 9-10: the rewrite's longest sentences quoted (10-23 live: four tries never found 'a sentence of 46
    words' and a mean of 14 words on their own)."""
    m = lint(script or "")
    if m["max_len"] <= 30 and m["mean_len"] <= 13.5:
        return ""
    longs = sorted((x for x in sentences(spoken(script or "")) if len(x.split()) > 20), key=lambda x: -len(x.split()))
    if not longs:
        return ""
    return ("\nSPLIT THESE SENTENCES of your rewrite, each into two or three spoken ones (the same words and facts, "
            "nothing new):\n" + "\n".join(f'- «{x}»' for x in longs[:n]))


def doctor(engine, job: Path, script: str, outline: str, style: str, title: str, minutes: float,
           target_words: int, _round: int = 1, _draft_words: int = 0) -> tuple:
    """(script, kept): one doctor call, the guard, one retry with the guard's reasons, else the draft unchanged.
    Writes script.before-doctor.txt and doctor.json into the job. Quality 9-10 (quality.py): up to doctor_attempts
    tries (the retry names the length gap), a second pass on a kept rewrite (doctor_rounds, doctor.round2.json) and
    hook_candidates cold opens judged blind against the draft's own (hook.json)."""
    t0 = time.time()
    attempts = max(2, int(_q("doctor_attempts", job, 2) or 2))
    model = os.environ.get("CLAUDE_DOCTOR_MODEL", engine.SCRIPT_BODY_MODEL)
    draft_words = int(_draft_words or 0) or len(spoken(script).split())   # round 2 and the hook: the PARTS' draft,
    lo, hi = keep_band(minutes, target_words, draft_words)                   # or each round takes back 3 % more
    sources = engine._sources_block(job, title)
    checklist = getattr(prompts, "DOCTOR_CHECKLIST", DOCTOR_CHECKLIST)
    template = getattr(prompts, "DOC_DOCTOR", "")
    v4 = _is_v4(outline)                     # engine v6 story: the v4 checklist + lint v4 + guard (HOOKS/story.md H3)
    if v4:
        import prompts_v4
        checklist = prompts_v4.DOCTOR_CHECKLIST_V4
    of_ = 48 if v4 else 30
    ask = engine._lang_prompt(doctor_prompt(title, minutes, target_words, script, outline, sources, checklist,
                                            template, v4=v4, lo_hi=(lo, hi)), style)
    lang = (getattr(engine, "STYLE_LANGUAGE", {}) or {}).get(style, "")
    refs = (outline or "") + "\n" + (sources or "")
    rec = {"draft": _sha16(script), "model": model, "band": [lo, hi], "attempts": [], "kept": False}
    keep, prompt = script, ask
    engine.log(f"script doctor: scoring and rewriting the draft ({len(spoken(script).split())} words, band {lo}–{hi})...")
    for attempt in range(1, attempts + 1):
        a0 = time.time()
        try:
            raw = _ask(engine, model, prompt)
        except engine._ClaudeError as e:
            rec["attempts"].append({"error": str(e)[:200], "seconds": round(time.time() - a0)})
            break
        r = parse_doctor(raw)
        if attempt == 1:
            rec.update({k: r[k] for k in ("scores", "notes", "na", "total", "after", "after_total", "plan")})
        if not r["script"] or engine._looks_like_refusal(r["script"]):
            rec["attempts"].append({"error": "no === SCRIPT === block, or a refusal", "seconds": round(time.time() - a0)})
            if attempts > 2 and attempt < attempts and not r["script"]:   # quality 9-10: a cut answer is asked again
                prompt = ask + CUT_RETRY
                continue
            break
        new = _restore_signoff(script, engine._clean_script(r["script"]))
        g = guard(script, new, refs, lo, hi, lang=lang, v4=(outline, minutes, title) if v4 else None)
        rec["attempts"].append({"ok": g["ok"], "reasons": g["reasons"], "words": g["words"],
                                "lint_failures": g["lint_failures"], "seconds": round(time.time() - a0)})
        if g["ok"]:
            keep, rec["kept"] = new, True
            rec["guard"] = {k: g[k] for k in ("words", "lint_failures", "added_numbers", "added_names")}
            break
        prompt = retry_prompt(ask, r["script"], g["reasons"])
        if attempts > 2:                                         # quality 9-10: the length gap in words and the
            prompt += length_hint(g.get("words"), lo, hi) + split_hint(r["script"])   # sentences to split, quoted
    rec["result"] = _sha16(keep)
    rec["seconds"] = round(time.time() - t0)
    if _round > 1:
        rec["round"] = _round
    try:
        if _round == 1:
            (job / "script.before-doctor.txt").write_text(script, encoding="utf-8")
        (job / ("doctor.json" if _round == 1 else f"doctor.round{_round}.json")).write_text(
            json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        engine.log(f"script doctor: could not write doctor.json ({e})")
    last = rec["attempts"][-1] if rec["attempts"] else {}
    if rec["kept"]:
        engine.log(f"script doctor: draft {rec.get('total')}/{of_} → rewrite kept (lint {last['lint_failures'][0]} → "
                   f"{last['lint_failures'][1]} failures, {last['words'][0]} → {last['words'][1]} words, "
                   f"{len(rec['attempts'])} call(s), {rec['seconds']}s)")
    else:
        why = "; ".join(last.get("reasons") or [last.get("error", "no answer")])
        engine.log(f"script doctor: kept the draft ({rec.get('total')}/{of_}) — {why[:300]}")
    if (rec.get("scores") or {}).get("D1") == 0:
        engine.log("script doctor: WARNING D1 = 0 — the story may not match the title (see doctor.json)")
    if _round == 1:
        kept = rec["kept"]
        if kept and int(_q("doctor_rounds", job, 1) or 1) >= 2:  # quality 9-10: the rewrite is doctored once more
            try:
                keep2, kept2 = doctor(engine, job, keep, outline, style, title, minutes, target_words, _round=2,
                                      _draft_words=draft_words)
                if kept2:
                    keep = keep2
            except Exception as e:                               # noqa: BLE001 - the first pass stays
                engine.log(f"script doctor: second pass skipped — {type(e).__name__}: {str(e)[:120]}")
        if int(_q("hook_candidates", job, 0) or 0) > 0:          # quality 9-10: the cold open, judged
            try:
                keep, hooked = hook_pass(engine, job, keep, outline, style, title, minutes, target_words,
                                         draft_words=draft_words)
                kept = kept or hooked
            except Exception as e:                               # noqa: BLE001 - the script as it is
                engine.log(f"script hook: skipped — {type(e).__name__}: {str(e)[:120]}")
        return keep, kept
    return keep, rec["kept"]


# ──────────────────────────────────────────────────────────────────────────
# 5) Quality 9-10: the cold open, written three more ways and judged blind
# ──────────────────────────────────────────────────────────────────────────

HOOK_WRITE = """You rewrite ONLY the cold open of a documentary script (the paragraphs below the title, before the story
starts). Film: "[TITLE]". The viewer decides in these seconds whether to stay.

THE COLD OPEN AS DRAFTED:
[OPEN]

THE REST OF THE SCRIPT STARTS WITH:
[NEXT]

THE PLAN AND SOURCES (the only facts you may use):
[REFS]

Write [N] DIFFERENT cold opens, each about [WORDS] spoken words (within 15 %), each a different approach — e.g. one opens
inside the decisive moment in present tense, one on a single concrete object or document the story turns on, one on
the person held back one beat and then named. Each follows the channel's craft: a real moment, present tense, the
place in the first two sentences, the person held back one beat then named with one label, the contradiction said
flat in a line of its own, ending on it (never a question, no exclamation marks, no "little did", no superlatives the
texts do not give). Never narrate the narration ("one more line", "this story", "in this video", "as we will
see"): hold the name back by SHOWING, not by announcing it. At least two of them open on another moment than the draft.
Use ONLY facts, names, numbers and dates that appear in the draft cold open, the script or the plan above — invent
nothing, keep every hedge ("around", "about"). Same language as the draft. Keep any line that
starts with "##" or "[[" exactly as it is, in its place. Each must lead into the rest of the script as the draft does.
Return JSON only: {"opens": ["…", "…", "…"]}"""

HOOK_JUDGE = """[N] cold opens for the same documentary, "[TITLE]" — the first seconds the viewer hears. Which one makes
the viewer stay? Judge: a real moment you can see, tension from the first sentence, the person held back then named,
the contradiction said flat, every sentence speakable, nothing vague, it leads into what follows. A line that talks
about the narration itself ("one more line", "this story") or a gimmick instead of a scene is a fault. It must lead into:
"[NEXT]"

[CANDS]

Return JSON only: {"ranking": [best number first, …], "why": "at most 25 words"}"""


# a cold open that talks about its own telling (10-23 live: "The name attached to it will not appear for one more line")
META_RE = re.compile(r"\b(one more line|next line|this (story|video|film|documentary)|in this (video|film)|as we('ll| will) "
                     r"see|our story|stay with (me|us)|you('re| are) about to)\b", re.I)


def split_open(script: str, min_words: int = 70, max_paras: int = 3) -> tuple:
    """(cold open, rest): the script's first paragraphs up to min_words spoken words (at most max_paras), never
    past a marker line; ("", script) when the script has no clean opening."""
    paras = re.split(r"(\n\s*\n)", (script or "").strip())
    head, n, used = [], 0, 0
    for i in range(0, len(paras), 2):
        para = paras[i]
        if MARKER_RE.search(para) and head:
            break
        head.append(para)
        used = i + 1
        n += len(spoken(para).split())
        if n >= min_words or len(head) >= max_paras:
            break
    if not head or n < 25:
        return "", script
    return "\n\n".join(head).strip(), "".join(paras[used + 1:]).strip() if used < len(paras) else ""


def hook_pass(engine, job: Path, script: str, outline: str, style: str, title: str, minutes: float,
              target_words: int, draft_words: int = 0) -> tuple:
    """(script, changed): hook_candidates new cold opens, a blind judge ranks them with the draft's own, and the best
    one that passes the doctor's guard (no new number, name, hedge, risky line; the length band — keep_band of the
    parts' draft, draft_words, as the doctor's) replaces it."""
    n = max(1, min(4, int(_q("hook_candidates", job, 0) or 0)))
    opening, rest = split_open(script)
    if not opening or not rest:
        engine.log("script hook: no clean cold open to rewrite")
        return script, False
    t0 = time.time()
    model = os.environ.get("CLAUDE_DOCTOR_MODEL", engine.SCRIPT_BODY_MODEL)
    sources = engine._sources_block(job, title)
    refs = (outline or "") + "\n" + (sources or "")
    lo, hi = keep_band(minutes, target_words, int(draft_words or 0) or len(spoken(script).split()))
    lang = (getattr(engine, "STYLE_LANGUAGE", {}) or {}).get(style, "")
    words = len(spoken(opening).split())
    nxt = " ".join(spoken(rest).split()[:60])
    ask = engine._lang_prompt(HOOK_WRITE.replace("[TITLE]", title or "").replace("[OPEN]", opening)
                              .replace("[NEXT]", nxt).replace("[REFS]", refs[:16000]).replace("[N]", str(n))
                              .replace("[WORDS]", str(words)), style)
    rec = {"draft_open": opening, "cands": [], "pick": 0}
    try:
        raw = _ask(engine, model, ask)
    except engine._ClaudeError as e:
        engine.log(f"script hook: no answer — {str(e)[:120]}")
        return script, False
    got = _json_of(raw)
    opens = [str(x).strip() for x in (got.get("opens") or []) if isinstance(x, str) and str(x).strip()][:n]
    ok = []
    for o in opens:
        new = o + "\n\n" + rest
        g = guard(script, engine._clean_script(new) if hasattr(engine, "_clean_script") else new, refs, lo, hi,
                  lang=lang)
        why = [r for r in g["reasons"] if not (r.startswith("lint failures")
                                                and g["lint_failures"][1] <= g["lint_failures"][0])]
        if META_RE.search(o) and not META_RE.search(opening):
            why.append(f"talks about its own telling: '{META_RE.search(o).group(0)}'")
        rec["cands"].append({"open": o, "ok": not why, "reasons": why[:4]})
        if not why:
            ok.append(o)
    if not ok:
        engine.log(f"script hook: {len(opens)} cold open(s) written, none passed the guard — the draft's stays")
        rec["seconds"] = round(time.time() - t0)
        _save_hook(job, rec)
        return script, False
    pool = [opening] + ok                                        # shown in a seeded order: no position bias
    order = sorted(range(len(pool)), key=lambda i: hashlib.md5(f"{title}|{i}".encode()).hexdigest())
    cands = "\n\n".join(f"{j + 1}.\n{pool[i]}" for j, i in enumerate(order))
    jud = engine._lang_prompt(HOOK_JUDGE.replace("[N]", str(len(pool))).replace("[TITLE]", title or "").replace("[NEXT]", nxt)
                              .replace("[CANDS]", cands), style)
    try:
        g = _json_of(_ask(engine, model, jud))
        rank = [int(x) - 1 for x in g.get("ranking") or []]
        best = order[rank[0]] if rank and 0 <= rank[0] < len(order) else 0
        rec["why"] = str(g.get("why") or "")[:200]
    except (engine._ClaudeError, ValueError, TypeError, AttributeError):
        best = 0
    rec["pick"] = best
    rec["seconds"] = round(time.time() - t0)
    _save_hook(job, rec)
    if best == 0:
        engine.log(f"script hook: the judge keeps the draft's cold open over {len(ok)} new one(s) — {rec.get('why', '')[:120]}")
        return script, False
    engine.log(f"script hook: cold open {best} of {len(ok)} new ones replaces the draft's — {rec.get('why', '')[:120]}"
               f" ({rec['seconds']} s)")
    return pool[best] + "\n\n" + rest, True


def _json_of(raw: str) -> dict:
    t = raw or ""
    try:
        got = json.loads(t[t.find("{"):t.rfind("}") + 1])
        return got if isinstance(got, dict) else {}
    except ValueError:
        return {}


def _save_hook(job: Path, rec: dict) -> None:
    try:
        (job / "hook.json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


if __name__ == "__main__":                                      # python scriptdoctor.py lint script.txt
    import sys                                                  # python scriptdoctor.py guard draft new [plan]
    cmd, files = (sys.argv[1] if len(sys.argv) > 1 else ""), sys.argv[2:]
    if cmd == "lint" and files:
        for f in files:
            print(f"{f}\n{lint_report(lint(Path(f).read_text(encoding='utf-8')))}\n")
    elif cmd == "guard" and len(files) >= 2:
        d, n = (Path(f).read_text(encoding="utf-8") for f in files[:2])
        refs = Path(files[2]).read_text(encoding="utf-8") if len(files) > 2 else ""
        r = guard(d, n, refs)
        print(json.dumps({k: v for k, v in r.items() if not k.startswith("lint_")}, ensure_ascii=False, indent=1))
    else:
        print(__doc__)
