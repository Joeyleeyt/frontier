"""editplan.py — the cut plan of Frontier engine v6 (bible EDIT_GRAMMAR; INTROS §4-5, §11; VISUAL_SYSTEMS §5.4).

When the picture changes, why, and how — planned on the voice's ACOUSTIC word clock (onset.retime):
  sentence/clause-start cuts placed in the breath with the style's lead (K2: TIGHT -1 f / STANDARD -3 f /
  ANTICIPATING -8 f), noun cuts only for lists, named entities, numbers, punch words and fast styles (K3 grain),
  turn words -7..-20 f, time-skip establishers -25..-37 f inside the pause, gaps >= 1.2 s = picture time,
  the hold rule (a planned change every <= 3.5 s inside any longer shot), intro shape A-F (K1) with the INTROS
  preset, transitions by structural role in 4 families (K4), the 12 join kinds on seams, stepped-motion spans (K6)
  and number / name / date label timing (§3.2).

Writes job/edit_plan.json (ENGINE_V6 contract):
  {shape, lead_f, shots:[{t0, t1, kind, sentence, noun, source_hint, join, transition, stepped}], holds,
   intro:{preset, t0, t1}}   (+ extra keys: fps, knobs, body, sync, roles, stats)
Read-only on its inputs: words (words_heard.json + audio.mp3, or a stylecopy ref job), script.txt /
script.chapters.txt, beats.json (storyshape), director.json, chapters.json, styles/<style>.json.

CLI:  python editplan.py JOB [--style S] [--out DIR] [--intro-end SEC] [--quiet]
      -> DIR/edit_plan.json (default DIR = JOB) + a stats report printed and saved as edit_plan.stats.txt
"""
from __future__ import annotations

import argparse
import difflib
import json
import re
import sys
from pathlib import Path

import numpy as np

import onset

HERE = Path(__file__).resolve().parent
FPS = 30.0
F = 1.0 / FPS

LEAD_F = {"TIGHT": -2, "STANDARD": -3, "ANTICIPATING": -8}          # K2, frames @30, negative = picture first
TURN_LEAD_F = (-7, -20)                                             # §3.1 turn word
TIMESKIP_LEAD_F = (-25, -37)                                        # §3.1 time-skip establisher
NOUN_LEAD_F = -3                                                    # §3.1 noun cut before the HEAD noun
MIN_INSERT = 0.6                                                    # §2.4 min shot outside bursts
HOLD_MAX = 3.5                                                      # Law 4
GAP_PICTURE = 1.2                                                   # Law 10: a VO gap this long is picture time

PUNCT_END = (".", "?", "!", "…", ".\"", "?\"", "!\"", ".”", "?”", "!”")
PUNCT_CLAUSE = (",", ";", ":", "—", "–")
TURN = {"en": {"but", "yet", "however", "until", "even", "instead", "still", "except", "although", "though"},
        "cs": {"ale", "jenže", "přesto", "avšak", "až", "ovšem", "jenomže", "naopak"},
        "pl": {"ale", "jednak", "lecz", "jednakże", "dopiero", "mimo", "tymczasem"},
        "de": {"aber", "doch", "jedoch", "bis", "trotzdem", "allerdings", "stattdessen"}}
TURN_PAIRS = ("or maybe", "and yet", "but then", "a ještě", "a přesto", "i jednak", "und doch")
CONJ = {"en": {"and", "but", "so", "because", "which", "when", "while", "where", "who", "until", "then", "after",
               "before", "as", "or"},
        "cs": {"a", "ale", "protože", "který", "která", "které", "když", "zatímco", "kde", "pak", "potom", "nebo"},
        "pl": {"i", "ale", "bo", "ponieważ", "który", "która", "które", "kiedy", "gdy", "gdzie", "potem", "albo"},
        "de": {"und", "aber", "weil", "der", "die", "das", "als", "wenn", "während", "wo", "dann", "oder"}}
TIMESKIP = re.compile(r"^(in|by|on|from|since|until|during|v|ve|w|we|im|am|seit|bis)\s+(\d{3,4}|the\s+(spring|summer|"
                      r"autumn|fall|winter|night|morning)|(january|february|march|april|may|june|july|august|"
                      r"september|october|november|december)\b)|(years?|months?|weeks?|days?|decades?|hours?)\s+"
                      r"(later|earlier|after|before)|^(later|the next (day|morning|year|week))|"
                      r"(let|lat|let|jahre)\s+(později|później|später)|^(o|po)\s+\S+\s+(let|lat)", re.I)
REVEAL = re.compile(r"\b(turns? out|the answer|revealed?|discovered|found out|the truth|in fact|it was)\b", re.I)
REALITY = re.compile(r"\b(real|true|lie|lied|fake|gone|never existed|skutečn|pravda|lež|prawd|kłamst|wahr|lüge)\w*",
                     re.I)
MEMORY = re.compile(r"\b(remember(s|ed)?|as a (child|boy|girl|kid)|years? (earlier|before)|vzpomín|wspomin|erinner)",
                    re.I)
STOP = set("""the a an of to in on at for with and or but so as is was were be been are it its it's this that
these those there their they them he she his her him we our you your i my me not no from by into than then when
which who whom what where why how all any each every some more most much many very just also only even still
about after before over under again once here had has have do does did done can could would should will may might
must shall said says say one two three""".split()) | set("""ktoś coś który która które jest były była było będzie jego
jej ich tego tylko jeszcze przez przy oraz także tutaj gdzie kiedy potem teraz wtedy więc jednak bardzo może mają mamy
jako nawet każdy tych nich siebie swoje swój swoja sobie jeden jedna jedno który která které jsou byla bylo byli jeho
jejich toho tento tato tyto také ještě když kde potom teď tehdy proto však velmi může mají jako dokonce každý sebe svůj
svoje něco někdo nikdo tady jenom pouze dass sind waren wird wurde sein seine ihre ihren diese dieser dieses auch noch
wenn dann sehr kann haben hatte nicht etwas jemand niemand hier dort schon immer alle jeder eine einen einem""".split())

# K1-K15 genome as the planner reads it (look.v6.edit in a style file, or look.edit); missing keys = DEFAULT
DEFAULT = {"lead": "STANDARD", "grain": "CLAUSE", "family": "PUNCTUATED", "intro_shape": "B", "intro_preset": None,
           "step": "S0", "bursts": ["noun_montage", "breath_montage"], "punctuation": ["film_burn", "blur_cut"],
           "rate": None, "decay": 0.12, "floor_rate": 12.0, "gap_shot": 2.4, "max_live": 8.0, "humour": "none",
           "three_d": False, "body": "DECELERATING", "hold_every": 75.0, "hold_len": (6.0, 16.0)}
# reference settings for the validation runs (technique only: the measured knob values of the bible's ledger)
REF = {"y14": {"hold_every": 60.0, "hold_len": (8.0, 26.0), "rate": 8.5, "lead": "TIGHT", "grain": "SENTENCE", "family": "HARD-ONLY", "intro_shape": "D", "intro_preset": "P4",
               "body": "FLAT", "gap_shot": 3.5, "bursts": ["breath_montage"], "intro_end": 87.96},
       "y07": {"hold_every": 120.0, "hold_len": (5.0, 9.0), "rate": 18.0, "lead": "STANDARD", "grain": "NOUN", "family": "PUNCTUATED", "intro_shape": "C", "intro_preset": "P3",
               "body": "FLAT", "gap_shot": 2.7, "bursts": ["noun_montage", "flash_forward"], "intro_end": 34.3},
       "y12": {"hold_every": 75.0, "hold_len": (7.0, 14.0), "rate": 17.0, "lead": "STANDARD", "grain": "CLAUSE", "family": "HARD-ONLY", "intro_shape": "B", "intro_preset": "P4",
               "body": "FLAT", "gap_shot": 2.4, "bursts": ["noun_montage", "strobe"], "intro_end": 11.1},
       "y02": {"hold_every": 60.0, "hold_len": (8.0, 22.0), "rate": 12.0, "lead": "ANTICIPATING", "grain": "IDEA", "family": "SOFT-HUB", "intro_shape": "D",
               "intro_preset": "P7", "body": "FLAT", "gap_shot": 6.0, "bursts": [], "intro_end": 55.0}}


