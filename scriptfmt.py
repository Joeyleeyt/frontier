"""scriptfmt.py — puts the "## " chapter lines into a pasted script, the way its channel needs them (2026-11-22: a VA
pasted a 25-dish NOSTALGIA script without them, so the video had no dish cards and a year timeline ended up on a dish).

A channel whose chapters are cards (look.cinema, chapter_cards on — NOSTALGIA, VINTAGE, HEARTH, MOVIE COUNTDOWN, GTA 6,
GTA 6 LIVE, COURTSIDE) reads its cards from "## Title" lines. A script written by Frontier has them; a pasted one often
does not. format() adds them and NEVER changes a spoken word: it only decides where a heading goes and what it says,
then inserts it between sentences.

  - a numbered countdown (chapter_items "number": the narrator says "Number twenty-five. Tomato Meat Loaf."): found in
    the words themselves, no AI — the heading is the name the narrator says;
  - every other shape (HEARTH's recipes with no number said, MOVIE COUNTDOWN's "Film (Year)", GTA 6's parts,
    COURTSIDE's chapters with a mood): Claude reads the script with the channel's own FORMAT rules and answers only
    where each heading goes (the words it starts on) and its text.

Then the result is read back with the engine's own parser (cinema.split_chapters) and the cards are listed exactly as
the video will draw them ("Chapter 25 · Tomato Meat Loaf"), with anything that would come out wrong.

    python scriptfmt.py <style> <script.txt>
"""

from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

HEAD_LINE = re.compile(r"(?m)^[ \t]*#{1,3}[ \t]*\S")

_UNITS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                       "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * (i + 2) for i, w in enumerate("twenty thirty forty fifty sixty seventy eighty ninety".split())}
_NUMWORD = r"(?:\d{1,3}|(?:(?:a|one)\s+hundred(?:\s+and)?\s+)?(?:%s)(?:[\s-]+(?:%s))?|(?:a|one)\s+hundred)" % (
    "|".join(sorted(list(_TENS) + list(_UNITS), key=len, reverse=True)), "|".join(sorted(_UNITS, key=len, reverse=True)))
# only a sentence that STARTS with "Number" is an item — cinema.py counts the same way ("And number one — the
# original…" in a hook is a promise, not the item)
NUMBER_LEAD = re.compile(r"\bnumber\s+(" + _NUMWORD + r")\b\s*([.,:;!?]|—|–|\s-\s)", re.I)


def _to_int(s: str) -> int:
    s = re.sub(r"\s+and\s+", " ", str(s).lower().strip())
    if s.isdigit():
        return int(s)
    total = 0
    if "hundred" in s:
        total, s = 100, s.split("hundred", 1)[1]
    for w in re.split(r"[\s-]+", s.strip()):
        if w in _TENS:
            total += _TENS[w]
        elif w in _UNITS:
            total += _UNITS[w]
    return total


def has_headings(script: str) -> bool:
    return bool(HEAD_LINE.search(script or ""))


def _style(mv, style: str) -> dict:
    return (getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}


def marks(info: dict, style: str = "") -> dict:
    """What a style reads from its script's marker lines — {"cards", "heads", "moods", "clips", "unsupported"}:
      cards  its chapters become cards (look.cinema, chapter_cards not off);
      heads  it reads "## " lines at all — cards, or its own prompt asks for headings (CELEBRITY's split-screen
             phrases), or its music follows chapter moods and the mood folders exist (assets/music/<style>/<mood>/);
      moods  the mood names a "## Title | mood" line may carry;
      clips  how many "[[clip: …]]" interview lines it plays (look.soundbites.quotes);
      unsupported  the script is built from a list found while planning (ASKED's "[[clip: #n]]" answers): a pasted
             script cannot carry it, whatever is added."""
    look = info.get("look") or {}
    cin = look.get("cinema") if isinstance(look.get("cinema"), dict) else {}
    cards = bool(cin) and cin.get("chapter_cards", True) is not False
    script_p = str((info.get("prompts") or {}).get("script") or "")
    moods = []
    if (look.get("sound") or {}).get("moods"):
        mdir = Path(__file__).parent / "assets" / "music" / style
        moods = sorted(p.name for p in mdir.iterdir() if p.is_dir()) if style and mdir.is_dir() else []
        if not moods and "| mood" in script_p:              # the style's own rules ask for one: its usual three
            moods = ["dramatic", "inspiring", "quiet"]
    heads = cards or bool(re.search(r"(?m)^.*\bheading\b.*##|##\s+A\s+Short|\"## ", script_p)) or bool(moods)
    clips = int((look.get("soundbites") or {}).get("quotes") or 0) if isinstance(look.get("soundbites"), dict) else 0
    return {"cards": cards, "heads": heads, "moods": moods, "clips": clips,
            "unsupported": bool(re.search(r"\[\[clip:\s*#", script_p))}


