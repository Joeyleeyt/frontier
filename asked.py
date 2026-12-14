"""ASKED — "When Hollywood Legends Were Asked About <star>" videos: about half the film is real interview answers of
OTHER famous people talking about one star (co-stars, directors, family, rivals), the other half a narrator who
introduces each speaker and carries the story between them.

A separate mode. It runs only for a style whose look carries an "asked" block (styles/asked.json); every hook in the
engine asks `on()` first, so no other style changes.

The order is turned round from the rest of Frontier: the answers are found FIRST and the script is written around
them (a narrator reacting to what was really said), then the voice, then each answer is cut into the voice where the
script put its "[[clip: #n]]" line (soundbites.after_voice places it, cinema shows it).

    gather()           who knew the star -> YouTube searches -> captions read -> answers picked -> cut -> checked
    script_block()     the answers as the backbone of the outline and the script prompts
    narration_words()  the narration's own word budget (the answers fill the rest of the minutes)
    take()             the cut answer for a "[[clip: #n]]" line
    tag_rows()         the speaker's name and role on each placed clip (cinema draws the name title from them)
    quote_events()     yellow capital captions of what the speaker says + the name title, for libass

Every step is cached in job/asked/, and job/asked/CLIPS.md lists the chosen answers with their links for review.

    python asked.py find "Bruce Lee" [minutes]     the answers for a star, without making a video (a scratch folder)
"""
from __future__ import annotations

import json
import math
import re
import shutil
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import soundbites as SB

HERE = Path(__file__).resolve().parent
W, H = 1920, 1080
STRIP_PNG = HERE / "assets" / "asked" / "filmstrip.png"
WIN = (208, 117, 1504, 846)          # x, y, w, h of the picture inside the film-strip frame

DEFAULTS = {
    "clip_share": 0.5,               # the share of the minutes the answers fill
    "clip_min_s": 9.0,               # an answer's shortest and longest length
    "clip_max_s": 28.0,
    "avg_s": 18.0,                   # used to size how many answers a video wants
    "per_speaker": 2,                # answers from one person at most (a long video raises it: _caps)
    "per_video": 2,                  # answers from one source video at most (a long video raises it: _caps)
    "people": 18,                    # people asked about who knew the star (a long video asks for more: _caps)
    "videos_max": 80,                # source videos whose captions are read (a long video reads more: _caps)
    "frame": "filmstrip",            # "filmstrip" | "none"
    "skip_channels": ["Sovrenza"],   # never cut from another channel making this same format
    "skip_titles": r"were asked about|legends (talk|react|on) |asked about .* for \d+ minutes",
    # not an interview: the Statham 15-minute test read 51 videos and a third were trailers, film scenes, reviews,
    # rankings and fan essays — none of them can hold a famous person answering on camera
    "not_interview": (r"\btrailer\b|\bteaser\b|movie ?clip|\bclip\b.*\(\d{4}\)|\bscene\b|\breview\b|\branked\b|\branking"
                      r"|explained|\breacts?\b|\breaction\b|full movie|\bedit\b|\bamv\b|fan ?made|\bvs\.? |top \d+"
                      r"|\bevery .* movie|box office|\bmovieclips\b"),
}


def _caps(c: dict, want: int) -> dict:
    """A 15-minute video wants ~25 answers; the 2-minute limits (18 people, 2 per person, 2 per video, 80 videos)
    gave the Statham test 16 answers from 7 people. The limits grow with what the video wants."""
    c = dict(c)
    c["people"] = max(int(c["people"]), min(36, 10 + want))
    c["videos_max"] = max(int(c["videos_max"]), min(160, 40 + want * 4))
    c["per_speaker"] = max(int(c["per_speaker"]), min(4, math.ceil(want / 8)))
    c["per_video"] = max(int(c["per_video"]), min(3, math.ceil(want / 10)))
    return c

PEOPLE_PROMPT = """A YouTube channel makes compilations titled like "When Hollywood Legends Were Asked About <star>": real
interview clips of OTHER famous people talking, on camera, about one star.

The video's title: "[INSERT TITLE HERE]"

Who is the star, and who are the people most likely to be on camera somewhere talking about them — co-stars, directors,
producers, rivals, opponents, friends, students, family who give interviews, famous admirers? Famous first. Only real
people who really knew, worked with, fought, or publicly admired the star. Never the star themself.
Return ONLY a JSON array with one object:
[{"star": "the star's full name as commonly written", "aliases": ["surname", "nickname", "other spellings"],
  "field": "actor / boxer / singer ... in one or two words",
  "people": [{"name": "full name", "relation": "how they knew the star, 2-6 words"}]}]
List [INSERT N HERE] people."""

ANSWER_PROMPT = """You are cutting a compilation: "When Hollywood Legends Were Asked About [INSERT STAR HERE]" — famous
people answering, on camera and in their own words, about [INSERT WHO HERE].

Below are transcripts (numbered by minutes:seconds) of YouTube videos where [INSERT STAR HERE] is mentioned. Find every
ANSWER in them where a NAMED person talks about [INSERT STAR HERE]: a memory, a story, praise, an honest opinion,
something funny or moving.
- Each answer runs [INSERT MIN HERE] to [INSERT MAX HERE] seconds of speech, starts at the beginning of a sentence and
  ends at the end of one, and makes sense on its own without the question before it. Most transcripts are automatic
  and carry no punctuation: judge where a thought begins and ends by its meaning. The last words are where the speaker
  FINISHES the thought — never a word like "but", "and", "so", "because" or "I" — and the first words never begin in
  the middle of a story whose start is missing ("He says, I win" needs the line before it).
- ONE speaker, who is NOT [INSERT STAR HERE] and NOT the host asking. Who speaks must be clear from the video's title,
  channel or words (the title "Quentin Tarantino on Bruce Lee", a host saying "my next guest, Jackie Chan", the speaker
  saying "when I worked with him on ..."). If you cannot tell who speaks, leave it out.
- JOINT INTERVIEWS COUNT: most interviews are press junkets with [INSERT STAR HERE] sitting beside a co-star. There the
  transcript has no names, but the words tell who speaks: someone who talks ABOUT [INSERT STAR HERE] in the third person
  ("Jason always…", "he did his own stunts", "working with him") is the OTHER guest, named in the title — and a host's
  question just before ("Ben, what was it like…") names them too. Those answers are wanted. [INSERT STAR HERE] talking
  about themself ("I", "me", "my") is never an answer.
- Never a narrator reading over footage, never a host's question or introduction, never an advert or a channel intro.
Return ONLY a JSON array (or [] when nothing fits), best first:
[{"video": "the video id", "speaker": "full name", "role": "how they knew the star, 2-6 words",
  "first_words": "the first 4 to 6 words, copied exactly from the transcript",
  "last_words": "the last 4 to 6 words, copied exactly", "says": "what they say, one short line",
  "strength": 1-10 (how gripping this is for a viewer)}]

[INSERT VIDEOS HERE]"""