# ---------------------------------------------------------------- inputs
def _read_json(p: Path, default=None):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def knobs_for(job: Path, style: str | None) -> dict:
    """The edit genome: DEFAULT <- styles/<style>.json look.v6.edit / look.edit <- a ref preset ('ref:y14')."""
    k = dict(DEFAULT)
    name = style or (Path(job, "style.txt").read_text(encoding="utf-8").strip() if Path(job, "style.txt").exists()
                     else None)
    if name and name.startswith("ref:"):
        k.update(REF.get(name[4:], {}))
        return k
    if not name:
        key = Path(job).name[:3]
        if key in REF and Path(job, "ref").is_dir():
            k.update(REF[key])
        return k
    st = _read_json(HERE / "styles" / f"{name}.json", {}) or {}
    if not st:                       # XEDIT R2 (HOOKS/xedit.md): an AI look that opted into look.v6.xedit reads its own
        auto = _read_json(Path(job, "auto_style.json"), {}) or {}     # edit genome (pace); every other look as today
        v6a = (auto.get("look") or {}).get("v6") if isinstance(auto.get("look"), dict) else None
        if isinstance(v6a, dict) and v6a.get("xedit"):
            st = auto
    look = st.get("look") or {}
    v6 = look.get("v6") if isinstance(look.get("v6"), dict) else {}
    for src in (look.get("edit"), v6.get("edit") if v6 else None):
        if isinstance(src, dict):
            k.update({a: b for a, b in src.items() if a in DEFAULT or a in ("intro_end",)})
    if look.get("three_d") or st.get("three_d"):
        k["three_d"] = True
    return k


def lang_of(words: list, job: Path) -> str:
    meta = _read_json(Path(job, "ref", "words.meta.json"), {}) or {}
    if meta.get("lang"):
        return str(meta["lang"])[:2]
    txt = " ".join(w["w"] for w in words[:600]).lower()
    if re.search(r"[ěřůť]", txt):
        return "cs"
    if re.search(r"[ąęłńśźż]", txt):
        return "pl"
    if re.search(r"[äöüß]", txt):
        return "de"
    return "en"


def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", w.lower())


def script_marks(job: Path, words: list) -> dict:
    """Word indices that open a paragraph / a chapter in the script ('## ' headings in script.chapters.txt, blank
    lines), aligned to the heard words with difflib. {} when there is no script."""
    p = Path(job, "script.chapters.txt") if Path(job, "script.chapters.txt").exists() else Path(job, "script.txt")
    if not p.exists():
        return {}
    sw, flags, pend = [], [], None
    for line in p.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s:
            pend = pend or "para"
            continue
        if s.startswith("#"):
            pend = "chapter"
            continue
        for k, w in enumerate(re.sub(r"\[[^\]]{1,40}\]", " ", s).split()):
            sw.append(_norm(w))
            flags.append(pend if k == 0 else None)
        pend = None
    hw = [_norm(w["w"]) for w in words]
    out = {}
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, sw, hw, autojunk=False).get_opcodes():
        if tag == "equal":
            for i, j in zip(range(i1, i2), range(j1, j2)):
                if flags[i]:
                    out[j] = flags[i]
    return out


def beats_marks(job: Path, sents: list) -> None:
    """storyshape's job/beats.json [{i, tag, sentence, t0, t1, payload}] -> sentence['beats'] (by time overlap)."""
    beats = _read_json(Path(job, "beats.json"), []) or []
    for b in beats if isinstance(beats, list) else []:
        try:
            t0 = float(b.get("t0"))
        except (TypeError, ValueError):
            continue
        for s in sents:
            if s["t0"] - 0.3 <= t0 < s["t1"] + 0.3:
                s.setdefault("beats", []).append(str(b.get("tag", "")).upper())
                break


def director_scenes(job: Path) -> list:
    d = _read_json(Path(job, "director.json"), {}) or {}
    out = []
    for s in d.get("scenes") or [] if isinstance(d, dict) else []:
        try:
            out.append((float(s["t"]), float(s.get("end", s["t"] + 4)), str(s.get("tool", "")), str(s.get("words", ""))))
        except (KeyError, TypeError, ValueError):
            pass
    return sorted(out)


# ---------------------------------------------------------------- the script on the clock
def _is_cap(w: str) -> bool:
    c = w.strip("\"'“”‘’(")
    return len(c) > 1 and c[:1].isupper() and not c.isupper() or (len(c) > 1 and c.isupper() and c.isalpha())


SKIP = set("""beneath above below across through without within toward towards around behind along against between
among during despite inside outside upon onto well now okay yes oh actually really probably maybe perhaps someone
something anyone everything nothing everyone nobody somebody instead finally later today tonight already""".split())


def subject_noun(ws: list) -> str:
    """A footage hint for the sentence: the first name, else the first content word that ends a noun phrase (followed
    by a function word or punctuation), skipping -ly/-ed/-ing words; else the longest content word."""
    clean = [w["w"].strip(",.;:!?\"“”'()") for w in ws]
    low = [_norm(w) for w in clean]
    for i, w in enumerate(clean[1:], 1):
        if _is_cap(w) and low[i] not in STOP | SKIP and low[i] not in ("i", "im"):
            return w
    content = [i for i, l in enumerate(low) if len(l) >= 4 and l not in STOP and l not in SKIP]
    for i in content:
        if low[i].endswith(("ly", "ed", "ing")):
            continue
        if i + 1 >= len(low) or low[i + 1] in STOP or ws[i]["w"].endswith(PUNCT_CLAUSE + PUNCT_END):
            return clean[i]
    return clean[max(content, key=lambda i: len(low[i]))] if content else clean[0]


def sentences(words: list, lang: str, marks: dict) -> list:
    """Sentences with what the cutter needs: clause starts, names, numbers, list items, turn / time-skip / punch,
    paragraph / chapter openings, a sequence tag (§2.1) and a sentence type (§8.2)."""
    out, i0 = [], 0
    for i, w in enumerate(words):
        nxt = words[i + 1] if i + 1 < len(words) else None
        end = w["w"].endswith(PUNCT_END) or nxt is None or nxt["s"] - w["e"] >= 1.5 or i - i0 >= 60
        if not end:
            continue
        out.append(_sentence(words, i0, i, lang, marks, out[-1] if out else None))
        i0 = i + 1
    return out


def _sentence(words, i0, i1, lang, marks, prev):
    ws = words[i0:i1 + 1]
    low = [_norm(w["w"]) for w in ws]
    text = " ".join(w["w"] for w in ws)
    pause = ws[0]["s"] - prev_end(words, i0)
    s = {"i0": i0, "i1": i1, "t0": ws[0]["s"], "t1": ws[-1]["e"], "text": text, "n": len(ws),
         "pause": round(max(0.0, pause), 3), "turn": low[0] in TURN.get(lang, TURN["en"])
         or " ".join(low[:2]) in TURN_PAIRS, "time_skip": bool(TIMESKIP.search(" ".join(low[:6]))),
         "question": ws[-1]["w"].rstrip("\"”'").endswith("?"), "clauses": [], "names": [], "numbers": [],
         "list": [], "beats": []}
    for k in range(i0 + 1, i1 + 1):
        gap = words[k]["s"] - words[k - 1]["e"]
        if words[k - 1]["w"].endswith(PUNCT_CLAUSE) or (_norm(words[k]["w"]) in CONJ.get(lang, CONJ["en"])
                                                          and gap >= 0.12):
            if k - (s["clauses"][-1] if s["clauses"] else i0) >= 3 and i1 - k >= 2:
                s["clauses"].append(k)
    k = i0 + 1
    while k <= i1:                                         # names: runs of capitalised words, never split
        if lang != "de" and _is_cap(words[k]["w"]) and _norm(words[k]["w"]) not in ("i", "im", "ive", "id", "ill"):
            j = k
            while j + 1 <= i1 and _is_cap(words[j + 1]["w"]) and not words[j]["w"].endswith(PUNCT_CLAUSE):
                j += 1
            s["names"].append((k, j))
            k = j + 1
            continue
        k += 1
    for k in range(i0, i1 + 1):
        if onset.is_number(words[k]["w"]) and (k == i0 or not onset.is_number(words[k - 1]["w"])):
            s["numbers"].append(k)
    # a spoken list: >= 3 comma items of <= 4 words (head noun = the item's last word: "illegal | fishing")
    segs, a = [], i0
    for k in range(i0, i1 + 1):
        if words[k]["w"].endswith((",", ";")) or k == i1:
            segs.append((a, k))
            a = k + 1
    items = [(x, y) for x, y in segs[1:] if y - x <= 3] + ([segs[0]] if segs and segs[0][1] - segs[0][0] <= 3 else [])
    if len(segs) >= 3 and len(items) >= 3:
        s["list"] = sorted(y if _norm(words[x]["w"]) not in ("not", "no", "ne", "nie", "kein") else x
                           for x, y in items)
    s["punch"] = s["n"] <= 4 and (s["pause"] >= 0.45 or ws[-1]["w"].endswith("!"))
    s["noun"] = subject_noun(ws)
    s["para"] = marks.get(i0) in ("para", "chapter") or (not marks and pause >= 1.0)
    s["chapter"] = marks.get(i0) == "chapter" or (not marks and pause >= 3.5)
    s["seq"] = ("LIST" if len(s["list"]) >= 3 else "EVIDENCE" if re.search(r"[\"“]|\b(said|wrote|according|told)\b",
                text, re.I) else "EMOTION" if re.search(r"\b(died|death|dead|killed|funeral|grief|mourn|zemřel|"
                r"smrt|zmarł|śmierć|starb|tod)\w*", text, re.I) else "MECHANISM" if re.search(r"\b(how|works?|"
                r"because|which means|so that|mechanism|process)\b", text, re.I) and s["n"] >= 16 else "EXPOSITION")
    s["stype"] = ("list" if s["list"] else "date" if s["time_skip"] or any(re.fullmatch(r"\d{4}[.,]?", words[k]["w"])
                  for k in s["numbers"]) else "number" if s["numbers"] else "person" if s["names"]
                  and low[0] in ("he", "she", "his", "her", "on", "ona", "er", "sie") else "name" if s["names"]
                  else "question" if s["question"] else "quote" if s["seq"] == "EVIDENCE" else "statement")
    return s