def _spec(script_p: str) -> str:
    """The part of a style's script prompt that says how its marker lines are written: its FORMAT / CHAPTER HEADINGS
    section, and every other paragraph naming "##", "[[clip" or "[[mood"."""
    keep = []
    for key in ("FORMAT", "CHAPTER HEADINGS"):
        i = script_p.find(key)
        if i >= 0:
            rest = script_p[i:]
            m = re.search(r"\n\n(?:HOW IT SOUNDS|[A-Z][A-Z ,'&()/-]{6,}\n)", rest[10:])
            keep.append(rest[:10 + m.start()] if m else rest[:1800])
            break
    for para in re.split(r"\n\s*\n", script_p):
        if re.search(r"##|\[\[clip|\[\[mood", para) and not any(para.strip() in k for k in keep):
            keep.append(para.strip())
    return "\n\n".join(keep).strip()[:3500]


def settings(mv, style: str) -> dict:
    """Everything the formatter needs about a style: marks() + how its cards are numbered, its rules, its name."""
    info = _style(mv, style)
    look = info.get("look") or {}
    cin = look.get("cinema") if isinstance(look.get("cinema"), dict) else {}
    mk = marks(info, style)
    return {"on": (mk["heads"] or mk["clips"] > 0) and not mk["unsupported"], **mk,
            "items": str(cin.get("chapter_items") or ""), "count": str(cin.get("chapter_count") or "up"),
            "kicker": str(cin.get("chapter_kicker") or ""), "word": str(cin.get("chapter_word") or ""),
            "layout": str(cin.get("chapter_layout") or ""),
            "language": str(info.get("language") or "English"),
            "spec": _spec(str((info.get("prompts") or {}).get("script") or "")),
            "label": str(info.get("label") or style).split(" — ")[0]}


# ── where the headings go ───────────────────────────────────────────────────────────────────────────────────────────
def _unglue(text: str) -> str:
    """"called it Tuesday.A quick word" -> "called it Tuesday. A quick word": a space only, never a word."""
    return re.sub(r"(?<=[a-z]{2}[.!?])(?=[A-Z][a-z])", " ", text)


def _sentence_start(text: str, i: int) -> bool:
    j = i - 1
    while j >= 0 and text[j] in " \t":
        j -= 1
    return j < 0 or text[j] in "\n.!?…\"”’)]"


def _title(name: str) -> str:
    name = name.strip().strip("\"“”'‘’").rstrip(".,;:!?—– ")
    words = name.split()
    # said in sentence case ("Cocktail franks in the fondue pot") -> a card title ("Cocktail Franks in the Fondue
    # Pot"); a name that already carries its own capitals ("Jell-O Salad", "E.T.") is left as it is
    if len(words) > 1 and all(not w[:1].isupper() for w in words[1:]):
        small = {"a", "an", "and", "the", "of", "in", "on", "with", "for", "to", "or", "at", "by", "from"}
        cap = lambda w: "-".join(p[:1].upper() + p[1:] for p in w.split("-"))
        name = " ".join(w if (k and w.lower() in small) else cap(w) for k, w in enumerate(words))
    elif len(words) == 1:
        name = name[:1].upper() + name[1:]
    return name


def number_anchors(text: str) -> list:
    """[(char offset, heading, number, spoken lead)] for every "Number twenty-five. Tomato Meat Loaf." that opens a
    sentence. "Number seven on this list costs…" (a number inside a sentence, no stop after it) is not an item."""
    out = []
    for m in NUMBER_LEAD.finditer(text):
        if not _sentence_start(text, m.start()):
            continue
        after = text[m.end():m.end() + 160]
        nm = re.match(r"\s*([^.!?\n]{1,90}?)[.!?](?=\s|$)", after)
        name = _title(nm.group(1)) if nm and len(nm.group(1).split()) <= 10 else ""
        lead = text[m.start():m.end() + (nm.end() if nm else 0)].strip()
        out.append((m.start(), name, _to_int(m.group(1)), lead))
    return out