SPEAKER_PROMPT = """These 3 frames (start, middle, end) are from a clip meant to show [INSERT SPEAKER HERE]
([INSERT ROLE HERE]) speaking, in an interview, about [INSERT STAR HERE].
The clip comes from the video "[INSERT TITLE HERE]" (channel: [INSERT CHANNEL HERE]). What is said in it:
"[INSERT WORDS HERE]"
Is the person SPEAKING in this clip [INSERT SPEAKER HERE] — or someone else: a talk-show or podcast host, an
interviewer, another guest, a narrator, [INSERT STAR HERE] themself? Do not judge by recognising a face. Judge by the
context: a name caption or lower third, the guest's chair against the host's desk, the video's title, and the words (a
speaker telling their own memory of the star in the first person). When it cannot be told, answer false.
Also say whether a big watermark, channel name or web address is burned ACROSS the picture (a small corner logo is fine)
— count as a watermark too a photo or a second picture PASTED onto the video by whoever re-uploaded it (a picture-in-
picture of the star in a corner, a fan channel's edit),
and whether the picture carries burned-in SUBTITLES: the spoken words written along the bottom as they are said. A name
caption or lower third naming the speaker, a show's title or a channel logo is NOT subtitles (that is fine).
Answer ONLY with JSON: {"ok": true|false, "speaker": "who speaks, 3-8 words", "watermark": true|false,
"subtitles": true|false, "why": "short"}"""

BLOCK = """

THE INTERVIEW ANSWERS — THE BACKBONE OF THIS VIDEO
This video is a compilation of real interview answers about [INSERT STAR HERE], with your narration between them. The
answers below are already cut and play with their own sound, word for word as written here. Together they run about
[INSERT CLIP S HERE] seconds; your narration is only the words BETWEEN them.
[INSERT CLIPS HERE]
HOW TO USE THEM
- Use EVERY answer exactly once, in the order that tells the best story (you choose the order — open strong).
- NEVER two answers of the same person back to back: when someone has two or three answers, spread them through the
  video with other people between them (the Statham test played Dwayne Johnson three times in a row).
- Before each answer, a short narration paragraph (two to five sentences) that introduces the speaker by name and who
  they are to [INSERT STAR HERE], and sets up the moment — the film, the fight, the year, the place — WITHOUT saying
  what they are about to say. Then one line holding only the marker, e.g.  [[clip: #3]]  (# and the answer's number).
- After an answer, the narration reacts in a sentence and carries the story on to the next person. The facts between
  the answers must be real: real films, years, places, events.
- The script OPENS ON NARRATION: two or three sentences of hook before the first marker, never a marker first (an
  answer at the very first second is cut short by the edit).
- The FIRST SENTENCE is about [INSERT STAR HERE] himself or herself: a striking real moment of the star — a stunt, a
  fight, a famous line, a turning point — that the footage can show with the star on screen. Never open on a date, a
  city or a production fact ("London, 2018. The set of…" put a London skyline on the first seconds of the Statham test).
- Never end on a marker: the last lines are narration (the closing thought and a line inviting comments).
- Never quote or retell an answer in the narration — the viewer is about to hear it, or just heard it.
"""


# ── settings ─────────────────────────────────────────────────────────────────────────────────────────────────────────
def conf(mv, style: str) -> dict:
    """The style's look.asked block over DEFAULTS, or {} when this style is not in the ASKED mode."""
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    c = look.get("asked")
    if not isinstance(c, dict) or c.get("on", True) is False:
        return {}
    return dict(DEFAULTS, **c)


def on(mv, style: str) -> bool:
    return bool(conf(mv, style))


def _log(mv, msg: str) -> None:
    (mv.log if mv is not None and hasattr(mv, "log") else print)(msg)


def _norm(w: str) -> str:
    return SB._norm(w)


def _stamp(t: float) -> str:
    return SB._stamp(t)


def _rjson(p: Path, default=None):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _wjson(p: Path, data) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


# ── 1. who the star is, and who talks about them ─────────────────────────────────────────────────────────────────────
def subject(mv, work: Path, title: str, c: dict) -> dict:
    f = work / "subject.json"
    got = _rjson(f)
    if (isinstance(got, dict) and got.get("star") and got.get("title") == title
            and int(got.get("asked_n") or len(got.get("people") or [])) >= int(c["people"])):
        return got
    prompt = PEOPLE_PROMPT.replace("[INSERT TITLE HERE]", title).replace("[INSERT N HERE]", str(int(c["people"])))
    with SB._claude_kind(mv, "asked.people"):
        ans = mv._json_items(prompt, max_tokens=2500)
    d = next((x for x in ans if isinstance(x, dict) and x.get("star")), {}) if isinstance(ans, list) else {}
    if not d:
        raise RuntimeError("could not tell who the video is about")
    d["title"] = title
    d["asked_n"] = int(c["people"])
    d["people"] = [p for p in (d.get("people") or []) if isinstance(p, dict) and p.get("name")][:int(c["people"])]
    d["aliases"] = [str(a) for a in (d.get("aliases") or []) if str(a).strip()]
    _wjson(f, d)
    _log(mv, f"asked: {d['star']} ({d.get('field', '')}) — {len(d['people'])} people who may talk about them: "
             + ", ".join(p["name"] for p in d["people"][:8]) + ("…" if len(d["people"]) > 8 else ""))
    return d


# ── 2. the videos ────────────────────────────────────────────────────────────────────────────────────────────────────
def candidates(mv, work: Path, subj: dict, c: dict) -> list:
    """[{id, title, duration, channel, words, hits}] — videos with English captions in which the star is named."""
    f = work / "candidates.json"
    sig = f"v2:{len(subj['people'])}:{int(c['videos_max'])}"
    got = _rjson(f)
    if isinstance(got, dict) and got.get("sig") == sig and got.get("vids"):
        return got["vids"]
    star = subj["star"]
    queries = []
    for p in subj["people"]:
        queries += [f"{p['name']} on {star}", f"{p['name']} talks about {star}", f"{p['name']} {star} interview"]
    queries += [f"{star} tribute interview", f"celebrities talk about {star}", f"{star} remembered by co-star",
                f"working with {star} interview"]
    skip_t = re.compile(str(c.get("skip_titles") or r"(?!x)x") + "|" + str(c.get("not_interview") or r"(?!x)x"), re.I)
    skip_c = {str(x).lower() for x in (c.get("skip_channels") or [])}
    seen, vids = set(), []
    with ThreadPoolExecutor(max_workers=4) as ex:
        for q, rows in zip(queries, ex.map(lambda q: SB.search(q, 6), queries)):
            for v in rows:
                if v["id"] in seen or not (30 <= float(v.get("duration") or 0) <= 5400):
                    continue
                if skip_t.search(v.get("title") or "") or str(v.get("channel") or "").lower() in skip_c:
                    continue
                seen.add(v["id"])
                vids.append(dict(v, q=q))
    _log(mv, f"asked: {len(queries)} searches -> {len(vids)} videos")
    # a person named in the title first: "Jackie Chan on Bruce Lee" over "Bruce Lee's best fights"
    names = [_norm(p["name"].split()[-1]) for p in subj["people"]]
    vids.sort(key=lambda v: 0 if any(n and n in _norm(v.get("title", "").replace(" ", "")) for n in names) else 1)
    who = f"{star} ({subj.get('field', '')})"
    kept = []
    for i in range(0, len(vids), 40):
        kept += SB._about(mv, vids[i:i + 40], who)
    kept = kept[:int(c["videos_max"])]
    with ThreadPoolExecutor(max_workers=6) as ex:
        words = list(ex.map(lambda v: SB.words_of(v["id"], work), kept))
    out = []
    for v, ws in zip(kept, words):
        if len(ws) < 40:
            continue
        hits = _star_hits(ws, subj, v)
        if hits:
            out.append(dict(v, words=ws, hits=hits))
    _log(mv, f"asked: {len(out)} of {len(kept)} videos have captions that name {star}")
    _wjson(f, {"sig": sig, "vids": out})
    return out