def chapters_from_json(job: Path, sents: list) -> None:
    ch = _read_json(Path(job, "chapters.json"), []) or []
    for c in ch if isinstance(ch, list) else []:
        try:
            t = float(c.get("t"))
        except (TypeError, ValueError, AttributeError):
            continue
        s = min(sents, key=lambda x: abs(x["t0"] - t)) if sents else None
        if s is not None and abs(s["t0"] - t) < 3.0:
            s["chapter"] = s["para"] = True


# ---------------------------------------------------------------- pace: grain x sequence x intro shape x body
GRAIN_RATE = {"IDEA": 7.0, "SENTENCE": 10.0, "CLAUSE": 17.0, "NOUN": 28.0}     # default body cuts/min per K3 grain
SEQ_X = {"LIST": 1.0, "EVIDENCE": 0.8, "EXPOSITION": 1.0, "MECHANISM": 1.6, "EMOTION": 1.5}
PRESET_WORDS = [("P3", r"secret|spy|heist|scam|lie|fake|deceiv|hoax|smuggl|tajn|špion|szpieg|geheim"),
                ("P4", r"mystery|remains|ruins|wreck|found|files|evidence|disappear|vanish|záhad|zmizel|tajemn"),
                ("P2", r"^\s*\d+\s|\b(reasons|things|ideas|ways|layers|inside)\b"),
                ("P1", r"disaster|survival|survive|crash|explosion|the day|katastrof|přežil"),
                ("P6", r"money|billion|rich|fortune|business|makes money|dollar|miliard|bohat"),
                ("P5", r"\bwhy\b|\bvs\.?\b|versus|compar|rank|system|how .* works|proč|dlaczego|warum"),
                ("P8", r"\bwho\b|founder|company|ceo|empire")]


def intro_window(sents: list, knobs: dict, dur: float, job: Path) -> tuple:
    """(t1 of the cold open, preset). Order: knobs intro_end, beats HOOK_END, the first chapter, the length rule of
    INTROS §11b (6-10 min: <= 40 s, 15-25: 35-90 s, 25-40: up to 90 s here), snapped to a sentence end."""
    t1 = knobs.get("intro_end")
    if t1 is None:
        hook = [s["t1"] for s in sents if "HOOK_END" in s.get("beats", [])]
        ch = [s["t0"] for s in sents if s.get("chapter") and s["t0"] > 15]
        target = 30.0 if dur < 600 else 60.0 if dur < 1500 else 90.0
        t1 = hook[0] if hook else (ch[0] if ch and ch[0] <= target * 1.6 else target)
        ends = [s["t1"] for s in sents if s["t1"] <= t1 + 8] or [t1]
        t1 = min(ends, key=lambda e: abs(e - t1))
    preset = knobs.get("intro_preset")
    if not preset:
        title = ""
        for f in ("title.txt", "ref/info.json"):
            p = Path(job, f)
            if p.exists():
                title = p.read_text(encoding="utf-8")[:400]
                break
        preset = next((p for p, rx in PRESET_WORDS if re.search(rx, title, re.I)), "P4")
    return float(t1), preset


def pace(t: float, s: dict, n: int, knobs: dict, t_intro: float, chapter_ix: int, dur: float) -> float:
    """Target shot length (s) at time t inside sentence s (index n)."""
    rate = float(knobs.get("rate") or GRAIN_RATE.get(knobs["grain"], 17.0))   # §2.1 EXPOSITION 12-24, MONTAGE 24-36
    L = 60.0 / max(1.0, rate) * SEQ_X.get(s.get("seq", "EXPOSITION"), 1.0)
    if t < t_intro:
        x, shape = t / max(1.0, t_intro), knobs.get("intro_shape", "B")
        m = {"A": 0.55, "B": 0.5 if x < 0.45 else 0.8, "C": 0.35 if n % 2 == 0 else 1.6,
             "D": 1.25 if x < 0.7 else 0.35, "E": 2.5 if n % 2 == 0 else 0.25, "F": 1.0 - 0.4 * x}.get(shape, 0.7)
        return max(0.6, L * m)
    body = knobs.get("body", "DECELERATING")
    if body == "DECELERATING":
        L = min(L * (1 + knobs.get("decay", 0.12)) ** chapter_ix, max(L, 60.0 / knobs.get("floor_rate", 12.0)))
    elif body == "RISING":
        L *= 1.0 - 0.25 * min(1.0, t / max(1.0, dur))
    if dur - t < 25:                                       # the last 15-30 s slow down (§2.2)
        L *= 1.4
    return L


# ---------------------------------------------------------------- cut candidates (§3.1)
def prev_end(words: list, k: int) -> float:
    """End of the sound before word k: the previous word's end, or the acoustic start of the breath before k when
    onset.py found one earlier (ElevenLabs/ai33 timings run each word up to the next one)."""
    if not k:
        return 0.0
    return min(words[k - 1]["e"], words[k].get("gap0", 1e9))


def _cut_in_breath(words: list, k: int, lead_f: float) -> float:
    """Cut for a thought start at word k: onset + lead, but in the breath — never inside the previous word, never
    inside word k: max(prev_end + 2 f, onset + lead), clamped to <= onset."""
    on = words[k]["s"]
    t = on + lead_f * F
    if k:
        pe = prev_end(words, k)
        t = max(t, pe + 2 * F) if pe + 2 * F <= on else on
    return min(t, on)