def _words_with_spans(text: str) -> list:
    return [(re.sub(r"[^a-z0-9]", "", w.group(0).lower()), w.start()) for w in re.finditer(r"\S+", text)]


def place_anchors(text: str, wanted: list) -> tuple:
    """Claude's [{"at": "first words", "heading": "..."}] -> ([(offset, heading)], [problems]). Each "at" is looked up in
    order, after the one before, by its first five words; a heading lands at the start of that sentence."""
    words = _words_with_spans(text)
    keys = [w for w, _ in words]
    out, problems, pos = [], [], 0
    for it in wanted:
        at = [re.sub(r"[^a-z0-9]", "", w.lower()) for w in str(it.get("at") or "").split()]
        at = [w for w in at if w][:5]
        head = re.sub(r"^[\s#]+", "", str(it.get("heading") or "")).strip()     # "## The Grab": Claude wrote the ## too
        if not at or not head:
            continue
        hit = -1
        for k in range(pos, len(keys) - len(at) + 1):
            if keys[k:k + len(at)] == at:
                hit = k
                break
        if hit < 0:
            problems.append(f"Couldn't find where \"{head}\" starts (\"{it.get('at')}\") — add that heading by hand.")
            continue
        off = words[hit][1]
        # back up to the start of its sentence when the words began mid-sentence
        while off > 0 and not _sentence_start(text, off):
            prev = text.rfind(" ", 0, off - 1)
            if prev < 0:
                off = 0
                break
            off = prev + 1
        out.append((off, head))
        pos = hit + 1
    return out, problems


def clip_anchors(text: str, wanted: list, cap: int) -> tuple:
    """Claude's [{"after": "last words of a paragraph" | "START", "what": "who says what"}] -> ([(offset, line)],
    [problems]): each "[[clip: …]]" line goes after the paragraph it follows (or before the first word)."""
    words = _words_with_spans(text)
    keys = [w for w, _ in words]
    out, problems = [], []
    for it in wanted[:max(0, cap)]:
        what = re.sub(r"[\[\]]", "", str(it.get("what") or "")).strip()
        after = str(it.get("after") or "").strip()
        if not what:
            continue
        if after.upper() == "START":
            out.append((0, f"[[clip: {what}]]"))
            continue
        tail = [w for w in (re.sub(r"[^a-z0-9]", "", x.lower()) for x in after.split()) if w][-5:]
        hit = -1
        for k in (range(len(keys) - len(tail), -1, -1) if tail else []):
            if keys[k:k + len(tail)] == tail:
                hit = k + len(tail) - 1
                break
        if hit < 0:
            problems.append(f"Couldn't find where the interview clip \"{what}\" goes — add a [[clip: …]] line by hand.")
            continue
        end = words[hit][1] + len(text[words[hit][1]:].split(None, 1)[0])
        para_end = text.find("\n\n", end)
        out.append((len(text) if para_end < 0 else para_end, f"[[clip: {what}]]"))
    return out, problems


def insert(text: str, anchors: list) -> str:
    """The text with each (offset, line) on its own line, a blank line around it. A bare heading text becomes
    "## heading"; a "[[clip: …]]" line goes in as it is (at one spot, a clip comes before a heading). (offset, line, end)
    takes the place of text[offset:end] — a title line the script already had (line "" only takes it out)."""
    rows = [(a[0], a[1] if a[1].startswith("[[") or not a[1] else f"## {a[1]}", a[2] if len(a) > 2 else a[0])
            for a in anchors]
    for off, line, end in sorted(rows, key=lambda r: (r[0], 0 if r[1].startswith("[[") else 1), reverse=True):
        left, right = text[:off].rstrip(), text[end:].lstrip()
        if not line:
            text = (left + "\n\n" if left else "") + right
            continue
        text = (left + "\n\n" if left else "") + line + ("\n\n" + right if right else "")
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


# ── titles the script already has, as plain lines ──────────────────────────────────────────────────────────────────
# 2026-11-23: a VA's script has its part titles on lines of their own (bold in the Google Doc; a plain-text paste loses
# the bold). The formatter put "## The Grab Button" in and left the plain line, and the narrator read it out loud.
LABELS = {"intro", "introduction", "hook", "the hook", "cold open", "opening", "conclusion", "outro", "closing",
          "ending", "the end", "script", "voiceover", "narration"}


def _norm(t: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(t or "").lower()).strip()


def is_label(t: str) -> bool:
    """"Introduction", "OUTRO:", "Hook" — a writer's label, never a part of its own and never spoken."""
    return _norm(t) in LABELS