def _close(a: str, b: str) -> bool:
    """Two words one or two letters apart ("statham" / "statum" / "stathum"): automatic captions mishear surnames."""
    if a == b:
        return True
    if len(a) < 5 or len(b) < 5 or abs(len(a) - len(b)) > 2:
        return False
    import difflib
    # 0.75: "statum" for "statham" is 0.77; a near miss only widens what Claude reads, it never picks an answer
    return difflib.SequenceMatcher(None, a, b).ratio() >= 0.75


def _star_hits(ws: list, subj: dict, v: dict) -> list:
    """The seconds where the star comes up in a video's captions. The Statham test found 9 of 48 videos: automatic
    captions mishear surnames, and a co-star at a junket says "Jason", not "Jason Statham". So: the full name or an
    alias; a surname within two letters; the first name alone when the video's title names the star; and a short
    video whose title names both the star and someone who knew them counts throughout."""
    star = subj["star"]
    parts = [_norm(w) for w in star.split() if _norm(w)]
    sur, first = (parts[-1] if parts else ""), (parts[0] if len(parts) > 1 else "")
    names = [[_norm(w) for w in n.split() if _norm(w)] for n in [star] + list(subj.get("aliases") or [])]
    hits = {round(a, 2) for a, _b, _i in SB._name_hits(ws, [n for n in names if n])}
    title = _norm(str(v.get("title") or "").replace(" ", ""))
    titled = bool(sur) and sur in title
    for a, _b, w in ws:
        t = _norm(w)
        if (sur and _close(t, sur)) or (titled and first and t == first):
            hits.add(round(float(a), 2))
    dur = float(v.get("duration") or 0)
    people = [_norm(p["name"].split()[-1]) for p in subj.get("people") or [] if p.get("name")]
    if titled and 0 < dur <= 900 and any(p and p in title for p in people):
        hits.update(float(x) for x in range(0, int(dur), 90))
    return sorted(hits)


def _excerpt(v: dict) -> str:
    """The lines around every mention of the star (45 s before, 75 s after), at most 160 lines."""
    lines = SB._lines(v["words"], per=14)
    keep = [ln for ln in lines if any(h - 45 <= ln[0] <= h + 75 for h in v["hits"])][:160]
    return (f"VIDEO {v['id']} — \"{v.get('title', '')[:90]}\" (channel: {v.get('channel', '')[:40]})\n"
            + "\n".join(f"  [{_stamp(t)}] {txt}" for t, txt in keep))


# ── 3. the answers ───────────────────────────────────────────────────────────────────────────────────────────────────
def answers(mv, work: Path, subj: dict, vids: list, c: dict) -> list:
    f = work / "answers.json"
    sig = "v2:" + ",".join(sorted(v["id"] for v in vids))
    got = _rjson(f)
    if isinstance(got, dict) and got.get("sig") == sig:
        return got.get("answers") or []
    star = subj["star"]
    who = f"{star}, the {subj.get('field', 'star')}"
    batches = [vids[i:i + 4] for i in range(0, len(vids), 4)]

    def ask(batch):
        prompt = (ANSWER_PROMPT.replace("[INSERT STAR HERE]", star).replace("[INSERT WHO HERE]", who)
                  .replace("[INSERT MIN HERE]", f"{c['clip_min_s']:.0f}").replace("[INSERT MAX HERE]", f"{c['clip_max_s']:.0f}")
                  .replace("[INSERT VIDEOS HERE]", "\n\n".join(_excerpt(v) for v in batch)))
        try:
            with SB._claude_kind(mv, "asked.answers"):
                ans = mv._json_items(prompt, max_tokens=3000)
        except (SystemExit, Exception) as e:                    # noqa: BLE001 - this batch gives nothing
            _log(mv, f"  asked: a batch of answers failed ({type(e).__name__})")
            return []
        ids = {v["id"] for v in batch}
        return [x for x in ans if isinstance(x, dict) and str(x.get("video")) in ids and x.get("speaker")]

    out = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for rows in ex.map(ask, batches):
            out += rows
    star_n = _norm(star)
    out = [a for a in out if _norm(a.get("speaker", "")) != star_n and str(a.get("speaker", "")).strip().lower()
           not in ("unknown", "host", "narrator", "")]
    for a in out:
        try:
            a["strength"] = float(a.get("strength") or 5)
        except (TypeError, ValueError):
            a["strength"] = 5.0
    out.sort(key=lambda a: -a["strength"])
    _log(mv, f"asked: {len(out)} answers about {star} found in {len(vids)} videos")
    _wjson(f, {"sig": sig, "answers": out})
    return out


# ── 4. cutting and checking ──────────────────────────────────────────────────────────────────────────────────────────
def _speaker_ok(mv, dest: Path, v: dict, ans: dict, star: str, words: str) -> tuple:
    files = [f for f in (dest.with_name(f"{dest.stem}_f{j}.jpg") for j in range(3)) if f.exists()]
    if not files or not hasattr(mv, "claude_vision"):
        return False, "no frames to check who speaks"
    prompt = (SPEAKER_PROMPT.replace("[INSERT SPEAKER HERE]", str(ans["speaker"]))
              .replace("[INSERT ROLE HERE]", str(ans.get("role") or "")).replace("[INSERT STAR HERE]", star)
              .replace("[INSERT TITLE HERE]", str(v.get("title") or "?")[:120])
              .replace("[INSERT CHANNEL HERE]", str(v.get("channel") or "?")[:60])
              .replace("[INSERT WORDS HERE]", words[:700]))
    try:
        with SB._claude_kind(mv, "asked.speaker"):
            raw = mv.claude_vision(prompt, files, max_tokens=300)
        m = re.search(r"\{.*\}", raw or "", re.DOTALL)
        d = json.loads(m.group(0)) if m else {}
    except Exception as e:                                      # noqa: BLE001 - unchecked = refused
        return False, f"the speaker check failed ({type(e).__name__})"
    # our own yellow captions go on every answer: someone else's subtitles under them would be two sets of words
    ok = d.get("ok") is True and not d.get("watermark") and not d.get("subtitles")
    return ok, (f"{str(d.get('speaker') or '?')[:50]}: {str(d.get('why') or '')[:90]}"
                + (" (watermark)" if d.get("watermark") else "") + (" (burned-in subtitles)" if d.get("subtitles") else ""))