def candidates(words: list, sents: list, knobs: dict, lang: str) -> list:
    lead = knobs["lead"] if isinstance(knobs["lead"], (int, float)) else LEAD_F.get(knobs["lead"], -3)
    grain = knobs["grain"]
    seen_names, out = set(), []

    def add(t, k, kind, prio, si, noun=None, lead_used=None):
        out.append({"t": round(max(0.0, t), 3), "k": k, "kind": kind, "prio": prio, "s": si,
                    "noun": noun or words[k]["w"].strip(",.;:!?\"“”'"), "lead_f": lead_used})

    for si, s in enumerate(sents):
        k0, on = s["i0"], s["t0"]
        tight = lead >= -2
        if s["time_skip"]:
            # inside the pause, aiming at -30 f (-25..-37, y06), never into the previous word; a TIGHT style cuts
            # 0.1-0.6 s before the YEAR instead, i.e. on the sentence start when the year comes late (y14 0:10.5)
            lf = -min(30.0, max(1.0, s["pause"] * FPS - 2))
            if tight:
                yr = next((k for k in range(k0, min(k0 + 6, s["i1"] + 1)) if re.fullmatch(r"1\d{3}|20\d{2}",
                                                                                           _norm(words[k]["w"]))), None)
                t_y = words[yr]["s"] - 0.35 if yr is not None else on
                lf = max(lf, min(lead, (t_y - on) * FPS))
            add(_cut_in_breath(words, k0, lf) if lf > -2 else on + lf * F, k0, "time_skip", 1.0, si,
                lead_used=round(lf, 1))
        elif s["turn"]:
            lf = max(TURN_LEAD_F[1], min(TURN_LEAD_F[0], -s["pause"] * FPS + 2)) if s["pause"] > 0.25 else lead
            if tight:
                lf = max(lf, TURN_LEAD_F[0])                              # TIGHT: the band's shallow end, -7 f
            add(_cut_in_breath(words, k0, lf), k0, "turn", 0.95, si, lead_used=lf)
        else:
            p = s["pause"]
            prio = 0.75 if p >= 0.7 else 0.6 if p >= 0.3 else 0.4     # y09: 74 % / 60 % / 13 % of starts cut
            if s["para"]:
                prio = min(0.95, prio + 0.15)
            if s["punch"]:
                kp = max((k for k in range(k0, s["i1"] + 1) if _norm(words[k]["w"]) not in STOP), default=k0)
                add(words[kp]["s"], kp, "punch", 0.8, si, lead_used=0)     # ON the word (§3.1 PUNCH)
                if kp != k0:
                    add(_cut_in_breath(words, k0, lead), k0, "sentence", prio * 0.8, si, s["noun"], lead)
                continue
            add(_cut_in_breath(words, k0, lead), k0, "sentence", prio, si, s["noun"], lead)
        cp = {"IDEA": 0.15, "SENTENCE": 0.3, "CLAUSE": 0.55, "NOUN": 0.55}.get(grain, 0.5)
        if on < knobs.get("_t_intro", 0.0):
            cp = min(0.6, cp + 0.2)
        for k in s["clauses"]:
            kk = next((j for j in range(k, min(k + 3, s["i1"])) if _norm(words[j]["w"]) not in STOP), k)
            pe = prev_end(words, k)
            t = max(pe if pe <= words[k]["s"] else words[k]["s"], words[kk]["s"] - 2 * F)
            add(min(t, words[kk]["s"]), k, "clause", cp, si, words[kk]["w"].strip(",.;:!?\"“”'"), -2)
        for k in s["list"]:                                              # NOUN MONTAGE: one shot per item
            add(words[k]["s"] + NOUN_LEAD_F * F, k, "list", 0.9 if "noun_montage" in knobs["bursts"] else 0.5,
                si, lead_used=NOUN_LEAD_F)
        for a, b in s["names"]:                                          # a person/place: picture before the name
            key = " ".join(_norm(words[j]["w"]) for j in range(a, b + 1))
            first = key not in seen_names
            seen_names.add(key)
            if a == k0 or not first:
                continue
            np_ = {"IDEA": 0.2, "SENTENCE": 0.35, "CLAUSE": 0.6, "NOUN": 0.7}.get(grain, 0.5)
            add(words[a]["s"] - 8 * F, a, "name", np_, si, " ".join(words[j]["w"] for j in range(a, b + 1)), -8)
        # content-noun inserts: the rhythm of NOUN grain; CLAUSE grain gets low-priority B-roll inserts for long
        # sentences (y12 "word-sync lives in the inserts"); the intro cuts one grain finer (§2.2: 1.3-3.4x faster)
        g = grain if on >= knobs.get("_t_intro", 0.0) else {"IDEA": "SENTENCE", "SENTENCE": "CLAUSE"}.get(grain, "NOUN")
        npr = {"NOUN": 0.42, "CLAUSE": 0.3}.get(g)
        if npr:
            for k in range(k0 + 1, s["i1"]):
                w = _norm(words[k]["w"])
                if len(w) >= 4 and w not in STOP and w not in SKIP and not any(a <= k <= b for a, b in s["names"]):
                    add(words[k]["s"] + NOUN_LEAD_F * F, k, "noun", npr, si, lead_used=NOUN_LEAD_F)
    return sorted(out, key=lambda c: (c["t"], -c["prio"]))


def gaps(words: list, min_gap: float = GAP_PICTURE) -> list:
    """VO gaps >= min_gap: (t_end of the last word, t_start of the next)."""
    return [(prev_end(words, i + 1), words[i + 1]["s"]) for i in range(len(words) - 1)
            if words[i + 1]["s"] - prev_end(words, i + 1) >= min_gap]


# ---------------------------------------------------------------- selection -> shots
MIN_LEN = {"sentence": 1.0, "turn": 0.8, "time_skip": 0.8, "punch": 0.7, "clause": 1.2, "list": MIN_INSERT,
           "name": 0.7, "noun": MIN_INSERT, "gap": MIN_INSERT, "burst": 0.03}
FORCED = ("chapter", "intro_end")


SPINE = re.compile(r"\b(because|perhaps|maybe|why|how|seems?|seemed|would|could|might|must|think|thought|believe|"
                   r"suggests?|theory|question|mystery|reason|probably|possible|likely|wonder|imagine|means?|meant|"
                   r"protože|možná|proč|jak|zřejmě|ponieważ|może|dlaczego|jak|weil|vielleicht|warum|wie)\b", re.I)


def long_holds(sents: list, knobs: dict, t_intro: float, dur: float) -> list:
    """§2.3 / Law 7: one LONG DESIGNED HOLD per 60-90 s (y13 body; y14 spine holds 6-26 s; y02 21-34 s while
    text types or the camera travels), preferring a spine / mechanism / emotion / question sentence or the one
    right after the fastest run. Returns [(t_start, t_end)] — inside, only forced cuts; events carry the picture."""
    every, (hmin, hmax) = float(knobs.get("hold_every", 75.0)), knobs.get("hold_len", (6.0, 16.0))
    out, t = [], max(t_intro, 20.0) + every * 0.5
    while t < dur - 30:
        best, bs = None, -1.0
        for i, s in enumerate(sents):
            if not (t - 20 <= s["t0"] <= t + 20) or (out and s["t0"] < out[-1][1] + 20):
                continue
            sc = (2.0 if (SPINE.search(s["text"]) or s["question"]) and not s["names"] and not s["numbers"] else 0)
            sc += 1.5 if s["seq"] in ("MECHANISM", "EMOTION") else 0
            sc += 1.5 if i and (sents[i - 1]["list"] or sents[i - 1]["seq"] == "LIST") else 0
            sc += 0.5 if s["pause"] >= 0.7 else 0
            sc -= abs(s["t0"] - t) / 40.0
            if sc > bs:
                best, bs = i, sc
        if best is None:
            t += every
            continue
        s0 = sents[best]
        ends = [x["t1"] for x in sents[best:] if hmin <= x["t1"] - s0["t0"] <= hmax]
        end = ends[-1] if ends else min(s0["t0"] + hmax, max(s0["t1"], s0["t0"] + hmin))
        out.append((s0["t0"] - 0.5, end))
        t = s0["t0"] + every
    return out


def select(cands: list, sents: list, words: list, knobs: dict, t_intro: float, dur: float) -> list:
    """Greedy pass in time order: a candidate becomes a cut when the shot is old enough for its kind and its
    priority beats a threshold that falls as the shot ages past the target length (pace()). Designed long holds
    (long_holds) take only forced cuts; between them the run is cut a little faster, so the rate stays and the
    edit breathes in gears (Law 7)."""
    holds = long_holds(sents, knobs, t_intro, dur)
    knobs["_holds"] = holds
    held = sum(b - a for a, b in holds) / max(1.0, dur - t_intro)
    run_x = max(0.55, 1.0 - held)                                         # shorter shots in the runs
    ch_ix, cuts, cur = 0, [], 0.0
    chapter_t = sorted(s["t0"] for s in sents if s.get("chapter"))
    s_of = {i: s for i, s in enumerate(sents)}
    pending = sorted(cands, key=lambda c: c["t"])
    for c in pending:
        s = s_of[c["s"]]
        if c["k"] == s["i1"] and c["kind"] not in ("punch", "list") and s["n"] > 1:
            continue                                                      # never on a sentence's last word
        if c["s"] == 0 and c["k"] == s["i0"]:
            continue                                                      # frame 0 already shows sentence 1
        ch_ix = sum(1 for t in chapter_t if t <= c["t"])
        L = pace(c["t"], s, c["s"], knobs, t_intro, ch_ix, dur)
        age = c["t"] - cur
        forced = c["kind"] in FORCED or (s.get("chapter") and c["kind"] in ("sentence", "turn", "time_skip")
                                          and c["k"] == s["i0"])
        hold = next(((a, b) for a, b in holds if a <= c["t"] < b), None)
        if hold is not None and not forced:
            if c["k"] == s["i0"] and abs(c["t"] - hold[0] - 0.5) < 0.6 and age >= MIN_LEN["sentence"]:
                cuts.append(dict(c, forced=False, hold=True))             # the cut that opens the long hold
                cur = c["t"]
            continue
        if c["t"] >= t_intro:
            L *= run_x
        if forced and age < 0.3 and cuts and (not cuts[-1].get("forced") or c["kind"] == "intro_end"):
            cuts[-1] = dict(c, forced=True)                               # the device takes the slot
            cur = c["t"]
            continue
        if age < (0.3 if forced else MIN_LEN.get(c["kind"], 1.0) * (0.75 if c["t"] < t_intro else 1.0)):
            continue
        thr = 1.0 - 0.6 * (age / max(0.3, L)) ** 2                    # 0.85 at L/2, 0.4 at L, 0.14 at 1.2 L
        if forced or c["prio"] >= thr:
            cuts.append(dict(c, forced=bool(forced)))
            cur = c["t"]
    return cuts


