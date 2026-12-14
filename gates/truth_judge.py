"""gates/truth_judge.py — the checks of the on-screen text truth gate: deterministic rules first (numbers, dates, quotes,
names, places against the script and FACTS, the narration around the moment), then one strict Claude call per ~60
strings for the rest; a fix is kept only when it passes the same deterministic rules (built from the script's words)."""
import re
from pathlib import Path

from .truth_text import Corpus, content, contains_run, day_months, numbers, quote_found, stem, tokens

NAMEY = {"name", "who", "place", "label", "byline", "outlet", "maker"}
QUOTEY = {"quote"}
ATTR = {"who", "role", "year", "date", "source", "outlet", "byline", "sub", "subtitle", "context", "unit", "note",
        "place", "title", "maker", "name", "k", "prefix", "suffix", "time", "text2"}
ATTRIB = {"source", "outlet", "byline", "year", "date", "who", "role", "time"}   # cleared or dropped, never re-guessed
PLACEY = {"place"}


def facts_files(job: Path, extra=()) -> list:
    """the research a job's texts may rest on: FACTS.md / facts.md / research*.md / research/*.md in the job, plus the
    paths in FRONTIER_TRUTH_FACTS (os.pathsep) and job/truth_facts.txt (one path a line)"""
    import os
    job, out = Path(job), []
    for n in ("FACTS.md", "facts.md", "research.md", "RESEARCH.md", "FACTCHECK.md"):
        if (job / n).is_file():
            out.append(job / n)
    for d in (job / "research",):
        if d.is_dir():
            out += sorted(p for p in d.glob("*.md") if p.is_file())
    listed = list(extra) + [x for x in os.environ.get("FRONTIER_TRUTH_FACTS", "").split(os.pathsep) if x.strip()]
    try:
        listed += [ln.strip() for ln in (job / "truth_facts.txt").read_text(encoding="utf-8").splitlines() if ln.strip()]
    except OSError:
        pass
    for x in listed:
        p = Path(os.path.expanduser(x))
        if p.is_file():
            out.append(p)
    uniq, seen = [], set()
    for p in out:                                    # FACTS.md and facts.md are one file on macOS
        try:
            st = p.stat()
        except OSError:
            continue
        if (st.st_dev, st.st_ino) not in seen:
            seen.add((st.st_dev, st.st_ino))
            uniq.append(p)
    return uniq


class Facts:
    """FACTS as chunks for retrieval (each bullet / short paragraph, with its section head)"""

    def __init__(self, paths: list):
        self.chunks, head = [], ""
        for p in paths:
            try:
                lines = Path(p).read_text(encoding="utf-8").splitlines()
            except OSError:
                continue
            buf = []
            for ln in lines + [""]:
                if ln.startswith("#"):
                    head = ln.strip("# ").strip()[:80]
                if not ln.strip() or ln.lstrip().startswith(("- ", "* ", "#")) or sum(len(b) for b in buf) > 700:
                    if buf:
                        self.chunks.append((head, " ".join(buf)[:900]))
                    buf = []
                if ln.strip() and not ln.startswith("#"):
                    buf.append(ln.strip())
        self.text = "\n".join(c for _, c in self.chunks)
        self.corpus = Corpus(self.text)
        self.ctoks = [set(tokens(c)) for _, c in self.chunks]
        df = {}
        for s in self.ctoks:
            for w in s:
                df[w] = df.get(w, 0) + 1
        n = max(1, len(self.chunks))
        import math
        self.idf = {w: math.log(1 + n / c) for w, c in df.items()}

    def top(self, query: str, k: int = 3) -> list:
        q = set(content(query)) | {x for x in numbers(query) if len(x) >= 2}
        q = {w for w in q if w in self.idf}
        if not q:
            return []
        sc = [(sum(self.idf[w] for w in q if w in s), i) for i, s in enumerate(self.ctoks)]
        sc = [x for x in sc if x[0] > 0]
        sc.sort(reverse=True)
        return [i for _, i in sc[:k]]