def _lines_of(v: dict, a: float, b: float, lo: float) -> list:
    """What is said, in short lines on the clip's own clock: [[t0, t1, text]]."""
    lines, cur, t0 = [], [], None
    for wa, wb, w in v["words"]:
        if wa < a - 0.05 or wa > b + 0.05:
            continue
        if not cur:
            t0 = wa
        cur.append(w)
        if len(cur) >= 6 or re.search(r"[.!?,]$", w):
            lines.append([round(t0 - lo, 3), round(wb - lo, 3), " ".join(cur)])
            cur = []
    if cur:
        lines.append([round(t0 - lo, 3), round(min(b, t0 + 3.0) - lo, 3), " ".join(cur)])
    # a line stays up until the next one comes, so the caption does not blink between phrases
    for i in range(len(lines) - 1):
        if lines[i + 1][0] - lines[i][1] < 0.6:
            lines[i][1] = round(max(lines[i][1], lines[i + 1][0] - 0.02), 3)
    return lines


DANGLING = {"but", "and", "so", "i", "the", "a", "an", "to", "of", "because", "that", "he", "she", "we", "you",
            "it", "with", "for", "or", "was", "is", "like", "um", "uh", "my", "his", "her", "if", "when", "then"}


def _span_strict(words: list, first: str, last: str):
    """(i, j) word indexes of the answer: its first words, and its last words AFTER them within 160 words — or None.
    soundbites._span falls back to "forty words on" when the last words are not found; an answer cut there ended
    mid-sentence ("…and I said I")."""
    toks = [_norm(w) for _, _, w in words]
    f = [t for t in (_norm(w) for w in first.split()) if t][:6]
    l_ = [t for t in (_norm(w) for w in last.split()) if t][-6:]
    if len(f) < 2 or len(l_) < 2:
        return None

    def find(seq, lo, hi):
        n = len(seq)
        need = n if n < 3 else n - 1
        for i in range(lo, min(hi, len(toks) - n + 1)):
            if sum(1 for x, y in zip(toks[i:i + n], seq) if x == y) >= need:
                return i
        return -1
    i = find(f, 0, len(toks))
    if i < 0:
        return None
    j = find(l_, i + 1, i + 160)
    return (i, j + len(l_) - 1) if j >= 0 else None


def _breath_edges(words: list, i: int, j: int, most_s: float, min_s: float = 8.0):
    """The answer's edges moved to where the speaker breathes: auto captions carry no full stops, so the end runs on to
    the next pause (a gap of 0.45 s, at most 4 s later and never past most_s) and an end on a word that cannot end a
    sentence ("but", "and", "I") is refused; a start in the middle of a phrase steps back to the breath before it."""
    if i > 0 and words[i][0] - words[i - 1][1] < 0.2:
        k = i
        while k > 0 and words[i][0] - words[k - 1][0] < 2.5 and words[k][0] - words[k - 1][1] < 0.35:
            k -= 1
        if k > 0 and words[k][0] - words[k - 1][1] >= 0.35:
            i = k
    k = j
    while (k + 1 < len(words) and words[k + 1][0] - words[k][1] < 0.45 and words[k + 1][1] - words[j][1] < 4.0
           and words[k + 1][1] - words[i][0] <= most_s):
        k += 1
    if k + 1 >= len(words) or words[k + 1][0] - words[k][1] >= 0.45:
        j = k                                  # a pause after it: the thought ends there
    if _norm(words[j][2]) in DANGLING:
        # it ends on "but" / "and": the answer ends at the last pause before, on a word that can end a sentence (the
        # 15-minute Statham test dropped five answers here that were whole a sentence earlier)
        back = [k_ for k_ in range(j - 1, i, -1) if words[k_ + 1][0] - words[k_][1] >= 0.35
                and _norm(words[k_][2]) not in DANGLING and float(words[k_][1]) - float(words[i][0]) >= min_s]
        if not back:
            return None
        j = back[0]
    return i, j


def _cut_one(mv, work: Path, k: int, ans: dict, v: dict, star: str, c: dict):
    ij = _span_strict(v["words"], str(ans.get("first_words") or ""), str(ans.get("last_words") or ""))
    if ij is None:
        return None, "the words were not found in the captions"
    ij = _breath_edges(v["words"], ij[0], ij[1], float(c["clip_max_s"]) + 4, float(c["clip_min_s"]))
    if ij is None:
        return None, "it ends mid-sentence"
    a, b = float(v["words"][ij[0]][0]), float(v["words"][ij[1]][1])
    if b - a > c["clip_max_s"] + 4 or b - a < c["clip_min_s"] - 2:
        return None, f"{b - a:.0f} s long"
    lo = max(0.0, a - SB.QUOTE_PAD[0])
    dest = work / "clips" / f"ask_{k:02d}"
    try:
        got = SB.cut(v["id"], lo, b + SB.QUOTE_PAD[1], dest, work)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as e:
        return None, f"the cut failed ({type(e).__name__})"
    if got < c["clip_min_s"] - 2:
        return None, "the download came back short"
    look = SB._on_camera(mv, [(dest, got, v["id"], v.get("title", ""), "")])[0]
    if look[0] and look[1] and not look[2]:
        # the answer drifts into B-roll or a title card at its end (the Statham test: Dwayne Johnson's answer ended on
        # a magazine's "Movies" card): it ends at the last pause before the drift, when that still leaves an answer
        words = v["words"]
        cut_at = a + (b - a) * 0.7
        j = max((k_ for k_ in range(ij[0], ij[1]) if float(words[k_][1]) <= cut_at
                 and float(words[k_ + 1][0]) - float(words[k_][1]) >= 0.4
                 and _norm(words[k_][2]) not in DANGLING), default=None)
        if j is not None and float(words[j][1]) - a >= c["clip_min_s"]:
            b = float(words[j][1])
            try:
                got = SB.cut(v["id"], lo, b + SB.QUOTE_PAD[1], dest, work)
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
                got = 0.0
            look = SB._on_camera(mv, [(dest, got, v["id"], v.get("title", ""), "")])[0] if got > 1 else (0, 0, 0)
            if all(look):
                _log(mv, f"  asked: {ans['speaker']} ({v['id']}) drifts off camera at its end — cut to {got:.1f} s")
    if look[0] and look[2] and not look[1]:
        # it cuts away to film footage in the middle and comes back: a junket answer does that, and the speaker's voice
        # carries on over it (the name title is on the first seconds, where the speaker is on camera)
        _log(mv, f"  asked: {ans['speaker']} ({v['id']}) cuts away in the middle — kept")
        look = (True, True, True)
    if not all(look):
        return None, "not a person on camera at its start and end"
    said = " ".join(w for wa, _wb, w in v["words"] if a - 0.05 <= wa <= b + 0.05)
    ok, why = _speaker_ok(mv, dest, v, ans, star, said)
    if not ok:
        return None, f"speaker not confirmed — {why}"
    return {"dest": str(dest), "dur": round(got, 3), "a": round(a, 2), "b": round(b, 2), "lo": round(lo, 2),
            "lines": _lines_of(v, a, b, lo), "said": said, "check": why}, ""