def fill_gaps(cuts: list, words: list, knobs: dict, t_intro: float) -> list:
    """Law 10: a VO gap >= 1.2 s is picture time. Breath shots start 0.35-0.7 s after the line ends (y12) and
    follow the style's gap_shot length; a 2-4 s gap may carry a 3-shot breath montage (y14 1:27.3, 0.63-0.75 s)."""
    out, last_bm = list(cuts), -999.0
    for g0, g1 in gaps(words):
        span = g1 - g0
        inside = [c for c in cuts if g0 - 0.05 <= c["t"] <= g1 and c["kind"] != "intro_end"]
        dev = [c["t"] for c in cuts if g0 - 0.05 <= c["t"] <= g1 and c["kind"] == "intro_end"]
        t = dev[0] + 0.7 if dev else g0 + min(0.5, span * 0.25)
        nxt_cut = min((c["t"] for c in cuts if c["t"] > t), default=g1)
        if "breath_montage" in knobs["bursts"] and 2.0 <= span <= 4.5 and g0 - last_bm > 120 and not inside:
            for d in (0.7, 0.75, 0.75):
                out.append({"t": round(t, 3), "k": None, "kind": "burst", "prio": 0.9, "s": None, "noun": "breath",
                            "lead_f": None, "burst": "breath_montage"})
                t += d
            last_bm = g0
            continue
        step = knobs.get("gap_shot", 2.4) * (0.6 if g0 < t_intro else 1.0)
        prev_cut = max((c["t"] for c in out if c["t"] <= g0), default=0.0)
        if g0 - prev_cut < 1.0 and span < step + 1.0:
            continue
        while t + MIN_INSERT < min(g1, nxt_cut) - 0.3:
            if all(abs(t - c["t"]) >= MIN_INSERT for c in out):
                out.append({"t": round(t, 3), "k": None, "kind": "gap", "prio": 0.8, "s": None, "noun": None,
                            "lead_f": None})
            t += step
    return sorted(out, key=lambda c: c["t"])


def events_for(t0: float, t1: float, words: list, sents: list, used: set) -> list:
    """Planned in-shot changes for a long shot (Law 4): build steps on clause starts, labels on names/numbers,
    beats on uncut sentence starts; a camera beat where nothing is said. Gaps <= HOLD_MAX."""
    pts = []
    for s in sents:
        if s["t1"] < t0 or s["t0"] > t1:
            continue
        if s["i0"] not in used and t0 + 0.5 < s["t0"] < t1 - 0.3:
            pts.append((s["t0"], "beat", s["noun"]))
        for k in s["clauses"]:
            pts.append((words[k]["s"], "build", words[k]["w"]))
        for a, _b in s["names"]:
            pts.append((words[a]["s"], "label", words[a]["w"]))
        for k in s["numbers"]:
            pts.append((words[k]["s"], "number", words[k]["w"]))
    pts = sorted(p for p in pts if t0 + 0.5 < p[0] < t1 - 0.3)
    ev, last = [], t0
    while t1 - last > HOLD_MAX:
        win = [p for p in pts if last + 1.0 <= p[0] <= last + HOLD_MAX]
        if win:
            p = win[-1] if len(win) == 1 or win[-1][0] - last <= 3.0 else max((q for q in win if q[0] - last <= 3.0),
                                                                              key=lambda q: q[0], default=win[0])
            ev.append({"t": round(p[0], 3), "kind": p[1], "word": p[2].strip(",.;:!?\"“”'")})
            last = p[0]
        else:
            last = last + 3.0
            ev.append({"t": round(last, 3), "kind": "camera", "word": None})
    return ev


# ---------------------------------------------------------------- roles -> transitions (§5.2), joins (§4), steps (§6)
FAMILIES = ("HARD-ONLY", "PUNCTUATED", "SOFT-HUB", "FAST")
ROLE_TX = {   # role: (HARD-ONLY, PUNCTUATED, SOFT-HUB, FAST); "a|b" = the style's K5 punctuation picks, else a
    "plain": ("cut", "cut", "cut", "cut"),
    "paragraph": ("cut+drop", "film_burn|blur_cut", "plate_dip", "breath_frame"),
    "turn": ("cut+register", "turn_dip", "plate_dip", "strobe"),
    "chapter": ("drop_restart", "black_build|black_reset", "time_card_plate", "leak_burst"),
    "time": ("blink", "time_dissolve", "linear_dissolve", "flash_out"),
    "memory": ("whip_smear", "flash_ramp|crt_on", "container_swap", "negative_flash"),
    "scale": ("cut", "glitch_block", "zoom_node", "punch_in"),
    "reveal": ("cut_into_event", "leak_flash|white_burn", "zoom_node", "hero_word"),
    "reality": ("cut", "strobe4", "slow_push", "strobe"),
    "cold_open_end": ("flash_dissolve", "black_boom", "dip_true_black", "black_white_burn"),
}
HARDISH = ("cut", "cut+drop", "cut+register", "drop_restart", "cut_into_event")    # a hard cut (+ sound event)
CAP_S = {"HARD-ONLY": 200.0, "PUNCTUATED": 15.0, "SOFT-HUB": 0.0, "FAST": 1.6}     # min s between specials
SOFT_ROLES = ("paragraph", "turn", "chapter", "time", "memory", "scale", "reveal", "cold_open_end")


def role_of(c: dict, s: dict | None, t_intro: float, intro_cut: float | None) -> str:
    if c["kind"] == "open":
        return "open"
    if intro_cut is not None and abs(c["t"] - intro_cut) < 1e-6:
        return "cold_open_end"
    if s is None or c["kind"] in ("gap", "burst", "list", "noun", "name", "clause"):
        return "plain"
    if c.get("k") != s["i0"] and c["kind"] != "punch":
        return "plain"
    head = " ".join(s["text"].split()[:10])
    if s.get("chapter"):
        return "chapter"
    if s["time_skip"]:
        return "time"
    if s["turn"]:
        return "turn"
    if MEMORY.search(head):
        return "memory"
    if "REVEAL" in s.get("beats", []) or REVEAL.search(head):
        return "reveal"
    if s["n"] <= 8 and REALITY.search(s["text"]):
        return "reality"
    if s.get("para"):
        return "paragraph"
    return "plain"


def transitions(shots: list, family: str, punct: list) -> None:
    """Pick the id by role and family, then enforce the family's density cap (HARD-ONLY <= 3 specials / 10 min,
    PUNCTUATED >= 15 s apart and film burns >= 45 s apart, FAST >= 1.6 s) and never the same special twice in a
    row; a special that does not fit falls back to the family's hard cut."""
    fi = FAMILIES.index(family) if family in FAMILIES else 1
    last_t, last_id, burns, n10 = -999.0, None, -999.0, []
    for sh in shots:
        role = sh.get("role", "plain")
        tx = ROLE_TX.get(role, ROLE_TX["plain"])[fi]
        if "|" in tx:
            opts = tx.split("|")
            pick = [o for o in opts if o in punct] or opts
            tx = next((o for o in pick if o != last_id), pick[0])
        special = tx not in HARDISH
        if family == "SOFT-HUB" and role in SOFT_ROLES:
            special = True
        if special:
            t = sh["t0"]
            n10 = [x for x in n10 if t - x < 600]
            ok = t - last_t >= CAP_S.get(family, 15.0) and (tx != last_id or family == "SOFT-HUB")
            if family == "HARD-ONLY":
                ok = len(n10) < 3 and role in ("cold_open_end", "chapter", "reveal", "memory", "time")
            if tx == "film_burn" and t - burns < 45:
                ok = False
            if role in ("cold_open_end", "chapter"):
                ok = True
            if not ok:
                tx = ROLE_TX["plain"][fi] if family != "SOFT-HUB" else "cut"
            else:
                last_t, last_id = t, tx
                n10.append(t)
                burns = t if tx == "film_burn" else burns
        sh["transition"] = tx


def joins(shots: list, sents: list, knobs: dict, scenes: list) -> None:
    """The 12 join kinds (§4) on seams only, ~1 per 1-3 min: never two joins < 40 s apart, never the same id < 60 s.
    MC2/MC3 need the 3D option (or MC2's 2D path: the photo becoming a print on a desk)."""
    last_any, last_id = -999.0, {}
    texts = {}
    for sh in shots:
        sh["join"] = "cut"
        s = sents[sh["sentence"]] if sh.get("sentence") is not None else None
        role, t = sh.get("role", "plain"), sh["t0"]
        want = None
        if sh["kind"] == "punch":
            want = "MC1"                                           # axial punch-in on the punch word
        elif s is not None and sh["kind"] in ("sentence", "turn", "time_skip", "punch"):
            key = _norm(s["text"])
            if key in texts and len(key) > 12:
                want = "MC9"                                       # the same line, another reality
            texts.setdefault(key, t)
            if want is None and s is sents[-1]:
                want = "MC11"                                      # bookend: the last image answers the first
            elif want is None and "CALLBACK" in s.get("beats", []):
                want = "MC11"
            elif want is None and role == "chapter":
                want = "MC2" if knobs.get("three_d") else "MC2_2d"  # the chapter's hero object changes reality
            elif want is None and role == "reveal" and sh.get("transition") in ("leak_flash", "white_burn"):
                want = "MC7"
            elif want is None and role == "memory" and knobs["family"] == "SOFT-HUB":
                want = "MC8"
            elif want is None and s["stype"] in ("person", "name") and any(
                    tool == "map" and e0 <= t <= e1 + 1.0 for e0, e1, tool, _w in scenes):
                want = "MC5"                                       # the map's mark becomes the person's card
            elif want is None and s["seq"] == "EVIDENCE" and role != "plain":
                want = "MC10"                                      # J-cut: their voice before their picture
        elif sh["kind"] == "name" and sh["t0"] < knobs.get("_t_intro", 60) and "barrage" in knobs["bursts"]:
            want = "MC4"
        elif sh["kind"] == "gap" and shots.index(sh) and shots[shots.index(sh) - 1]["kind"] == "gap":
            want = "MC6" if knobs["family"] != "SOFT-HUB" else None
        if want and t - last_any >= 40 and t - last_id.get(want, -999) >= 60:
            sh["join"] = want
            last_any, last_id[want] = t, t