def det(row: dict, text: str, S: Corpus, F: Corpus, local: str) -> tuple:
    """(status, hard reasons, flags): 'echo' = the narration around it says it word for word; 'fail' = a hard rule
    broke; 'check' = for the judge. A flag starting with '!' is strong: without a judge it fails the string."""
    field = next((k for k in reversed(row["sub"]) if isinstance(k, str)), "")
    quote = field in QUOTEY or (row["kind"] == "pull" and field == "text")
    ltoks = tokens(local)
    # a heading / label line the narration says right there, word for word, passes at once; an attribute (who, year,
    # source, place, unit...) is judged even then — "2013" said nearby is not the year of this quote
    attr = field in ATTR and not (row["tool"] in ("label", "intro") and field in ("text", "name"))
    if not quote and not attr and row["tool"] != "map" and tokens(text) and contains_run(ltoks, tokens(text)):
        return "echo", [], []
    if numbers(text) and not content(text) and numbers(text) <= numbers(local) and not quote \
            and field not in ("year", "date", "time"):
        return "echo", [], []                        # a figure the narration says right here ("a million" = £1,000,000)
    if row["tool"] == "map" and field in ("name", "label") and content(text) and numbers(text) <= (S.nums | F.nums):
        lv = {stem(w) for w in ltoks}
        said = [w for w in content(text) if stem(w) in lv or w in lv]
        if len(said) >= max(1, 0.6 * len(content(text))):
            return "echo", [], []                    # the narration names this map place right here
    hard, flags = [], []
    lnums = numbers(local)
    for n in sorted(numbers(text)):
        if n in S.nums:
            if n not in lnums and not (len(n) == 4 and n.isdigit()):
                flags.append(f"number {n} is said elsewhere in the script, not here")
        elif n in F.nums:
            flags.append(f"!number {n} is only in FACTS")
        else:
            hard.append(f"number {n} is in neither the script nor FACTS")
    ldm = day_months(local)
    for d, m in sorted(day_months(text)):
        if (d, m) in S.dms:
            if (d, m) not in ldm:
                flags.append(f"date {d}/{m} is said elsewhere in the script, not here")
        elif (d, m) in F.dms:
            flags.append(f"!date {d}/{m} is only in FACTS")
        else:
            hard.append(f"date {d}/{m} is in neither the script nor FACTS")
    if quote:
        if quote_found(text, S.quotes):
            pass
        elif quote_found(text, F.quotes):
            flags.append("!quoted only in FACTS, never in the script")
        else:
            hard.append("not a passage the script or FACTS quote word for word")
    miss = S.has_words(text)
    if miss:
        none = F.has_words(" ".join(miss)) if F.toks else miss
        only_f = [w for w in miss if w not in none]
        caps = {w.lower() for w in re.findall(r"(?<!^)(?<![.!?] )\b[A-Z][a-z]{2,}", text)}
        namey = field in NAMEY or row["tool"] == "map" or row["kind"] == "name"
        names = [w for w in none if namey or w in caps]
        if names:
            hard.append("name/word in neither the script nor FACTS: " + ", ".join(names[:4]))
        elif none:
            flags.append("words the script never uses: " + ", ".join(none[:4]))
        if only_f:
            flags.append(("!" if namey else "") + "only in FACTS: " + ", ".join(only_f[:4]))
    dateline = field in PLACEY or (row["tool"] == "label" and field == "sub" and row["kind"] in ("date", "place"))
    mapplace = row["tool"] == "map" and field in ("name", "label")
    if (dateline or row["tool"] == "map") and content(text):
        lv = {stem(w) for w in ltoks}
        if not any(stem(w) in lv for w in content(text)):
            if dateline and (row["tool"] != "label" or row["kind"] == "date"):
                hard.append("dateline place not named by the narration here")      # the JFK plan's 13 of 13
            elif mapplace and not row.get("tie"):
                hard.append("map place neither named by the narration here nor tied to it by FACTS")
            else:
                flags.append(("!" if dateline else "") + "not named in the narration around it")
    if hard and not S.english:
        # Czech / Polish / German scripts spell figures out and inflect names (Pchjongjang -> Pchjongjangu): what an
        # English reading cannot find goes to the judge instead of failing outright
        flags = ["!" + h + " (as written)" for h in hard] + flags
        hard = []
    return ("fail" if hard else "check"), hard, flags


