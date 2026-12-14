"""gates/truth_text.py — the deterministic half of the on-screen text truth gate (gates/truth.py): text normalisation,
numbers (digits and English number words), dates, quoted spans, the script/FACTS vocabulary and the narration clock."""
import json
import re
from pathlib import Path

MONTHS = {m: i + 1 for i, m in enumerate(("january", "february", "march", "april", "may", "june", "july", "august",
                                           "september", "october", "november", "december"))}
MONTHS.update({m[:3]: i for m, i in list(MONTHS.items())})
MONTHS["sept"] = 9
UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
SCALES = {"hundred": 100, "thousand": 1000, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}
STOP = set("""a an the and or of to in on at by for from with as is was were be been are it its this that these those
his her their our your my he she they we you i not no but if then than so do did does into over under about after
before up down out off one all any some more most very just also only who whom whose which what when where why how
there here has have had will would can could should s t d ll ve re m""".split())


def norm(s) -> str:
    s = str(s or "").replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"')
    s = s.replace("–", "-").replace("—", " - ").replace(" ", " ")
    return s


def tokens(s) -> list:
    """lower-case word tokens; apostrophes dropped (agency's -> agencys), digits split at , . : (4,295 -> 4 295)"""
    return re.findall(r"[^\W_]+", norm(s).lower().replace("'", ""))


def content(s) -> list:
    return [w for w in tokens(s) if w not in STOP and not w.isdigit() and len(w) > 2]


def _num_str(v: float) -> str:
    return str(int(v)) if float(v).is_integer() else ("%.4f" % v).rstrip("0").rstrip(".")


def numbers(s) -> set:
    """every figure a text states, as plain strings: 4,295 -> 4295, $2.5 -> 2.5, 09:12 -> 9:12, 22nd -> 22, 12% -> 12;
    English number words too (five hundred fifty-two -> 552, nineteen sixty-three -> 1963, two million -> 2000000)"""
    t = norm(s)
    out = set()
    for m in re.finditer(r"(?<![\w.])(\d{1,2}):(\d{2})(?::(\d{2}(?:\.\d+)?))?", t):
        out.add(f"{int(m.group(1))}:{m.group(2)}")
        if m.group(3):
            out.add(f"{int(m.group(1))}:{m.group(2)}:{m.group(3)}")
    for m in re.finditer(r"\b(\d{1,2}|[a-z]+)\s+o'?clock\b", t.lower().replace("’", "'")):
        v = m.group(1)
        v = int(v) if v.isdigit() else UNITS.get(v)
        if v:
            out.add(f"{v}:00")
    t2 = re.sub(r"(?<![\w.])\d{1,2}:\d{2}(?::\d{2}(?:\.\d+)?)?", " ", t)
    for m in re.finditer(r"(?<![\w])(\d[\d,]*(?:\.\d+)?)(?:st|nd|rd|th|s)?\b", t2):
        raw = m.group(1).rstrip(",.")
        if re.fullmatch(r"\d{1,3}(,\d{3})+(\.\d+)?", raw):
            raw = raw.replace(",", "")
        for part in raw.split(","):
            if part:
                try:
                    out.add(_num_str(float(part)))
                except ValueError:
                    pass
    out |= _word_numbers(t)
    scale = {"thousand": 10 ** 3, "million": 10 ** 6, "billion": 10 ** 9, "trillion": 10 ** 12}
    lo = t.lower().replace("-", " ")
    for m in re.finditer(r"\b(?:(\d+(?:\.\d+)?)|(a|one|two|three|four|five|six|seven|eight|nine|ten))?\s*(?:and\s+)?"
                         r"(a half|half an?|half|a quarter|quarter of an?)?\s*(thousand|million|billion|trillion)\b", lo):
        num, word, frac, sc = m.groups()
        base = float(num) if num else float(UNITS.get(word, 1) if word not in (None, "a") else 1) if (num or word) else 0.0
        f = 0.5 if frac and "half" in frac else 0.25 if frac and "quarter" in frac else 0.0
        v = (base + f) if (num or (word and word != "a")) else (f or 1.0)
        out.add(_num_str(v * scale[sc]))
    # money said in cents or coins (ROADSIDE 2026-11-18: "a slice cost just twenty cents" is the "$0.20" on screen —
    # the gate dropped it as a figure in neither the script nor FACTS): "N cents" also counts as N/100, and "cost a
    # quarter" / "a dime" / "a nickel" as 0.25 / 0.1 / 0.05
    for m in re.finditer(r"((?:[a-z]+[ -]){0,3}[a-z]+|\d+)\s+cents?\b", lo):
        ph = m.group(1)
        vals = {float(ph)} if ph.isdigit() else {float(x) for x in _word_numbers(ph) if re.fullmatch(r"\d+", x)}
        for v in vals:
            if 0 < v < 100:
                out.add(_num_str(v / 100))
    coins = {"quarter": 0.25, "dime": 0.1, "nickel": 0.05, "penny": 0.01}
    for m in re.finditer(r"\b(?:cost|costs|for|was|were|just|only|paid|pay|charged|price of)\s+(?:just\s+|only\s+)?a\s+"
                         r"(quarter|dime|nickel|penny)\b", lo):
        out.add(_num_str(coins[m.group(1)]))
    return out