def _overlap(x: str, y: str) -> float:
    """How much two answers say the same: shared content words over the shorter answer's words."""
    a = {_norm(w) for w in str(x).split() if len(_norm(w)) > 3}
    b = {_norm(w) for w in str(y).split() if len(_norm(w)) > 3}
    return len(a & b) / max(1, min(len(a), len(b)))


GHOST = re.compile(r"thanks? (you )?for watching|please subscribe|like and subscribe|see you (in the )?next|"
                   r"subtitles by|transcribed by", re.I)

FIX_PROMPT = """These caption lines were heard by a speech recogniser in an interview clip of [INSERT SPEAKER HERE] talking
about [INSERT STAR HERE]. YouTube's own automatic captions of the same words are below for reference (they are often
worse, but sometimes catch a name). Names that may come up: [INSERT NAMES HERE].
Fix ONLY words that were misheard — mostly names of people, films, shows and places — and drop "uh"/"um". Keep every
other word as it is, one output line per input line, in the same order.
LINES:
[INSERT LINES HERE]
YOUTUBE'S CAPTIONS: "[INSERT REF HERE]"
Return JSON only: {"lines": ["...", "..."]}"""


def _heard_lines(mv, wav: Path, said: str, subj: dict, ans: dict) -> list:
    """The answer's captions from its OWN sound: YouTube's automatic captions wrote "my eyes pop black" and "Boost Lee";
    a speech recogniser hears the clip itself (word times, lines broken at punctuation), then one cheap Claude call
    fixes misheard names. [] when no recogniser is there (YouTube's captions stay)."""
    try:
        from faster_whisper import WhisperModel
        if SB._WHISPER is None:
            SB._WHISPER = WhisperModel("small", device="cpu", compute_type="int8")
        segs, _ = SB._WHISPER.transcribe(str(wav), language="en", vad_filter=True, word_timestamps=True,
                                         vad_parameters={"min_speech_duration_ms": 300})
        words = [w for sg in segs if sg.no_speech_prob < 0.6 for w in (sg.words or [])]
    except Exception as e:                                      # noqa: BLE001 - YouTube's captions then
        _log(mv, f"  asked: captions stay YouTube's ({type(e).__name__})")
        return []
    lines, cur = [], []
    for w in words:
        if re.fullmatch(r"\W*(uh|um|uhm|erm)\W*", w.word.strip(), re.I):
            continue
        cur.append(w)
        if len(cur) >= 6 or re.search(r"[.!?,;]$", w.word.strip()):
            lines.append([round(float(cur[0].start), 3), round(float(cur[-1].end), 3),
                          " ".join(x.word.strip() for x in cur).strip()])
            cur = []
    if cur:
        lines.append([round(float(cur[0].start), 3), round(float(cur[-1].end), 3), " ".join(x.word.strip() for x in cur).strip()])
    # the recogniser's known inventions in a quiet tail ("Thanks for watching." closed Amy Smart's answer in the
    # Statham test) — dropped unless YouTube's own captions really carry the words
    ghost = GHOST
    ref = _norm(said.replace(" ", ""))
    lines = [ln for ln in lines if ln[2] and not (ghost.search(ln[2]) and _norm(ln[2].replace(" ", "")) not in ref)]
    if len(lines) < 2:
        return []
    for i in range(len(lines) - 1):                            # a line stays up until the next one comes
        if lines[i + 1][0] - lines[i][1] < 0.6:
            lines[i][1] = round(max(lines[i][1], lines[i + 1][0] - 0.02), 3)
    names = ", ".join([subj["star"]] + [p["name"] for p in subj.get("people", [])][:24])
    prompt = (FIX_PROMPT.replace("[INSERT SPEAKER HERE]", str(ans.get("speaker") or ""))
              .replace("[INSERT STAR HERE]", subj["star"]).replace("[INSERT NAMES HERE]", names)
              .replace("[INSERT LINES HERE]", "\n".join(ln[2] for ln in lines)).replace("[INSERT REF HERE]", said[:1500]))
    try:
        with SB._claude_kind(mv, "asked.captions"):
            raw = mv.claude(prompt, getattr(mv, "SCRIPT_MODEL", "claude-sonnet-5"), max_tokens=1500)
        m = re.search(r"\{.*\}", str(raw or ""), re.S)
        new = [str(x).strip() for x in (json.loads(m.group(0)).get("lines") if m else [])]
        if len(new) == len(lines):
            for ln, t in zip(lines, new):
                ln[2] = t or ln[2]
    except Exception as e:                                      # noqa: BLE001 - the heard words then
        _log(mv, f"  asked: caption names not checked ({type(e).__name__})")
    return lines


def _want_n(minutes: float, c: dict) -> int:
    return max(2, int(math.ceil(minutes * 60.0 * float(c["clip_share"]) / float(c["avg_s"]))))