def clean_title(t: str) -> str:
    """"Part 2: The Ring" / "2. The Ring" -> "The Ring" (the card numbers the parts itself)."""
    u = re.sub(r"^\s*(?:part|chapter|section)\s+\w+\s*[:.\-–—]\s*", "", t, flags=re.I)
    u = re.sub(r"^\s*#?\d{1,3}\s*[.):]\s+", "", u).strip()
    return u.rstrip(":").strip() or t.strip()


_SOFT_END = "[\"”’')\\]]*"


def title_lines(text: str) -> list:
    """[(start, end, line)] of the lines that stand alone like a title: one to ten words, opening on a capital or a
    digit, no full stop, after a finished sentence (or first in the script) and before a line of narration that opens
    on a capital. Never a spoken lead ("Number five. …", "Fiftieth place …"), a marker line, or a line inside a
    paragraph that was hard-wrapped (there a blank line is asked for on both sides)."""
    import cinema
    rows, off = [], 0
    for ln in text.split("\n"):
        rows.append((off, off + len(ln), ln))
        off += len(ln) + 1
    full = [r for r in rows if r[2].strip()]

    def ends(t):
        return bool(re.search(r"[.!?…:]" + _SOFT_END + r"\s*$", t))

    wrapped = len(full) >= 8 and sum(1 for r in full if 6 <= len(r[2].split()) <= 16 and not ends(r[2])) > 0.4 * len(full)
    out = []
    for k, (a, b, ln) in enumerate(full):
        t = ln.strip()
        if not 1 <= len(t.split()) <= 10 or HEAD_LINE.match(ln) or t.startswith("[["):
            continue
        if re.search(r"[.!?…,;]" + _SOFT_END + r"$", t) or not re.match(r"[\"“'‘(]?[A-Z0-9#]", t):
            continue
        # "Their message was simple:" leads into a quote; "The Grab Button:" (every longer word on a capital) is a title
        if t.endswith(":") and not is_label(t) and any(w[:1].islower() for w in re.findall(r"[A-Za-z]{4,}", t)):
            continue
        if NUMBER_LEAD.match(t + ".") or cinema.PLACE_LEAD.match(t):
            continue
        nxt = full[k + 1][2].strip() if k + 1 < len(full) else ""
        prev = full[k - 1][2].strip() if k else ""
        if not nxt or not re.match(r"[\"“'‘(]?[A-Z0-9#]", nxt):
            continue
        # (the first line of all and a label may stand right above the first part's own title)
        if len(nxt.split()) < 6 and not ends(nxt) and k and not is_label(t):
            continue
        if prev and not (ends(prev) or HEAD_LINE.match(prev) or prev.startswith("[[") or is_label(prev)
                         or (out and out[-1][2] == prev)):
            continue
        if wrapped:
            i = rows.index((a, b, ln))
            if (i and rows[i - 1][2].strip()) or (i + 1 < len(rows) and rows[i + 1][2].strip()):
                continue
        out.append((a, b, t))
    return out


def _without(text: str, spans: list) -> str:
    for a, b in sorted(spans, reverse=True):
        text = text[:a] + text[b:]
    return text