def stepped(shots: list, knobs: dict, t_intro: float) -> None:
    """K6 step scope: S1 designed cards at 12 fps, S2 the whole composite on the cold open's first ~18 % and one
    reveal per chapter, S3 archive stills on twos, S4 native cadence kept."""
    scope, done_ch = knobs.get("step", "S0"), set()
    for sh in shots:
        st = None
        hint = sh.get("source_hint") or ""
        if scope == "S1" and hint.split(":")[0] in ("graphic", "card", "date", "label", "list_item"):
            st = {"scope": "S1", "fps": 12}
        elif scope == "S2":
            ch = sh.get("chapter_ix", 0)
            if sh["t1"] <= 0.18 * t_intro + 0.5 or (sh.get("role") == "reveal" and ch not in done_ch):
                st = {"scope": "S2", "fps": 12, "pattern": [3, 2]}
                if sh.get("role") == "reveal":
                    done_ch.add(ch)
        elif scope == "S3" and hint.split(":")[0] in ("photo", "archive", "era_scene"):
            st = {"scope": "S3", "fps": 12}
        elif scope == "S4":
            st = {"scope": "S4", "native": True}
        sh["stepped"] = st


def source_hint(sh: dict, s: dict | None, scenes: list) -> str:
    """What the picture should be (§8.2), for the footage picker / director; a director scene wins."""
    for e0, e1, tool, w in scenes:
        if e0 - 0.3 <= sh["t0"] < e1:
            return f"{tool}:{w[:40]}"
    k = sh["kind"]
    if k in ("gap", "burst"):
        return "breath" if sh.get("noun") in (None, "breath") else f"montage:{sh['noun']}"
    if s is None:
        return "broll"
    if k == "list":
        return f"list_item:{sh['noun']}"
    if k == "name":
        return f"named:{sh['noun']}"
    if k == "time_skip" or s["stype"] == "date":
        return f"era_scene:{s['noun']}"
    if k == "punch":
        return f"punch:{sh['noun']}"
    return {"number": "graphic:number", "person": "photo:person", "name": "photo:named", "question": "hold:evidence",
            "quote": "document:quote", "list": "montage:list"}.get(s["stype"], f"broll:{s['noun']}")


# ---------------------------------------------------------------- label timing (§3.2, VISUAL_SYSTEMS §5.4)
UNITS = set("percent per cent dollars dollar euros pounds people years months days hours km miles tons tonnes "
            "procent procenta lidí let roků dolarů korun osób lat złotych prozent menschen jahre".split())


def sync_labels(words: list, sents: list, cut_at: dict) -> list:
    """When on-screen text must land: numbers readable ON the spoken number (label starts on the acoustic onset,
    complete <= +0.3 s; a counter rolls 0.6-1.2 s and LANDS on the onset), dates with the era's cut, names: the
    person's picture by -8 f, the name text complete by the end of the spoken name, list text leads 0.1-0.25 s."""
    out, seen = [], set()
    for si, s in enumerate(sents):
        for k in s["numbers"]:
            j = k
            while j + 1 <= s["i1"] and (onset.is_number(words[j + 1]["w"]) or _norm(words[j + 1]["w"]) in UNITS):
                j += 1
            on, txt = words[k]["s"], " ".join(words[x]["w"] for x in range(k, j + 1)).strip(",.;:!?")
            if j == k and _norm(words[k]["w"]) in ("one", "jeden", "jedna", "jedno", "eins", "ein", "eine", "jeden"):
                continue                                   # "one of", "jeden z": an article, not a number to show
            if re.fullmatch(r"1\d{3}|20\d{2}", _norm(words[k]["w"])):
                out.append({"t": on, "kind": "date", "text": txt, "start": round(cut_at.get(si, on - 0.1), 3),
                            "until": round(on + 2.2, 3)})
            else:
                out.append({"t": on, "kind": "number", "text": txt, "start": round(on, 3),
                            "readable_by": round(on + 0.3, 3), "counter": [round(on - 0.9, 3), round(on, 3)]})
        for a, b in s["names"]:
            key = " ".join(_norm(words[x]["w"]) for x in range(a, b + 1))
            if key in seen:
                continue
            seen.add(key)
            on = words[a]["s"]
            out.append({"t": on, "kind": "name", "text": " ".join(words[x]["w"] for x in range(a, b + 1)).strip(",.;:"),
                        "picture_by": round(on - 8 * F, 3), "start": round(on, 3), "done_by": round(words[b]["e"], 3)})
        for k in s["list"]:
            out.append({"t": words[k]["s"], "kind": "list_text", "text": words[k]["w"].strip(",.;:"),
                        "start": round(words[k]["s"] - 0.15, 3)})
    return sorted(out, key=lambda x: x["t"])


# ---------------------------------------------------------------- the plan
LIFE_FLASH = [2, 2, 4, 2, 4, 3, 3, 2, 3, 2, 1, 2, 3, 2, 4, 3, 1, 4, 1, 4, 2, 1, 3, 1, 1, 4, 1, 3, 2, 9, 1]


def _sentence_at(sents: list, t: float):
    for i, s in enumerate(sents):
        if s["t0"] - 0.45 <= t < s["t1"]:
            return i
    nxt = [i for i, s in enumerate(sents) if s["t0"] >= t]
    return nxt[0] if nxt and sents[nxt[0]]["t0"] - t < 1.0 else None