def gather(mv, job: Path, title: str, style: str, minutes: float) -> list:
    """The answers this video plays: [{n, speaker, role, says, video, title, channel, link, a, b, dur, mp4, wav, lines}].
    Cached in job/asked/clips.json for these minutes."""
    c = conf(mv, style)
    if not c:
        return []
    work = Path(job) / "asked"
    done = _rjson(work / "clips.json")
    if isinstance(done, dict) and done.get("minutes") == minutes and done.get("title") == title:
        return done.get("clips") or []
    work.mkdir(parents=True, exist_ok=True)
    want = _want_n(minutes, c)
    c = _caps(c, want)
    subj = subject(mv, work, title, c)
    vids = candidates(mv, work, subj, c)
    found = answers(mv, work, subj, vids, c)
    by_id = {v["id"]: v for v in vids}
    # the best answers first, spread over people and videos; twice as many tried as wanted (some fail the checks)
    # first one answer per person (a short video never hears one person twice while others wait), then a second each
    picks, n_spk, n_vid, taken = [], {}, {}, set()
    for cap in range(1, int(c["per_speaker"]) + 1):
        for k_, ans in enumerate(found):
            v = by_id.get(str(ans.get("video")))
            if v is None or k_ in taken or len(picks) >= want * 2 + 2:
                continue
            spk = _norm(ans["speaker"])
            if n_spk.get(spk, 0) >= cap or n_vid.get(v["id"], 0) >= int(c["per_video"]):
                continue
            picks.append((ans, v))
            taken.add(k_)
            n_spk[spk] = n_spk.get(spk, 0) + 1
            n_vid[v["id"]] = n_vid.get(v["id"], 0) + 1
    _log(mv, f"asked: cutting {len(picks)} answers for {want} wanted…")
    results = [None] * len(picks)
    rejected = [None] * len(picks)

    def run(i):
        ans, v = picks[i]
        try:
            res, why = _cut_one(mv, work, i + 1, ans, v, subj["star"], c)
        except Exception as e:                                  # noqa: BLE001 - one answer, never the video
            res, why = None, f"{type(e).__name__}: {str(e)[:120]}"
        if res is None:
            _log(mv, f"  asked: {ans['speaker']} ({v['id']}) left out — {why}")
            rejected[i] = {"speaker": ans["speaker"], "video": v["id"], "title": v.get("title", ""), "why": why,
                           "says": ans.get("says") or ""}
        results[i] = res

    with ThreadPoolExecutor(max_workers=4) as ex:
        list(ex.map(run, range(len(picks))))
    clips, n_spk = [], {}
    for (ans, v), res in zip(picks, results):
        if res is None or len(clips) >= want:
            continue
        # the same speaker twice only when they have something else to say (never two answers from one stretch, and
        # never the same story told twice: the Bruce Lee test played Kareem's "Linda kicked the bag" in two interviews)
        if any(c_["video"] == v["id"] and abs(c_["a"] - res["a"]) < 40 for c_ in clips):
            continue
        same = [c_ for c_ in clips if _norm(c_["speaker"]) == _norm(ans["speaker"])]
        if any(_overlap(c_["said"], res["said"]) > 0.22 for c_ in same):
            _log(mv, f"  asked: {ans['speaker']} ({v['id']}) left out — the same story as their other answer")
            continue
        n = len(clips) + 1
        dest = work / "clips" / f"clip_{n:02d}"
        for ext in (".mp4", ".wav"):
            shutil.copyfile(res["dest"] + ext, str(dest) + ext)
        if str(c.get("frame") or "filmstrip") == "filmstrip":
            _frame(dest)
        heard = _heard_lines(mv, Path(str(dest) + ".wav"), res["said"], subj, ans)
        if heard:
            res["lines"], res["said"] = heard, " ".join(x[2] for x in heard)
        clips.append({"n": n, "speaker": ans["speaker"], "role": ans.get("role") or "", "says": ans.get("says") or "",
                      "video": v["id"], "title": v.get("title", ""), "channel": v.get("channel", ""),
                      "link": f"https://www.youtube.com/watch?v={v['id']}&t={int(res['a'])}s",
                      "a": res["a"], "b": res["b"], "dur": res["dur"], "mp4": str(dest) + ".mp4",
                      "wav": str(dest) + ".wav", "lines": res["lines"], "said": res["said"],
                      "strength": ans.get("strength"), "check": res["check"]})
    _wjson(work / "clips.json", {"title": title, "minutes": minutes, "star": subj["star"], "clips": clips})
    left = [r for r in rejected if r]
    _wjson(work / "rejected.json", left)                  # why each answer was left out (the log goes with the job)
    _review_list(work, subj["star"], title, clips, want, left)
    _log(mv, f"asked: {len(clips)} of {want} answers ready ({sum(x['dur'] for x in clips):.0f} s) — "
             + ", ".join(f"#{x['n']} {x['speaker']}" for x in clips) + f"; the list: {work / 'CLIPS.md'}")
    if len(clips) < want:
        _log(mv, f"asked: ⚠ only {len(clips)} of {want} answers passed the checks — the narration fills the rest")
    return clips


def _review_list(work: Path, star: str, title: str, clips: list, want: int, left: list = ()) -> None:
    rows = [f"# Interview answers — {title}", "", f"{len(clips)} of {want} wanted, about {star}. "
            "Check each one: is it really this person, and is it worth hearing?", ""]
    for x in clips:
        rows += [f"## #{x['n']} {x['speaker']} — {x['role']} ({x['dur']:.0f} s)",
                 f"- Says: {x['says']}", f"- Words: \"{x['said'][:600]}\"",
                 f"- Source: {x['title']} ({x['channel']}) — {x['link']}", f"- Check: {x['check']}", ""]
    if left:
        rows += ["# Left out", ""] + [f"- {r['speaker']} — {r['title'][:70]} ({r['video']}): {r['why']}" for r in left]
    (work / "CLIPS.md").write_text("\n".join(rows), encoding="utf-8")


# ── 5. the frame ─────────────────────────────────────────────────────────────────────────────────────────────────────
def _strip_png() -> Path:
    """The film strip laid over every answer: a black strip with sprocket holes round a window, a soft shadow. Drawn
    once (assets/asked/filmstrip.png)."""
    if STRIP_PNG.exists():
        return STRIP_PNG
    from PIL import Image, ImageDraw, ImageFilter
    x, y, w, h = WIN
    band = 62
    sx0, sy0, sx1, sy1 = x - 40, y - band, x + w + 40, y + h + band
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ImageDraw.Draw(shadow).rectangle([sx0 + 10, sy0 + 16, sx1 + 10, sy1 + 16], fill=(0, 0, 0, 170))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    strip = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(strip)
    d.rectangle([sx0, sy0, sx1, sy1], fill=(14, 13, 12, 255))
    d.rectangle([x, y, x + w - 1, y + h - 1], fill=(0, 0, 0, 0))
    hole_w, hole_h, step = 30, 20, 58
    for hx in range(sx0 + 24, sx1 - 24 - hole_w, step):
        for hy in (sy0 + (band - hole_h) // 2, y + h + (band - hole_h) // 2):
            d.rounded_rectangle([hx, hy, hx + hole_w, hy + hole_h], radius=5, fill=(222, 216, 204, 235))
    # a thin warm edge round the picture, like the gate of a projector
    d.rectangle([x - 2, y - 2, x + w + 1, y + h + 1], outline=(40, 36, 30, 255), width=2)
    out = Image.alpha_composite(shadow, strip)
    # the window is clear glass: the shadow under the strip must not darken the answer itself
    od = ImageDraw.Draw(out)
    od.rectangle([x, y, x + w - 1, y + h - 1], fill=(0, 0, 0, 0))
    od.rectangle([x - 2, y - 2, x + w + 1, y + h + 1], outline=(40, 36, 30, 255), width=2)
    STRIP_PNG.parent.mkdir(parents=True, exist_ok=True)
    out.save(STRIP_PNG)
    return STRIP_PNG


def _frame(dest: Path) -> None:
    """dest.mp4 becomes the answer inside the film strip over its own blurred, darkened picture (the bare cut is kept
    as dest_raw.mp4). Nothing moves: a still frame cannot judder."""
    src = Path(str(dest) + ".mp4")
    raw = Path(str(dest) + "_raw.mp4")
    shutil.copyfile(src, raw)
    x, y, w, h = WIN
    fc = (f"[0:v]split[a][b];[a]scale={W}:{H},boxblur=28:2,eq=brightness=-0.34:saturation=0.6[bg];"
          f"[b]scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1[fg];"
          f"[bg][fg]overlay={x}:{y}[m];[m][1:v]overlay=0:0,format=yuv420p[v]")
    tmp = Path(str(dest) + "_fr.mp4")
    try:
        # the strip is one still picture: overlay repeats its last frame, so the answer's own length decides
        subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-i", str(_strip_png()),
                        "-filter_complex", fc, "-map", "[v]", "-an"] + SB.ENC + [str(tmp)],
                       check=True, capture_output=True, timeout=600)
        tmp.replace(src)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError):
        tmp.unlink(missing_ok=True)              # the bare cut stays, full frame