def _ai_marks(mv, style: str, script: str, title: str, st: dict, heads: bool, clips: int) -> tuple:
    """Claude reads the script with the channel's own rules and answers only WHERE each marker line goes and what it
    says: ([{"at", "heading"}], [{"after", "what"}])."""
    jobs, shape = [], []
    if heads:
        moods = (f" Every heading ends with \" | \" and one mood from this list: {', '.join(st['moods'])} — the music "
                 "of that chapter (for example \"## The Man Who Sued the League | dramatic\").") if st["moods"] else ""
        jobs.append("HEADINGS: decide where each \"## \" heading line goes and what it says, following the rules exactly "
                    "(the hook / cold open / intro before the first heading gets NO heading unless the rules say so; "
                    "the closing words after the last section get NO heading; never one per paragraph)." + moods)
        shape.append('"headings": [{"at": "the first 6 to 10 words of the sentence where the heading goes, copied '
                     'exactly from the script", "heading": "the heading text, without the ##"}]')
    if clips:
        jobs.append(f"INTERVIEW CLIPS: choose where the real person's own recorded voice should play — up to {clips} "
                    "\"[[clip: …]]\" line(s), each after the paragraph that sets it up, or at the very START when the "
                    "rules say the video opens on one. Describe the clip the way the rules do (who, in an interview, "
                    "talking about what) — something they really said on record about what the narration just told.")
        shape.append('"clips": [{"after": "the LAST 6 to 10 words of the paragraph it follows, copied exactly '
                     '(or START)", "what": "Spencer Haywood in an interview talking about suing the NBA"}]')
    ask = (f"A narration script for the YouTube channel {st['label']} was pasted without the marker lines its video "
           "tool reads. Those lines are never spoken: the tool turns them into what the channel shows (title cards, "
           "headings on screen, music changes, real interview clips), so each must sit exactly where it belongs.\n\n"
           "THE CHANNEL'S OWN RULES FOR THEM:\n" + st["spec"] + "\n\nYOUR JOB — do NOT rewrite or add any spoken "
           "words:\n- " + "\n- ".join(jobs) + "\n\nReturn JSON only, in script order:\n{" + ", ".join(shape) + "}\n\n"
           f"TITLE OF THE VIDEO: {title or '(none)'}\n"
           # the rules count in time ("a heading every 40 to 70 seconds"): how long this script runs, so they can
           f"LENGTH: {len(script.split())} words, about {len(script.split()) / 140:.1f} minutes of narration at 140 "
           f"words a minute.\n\nTHE SCRIPT:\n{script}")
    model = getattr(mv, "SCRIPT_MODEL", None) or getattr(mv, "CLAUDE_MODEL", "claude-sonnet-5")
    raw = str(mv.claude(ask, model, max_tokens=4000) or "")
    m = re.search(r"\{.*\}", raw, re.S)
    got = json.loads(m.group(0)) if m else {}
    if isinstance(got, list):                                 # an answer that gave only the list of headings
        got = {"headings": got}
    hs = [g for g in got.get("headings") or [] if isinstance(g, dict)]
    cs = [g for g in got.get("clips") or [] if isinstance(g, dict)]
    return hs, cs


# ── what the engine will make of it ─────────────────────────────────────────────────────────────────────────────────
def _spoken(text: str) -> list:
    import cinema
    lines = [ln for ln in text.splitlines()
             if not (HEAD_LINE.match(ln) or cinema.CLIP.match(ln) or cinema.MOOD.match(ln))]
    t = _unglue(" ".join(lines))
    return [re.sub(r"[^\w']", "", w.lower()) for w in t.split() if re.sub(r"[^\w']", "", w)]