PROMPT = """You check the ON-SCREEN TEXTS of the documentary video "[TITLE]" before it is rendered. A viewer reads each
text while hearing the narration around it, so each must be TRUE according to this video's own script (the narration,
given above) and its research FACTS (excerpts below). Nothing else counts — not even what you know to be true. Be
strict: a wrong text on screen is far worse than a missing one.

A text PASSES only if:
1. Every fact in it — name, date, year, number, place, title, role, source, quote, cause, result — is stated by the
   script or the FACTS excerpts, exactly (same day, month, year, figure, spelling). "Probably true" FAILS.
2. It is about the right thing at that moment: a place in a dateline or on a map is where the NARRATION AROUND IT
   says this happened (a place named elsewhere in the script is not enough); a date is the date of this event; a
   year beside a quote is the year it was said or written (not when it was reprinted or released); a sub-label, role,
   source or caption describes this person, thing or fact the way the script does.
3. A quote (a "quote" field, a pull quote) is word for word a passage the script or FACTS put in quotation marks,
   from that same speaker or document. The narrator's own sentence shown as someone's quote, a paraphrase, or a
   wrong speaker, year or source FAILS.
4. It keeps every qualifier and attribution of the script's sentence and does not overstate or invert it. Examples
   (from other videos): script "the files stayed secret outside the agency for 20 years" -> "SECRET FOR 20 YEARS"
   FAILS (fix "SECRET OUTSIDE THE AGENCY"); "the cause was never established" -> "CAUSE NEVER FOUND" FAILS;
   "the tests do not support the idea of a second leak" -> "NO SECOND LEAK" FAILS; "so why hide so much from the
   families asking?" -> "WHY HIDE IT FROM THE PUBLIC?" FAILS; "by the pilot's account, he met the buyer at the
   airport" -> a map subtitle "where the pilot met the buyer" FAILS (fix "the pilot's account: he met the buyer");
   no "never", "no", "all", "first", "only" the script does not say; no motive, meaning or conclusion it does not give.
5. A short heading that echoes the narration's own words, or the question the script itself asks next, passes.
   Judge each text ON ITS OWN: a wrong sibling field (a wrong sub-label, place or source in the same item) does not
   make a true name, date or line fail — only that sibling fails.
6. A source line names the document or body the script/FACTS give for that fact, with the right year.

For each text that FAILS give "fix": the shortest TRUE version built from the script's own words (FACTS' words only
for a source line), same language, same kind of content (a date stays a date, a place a place, a name a name), the
original's capitalisation (ALL CAPS stays ALL CAPS, sentence case stays sentence case), in natural words (never
drop small words to save space), about as long as the original, no brackets or notes. If nothing true can stand there (an invented place, quote or claim), "fix": "".

TEXTS — id | tool/type.field | "text" | the other fields of its item | the narration around it | notes:
[ROWS]

FACTS EXCERPTS (the video's research notes):
[FACTS]

For EVERY text give "evidence": the script's (or FACTS') own words it rests on, copied exactly, at most 30 words
("" when nothing supports it). Compare the text with its evidence word by word before you decide.

Return ONLY a JSON array, one object per id, in order:
{"id": "t12", "ok": true, "evidence": "..."} or {"id": "t12", "ok": false, "evidence": "...", "why": "at most 15
words", "fix": "..."}"""


def _siblings(row: dict) -> str:
    it = row.get("item") or {}
    keep = []
    for k, v in it.items():
        if k in ("words", "query", "q", "q2", "need", "claim", "_rows", "cue", "end_cue") or isinstance(v, (dict,)):
            continue
        if isinstance(v, list):
            v = "; ".join(str(x.get("label") or x.get("name") or x.get("v") or x) if isinstance(x, dict) else str(x)
                          for x in v[:6])
        keep.append(f"{k}={str(v)[:60]}")
    return ", ".join(keep)[:320]


def batch_prompt(rows: list, title: str, facts: "Facts", max_facts_chars: int = 14000) -> str:
    lines, picked = [], []
    for r in rows:
        where = f"{r['tool']}/{r['kind']}." + ".".join(str(k) for k in r["sub"])
        notes = r.get("ask_note") or "; ".join(r.get("hard", []) + [f[1:] for f in r.get("flags", []) if f.startswith("!")])
        lines.append(f"{r['id']} | {where} | \"{r['text']}\" | {_siblings(r)} | at {r['t']:.0f}s: "
                     f"\"{r['local'][:600]}\" | {notes or '-'}")
        if facts is not None:
            for i in facts.top(r["text"], 2) + facts.top(f"{r['text']} {r['words']}", 3):
                if i not in picked:
                    picked.append(i)
    fx, n = [], 0
    for i in picked:
        head, c = facts.chunks[i]
        s = f"- ({head}) {c}"
        if n + len(s) > max_facts_chars:
            break
        fx.append(s)
        n += len(s)
    return (PROMPT.replace("[TITLE]", title or "a documentary").replace("[ROWS]", "\n".join(lines))
            .replace("[FACTS]", "\n".join(fx) or "(none — the script is the only truth)"))