def _word_numbers(t: str) -> set:
    out, groups = set(), []
    st = {"cur": 0, "total": 0, "run": False}
    words = re.findall(r"[a-z]+", t.lower().replace("-", " "))

    def flush():
        groups.append(st["total"] + st["cur"])
        st["cur"] = st["total"] = 0

    def end():
        if st["run"]:
            flush()
            out.update(_num_str(g) for g in groups)
            if len(groups) == 2 and 10 <= groups[0] <= 20 and 0 <= groups[1] <= 99:   # nineteen sixty-three
                out.add(str(groups[0] * 100 + groups[1]))
        groups.clear()
        st["run"] = False

    for w in words:
        if w in UNITS or w in TENS:
            v = UNITS.get(w, TENS.get(w))
            if st["run"]:
                low = st["cur"] % 100
                fits = (w in TENS and low == 0) or (w in UNITS and (low == 0 or (v < 10 and low % 10 == 0 and low >= 20)))
                if not fits:
                    flush()
            st["cur"] += v
            st["run"] = True
        elif w in SCALES and st["run"]:
            if SCALES[w] == 100:
                st["cur"] = (st["cur"] or 1) * 100
            else:
                st["total"] += (st["cur"] or 1) * SCALES[w]
                st["cur"] = 0
        elif w == "and" and st["run"]:
            continue
        else:
            end()
    end()
    return out


def day_months(s) -> set:
    """(day, month) pairs a text states: '29 November', 'November 29th', '15 OCTOBER' -> {(29, 11)}"""
    t, out = norm(s).lower(), set()
    mon = r"(january|february|march|april|may|june|july|august|september|october|november|december|jan|feb|mar|apr|jun|jul|aug|sept|sep|oct|nov|dec)\.?"
    for m in re.finditer(r"\b(\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?" + mon + r"\b", t):
        out.add((int(m.group(1)), MONTHS[m.group(2)]))
    for m in re.finditer(r"\b" + mon + r"\s+(\d{1,2})(?:st|nd|rd|th)?\b(?!\d|:)", t):
        if int(m.group(2)) <= 31:
            out.add((int(m.group(2)), MONTHS[m.group(1)]))
    return {(d, mo) for d, mo in out if 1 <= d <= 31}


def quoted_spans(text) -> list:
    """the token lists of every passage the text puts in quotation marks (3+ words), line by line — a line with an odd
    number of marks (a stray inch mark, a quote running on) offers every consecutive pair"""
    out = []
    for ln in norm(text).splitlines():
        marks = [m.start() for m in re.finditer(r'"', ln)]
        pairs = [(marks[i], marks[i + 1]) for i in range(0, len(marks) - 1, 2)] if len(marks) % 2 == 0 else \
            [(marks[i], marks[i + 1]) for i in range(len(marks) - 1)]
        if len(marks) % 2:
            pairs.append((marks[-1], len(ln)))          # a quote that runs to the end of its paragraph
        for a, b in pairs:
            tk = tokens(ln[a + 1:b])
            if len(tk) >= 3:
                out.append(tk)
        for m in re.finditer(r"(?<![\w])'([^']{12,}?)'(?![\w])", ln):
            if len(tokens(m.group(1))) >= 3:
                out.append(tokens(m.group(1)))
    return out