def build_plan(job, style: str | None = None, intro_end: float | None = None, cache_dir=None,
               knobs_over: dict | None = None) -> dict:
    job = Path(job)
    words = onset.job_words(job, cache_dir=cache_dir)
    if not words:
        raise ValueError(f"{job}: no words")
    lang = lang_of(words, job)
    marks = script_marks(job, words)
    sents = sentences(words, lang, marks)
    if not marks:                                          # pause-guessed chapters: at most one per 150 s
        last = -999.0
        for x in sents:
            if x["chapter"]:
                if x["t0"] - last < 150:
                    x["chapter"] = False
                else:
                    last = x["t0"]
    chapters_from_json(job, sents)
    beats_marks(job, sents)
    knobs = knobs_for(job, style)
    knobs.update({k: v for k, v in (knobs_over or {}).items() if k in DEFAULT or k == "intro_end"})
    if intro_end is not None:
        knobs["intro_end"] = float(intro_end)
    dur = words[-1]["e"] + 0.5
    t_intro, preset = intro_window(sents, knobs, dur, job)
    knobs["_t_intro"] = t_intro
    lead = knobs["lead"] if isinstance(knobs["lead"], (int, float)) else LEAD_F.get(knobs["lead"], -3)
    cands = candidates(words, sents, knobs, lang)
    body0 = next((i for i, s in enumerate(sents) if s["t0"] >= t_intro - 0.3), None)
    if body0 is not None:                                  # the cold open ends ON a device: in the seam gap when
        s = sents[body0]                                   # there is one (y14 1:27.96), else on the body's 1st line
        t_dev = _cut_in_breath(words, s["i0"], lead)
        if body0 and s["t0"] - sents[body0 - 1]["t1"] >= GAP_PICTURE:
            t_dev = sents[body0 - 1]["t1"] + 0.3
        cands.append({"t": round(t_dev, 3), "k": s["i0"] if t_dev >= s["t0"] - 0.5 else None, "kind": "intro_end",
                      "prio": 1.0, "s": body0, "noun": s["noun"], "lead_f": lead})
    if knobs.get("intro_shape") == "A" and sents:          # nuclear hook: a life-flash under sentence 1
        t, end = 0.0, min(3.0, sents[0]["t1"])
        for fr in LIFE_FLASH:
            t += fr * F
            if t >= end - 0.2:
                break
            cands.append({"t": round(t, 3), "k": None, "kind": "burst", "prio": 1.0, "s": 0, "noun": "life_flash",
                          "lead_f": None, "burst": "life_flash"})
    cuts = select([c for c in cands if c["kind"] != "burst"], sents, words, knobs, t_intro, dur)
    cuts = sorted(cuts + [c for c in cands if c["kind"] == "burst"], key=lambda c: c["t"])
    cuts = fill_gaps(cuts, words, knobs, t_intro)
    dedup = []
    for c in cuts:
        if c["t"] <= F:
            continue
        if dedup and c["t"] - dedup[-1]["t"] < (F if c["kind"] == "burst" else MIN_INSERT * 0.5):
            if c["kind"] in FORCED and dedup[-1]["kind"] not in FORCED:
                dedup[-1] = c                                  # a forced device wins its slot
            continue
        dedup.append(c)
    intro_cut = next((c["t"] for c in dedup if c["kind"] == "intro_end"), None)
    chapter_t = sorted(s["t0"] for s in sents if s.get("chapter"))
    scenes = director_scenes(job)
    bounds = [{"t": 0.0, "kind": "open", "k": 0, "s": 0, "noun": sents[0]["noun"] if sents else None}] + dedup
    shots, used = [], {c["k"] for c in dedup if c.get("k") is not None}
    for i, c in enumerate(bounds):
        t0, t1 = c["t"], (bounds[i + 1]["t"] if i + 1 < len(bounds) else dur)
        si = c["s"] if c.get("s") is not None else _sentence_at(sents, t0 + 0.05)
        s = sents[si] if si is not None else None
        sh = {"t0": round(t0, 3), "t1": round(t1, 3), "kind": c["kind"], "sentence": si,
              "noun": c.get("noun") or (s["noun"] if s else None), "source_hint": None, "join": "cut",
              "transition": "cut", "stepped": None, "role": role_of(c, s, t_intro, intro_cut),
              "chapter_ix": sum(1 for t in chapter_t if t <= t0 + 0.5), "lead_f": c.get("lead_f")}
        if c.get("burst"):
            sh["burst"] = c["burst"]
        if c.get("hold"):
            sh["designed_hold"] = True
        if c.get("k") is not None and c["kind"] != "burst":
            sh["word"] = {"i": c["k"], "w": words[c["k"]]["w"], "onset": words[c["k"]]["s"],
                          "whisper": words[c["k"]].get("s_whisper")}
            sh["breath_f"] = round((words[c["k"]]["s"] - prev_end(words, c["k"])) * FPS, 1)
        if t1 - t0 > HOLD_MAX:
            sh["events"] = events_for(t0, t1, words, sents, used)
        shots.append(sh)
    transitions(shots, knobs["family"], knobs.get("punctuation") or [])
    joins(shots, sents, knobs, scenes)
    for sh in shots:
        sh["source_hint"] = source_hint(sh, sents[sh["sentence"]] if sh["sentence"] is not None else None, scenes)
    stepped(shots, knobs, t_intro)
    cut_at = {sh["sentence"]: sh["t0"] for sh in shots if sh["kind"] == "time_skip"}
    holds = [{"t0": sh["t0"], "t1": sh["t1"], "events": sh["events"]} for sh in shots if sh.get("events") is not None]
    return {"version": 1, "engine": "v6", "shape": knobs.get("intro_shape", "B"), "body": knobs.get("body"),
            "lead_f": lead, "fps": FPS, "lang": lang, "duration": round(dur, 3),
            "knobs": {k: v for k, v in knobs.items() if not k.startswith("_")},
            "intro": {"preset": preset, "t0": 0.0, "t1": round(t_intro, 3), "shape": knobs.get("intro_shape"),
                      "ends_on": next((sh["transition"] for sh in shots if sh["role"] == "cold_open_end"), None)},
            "shots": shots, "holds": holds, "sync": sync_labels(words, sents, cut_at),
            "sentences": [{"t0": round(s["t0"], 3), "t1": round(s["t1"], 3), "text": s["text"], "pause": s["pause"],
                           "seq": s["seq"],
                           "stype": s["stype"], "turn": s["turn"], "time_skip": s["time_skip"], "para": s["para"],
                           "chapter": s["chapter"], "beats": s["beats"]} for s in sents]}


# ---------------------------------------------------------------- stats (§16 on the PLAN; the same numbers on a ref's real cuts)
def cut_stats(cuts: list, sents: list, dur: float, t_intro: float = 0.0) -> dict:
    """Rhythm numbers of any cut list (seconds) against the sentence onsets of the same word clock."""
    c = np.array(sorted(x for x in cuts if 0.0 < x < dur))
    on = np.array([s["t0"] for s in sents if s["t0"] > 2.0])
    pz = np.array([s["pause"] for s in sents if s["t0"] > 2.0])
    win = np.histogram(c, bins=np.arange(0.0, dur + 10.0, 10.0))[0] if c.size else np.zeros(1)
    shots = np.diff(np.concatenate([[0.0], c, [dur]]))
    hit = np.array([bool(((c >= t - 0.4) & (c <= t + 0.15)).any()) for t in on]) if on.size else np.zeros(0, bool)
    lead = np.array([(c[np.argmin(np.abs(c - t))] - t) * FPS for t in on
                     if c.size and -0.4 <= c[np.argmin(np.abs(c - t))] - t <= 0.15])
    near = float(np.mean([np.min(np.abs(on - x)) <= 0.15 for x in c])) if c.size and on.size else 0.0
    pc = {}
    for name, lo, hi in (("<0.3", 0, 0.3), ("0.3-0.7", 0.3, 0.7), ("0.7-1.5", 0.7, 1.5), (">=1.5", 1.5, 99)):
        m = (pz >= lo) & (pz < hi)
        pc[name] = (round(float(hit[m].mean()), 2) if m.any() else None, int(m.sum()))
    intro = c[c < t_intro] if t_intro else c[:0]
    body = c[c >= t_intro] if t_intro else c
    return {"cuts": int(c.size), "per_min": round(c.size / (dur / 60.0), 1),
            "per10": {"median": float(np.median(win)), "p10": float(np.percentile(win, 10)),
                      "p90": float(np.percentile(win, 90)), "zero_share": round(float((win == 0).mean()), 2)},
            "shot": {"median": round(float(np.median(shots)), 2), "p10": round(float(np.percentile(shots, 10)), 2),
                     "p90": round(float(np.percentile(shots, 90)), 2)},
            "sentence_starts_cut": round(float(hit.mean()), 2) if hit.size else None, "by_pause": pc,
            "cuts_at_sentence_onset": round(near, 2),
            "lead_f": {"median": round(float(np.median(lead)), 1), "p25": round(float(np.percentile(lead, 25)), 1),
                       "p75": round(float(np.percentile(lead, 75)), 1), "n": int(lead.size)} if lead.size else None,
            "intro_per_min": round(intro.size / (t_intro / 60.0), 1) if t_intro else None,
            "body_per_min": round(body.size / ((dur - t_intro) / 60.0), 1) if dur > t_intro else None}


def plan_checks(plan: dict) -> dict:
    """§16 acceptance tests that can run on the plan alone."""
    shots, k2 = plan["shots"], plan["lead_f"]
    hv, short, sent_leads, last_word = [], 0, [], 0
    for i, sh in enumerate(shots):
        d = sh["t1"] - sh["t0"]
        in_burst = sh["kind"] == "burst" or (i + 1 < len(shots) and shots[i + 1]["kind"] == "burst")
        if d > HOLD_MAX:
            pts = [sh["t0"]] + [e["t"] for e in sh.get("events") or []] + [sh["t1"]]
            if max(np.diff(pts)) > HOLD_MAX + 0.01:
                hv.append(sh["t0"])
        if d < MIN_INSERT - 0.01 and not in_burst and sh is not shots[-1]:
            short += 1
        if sh["kind"] == "sentence" and sh.get("word") and sh.get("breath_f", 99) >= abs(k2) + 2:
            sent_leads.append((sh["t0"] - sh["word"]["onset"]) * FPS)          # only where the breath allows it
        if sh["kind"] == "sentence" and sh.get("breath_f", 99) < abs(k2) + 2:
            last_word += 1
    tx = [sh["transition"] for sh in shots[1:]]
    hard = sum(1 for t in tx if t in HARDISH)
    jn = {}
    for sh in shots:
        if sh["join"] != "cut":
            jn[sh["join"]] = jn.get(sh["join"], 0) + 1
    med = float(np.median(sent_leads)) if sent_leads else None
    return {"hold_violations": len(hv), "hold_violation_at": hv[:5], "short_shots": short, "no_breath_cuts": last_word,
            "sentence_cut_lead_median_f": round(med, 1) if med is not None else None,
            "k2_band_ok": med is not None and abs(med - k2) <= 2.0, "hard_share": round(hard / max(1, len(tx)), 3),
            "specials": {t: tx.count(t) for t in sorted(set(tx)) if t not in HARDISH}, "joins": jn,
            "holds": len(plan["holds"]), "events": sum(len(h["events"]) for h in plan["holds"])}