# ── 6. the script ────────────────────────────────────────────────────────────────────────────────────────────────────
def script_block(mv, job: Path, title: str, style: str, minutes: float) -> str:
    """The answers for the outline and script prompts ("" when none were found: the video is then plain narration)."""
    try:
        clips = gather(mv, job, title, style, minutes)
    except Exception as e:                                     # noqa: BLE001 - the video still gets made
        _log(mv, f"asked: no interview answers — {type(e).__name__}: {str(e)[:160]}")
        return ""
    if not clips:
        # the style's own prompts speak of answers "listed below": with none, the writer invented seven clip lines
        # (the first Statham test) — say plainly there are none
        return ("\n\nNO INTERVIEW ANSWERS WERE FOUND FOR THIS VIDEO. Write plain narration for the whole length: no "
                "[CLIP: …] in the plan and no [[clip: …]] lines in the script.")
    star = (_rjson(Path(job) / "asked" / "clips.json") or {}).get("star") or ""
    rows = "\n".join(f"#{x['n']} — {x['speaker']} ({x['role']}), {x['dur']:.0f} s: \"{x['said']}\"" for x in clips)
    return (BLOCK.replace("[INSERT STAR HERE]", star).replace("[INSERT CLIP S HERE]", f"{sum(x['dur'] for x in clips):.0f}")
            .replace("[INSERT CLIPS HERE]", rows))


FILL_PROMPT = """This narration runs between real interview answers (the lines "[[clip: #n]]") in a video about
[INSERT STAR HERE]. It is [INSERT HAVE HERE] spoken words; the video needs [INSERT WANT HERE] — [INSERT TASK HERE]

[INSERT HOW HERE]
- Keep EVERY "[[clip: #n]]" line exactly as it is, each on its own line, in the SAME order — add none, remove none.
- Keep the opening hook first and the closing lines last.
- Never retell what an answer says.
Return only the narration with its marker lines.

NARRATION:
[INSERT SCRIPT HERE]"""

_MARK = r"(?im)^[ \t]*\[\[\s*clip\s*:[^\]]*\]\][ \t]*$"


def fill_length(mv, script: str, target_words: int, style: str, job=None) -> str:
    """The narration at the length the minutes need, within -3 % / +5 %. Asked for ~1,480 words, the 15-minute Statham
    test got ~1,000 (11:40); a pass that stopped at 88 % gave 13:37; told only "about N words" it overshot to 1,890 (17:23).
    So each pass is told exactly how many words to ADD or CUT and the ceiling, a long result is trimmed back, and a reply
    that loses or moves a marker line is thrown away (the closest good one stays). Up to three passes."""
    if not target_words:
        return script
    lo, hi = int(target_words * 0.97), int(target_words * 1.05)
    marks = [m.strip().lower() for m in re.findall(_MARK, script)]
    star = str((_rjson(Path(job) / "asked" / "clips.json") or {}).get("star") or "") if job else ""
    best = script
    for attempt in range(3):
        have = mv._spoken_count(best)
        if lo <= have <= hi:
            break
        longer = have < lo
        diff = abs(int(target_words) - have)
        task = (f"ADD about {diff} words, no more. The finished narration is {int(target_words)} words, never more than {hi}."
                if longer else f"CUT about {diff} words. The finished narration is {int(target_words)} words, never fewer than {lo}.")
        how = ("Add more of the star's real story between the answers — the films, fights, years, places and people around "
               "each moment, how each speaker came to know the star, what happened next. Real facts only, the same voice, "
               "short spoken sentences, numbers written as spoken." if longer else
               "Cut what repeats and what does not move the story; keep the facts, names, years and every introduction of a "
               "speaker. The same voice, short spoken sentences.")
        _log(mv, f"asked: the narration is {have} words of {target_words} — {'adding' if longer else 'cutting'} about {diff}")
        prompt = (FILL_PROMPT.replace("[INSERT STAR HERE]", star or "the star").replace("[INSERT HAVE HERE]", str(have))
                  .replace("[INSERT WANT HERE]", str(int(target_words))).replace("[INSERT TASK HERE]", task)
                  .replace("[INSERT HOW HERE]", how).replace("[INSERT SCRIPT HERE]", best))
        try:
            got = mv._clean_script(mv.claude(mv._lang_prompt(prompt, style), mv.SCRIPT_BODY_MODEL,
                                             max_tokens=int(max(6000, target_words * 3)), provider=mv.SCRIPT_PROVIDER))
        except Exception as e:                                  # noqa: BLE001 - the closest good script stays
            _log(mv, f"  asked: length not changed ({type(e).__name__})")
            break
        n_new = mv._spoken_count(got)
        same_marks = [m.strip().lower() for m in re.findall(_MARK, got)] == marks
        if same_marks and abs(n_new - target_words) < abs(have - target_words):
            best = got
            _log(mv, f"asked: the narration is now {n_new} words")
        else:
            _log(mv, f"  asked: length pass {attempt + 1} rejected ({n_new} words"
                     + ("" if same_marks else ", the answer markers changed") + ")")
    return best


def narration_words(mv, job: Path, title: str, style: str, minutes: float, wpm: float) -> int:
    """The narration's word budget: the minutes the answers leave (never under a third of the video)."""
    try:
        clips = gather(mv, job, title, style, minutes)
    except Exception as e:                                     # noqa: BLE001 - narration for the whole length then
        _log(mv, f"asked: no interview answers — {type(e).__name__}: {str(e)[:160]}")
        return 0
    total = minutes * 60.0
    clip_s = sum(float(x["dur"]) for x in clips)
    narr_s = max(total - clip_s, total / 3.0)
    # the narrator reads a little faster than the style's pace (Statham: ~156 against 150 words a minute)
    words = int(narr_s / 60.0 * wpm * 1.04)
    _log(mv, f"asked: the answers fill {clip_s:.0f} s — the narration gets about {narr_s:.0f} s ({words} words)")
    return words