def stem(w: str) -> str:
    for suf in ("ings", "ing", "edly", "ed", "ers", "er", "ies", "es", "s", "ly"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            w = w[:-len(suf)]
            break
    if len(w) > 3 and w[-1] == w[-2]:
        w = w[:-1]
    return w.rstrip("e") if len(w) > 4 else w


def contains_run(hay: list, needle: list) -> bool:
    """needle is a contiguous run of hay (token lists)"""
    n = len(needle)
    if not n or n > len(hay):
        return False
    first = needle[0]
    for i in range(len(hay) - n + 1):
        if hay[i] == first and hay[i:i + n] == needle:
            return True
    return False


def quote_found(quote: str, spans: list) -> bool:
    """a quote is word for word inside one quoted passage (an ellipsis may join pieces of the same passage)"""
    pieces = [tokens(p) for p in re.split(r"\.\.\.|…|\[\.\.\.\]", norm(quote)) if tokens(p)]
    if not pieces:
        return True
    return any(all(contains_run(sp, p) for p in pieces) for sp in spans)


class Corpus:
    """script + FACTS as searchable sets: tokens, numbers, day-month pairs, quoted passages"""

    def __init__(self, text: str):
        self.text = norm(text)
        self.toks = tokens(text)
        self.vocab = set(self.toks)
        self.stems = {stem(w) for w in self.vocab}
        self.nums = numbers(text)
        self.dms = day_months(text)
        self.quotes = quoted_spans(text)
        common = {"the", "and", "of", "to", "in", "a", "is", "was", "that", "it", "he", "his", "for", "on", "with"}
        self.english = bool(self.toks) and sum(w in common for w in self.toks) / len(self.toks) >= 0.08

    def has_run(self, s) -> bool:
        return contains_run(self.toks, tokens(s))

    def has_words(self, s) -> list:
        """the content words of s this corpus never uses (inflections forgiven: run/running, brief/briefed)"""
        return [w for w in content(s) if w not in self.vocab and stem(w) not in self.stems]


def load_words(job: Path) -> list:
    """[(start, end, word)] — the narration clock (words_heard / words / words_onset), else [] """
    for name in ("words_heard.json", "words.json", "words_onset.json"):
        try:
            data = json.loads((Path(job) / name).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        out = []
        for w in data if isinstance(data, list) else data.get("words") or []:
            if isinstance(w, (list, tuple)) and len(w) >= 3:
                out.append((float(w[1]), float(w[2]), str(w[0])))
            elif isinstance(w, dict):
                s = w.get("s", w.get("start"))
                e = w.get("e", w.get("end", s))
                txt = w.get("w", w.get("word", w.get("text", "")))
                if s is not None:
                    out.append((float(s), float(e), str(txt)))
        if out:
            return sorted(out)
    return []


def load_cues(job: Path) -> list:
    """[(start, end, text)] from subs.srt"""
    try:
        raw = (Path(job) / "subs.srt").read_text(encoding="utf-8")
    except OSError:
        return []
    out = []
    for block in re.split(r"\n\s*\n", raw.strip()):
        m = re.search(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)\s*\n(.*)", block, re.S)
        if m:
            g = [int(x) for x in m.groups()[:8]]
            a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
            b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
            out.append((a, b, " ".join(m.group(9).split())))
    return out


class Clock:
    """the narration said between two times"""

    def __init__(self, job: Path):
        self.words = load_words(job)
        self.cues = load_cues(job) if not self.words else []

    def between(self, a: float, b: float) -> str:
        if self.words:
            return " ".join(w for s, e, w in self.words if e >= a and s <= b)
        return " ".join(t for s, e, t in self.cues if e >= a and s <= b)

    def stream(self) -> list:
        """[(token, time)] — every spoken token with its time (a cue's words spread over the cue)"""
        if getattr(self, "_stream", None) is None:
            out = []
            if self.words:
                for a, b, w in self.words:
                    out += [(x, a) for x in tokens(w)]
            else:
                for a, b, t in self.cues:
                    tk = tokens(t)
                    out += [(x, a + (b - a) * i / max(1, len(tk))) for i, x in enumerate(tk)]
            self._stream = out
        return self._stream

    def find(self, phrase: str, est: float = None):
        """when the narration says these words (the occurrence nearest est), or None"""
        tk, st = tokens(phrase), self.stream()
        if not tk or not st:
            return None
        toks = [w for w, _ in st]
        hits = [st[i][1] for i in range(len(st) - len(tk) + 1) if toks[i] == tk[0] and toks[i:i + len(tk)] == tk]
        if not hits:
            return None
        return min(hits, key=lambda t: abs(t - est)) if est is not None else hits[0]