def report(plan: dict, ref_cuts: list | None = None) -> str:
    sents, dur, ti = plan["sentences"], plan["duration"], plan["intro"]["t1"]
    ps = cut_stats([sh["t0"] for sh in plan["shots"][1:]], sents, dur, ti)
    ck = plan_checks(plan)
    rows = [("cuts / min", "per_min"), ("cuts per 10 s (median)", ("per10", "median")),
            ("cuts per 10 s (p10-p90)", None), ("10-s windows with 0 cuts", ("per10", "zero_share")),
            ("median shot (s)", ("shot", "median")), ("sentence starts with a cut", "sentence_starts_cut"),
            ("cuts within 0.15 s of a sentence onset", "cuts_at_sentence_onset"),
            ("lead at sentence starts (f, median)", ("lead_f", "median")), ("intro cuts / min", "intro_per_min"),
            ("body cuts / min", "body_per_min")]
    rs = cut_stats(ref_cuts, sents, dur, ti) if ref_cuts else None

    def g(d, key):
        if d is None:
            return "-"
        if key is None:
            return f"{d['per10']['p10']:.0f}-{d['per10']['p90']:.0f}"
        if isinstance(key, tuple):
            sub = d.get(key[0])
            v = sub.get(key[1]) if sub else None
        else:
            v = d.get(key)
        return "-" if v is None else str(v)
    L = [f"edit plan: {len(plan['shots'])} shots over {dur / 60:.1f} min, shape {plan['shape']} / body {plan['body']},"
         f" lead {plan['lead_f']} f, intro {plan['intro']['preset']} 0-{ti:.1f} s ending on {plan['intro']['ends_on']}",
         f"{'metric':42s} {'plan':>12s} {'reference':>12s}"]
    for name, key in rows:
        L.append(f"{name:42s} {g(ps, key):>12s} {g(rs, key) if rs else '':>12s}")
    L.append("sentence starts cut, by pause before: plan " + json.dumps(ps["by_pause"])
             + ("  ref " + json.dumps(rs["by_pause"]) if rs else ""))
    L.append(f"hold rule (Law 4): {ck['hold_violations']} violations in {ck['holds']} holds ({ck['events']} planned"
             f" events); shots < 0.6 s outside bursts: {ck['short_shots']}; sentence-cut lead median "
             f"{ck['sentence_cut_lead_median_f']} f where the breath allows it (K2 band +-2 f: "
             f"{'OK' if ck['k2_band_ok'] else 'OFF'}); {ck['no_breath_cuts']} sentence cuts with no breath (on the onset)")
    L.append(f"transitions: hard share {ck['hard_share']:.1%}, specials {ck['specials']}; joins {ck['joins']}")
    return "\n".join(L)


# ---------------------------------------------------------------- integration helpers (see v6/HOOKS/editplan.md)
# plan transition id -> the nearest recipe that devices.TRANSITIONS already has (None = hard cut until devices.py
# gains the measured recipe of EDIT_GRAMMAR §5.1)
DEVICE_NOW = {"flash_dissolve": "flash_white", "white_burn": "flash_white", "flash_ramp": "flash_white",
              "leak_flash": "leak_burst", "film_burn": "leak_burst", "leak_burst": "leak_burst",
              "turn_dip": "dip_black", "black_build": "dip_black", "black_reset": "dip_black", "black_boom": "dip_black",
              "time_dissolve": "dip_black", "plate_dip": "dip_black", "dip_true_black": "dip_black",
              "whip_smear": "whip_blur", "zoom_node": "zoom_through", "glitch_block": "glitch_slice", "crt_on": "crt_off"}


def load_plan(job) -> dict | None:
    """job/edit_plan.json when it is newer than the words it was planned on, else None."""
    job = Path(job)
    p = job / "edit_plan.json"
    if not p.exists():
        return None
    try:
        src = onset.job_paths(job)["words"]
        if src.stat().st_mtime > p.stat().st_mtime + 1:
            return None
    except (FileNotFoundError, OSError):
        pass
    return _read_json(p)


def cut_marks(plan: dict) -> list:
    """Every planned cut (s), for make_video._phrase_marks: where a literal-footage cut may land."""
    return sorted({round(float(sh["t0"]), 2) for sh in (plan or {}).get("shots", [])[1:]})


def snap_labels(labels: list, plan: dict, window: float = 1.5) -> tuple:
    """Director labels [{t, dur, text, ...}] checked against the plan's label clock (§3.2): a LATE label moves to
    its sync start (a number readable ON the spoken number, a name text starting on the name, a date with its
    era's cut); one > 1.5 s early moves to -0.9 s. Returns (labels, moved); moved ones keep `t_v5`."""
    sync, out, moved = (plan or {}).get("sync") or [], [], 0
    toks = lambda s: {_norm(x) for x in re.split(r"[\s/,.-]+", str(s)) if len(_norm(x)) >= 2}
    for lb in labels or []:
        lb = dict(lb)
        try:
            t = float(lb.get("t"))
        except (TypeError, ValueError):
            out.append(lb)
            continue
        lt = toks(lb.get("text", "")) | toks(lb.get("sub", ""))
        best = None
        for sy in sync:
            if abs(sy["t"] - t) <= window and (toks(sy["text"]) & lt):
                if best is None or abs(sy["t"] - t) < abs(best["t"] - t):
                    best = sy
        if best is not None:
            start = float(best.get("start", best["t"]))
            # only LATE labels move (Law 1 / §3.2); an early one is anticipation the eye needs (VISUAL_SYSTEMS §5.4:
            # names 0.7-1.5 s, numbers 0.3-0.9 s ahead) unless it is more than 1.5 s ahead of its word
            new = start if t > start + 0.02 else (start - 0.9 if t < start - 1.5 else None)
            if new is not None:
                lb["t"], lb["t_v5"] = round(new, 3), t
                moved += 1
        out.append(lb)
    return out, moved


def ref_cut_times(job: Path, hard_only: bool = True) -> list | None:
    """A stylecopy reference's own cuts (frame-exact cuts_exact.json next to the plan if present, else measure.json)."""
    for p in (Path(job, "cuts_exact.json"),):
        d = _read_json(p)
        if d:
            return [c["t"] for c in d["cuts"] if not hard_only or c.get("kind") == "cut"]
    m = _read_json(Path(job, "measure.json"))
    if m and m.get("cuts", {}).get("list"):
        return [c["t"] for c in m["cuts"]["list"] if not hard_only or c.get("kind") == "cut"]
    return None


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Frontier v6 edit plan: JOB -> edit_plan.json + stats")
    ap.add_argument("job")
    ap.add_argument("--style", help="style name (styles/<S>.json look.v6.edit) or ref:y14 / ref:y07 / ref:y12 / ref:y02")
    ap.add_argument("--out", help="output folder (default: the job folder)")
    ap.add_argument("--intro-end", type=float, help="end of the cold open (s); default from beats/chapters/length")
    ap.add_argument("--ref-cuts", help="a cuts_exact.json / measure.json to compare against (refs)")
    ap.add_argument("--all-cuts", action="store_true", help="compare against every reference transition, not only hard cuts")
    ap.add_argument("--knobs", help='JSON overrides, e.g. {"step": "S2", "family": "SOFT-HUB"}')
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)
    job = Path(a.job).expanduser()
    out = Path(a.out).expanduser() if a.out else job
    out.mkdir(parents=True, exist_ok=True)
    plan = build_plan(job, a.style, a.intro_end, cache_dir=out, knobs_over=json.loads(a.knobs) if a.knobs else None)
    ref = None
    if a.ref_cuts:
        d = _read_json(Path(a.ref_cuts), {}) or {}
        lst = d.get("cuts", {}).get("list") if isinstance(d.get("cuts"), dict) else d.get("cuts")
        ref = [c["t"] for c in lst or [] if a.all_cuts or c.get("kind") == "cut"]
    elif Path(job, "ref").is_dir():
        ref = ref_cut_times(out, not a.all_cuts) or ref_cut_times(job, not a.all_cuts)
    plan["stats"] = {"plan": cut_stats([sh["t0"] for sh in plan["shots"][1:]], plan["sentences"], plan["duration"],
                                       plan["intro"]["t1"]), "checks": plan_checks(plan)}
    if ref:
        plan["stats"]["reference"] = cut_stats(ref, plan["sentences"], plan["duration"], plan["intro"]["t1"])
    (out / "edit_plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    txt = report(plan, ref)
    (out / "edit_plan.stats.txt").write_text(txt + "\n", encoding="utf-8")
    if not a.quiet:
        print(txt)
        print("wrote", out / "edit_plan.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