def fix_ok(row: dict, fix: str, S: Corpus, F: Corpus) -> bool:
    """a rewrite stands only if it passes the hard rules and uses no word or figure the script/FACTS lack"""
    fix = str(fix or "").strip()
    if not fix or fix.lower() == row["text"].lower() or len(fix) > max(len(row["text"]) * 1.6 + 8, 24):
        return False
    if any(c in fix and c not in row["text"] for c in "()[]"):
        return False                                 # an editor's note, not a screen text
    field = next((k for k in reversed(row["sub"]) if isinstance(k, str)), "")
    has_d = lambda x: bool(re.search(r"\d", x))
    if has_d(row["text"]) and not has_d(fix) and (field in ("value", "date", "year", "time", "v") or
                                                     re.fullmatch(r"[\d\s.,:%$/-]+", row["text"])):
        return False                                 # a figure or date stays a figure or date
    if field == "value" and not re.fullmatch(r"[\d\s.,:%$/+-]+", fix):
        return False
    if (row["kind"] == "name" and field == "text") or field in ATTRIB:
        return False                                 # a name, source, speaker or date is right or it goes
    status, hard, flags = det(row, fix, S, F, row.get("local", ""))
    if hard:
        return False
    if any(f.lstrip("!").startswith(("words the script never uses", "number", "date")) and "elsewhere" not in f
           for f in flags):
        return False
    return True


HEDGES = {"outside", "probably", "possibly", "perhaps", "allegedly", "alleged", "reportedly", "claimed",
          "claims", "according", "account", "believed", "apparently", "nearly", "almost", "partly", "likely",
          "suggested", "suggests", "except", "unless", "unconfirmed", "unproven", "disputed", "contested"}
YEAR_HEDGES = {"reprinted", "released", "published", "declassified", "republished", "unsealed"}
CLAIM_FIELDS = {"text", "line", "subtitle", "context", "caption"}