# ── 7. into the voice and onto the picture ───────────────────────────────────────────────────────────────────────────
def take(mv, job: Path, want: dict):
    """(dest stem, seconds, video id, lines) for a "[[clip: #n]]" line, None when there is no such answer."""
    m = re.search(r"#\s*(\d+)", str(want.get("what") or ""))
    clips = (_rjson(Path(job) / "asked" / "clips.json") or {}).get("clips") or []
    x = next((c_ for c_ in clips if m and int(c_["n"]) == int(m.group(1))), None)
    if x is None or not Path(x["mp4"]).exists() or not Path(x["wav"]).exists():
        _log(mv, f"  asked: no answer for {want.get('what', '')!r}")
        return None
    _log(mv, f"  asked: #{x['n']} {x['speaker']} ({x['dur']:.1f} s)")
    return Path(x["mp4"]).with_suffix(""), float(x["dur"]), x["video"], x["lines"]


def tag_rows(job: Path, rows: list) -> None:
    """The speaker's name and role on each placed clip, and its sound mark (a projector click as it comes in)."""
    clips = (_rjson(Path(job) / "asked" / "clips.json") or {}).get("clips") or []
    by_mp4 = {str(Path(x["mp4"])): x for x in clips}
    for r in rows:
        x = by_mp4.get(str(Path(str(r.get("mp4") or ""))))
        if x is None:
            continue
        r.update({"look": "asked", "speaker": x["speaker"], "role": x["role"], "n": x["n"]})
        try:
            Path(x["mp4"]).with_suffix(".sfx.json").write_text(json.dumps([[0.0, "whoosh", -14.0]]), encoding="utf-8")
        except OSError:
            pass


ASS_STYLES = [
    "Style: AskQuote,Montserrat ExtraBold,60,&H0000D4FF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,0.5,0,1,3.2,1.6,2,80,80,0,1",
    "Style: AskName,Montserrat ExtraBold,58,&H00FFFFFF,&H000000FF,&H00000000,&H96000000,-1,0,0,0,100,100,0.5,0,1,2.6,1.4,1,0,0,0,1",
    "Style: AskRole,Montserrat ExtraBold,32,&H00D8D8D8,&H000000FF,&H00000000,&H96000000,0,0,0,0,100,100,1.5,0,1,2.0,1.0,1,0,0,0,1",
]


def quote_events(mv, r: dict) -> list:
    """libass events for one placed answer: what is said in yellow capitals at the bottom, each line on its words, and
    the speaker's name title low on the left for the first seconds."""
    esc = lambda s: str(s).replace("\\", "").replace("{", "(").replace("}", ")")
    t0, dur = float(r.get("t") or 0), float(r.get("dur") or 0)
    ev, lines = [], []
    for ln in r.get("lines") or []:
        try:
            a, b, text = float(ln[0]), float(ln[1]), esc(ln[2]).strip().upper()
        except (TypeError, ValueError, IndexError):
            continue
        if text and b - a >= 0.25 and not GHOST.search(text):     # an answer cut before the filter carries one
            lines.append((a, b, text))
    for i, (a, b, text) in enumerate(lines):
        # a line goes before the next one comes: two lines are never on screen together
        end = min(b + 0.15, dur, lines[i + 1][0] - 0.03 if i + 1 < len(lines) else dur)
        if end - a < 0.2:
            continue
        ev.append(f"Dialogue: 5,{mv._ass_time(t0 + a)},{mv._ass_time(t0 + end)},AskQuote,,0,0,0,,"
                  f"{{\\an2\\pos(960,{WIN[1] + WIN[3] - 26})\\fad(80,80)}}{text}")
    if r.get("speaker"):
        x, y = WIN[0] + 44, WIN[1] + WIN[3] - 190
        a, b = t0 + 0.35, t0 + min(dur - 0.2, 5.2)
        ev.append(f"Dialogue: 6,{mv._ass_time(a)},{mv._ass_time(b)},AskName,,0,0,0,,"
                  f"{{\\an1\\pos({x},{y})\\fad(220,260)}}{esc(r['speaker'])}")
        if r.get("role"):
            ev.append(f"Dialogue: 6,{mv._ass_time(a + 0.12)},{mv._ass_time(b)},AskRole,,0,0,0,,"
                      f"{{\\an1\\pos({x + 2},{y + 46})\\fad(220,260)}}{esc(str(r['role']).upper())}")
    return ev


def _placed(job: Path) -> list:
    rows = _rjson(Path(job) / "soundbites.json", []) or []
    return [r for r in rows if isinstance(r, dict) and r.get("look") == "asked"]


def answer_spans(job: Path) -> list:
    """[(start, end)] of every placed interview answer — the narrator's captions keep out of them."""
    return [(float(r.get("t") or 0), float(r.get("t") or 0) + float(r.get("dur") or 0)) for r in _placed(job)]


def drop_over_answers(job: Path, items: list) -> list:
    """The director's text labels without the ones that would sit over an interview answer."""
    spans = [(float(r.get("t") or 0), float(r.get("t") or 0) + float(r.get("dur") or 0)) for r in _placed(job)]
    out = []
    for it in items or []:
        try:
            a = float(it.get("t") or 0)
            b = a + max(2.2, float(it.get("dur") or 3.6))
        except (AttributeError, TypeError, ValueError):
            out.append(it)
            continue
        if not any(a < e + 0.3 and b > s - 0.3 for s, e in spans):
            out.append(it)
    return out


def with_answers(mv, job: Path, got) -> tuple:
    """(styles, events) of the labels with every placed answer's captions and name title added."""
    styles, events = (list(got[0]), list(got[1])) if isinstance(got, tuple) and len(got) == 2 else ([], [])
    rows = _placed(job)
    if not rows:
        return styles, events
    for r in rows:
        events += quote_events(mv, r)
    _log(mv, f"asked: captions and name titles on {len(rows)} interview answer(s)")
    return styles + ASS_STYLES, events


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["find"] and len(sys.argv) > 2:
        # python asked.py find "Bruce Lee" [minutes] — the answers for a star in a scratch folder (makes no video)
        import make_video as mv
        import motion
        import styles
        styles.apply_to_engine(mv, motion)            # the style files load into the engine here, as the app does
        name = sys.argv[2]
        minutes = float(sys.argv[3]) if len(sys.argv) > 3 else 2.0
        style = next((s for s, i in (mv.STYLE_INFO or {}).items() if isinstance((i.get("look") or {}).get("asked"), dict)), "")
        if not style:
            sys.exit("no style with look.asked")
        job = Path(tempfile.mkdtemp(prefix="asked_"))
        got = gather(mv, job, f"When Hollywood Legends Were Asked About {name}", style, minutes)
        print(f"\n{len(got)} answers — {job / 'asked' / 'CLIPS.md'}")
    else:
        print(__doc__)