def cards(mv, style: str, script: str) -> dict:
    """What the video will make of this script's marker lines, read with the engine's own parser
    (cinema.split_chapters): its cards numbered as cinema.py numbers them (or its headings, for a style that shows
    them another way), its interview clips, and what would go wrong."""
    import cinema
    st = settings(mv, style)
    job = Path(tempfile.mkdtemp(prefix="scriptfmt_"))
    (job / "script.txt").write_text(script, encoding="utf-8")
    cinema.split_chapters(job)
    try:
        chs = json.loads((job / "chapters.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        chs = []
    try:
        clips = json.loads((job / "clips_wanted.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        clips = []
    problems = []
    if st["items"] == "number":
        items = [c for c in chs if re.match(r"\s*number\b", str(c.get("lead") or ""), re.I)]
    elif st["items"] == "place":
        items = [c for c in chs if cinema.PLACE_LEAD.match(str(c.get("lead") or ""))]
    else:
        items = list(chs)
    if st["items"] and not items:
        # cinema.py's own rule: when no chapter's first words say its number, every chapter is a card — the way a
        # script with "## Number twenty-five. Tomato Meat Loaf." headings (the number in the heading) is drawn
        items = list(chs)
    for c in chs:
        if c not in items:
            problems.append(f"\"{c.get('title')}\" gets no card: its first sentence doesn't say "
                            f"{'its number' if st['items'] == 'number' else 'its place'} "
                            f"(it starts \"{' '.join(str(c.get('lead') or '').split()[:6])}…\").")
    word_up, word = cinema.WORDS.get(st["language"], cinema.WORDS["English"])
    out, off_by = [], []
    n_all = len(items)
    for i, c in enumerate(items):
        num = (n_all - i) if st["count"] == "down" else (i + 1)
        kick = ""
        if st["cards"]:
            if st["kicker"] == "number_words":
                kick = f"{st['word'] or 'Number'} {cinema._num_words(num)}"
            elif st["kicker"] == "title":
                kick = f"{st['word'] or word} {num}"
            elif st["kicker"] == "place":
                kick = f"{cinema._ordinal(num)} {(st['word'] or 'Place').upper()}"
            else:
                kick = f"{(st['word'] or word_up).upper()} {num}"
            if st["layout"] == "wall":
                kick = f"{(st['word'] or word).upper()} {num:02d}"
        title, mood = str(c.get("title") or ""), str(c.get("mood") or "")
        if st["items"] == "place":                         # the film as its card shows it: no "5." or "Fifth Place:"
            import posters
            film, year = posters.split_title(title)
            title = f"{film} ({year})" if film and year else film or title
        lead = str(c.get("lead") or "")
        # what the narrator says as the card comes up: "Number five. Cocktail franks in the fondue pot." (two short
        # sentences when the first is only the number or the place)
        first = re.match(r"\s*(.+?[.!?](?:\s+[^.!?]{1,80}[.!?])?)(?=\s|$)", lead) if len(lead.split(".")[0].split()) <= 3 \
            else re.match(r"\s*(.+?[.!?])(?=\s|$)", lead)
        said = first.group(1) if first and len(first.group(1).split()) <= 12 else " ".join(lead.split()[:10]) + "…"
        if st["items"] == "number":
            # the number the script gives this item: said at its start, or written in its heading
            m = NUMBER_LEAD.match(lead) or NUMBER_LEAD.match(title + ".")
            if m and _to_int(m.group(1)) != num:
                off_by.append((kick, m.group(1)))
        if st["moods"] and not mood:
            problems.append(f"\"{title}\" has no mood (add \" | {st['moods'][0]}\" after its title).")
        elif st["moods"] and mood not in st["moods"]:
            problems.append(f"\"{title}\": \"{mood}\" is not one of this channel's music moods ({', '.join(st['moods'])}).")
        out.append({"kicker": kick, "title": title, "mood": mood, "said": said})
    if off_by and len(off_by) == len(out):
        # every card is off: the script is missing items, or counts the other way (cards are numbered from the count)
        problems.append(f"The cards count {out[0]['kicker']} to {out[-1]['kicker']}, but the script says "
                        f"\"Number {off_by[0][1]}\" to \"Number {off_by[-1][1]}\". Frontier numbers the cards by how "
                        f"many items the script has ({n_all}) — is part of the list missing, or is something before "
                        "the first item marked as a heading?")
    else:
        problems += [f"The card says {k} but the script says \"Number {said}\" — a number is missing, doubled or "
                     "out of order." for k, said in off_by]
    if st["heads"] and not items:
        problems.append("No chapter " + ("cards" if st["cards"] else "headings") + " would be made from this script.")
    if st["clips"] and not clips:
        problems.append("No interview clip is marked, so the video plays without the person's own voice.")
    elif st["clips"] and len(clips) > st["clips"]:
        problems.append(f"{len(clips)} interview clips are marked; this channel plays at most {st['clips']}.")
    return {"cards": out, "kind": "cards" if st["cards"] else "headings", "problems": problems, "chapters": len(chs),
            "clips": [{"what": str(c.get("what") or ""), "first": bool(c.get("first"))} for c in clips]}


MD_BOLD_LINE = re.compile(r"^[ \t]*(?:\*\*|__)(?P<t>[^*_\n]+?)(?:\*\*|__)[ \t]*$", re.M)


def repair(script: str, st: dict) -> tuple:
    """(script, [what was fixed]) — the heading mistakes a pasted script makes, put right the way a person would
    (2026-11-22: a VA put "## " in front of the whole intro paragraph, so the narrator never read it):
      - a line in **bold** (Markdown, as ChatGPT writes it) is a heading;
      - a "## " line that is really narration (a paragraph: more than 20 words or three sentences) loses its "## ",
        so the narrator reads it again;
      - in a numbered list whose headings carry the number ("## Number twenty-five. Tomato Meat Loaf."), every
        heading becomes a card — so a heading before the first item (the intro's) would be an extra card and is taken
        out (its line is not spoken either way)."""
    fixes = []
    if st["heads"]:
        n_bold = 0

        def bold(m):
            nonlocal n_bold
            t = m.group("t").strip()
            if len(t.split()) > 15:
                return m.group(0)
            n_bold += 1
            return "## " + t
        script = MD_BOLD_LINE.sub(bold, script)
        if n_bold:
            fixes.append(f"{n_bold} bold line{'s' if n_bold != 1 else ''} turned into heading{'s' if n_bold != 1 else ''}.")
    lines = script.split("\n")
    for i, ln in enumerate(lines):
        if not HEAD_LINE.match(ln):
            continue
        text = re.sub(r"^[ \t]*(?:#+[ \t]*)+", "", ln).replace("**", "").strip()
        if len(text.split()) > 20 or len(re.findall(r"[.!?](?:\s|$)", text)) >= 3:
            lines[i] = text
            fixes.append(f"\"{' '.join(text.split()[:7])}…\" was marked as a heading but it is narration — the \"##\" "
                         "was taken off, so the narrator reads it.")
        else:
            lines[i] = "## " + text
    if st["items"] == "number":
        heads = [i for i, ln in enumerate(lines) if HEAD_LINE.match(ln)]
        numbered = [i for i in heads if NUMBER_LEAD.match(lines[i][3:].strip() + ".")]
        if numbered and len(numbered) >= len(heads) // 2:
            for i in [i for i in heads if i < numbered[0]]:
                fixes.append(f"\"{lines[i][3:].strip()}\" was a heading before the first item — it would have become "
                             "an extra card, so it was taken out.")
                lines[i] = ""
    # the same title twice — once plain, once as a heading: the plain one would be read out loud (2026-11-23)
    import cinema
    for i in [i for i, ln in enumerate(lines) if HEAD_LINE.match(ln)]:
        want = _norm(clean_title(lines[i].lstrip("# ").split(" | ")[0]))
        for step in (-1, 1):
            k = i + step
            while 0 <= k < len(lines) and not lines[k].strip():
                k += step
            t = lines[k].strip() if 0 <= k < len(lines) else ""
            if want and t and not HEAD_LINE.match(t) and _norm(clean_title(t)) == want \
                    and not re.search(r"[.!?]$", t) and not NUMBER_LEAD.match(t + ".") and not cinema.PLACE_LEAD.match(t):
                fixes.append(f"\"{t}\" was there twice — the plain line was taken out, so the narrator doesn't read the "
                             "title.")
                lines[k] = ""
    script = re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip() + "\n"
    # a heading line always stands alone: a blank line before and after it
    script = re.sub(r"(?m)^(##[^\n]*)\n(?!\n)", r"\1\n\n", script)
    script = re.sub(r"(?m)([^\n])\n(##[^\n]*)$", r"\1\n\n\2", script)
    return script, fixes


def format(mv, style: str, script: str, title: str = "") -> dict:
    """{"on", "already", "script", "cards", "kind", "clips", "problems", "same_words", "method"} — the script with the
    marker lines its channel reads."""
    st = settings(mv, style)
    script = (script or "").replace("\r\n", "\n").replace("\r", "\n")
    base = {"on": st["on"], "label": st["label"], "cards": [], "clips": [], "kind": "cards" if st["cards"] else "headings",
            "same_words": True, "method": "", "script": script}
    if st.get("unsupported"):
        return {**base, "on": False, "problems": [f"{st['label']} builds its videos around interview answers it finds "
                                                  "while planning — a pasted script can't carry them. Leave the script "
                                                  "empty and let Frontier write it."]}
    if not st["on"]:
        return {**base, "problems": []}
    if len(script.split()) < 40:
        return {**base, "problems": ["Paste the whole script first."]}
    script, fixes = repair(script, st)
    need_heads = st["heads"] and not has_headings(script)
    need_clips = st["clips"] if st["clips"] and "[[clip:" not in script.lower() else 0
    already = not (need_heads or need_clips)
    problems, method = [], "check"
    fixed = script
    src = script                                          # what the narrator is meant to read (same_words)
    if not already:
        text = _unglue(script)
        anchors, drop = [], []
        plain = title_lines(text) if need_heads else []
        # the video's own title on top, and a writer's labels ("Introduction", "Outro"): neither a part nor spoken
        for x in [x for x in plain if is_label(x[2]) or (title and _norm(x[2]) == _norm(title))]:
            plain.remove(x)
            drop.append((x[0], "", x[1]))
            fixes.append(f"\"{x[2]}\" is {'a label' if is_label(x[2]) else 'the video title'}, so it was taken out — "
                         "the narrator doesn't read it.")
        if need_heads and st["items"] == "number":
            found = number_anchors(text)
            if len(found) >= 2:
                names = {_norm(name) for _o, name, _n, _l in found if name}
                for a, b, t in plain:                    # "Tomato Meat Loaf" alone above "Number 25. Tomato Meat Loaf."
                    if _norm(clean_title(t)) in names:
                        drop.append((a, "", b))
                        fixes.append(f"\"{t}\" was there twice — the plain line was taken out, so the narrator doesn't "
                                     "read the title.")
                    else:
                        problems.append(f"\"{t}\" stands alone like a title, so the narrator reads it. Delete that line if "
                                        "it is not narration.")
                method = "auto"
                for off, name, n, lead in found:
                    if not name:
                        problems.append(f"After \"{lead[:40]}\" the narrator doesn't say the name — type it after "
                                        f"\"## \" in the heading marked NAME.")
                    anchors.append((off, name or "NAME"))
        elif need_heads and len(plain) >= 2 and not st["moods"]:
            # the script names its own parts: those titles are the headings, word for word
            method = "titles"
            if not text[:plain[0][0]].strip():
                w0, w1 = set(_norm(plain[0][2]).split()), set(_norm(title).split())
                if len(plain) > 2 and w0 and len(w0 & w1) >= 0.6 * len(w0):
                    x = plain.pop(0)                     # the video's title, worded a little differently
                    drop.append((x[0], "", x[1]))
                    fixes.append(f"\"{x[2]}\" is the video title, so it was taken out — the narrator doesn't read it.")
                else:
                    problems.append(f"\"{clean_title(plain[0][2])}\" is the first line, so the video opens on its card "
                                    "with no hook before it. If it is only the video's title, delete that line.")
            anchors = [(a, clean_title(t), b) for a, b, t in plain]
            said = ", ".join(f"\"{clean_title(t)}\"" for _a, _b, t in plain[:8]) + ("…" if len(plain) > 8 else "")
            fixes.append(f"{len(plain)} title lines became headings, so the narrator doesn't read them: {said}. If one "
                         "of them is narration, take the \"## \" off it below.")
            plain = []
        ai_heads = need_heads and not anchors
        if ai_heads or need_clips:
            method = "ai"
            try:
                hs, cs = _ai_marks(mv, style, text, title, st, ai_heads, need_clips)
            except Exception as e:                       # noqa: BLE001
                return {**base, "method": "ai", "problems": [f"Frontier couldn't read the script just now "
                                                             f"({str(e)[:120]}). Try again in a minute."]}
            if ai_heads:
                got, miss = place_anchors(text, hs)
                # a heading placed at a title line the script already has takes that line's place, in its own words
                for off, head in got:
                    hit = next((x for x in plain if x[0] <= off <= x[1]
                                or (off > x[1] and not text[x[1]:off].strip())), None)
                    if hit is None:
                        anchors.append((off, head))
                        continue
                    plain.remove(hit)
                    mood = re.search(r"\s\|\s*\S+\s*$", head)
                    anchors.append((hit[0], clean_title(hit[2]) + (mood.group(0).rstrip() if mood else ""), hit[1]))
                    fixes.append(f"The title line \"{hit[2]}\" became a heading, so the narrator doesn't read it.")
                problems += miss
                problems += [f"\"{t}\" stands alone like a title but is not a heading, so the narrator reads it. If it "
                             "is a title, put \"## \" in front of it." for _a, _b, t in plain]
            if need_clips:
                got, miss = clip_anchors(text, cs, need_clips)
                anchors += got
                problems += miss
        anchors += drop
        fixed = insert(text, anchors) if anchors else script
        # what is left once the title lines are out (each one is named in `fixes`) must be spoken word for word
        src = _without(text, [(x[0], x[2]) for x in anchors if len(x) > 2])
    view = cards(mv, style, fixed)
    same = _spoken(src) == _spoken(fixed)
    if not same:
        problems.insert(0, "Some spoken words changed — use your original script instead.")
    return {**base, "already": already and not fixes, "script": fixed, "cards": view["cards"], "kind": view["kind"],
            "clips": view["clips"], "problems": problems + view["problems"], "same_words": same, "method": method,
            "fixes": fixes}


if __name__ == "__main__":                       # python scriptfmt.py <style> <script.txt>
    import sys
    import make_video as _mv
    import motion as _motion
    import styles as _styles
    _styles.apply_to_engine(_mv, _motion)
    r = format(_mv, sys.argv[1], Path(sys.argv[2]).read_text(encoding="utf-8"))
    print(json.dumps({k: v for k, v in r.items() if k != "script"}, indent=1, ensure_ascii=False)[:6000])
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(r["script"], encoding="utf-8")