def supported(evidence: str, S: Corpus, F: Corpus) -> bool:
    """the judge's evidence really is the script's / FACTS' words: a run of at least min(6, its length) tokens"""
    ev = tokens(evidence)
    if not ev:
        return False
    need = min(len(ev), 6, max(2, -(-len(ev) * 3 // 5)))
    for hay in (S.toks, F.toks):
        for i in range(0, len(ev) - need + 1):
            if contains_run(hay, ev[i:i + need]):
                return True
    return False


def hedge_near(text: str, evidence: str, hedge: str) -> bool:
    """the qualifier sits inside the stretch of the evidence that says the text (4 tokens either side)"""
    ev = tokens(evidence)
    want = {stem(w) for w in content(text)} | numbers(text)
    pos = [i for i, w in enumerate(ev) if stem(w) in want or w in want]
    if len(pos) < 1:
        return False
    a, b = max(0, min(pos) - 4), max(pos) + 5
    return any(stem(w) == stem(hedge) or w == hedge for w in ev[a:b])


def dropped_hedge(row: dict, text: str, evidence: str) -> str:
    """a qualifier of the evidence ('outside', 'by X's account', 'probably', 'reprinted in') the text leaves out"""
    field = next((k for k in reversed(row["sub"]) if isinstance(k, str)), "")
    ev, tx = set(tokens(evidence)), set(tokens(text))
    if field in ("year", "date") and row["kind"] in ("quote", "pull"):
        miss = sorted(w for w in YEAR_HEDGES & ev if w not in tx)
        return ", ".join(miss)
    claim = field in CLAIM_FIELDS or (field == "sub" and row["tool"] == "label" and row["kind"] == "phrase")
    if not claim or len(content(text)) < 3 or row["kind"] == "name":
        return ""
    miss = sorted(w for w in HEDGES & ev if w not in tx and stem(w) not in {stem(x) for x in tx})
    return ", ".join(miss)


CONFIRM = """A first checker flagged the ON-SCREEN TEXTS below of the documentary "[TITLE]" as not supported by the
video's own script (given above) or its research FACTS (excerpts below). Look at each one again, carefully and fairly:
- "false": true only if the text really states something the script/FACTS do not say, says it about the wrong moment,
  drops a qualifier the script keeps (outside X, by X's account, probably, reprinted in), or is a quote the script/FACTS
  do not quote word for word from that speaker. A true, plain label (a name said here, a date of this event, a place
  FACTS tie to this event, a short echo of the narration) is "false": false even if worded differently.
- Paraphrase is TRUE: other words with the same meaning ("returns the brand" = "is giving the brand back", "buys" =
  "the brand is sold to") pass. Only a changed meaning, an added fact, a dropped qualifier, a wrong moment, place,
  date, figure or speaker is false. The note after each text only says what to check — it is not a verdict.
- Judge each text ON ITS OWN: a wrong sibling field never makes a true name, date or line false.
- "evidence": the script's or FACTS' own words that decide it, copied exactly (at most 30 words).
- "fix" (only when false): the shortest true version from the script's own words, same kind of content and register,
  no brackets; "" when nothing true can stand there.

TEXTS — id | tool/type.field | "text" | the other fields of its item | the narration around it | what to check:
[ROWS]

FACTS EXCERPTS:
[FACTS]

Return ONLY a JSON array, one object per id: {"id": "t12", "false": true, "evidence": "...", "fix": "..."} or
{"id": "t12", "false": false, "evidence": "..."}"""


def confirm_prompt(rows: list, title: str, facts) -> str:
    p = batch_prompt(rows, title, facts)
    head, tail = p.split("TEXTS — id |", 1)
    body = tail.split("\n", 1)[1]
    rows_txt, rest = body.split("\n\nFACTS EXCERPTS (the video's research notes):\n", 1)
    facts_txt = rest.split("\n\nFor EVERY text give", 1)[0]
    return CONFIRM.replace("[TITLE]", title or "a documentary").replace("[ROWS]", rows_txt).replace("[FACTS]", facts_txt)


def facts_tie(row: dict, facts) -> bool:
    """a place the FACTS tie to this moment: one FACTS chunk names the place and at least two content words of the
    item's own words / subtitle / note, 3+ of them (Love Field with the route printed in Dallas) — the judge alone
    never drops such a map place"""
    if facts is None:
        return False
    it = row.get("item") or {}
    place = set(content(row["text"]))
    ctx = {stem(w) for w in content(" ".join(str(it.get(k) or "") for k in ("words", "subtitle", "note", "title",
                                                                             "date")) + " " + row.get("words", ""))}
    ctx -= {stem(w) for w in place}
    ctx = {w for w in ctx if len(w) >= 4}
    if not place or len(ctx) < 3:
        return False
    for toks in facts.ctoks:
        if place <= toks or all(any(stem(w) == stem(x) for x in toks) for w in place):
            st = {stem(x) for x in toks}
            if len(ctx & st) >= 3:
                return True
    return False


COVER_FIELDS = {"text", "line", "sub", "subtitle"}


def headline(row: dict) -> bool:
    """a heading-like text (a phrase label, a pivot or question line, a map caption): where overstatement lives — it
    always gets the second look"""
    field = next((k for k in reversed(row["sub"]) if isinstance(k, str)), "")
    return (row["tool"] == "label" and row["kind"] == "phrase" and field in ("text", "sub")) or \
        (row["kind"] in ("pivot", "question") and field == "line") or (row["tool"] == "map" and field == "subtitle")


def uncovered(row: dict, text: str, evidence: str, local: str) -> list:
    """content words of a claim-like text that neither the judge's evidence nor the narration around it contain
    ('public' in WHY KEEP IT FROM THE PUBLIC? against 'the people asking') — a reason for a second look"""
    field = next((k for k in reversed(row["sub"]) if isinstance(k, str)), "")
    if field not in COVER_FIELDS or (row["tool"] == "label" and row["kind"] == "name" and field == "text") \
            or not (row["tool"] in ("label", "map") or row["kind"] in ("pivot", "question")):
        return []                                    # headings and map captions — where overstatement lives
    have = {stem(w) for w in tokens(evidence) + tokens(local)}
    return [w for w in content(text) if len(w) >= 4 and stem(w) not in have and w not in have]
