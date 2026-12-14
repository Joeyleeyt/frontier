"""refs.py — the creator's references in the extra instructions (Robin 2026-10-16).

In Extra instructions a creator can point at things and say what to take from each:
    "Use the movement from @roster, the post graphics from @pages and the person animations from @meta."
    "Make the intro like https://youtu.be/abc123XYZ90 and use the colours of @photo-3fa2c1d9."
@<tag> is a Frontier style (the replicated edit styles carry an XEDIT family), @photo-<id> a picture uploaded in the
Studio (uploads/refphotos/<id>.jpg); a YouTube link or a picture link is read as it is. Each reference is read ONCE per
video, before the look is designed (job/refs.json, keyed by the text):
  - a style: its card, and for an edit style the XEDIT templates that fit the words around the tag;
  - a YouTube video asked for its look, intro or edit: Gemini watches the stretch that matters (an intro: the first
    35 s) and writes a recipe another editor can rebuild with this film's own material. A video given as research
    stays research: make_video._sources_block reads its captions, as before;
  - a photo or a picture link: its palette, grade, composition and type — or, when the words say to show it, what it
    shows.
Every designer gets the result as one block after the extra instructions (make_video._extra_block, autostyle's
creator_brief). The edit families the creator tagged join this video's XEDIT palette (apply_xedit), and so does the
library family of an edit style that has no palette family of its own (META, PAGES, GALLERY, PORTRAIT FILE, CASE
FOLDER). The techniques are taken, never the people, logos, words or footage of someone else's video.

    parse(text) -> [ref]                      the references and the sentence around each (no network)
    styles_list() -> [row]                    the Studio's "@" menu
    estimate(text) -> {refs, extra_s, note}   the composer's chips and the minutes a video's references add
    prepare(engine, job, title, text, log)    read every reference (job/refs.json); -> {"refs": [...]} or {}
    block(job) -> str                         the prompt block ("" when there is none)
    apply_xedit(engine, style, job, title, log) -> undo   tagged edit families into this video's XEDIT look
    research_ids(text) -> set                 the linked YouTube videos that are research (make_video._linked_videos)
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
import threading
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

HERE = Path(__file__).resolve().parent
PHOTOS = HERE / "uploads" / "refphotos"
FILE = "refs.json"
VERSION = 1
VIDEO_S = 90                # what one YouTube reference adds to a video: Gemini watches its stretch (30-90 s measured)
PHOTO_S = 20                # one photo or picture link: one look at it
MAX_REFS = 8                # more than this are left out (the first eight in the text count)
INTRO_SPAN = (0.0, 35.0)    # "the intro": the first 35 seconds
WATCH_MAX_S = 90.0          # the longest stretch of a reference video that is watched
HIDDEN = {"mentor"}         # styles the "@" menu never offers (Robin 10-16)

_YT = re.compile(r"https?://(?:www\.|m\.)?(?:youtube\.com|youtu\.be)/[^\s<>\"'\])]+", re.I)
_YT_ID = re.compile(r"(?:[?&]v=|youtu\.be/|/shorts/|/live/|/embed/)([A-Za-z0-9_-]{11})")
_PIC = re.compile(r"https?://[^\s<>\"'\])]+?\.(?:jpe?g|png|webp|gif)(?:\?[^\s<>\"'\])]*)?(?![A-Za-z0-9_/-])", re.I)
_PHOTO = re.compile(r"(?<![A-Za-z0-9._@])@photo-([0-9a-fA-F]{8})(?![0-9A-Za-z])")
_TAG = re.compile(r"(?<![A-Za-z0-9._@])@([A-Za-z0-9][A-Za-z0-9_-]{0,40})")
_TIME = r"(\d{1,2}(?::\d{2}){1,2}|\d+(?:\.\d+)?\s*(?:s|sec|secs|seconds|sekund\w*)\b)"

# what the words around a reference ask for (English + Czech/Polish/German, folded): a stretch of a video, a use
_INTRO_W = re.compile(r"\b(intro\w*|opening|open(?:s|er)?|cold open|hook|beginning|start\w*|first \d+ ?(?:s|sec\w*)|"
                      r"uvod\w*|zacat\w*|zacin\w*|poczat\w*|wstep\w*|anfang|einstieg)\b")
_STYLE_W = re.compile(r"\b(style|styl\w*|look\w*|vibe|feel|aesthetic\w*|edit\w*|cuts?|cutting|pac(?:e|ing)|"
                      r"transition\w*|prechod\w*|colou?r\w*|barv\w*|grade|grading|font\w*|typo\w*|type|text\w*|"
                      r"titles?|titulk\w*|subtitles?|captions?|graphics?|grafik\w*|animat\w*|motion|movement|pohyb\w*|"
                      r"camera|kamer\w*|music|hudb\w*|sound\w*|zvuk\w*|effects?|efekt\w*|overlays?|format|structure|"
                      r"rhythm|rytm\w*|tempo|like (?:this|that|in)|jako (?:v|tady|tohle|tenhle)|stejn\w*|same)\b")
_SHOW_W = re.compile(r"\b(show|put|insert|include|display|add (?:it|this)|use (?:this|the|my) (?:photo|picture|image|pic)|"
                     r"ukaz\w*|vloz\w*|pouzij (?:tu |tuhle |moji |tuto )?(?:fotk\w*|obrazek|fotograf\w*)|"
                     r"pokaz\w*|wstaw\w*|zeig\w*)\b")
_FACT_W = re.compile(r"\b(source\w*|research\w*|facts?|fakt\w*|zdroj\w*|informac\w*|info|based on|according to|"
                     r"podle|transcript\w*|what (?:he|she|they) says?)\b")

# words that pick a library template for what the creator asked of a style (folded; English + Czech)
_CONCEPTS = {
    "movement": "move moves moving motion camera push pull pan dolly travel travels glide drift rise rises rising slide "
                "sweep whip zoom parallax track tracking fly flying orbit pohyb pohyby kamera kamery jizda",
    "transition": "transition transitions whip wipe glitch flash swipe turn match cut cuts prechod prechody strih",
    "person": "person people face faces portrait portraits head heads founder man woman leader hero cutout cut-out "
              "figure character arrive arrives rise osoba osoby osobu clovek lide postava postavy oblicej tvar tvare",
    "post": "post posts tweet tweets page pages article articles headline headlines newspaper document documents "
            "screenshot screen social web card cards quote prispevek prispevky clanek clanky stranka stranky noviny",
    "number": "number numbers count counter counting money amount stat stats statistic dollars cislo cisla penize",
    "map": "map maps place places country border route arrow arrows mapa mapy",
    "text": "title titles text type typed typing typewriter caption captions words quote font napis titulek titulky",
    "list": "list lineup roster ranking rank versus vs compare comparison camps seznam zebricek",
    "photo": "photo photos polaroid polaroids picture pictures image images still stills fotka fotky obrazek",
    "phone": "phone app screen device mobile mobil telefon",
    "intro": "intro opening open hook title cold start first uvod zacatek",
}


def _fold(text: str) -> str:
    n = unicodedata.normalize("NFKD", str(text or "").lower().replace("ł", "l").replace("ß", "ss"))
    return "".join(c for c in n if not unicodedata.combining(c))


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", _fold(s)).strip("-")[:40]


def _sha(*parts) -> str:
    return hashlib.sha1("\x00".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def _secs(tok: str) -> float:
    tok = str(tok or "").strip().lower()
    if ":" in tok:
        v = 0.0
        for p in tok.split(":"):
            v = v * 60 + float(p or 0)
        return v
    m = re.match(r"(\d+(?:\.\d+)?)", tok)
    return float(m.group(1)) if m else 0.0


# ── the styles a creator can tag ───────────────────────────────────────────────────────────────────────────────────
_IDX_LOCK = threading.Lock()


def _styles() -> dict:
    import styles
    if not styles.STYLES:
        styles.load_all()
    return styles.STYLES


def _xfam(st: dict) -> str:
    """The XEDIT family an edit style is built on ("" for every other style)."""
    x = ((st.get("look") or {}).get("v6") or {}).get("xedit") if isinstance((st.get("look") or {}).get("v6"), dict) \
        else None
    fam = str(x.get("family") or "") if isinstance(x, dict) else ""
    return fam if fam and fam != "auto" else ""


def _short(label: str) -> str:
    return re.sub(r"^[^\w]+", "", str(label or "").split(" — ")[0]).strip()


def _offered(name: str, st: dict) -> bool:
    return not (name in HIDDEN or st.get("variant_of") or st.get("auto") or str(name).startswith("auto-")
                or st.get("hidden"))


def styles_list() -> list:
    """[{tag, name, label, sub, family, edit, poster, sample}] — the replicated edit styles first, then Frontier's own
    styles, then the creator's own; each group in its "order"."""
    import styles as S
    rows = []
    for name, st in _styles().items():
        if not _offered(name, st):
            continue
        fam = _xfam(st)
        edit = bool(fam and (st.get("replica") or str(name).startswith("edit-")))
        label = _short(st.get("label") or name) or name
        sub = str(st.get("tagline") or (str(st.get("label") or "").split(" — ", 1)[1:] or [""])[0] or "").strip()
        look = st.get("look") or {}
        rows.append({"tag": _slug(label) or _slug(name), "name": name, "label": label, "sub": sub[:120],
                     "family": fam or None, "edit": edit,
                     "poster": f"/ref/{name}" if look.get("reference") else None,
                     "sample": f"/sample/{name}" if (look.get("sample") or (HERE / "samples" / f"{name}.mp4").is_file())
                     else None,
                     "_k": (0 if edit else 1 if S.is_builtin(name, st) else 2, st.get("order", 99), label)})
    rows.sort(key=lambda r: r["_k"])
    seen = set()
    for r in rows:                                               # one tag, one style: the first in the list keeps it
        if r["tag"] in seen:
            r["tag"] = _slug(r["name"])
        seen.add(r["tag"])
        r.pop("_k", None)
    return rows


def _index() -> dict:
    """{alias: style row}: the tag, the style's own name, the name without "edit-", and an edit style's XEDIT family
    (only where no style has that name already: @dossier stays the DOSSIER channel)."""
    with _IDX_LOCK:
        rows = styles_list()
        idx = {}
        for r in rows:                                           # every style's own tag and name first
            for a in (r["tag"], _slug(r["name"])):
                idx.setdefault(a, r)
        for r in rows:                                           # then the short aliases, only where they are free
            for a in (_slug(re.sub(r"^edit-", "", r["name"])), _slug(r["family"] or "") if r["edit"] else ""):
                if a:
                    idx.setdefault(a, r)
        return idx


# ── parse ──────────────────────────────────────────────────────────────────────────────────────────────────────────
def _yt_id(url: str) -> str:
    m = _YT_ID.search(url or "")
    return m.group(1) if m else ""


def parse(text: str, index: dict = None) -> list:
    """The references in `text`, in order: [{n, kind (style|youtube|photo|image), token, span, ask, ...}].
    kind style: style/label/family/edit/known; youtube: id/url/t (a t= in the link); photo: id/path/known;
    image: url. `ask`: the sentence it sits in, the reference itself written as [this]."""
    text = str(text or "")
    if not text.strip():
        return []
    idx = _index() if index is None else index
    found = []
    taken = []

    def free(a, b):
        return all(b <= x or a >= y for x, y in taken)

    for m in _YT.finditer(text):
        url = m.group(0).rstrip(".,;:!?")
        vid = _yt_id(url)
        if not vid:
            continue                                             # a channel / playlist link: research (make_video)
        tq = re.search(r"[?&#]t=(\d+)(?:s)?\b", url)
        found.append({"kind": "youtube", "token": url, "span": (m.start(), m.start() + len(url)), "id": vid,
                      "url": f"https://www.youtube.com/watch?v={vid}", "t": float(tq.group(1)) if tq else None})
        taken.append((m.start(), m.start() + len(url)))
    for m in _PIC.finditer(text):
        if not free(m.start(), m.end()) or _YT.match(m.group(0)):
            continue
        found.append({"kind": "image", "token": m.group(0), "span": (m.start(), m.end()), "url": m.group(0)})
        taken.append((m.start(), m.end()))
    for m in _PHOTO.finditer(text):
        if not free(m.start(), m.end()):
            continue
        pid = m.group(1).lower()
        path = PHOTOS / f"{pid}.jpg"
        found.append({"kind": "photo", "token": m.group(0), "span": (m.start(), m.end()), "id": pid,
                      "path": str(path), "known": path.is_file()})
        taken.append((m.start(), m.end()))
    for m in _TAG.finditer(text):
        if not free(m.start(), m.end()):
            continue
        raw = m.group(1).rstrip("-_")
        if not raw or raw.lower().startswith("photo-"):
            continue
        end = m.start() + 1 + len(raw)
        row = idx.get(_slug(raw))
        found.append({"kind": "style", "token": "@" + raw, "span": (m.start(), end), "known": bool(row),
                      "style": (row or {}).get("name") or "", "label": (row or {}).get("label") or raw,
                      "family": (row or {}).get("family") or "", "edit": bool((row or {}).get("edit"))})
        taken.append((m.start(), end))
    found.sort(key=lambda r: r["span"][0])
    found = found[:MAX_REFS]
    for i, r in enumerate(found, 1):
        r["n"] = i
        r["ask"] = _ask_of(text, r, found)
        r["local"] = _local(text, r, found)
    return found


def _ask_of(text: str, ref: dict, refs: list) -> str:
    """The sentence a reference sits in (a line, or up to . ! ? ; — never one inside a link), the reference written
    as [this] and the other references as their short names: what the creator wants from it."""
    cuts = _bounds(text, refs)
    a, b = ref["span"]
    lo = max(c for c in cuts if c < a) + 1
    hi = min(c for c in cuts if c >= b)
    seg = text[lo:hi]
    for r in sorted(refs, key=lambda r: -r["span"][0]):           # replaced from the end: the offsets stay right
        x, y = r["span"]
        if x >= lo and y <= hi:
            name = "[this]" if r is ref else (("@" + r["label"]) if r["kind"] == "style" else
                                              {"youtube": "[a video]", "photo": "[a photo]", "image": "[a picture]"}
                                              .get(r["kind"], "[it]"))
            seg = seg[:x - lo] + name + seg[y - lo:]
    return re.sub(r"\s+", " ", seg).strip(" ,:-–")[:240]


_SEP = re.compile(r"\s*(?:[,;]|:(?!\d)|\s(?:and|a|i|und|oraz|plus|then|pak|potom|a pak|but|ale)\s)\s*", re.I)
_CONJ = re.compile(r"^(?:(?:and|a|i|und|oraz|plus|then|pak|potom|but|ale|also|taky|také|for|pro|na|für)\s+)+", re.I)
_TIMES = re.compile(r"\(?\s*\d{1,2}:\d{2}(?:\s*(?:-|–|to|až|az|do)\s*\d{1,2}:\d{2})?\s*\)?")
_LEAD = re.compile(r"^(?:(?:i|we)\s+(?:really\s+)?(?:need|want|would like)\s+(?:you\s+)?to\s+)?(?:please\s+|pls\s+|"
                   r"prosím\s+|prosim\s+)?(?:(?:use|take|borrow|copy|apply|add|give it|do|make|get|have|chci|potřebuju|"
                   r"potrebuju|použij|pouzij|vezmi|udělej|udelej|dej|nech|mach|nimm|użyj|uzyj|zrób|zrob|weź|wez)\s+)?",
                   re.I)
_TAIL = re.compile(r"(?:\s+(?:from|of|like|in|as|z|ze|od|jako|von|wie|do|in the style of|ve stylu))+\s*$", re.I)


def _local(text: str, ref: dict, refs: list) -> str:
    """The reference's own part of its sentence — "the motion graphics of the posts" in "…the movement from @roster
    and the motion graphics of the posts from @pages style, and…": from the clause break (, ; and a i und) before it
    (never past another reference) to the break after it, the reference and its "style / sample" taken out, the
    leading "use / take / make" and the trailing "from / like" too."""
    cuts = _bounds(text, refs)
    a, b = ref["span"]
    lo = max(c for c in cuts if c < a) + 1
    hi = min(c for c in cuts if c >= b)
    for r in refs:
        x, y = r["span"]
        if r is not ref and lo <= x and y <= a:
            lo = max(lo, y)
        if r is not ref and x >= b and x < hi:
            hi = min(hi, x)
    before, after = text[lo:a], text[b:hi]
    seps = list(_SEP.finditer(before))
    if seps:
        before = before[seps[-1].end():]
    m = _SEP.search(after)
    if m:
        after = after[:m.start()]
    after = re.sub(r"^\s*(?:sample|samples|style|styl\w*|edit\w*|look|stylem)\b", "", after, flags=re.I)
    s = _TIMES.sub(" ", f"{before} {after}")
    s = re.sub(r"\s+", " ", s).strip(" ,.;:-–()")
    for _ in range(3):
        s = _TAIL.sub("", s).strip(" ,.;:-–()")
        s = _CONJ.sub("", _LEAD.sub("", s)).strip(" ,.;:-–()")
    return s[:100]


def _bounds(text: str, refs: list) -> list:
    """Where sentences end: a new line, ! ? ;, or a full stop followed by a space — outside every reference."""
    spans = [r["span"] for r in refs]
    cuts = [-1]
    for i, ch in enumerate(text):
        if ch in "\n!?;" or (ch == "." and (i + 1 == len(text) or text[i + 1].isspace())):
            if not any(x <= i < y for x, y in spans):
                cuts.append(i)
    cuts.append(len(text))
    return cuts


# ── what to take from each (rules, then one utility-model call that may refine them) ───────────────────────────────
def _is_intro(r: dict) -> bool:
    """The creator asked this reference of the cold open ("the intro", where "intro")."""
    return bool(_INTRO_W.search(_fold(r.get("where") or ""))) or bool(_INTRO_W.search(_fold(r.get("element") or "")))


def _segment(ask: str, ref: dict, element: str):
    """[a, b] of a video the ask names: "0:10-0:40", "from 1:20 to 1:50", "at 2:10", "first 20 seconds", a t= in the
    link, the intro (the first 35 s); None = the default stretch."""
    f = _fold(ask)
    m = re.search(_TIME + r"\s*(?:-|–|to|until|az|do|bis)\s*" + _TIME, f)
    if m:
        a, b = _secs(m.group(1)), _secs(m.group(2))
        if b > a:
            return [a, min(b, a + WATCH_MAX_S)]
    m = re.search(r"\b(?:first|prvnich|first the|pierwsz\w*|ersten)\s+(\d+)\s*(?:s|sec\w*|sekund\w*|seconds)\b", f)
    if m:
        return [0.0, min(float(m.group(1)), WATCH_MAX_S)]
    m = re.search(r"\b(?:at|v|w|bei|kolem|around)\s+" + _TIME, f)
    if m:
        t = _secs(m.group(1))
        return [max(0.0, t - 5.0), t + 30.0]
    if ref.get("t") is not None:
        return [float(ref["t"]), float(ref["t"]) + 45.0]
    if element == "intro":
        return list(INTRO_SPAN)
    return None


def _rule(ref: dict) -> dict:
    """{use, element, where, segment} from the words alone (the reference's own clause, then its sentence)."""
    fl, fs = _fold(ref.get("local") or ""), _fold(ref.get("ask") or "")
    f = fl or fs                                                 # its own clause decides; the sentence when it has none
    intro = bool(_INTRO_W.search(f))
    styleish = bool(_STYLE_W.search(f)) or (ref["kind"] == "youtube" and bool(_STYLE_W.search(fs)) and
                                            not _FACT_W.search(fs))
    if ref["kind"] == "style":
        el = ref.get("local") or ""
        return {"use": "style", "element": "intro" if intro and not el else el or "its look and edit",
                "where": "intro" if intro else "where it fits", "segment": None}
    if ref["kind"] == "youtube":
        if intro or styleish:
            el = "the intro" if intro else ref.get("local") or "its look and edit"
            return {"use": "style", "element": el, "where": "intro" if intro else "the whole video",
                    "segment": _segment(ref.get("ask") or "", ref, "intro" if intro else "")}
        return {"use": "facts", "element": "the facts", "where": "", "segment": None}
    show = bool(_SHOW_W.search(f)) and not styleish
    return {"use": "content" if show else "style", "element": "the picture itself" if show else
            (ref.get("local") or "its colours, light and composition"),
            "where": "intro" if intro else "", "segment": None}


_CLASSIFY = """A creator wrote these extra instructions for a video titled "[TITLE]":
---
[TEXT]
---
They point at references, numbered here:
[LIST]

For EACH reference say what the creator wants from it:
- "use": "style" (a technique to imitate: its look, edit, intro, motion graphics, colours, type, sound, pacing),
  "content" (show this very picture / clip in the video) or "facts" (research the subject from it).
- "element": the exact thing to take, in 2-8 words of English ("the intro", "the camera movement", "the post
  graphics", "the person animations", "the colour grade", "the whole look").
- "where": "intro" (the cold open), "whole" (the whole video) or a short moment ("when the defector is introduced").
- "segment": for a YouTube video, [start, end] in seconds of the part that matters (the intro: [0, 35]; at most 90
  seconds long), else null.
Answer with JSON only: {"refs": [{"n": 1, "use": "...", "element": "...", "where": "...", "segment": null}]}"""


def _classify(engine, title: str, text: str, refs: list, log=print) -> None:
    """Fill use / element / where / segment on every reference: the rules first, then one utility-model call that may
    refine them (a failed call keeps the rules)."""
    for r in refs:
        r.update(_rule(r))
    if engine is None or not hasattr(engine, "claude"):
        return
    lines = []
    for r in refs:
        what = {"style": f"the Frontier style @{r.get('label')}", "youtube": f"a YouTube video ({r.get('id')})",
                "photo": "a photo the creator uploaded", "image": "a picture link"}[r["kind"]]
        lines.append(f"{r['n']}. {what} — in the words: \"{r.get('ask')}\"")
    prompt = (_CLASSIFY.replace("[TITLE]", str(title or "")[:200]).replace("[TEXT]", str(text or "")[:3000])
              .replace("[LIST]", "\n".join(lines)))
    try:
        raw = engine.claude(prompt, getattr(engine, "UTILITY_MODEL", "claude-sonnet-5"), max_tokens=1200,
                            provider=getattr(engine, "CLAUDE_PROVIDER", None))
        got = _json(raw).get("refs") or []
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - the rules stand
        log(f"  references: read by the rules ({type(e).__name__}: {str(e)[:80]})")
        return
    by_n = {int(g.get("n") or 0): g for g in got if isinstance(g, dict)}
    for r in refs:
        g = by_n.get(r["n"])
        if not g:
            continue
        use = str(g.get("use") or "").lower()
        if use in ("style", "content", "facts") and not (r["kind"] == "style" and use != "style"):
            if not (r["kind"] in ("photo", "image") and use == "facts"):
                r["use"] = use
        if str(g.get("element") or "").strip():
            r["element"] = str(g["element"]).strip()[:80]
        if str(g.get("where") or "").strip():
            r["where"] = str(g["where"]).strip()[:80]
        seg = g.get("segment")
        if r["kind"] == "youtube" and isinstance(seg, list) and len(seg) == 2:
            try:
                a, b = float(seg[0]), float(seg[1])
                if b > a >= 0:
                    r["segment"] = [a, min(b, a + WATCH_MAX_S)]
            except (TypeError, ValueError):
                pass
        if r["kind"] == "youtube" and r.get("use") == "style" and not r.get("segment"):
            r["segment"] = list(INTRO_SPAN) if _is_intro(r) else [0.0, 60.0]


def _json(raw: str) -> dict:
    s = str(raw or "").strip()
    s = re.sub(r"^```(?:json)?\s*|\s*```$", "", s)
    try:
        d = json.loads(s)
        return d if isinstance(d, dict) else {"refs": d} if isinstance(d, list) else {}
    except ValueError:
        m = re.search(r"\{.*\}", s, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except ValueError:
                return {}
    return {}


# ── estimate (the composer) ────────────────────────────────────────────────────────────────────────────────────────
def estimate(text: str) -> dict:
    """{refs: [{kind, token, label, thumb, ask, known}], extra_s, note} — rule-based and instant."""
    refs = parse(text)
    out, extra = [], 0
    for r in refs:
        k = r["kind"]
        if k == "style":
            row = {"label": r["label"], "thumb": f"/ref/{r['style']}" if r.get("style") else None, "known": r["known"]}
        elif k == "youtube":
            rule = _rule(r)
            row = {"label": "YouTube video" + (" · research" if rule["use"] == "facts" else ""),
                   "thumb": f"https://i.ytimg.com/vi/{r['id']}/mqdefault.jpg", "known": True, "use": rule["use"]}
            extra += VIDEO_S if rule["use"] != "facts" else 0
        elif k == "photo":
            row = {"label": "Photo", "thumb": f"/api/refs/photo/{r['id']}.jpg" if r["known"] else None,
                   "known": r["known"]}
            extra += PHOTO_S if r["known"] else 0
        else:
            row = {"label": "Picture link", "thumb": r["url"], "known": True}
            extra += PHOTO_S
        out.append(dict(row, kind=k, token=r["token"], ask=r.get("ask") or ""))
    note = ""
    if extra:
        note = (f"Frontier watches each linked video and photo before it starts — about +{max(1, round(extra / 60))} "
                f"min.")
    return {"refs": out, "extra_s": extra, "note": note}


def research_ids(text: str) -> set:
    """The YouTube video ids linked in `text` that are research (no look, intro or edit asked of them) — what
    make_video._linked_videos reads captions from. A prepared job's own reading (job/refs.json) wins over the rules."""
    return {r["id"] for r in parse(text, index={}) if r["kind"] == "youtube" and _rule(r)["use"] == "facts"}


def non_research_ids(job) -> set:
    """The YouTube ids this job reads as references, not research (job/refs.json, else nothing)."""
    try:
        d = json.loads((Path(job) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return set()
    return {r.get("id") for r in d.get("refs") or [] if r.get("kind") == "youtube" and r.get("use") != "facts"}


# ── prepare: read every reference once ─────────────────────────────────────────────────────────────────────────────
def prepare(engine, job, title: str, text: str, log=print) -> dict:
    """Read every reference in `text` (once per text: job/refs.json keeps it) — {} when there is none."""
    job = Path(job)
    refs = parse(text)
    f = job / FILE
    if not refs:
        f.unlink(missing_ok=True)
        return {}
    sha = _sha(VERSION, text, title)
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
        if old.get("sha") == sha and all(r.get("read") for r in old.get("refs") or []):
            return old
    except (OSError, ValueError):
        pass
    t0 = time.time()
    _classify(engine, title, text, refs, log)
    work = job / "refs"
    work.mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(max_workers=min(4, len(refs))) as ex:
        list(ex.map(lambda r: _read(engine, work, r, log), refs))
    for r in refs:
        r.pop("span", None)
    out = {"v": VERSION, "sha": sha, "title": title, "made": time.strftime("%Y-%m-%d %H:%M"),
           "s": round(time.time() - t0, 1), "refs": refs}
    job.mkdir(parents=True, exist_ok=True)
    tmp = f.with_name(f.name + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(f)
    log(f"references: {len(refs)} read in {out['s']:.0f} s — " + "; ".join(_short_line(r) for r in refs))
    return out


def _short_line(r: dict) -> str:
    name = {"style": f"@{r.get('label')}", "youtube": f"video {r.get('id')}", "photo": f"photo {r.get('id')}",
            "image": "picture link"}.get(r["kind"], r["kind"])
    bad = "" if r.get("ok", True) else f" (not read: {str(r.get('why') or '')[:60]})"
    return f"{name} → {r.get('use')}: {r.get('element')}{bad}"


def _read(engine, work: Path, r: dict, log) -> None:
    try:
        if r["kind"] == "style":
            _read_style(r)
        elif r["kind"] == "youtube":
            if r.get("use") == "facts":
                r.update(ok=True)                                # make_video._sources_block reads its captions
            else:
                _read_video(engine, work, r, log)
        else:
            _read_picture(engine, work, r, log)
    except (Exception, SystemExit) as e:                         # noqa: BLE001 - one reference never stops a video
        r.update(ok=False, why=f"{type(e).__name__}: {str(e)[:160]}")
        log(f"  references: {_short_line(r)}")
    r["read"] = True


def _read_style(r: dict) -> None:
    st = _styles().get(r.get("style") or "")
    if not st:
        r.update(ok=False, why="no style with that name")
        return
    r["card"] = {"label": str(st.get("label") or r["style"])[:120],
                 "about": str(st.get("description") or "")[:400],
                 "points": [str(p)[:100] for p in (st.get("points") or [])][:4]}
    if r.get("family"):
        r["templates"] = templates_for(r["family"], r.get("element") or r.get("ask") or "")
    r["ok"] = True


def templates_for(family: str, ask: str, n: int = 5) -> list:
    """[{id, title}] — the XEDIT library templates of `family` that fit what the creator asked of it (keyword overlap
    with the template's id, title, use_when and notes; concepts in English and Czech). The family's first ones when
    nothing fits."""
    try:
        from xedit.library import expand as LX
        lib = {k: v for k, v in LX.load().items() if (v.get("family") or k.split(".")[0]) == family}
    except Exception:                                            # noqa: BLE001 - the director still sees the family
        return []
    words = set(re.findall(r"[a-z0-9]+", _fold(ask)))
    want = set()
    for _, ws in _CONCEPTS.items():
        bag = set(ws.split())
        if words & bag:
            want |= bag
    want |= {w for w in words if len(w) > 3}
    scored = []
    for k, v in lib.items():
        hay = set(re.findall(r"[a-z0-9]+", _fold(" ".join([k.replace("_", " ").replace(".", " "), str(v.get("title") or ""),
                                                           str(v.get("use_when") or ""), str(v.get("notes") or "")]))))
        scored.append((len(hay & want), k, v))
    scored.sort(key=lambda x: (-x[0], x[1].startswith(family + ".x_"), x[1]))
    pick = [x for x in scored if x[0] > 0][:n] or scored[:n]
    return [{"id": k, "title": str(v.get("title") or "")[:80]} for _, k, v in pick]


_WATCH = """You are a film editor studying a reference video. The creator of a NEW documentary wants to take this from
it: "[ASK]" (the thing to take: [ELEMENT]). Watch [SPAN] and describe ONLY that, as a recipe another editor rebuilds
with completely different footage and a different subject: techniques, timings, layouts, motion, type, colour and
sound — never the people, the logos, the channel or the words on screen.
Answer with JSON only:
{"what": "one line: what this part is",
 "seconds": <how long the part is>, "shots": <number of shots in it>, "avg_shot_s": <average shot length>,
 "recipe": ["8 to 14 short lines in time order, each starting with its time, e.g. '0.0-1.2 s: ...'"],
 "text": "how on-screen text looks and moves (font kind, case, size, colour, position, animation) — or 'none'",
 "transitions": ["the transitions used"],
 "camera": "the camera and motion moves",
 "colour": "the grade and palette, with hex codes",
 "sound": "music and sound-design hits and how they land on the cuts",
 "pace": "slow | medium | fast | frantic"}"""


def _read_video(engine, work: Path, r: dict, log) -> None:
    """Gemini watches the stretch of a public YouTube video that matters (Google's own key first, then the OpenLux
    relay) and writes its recipe; without either, frames of a small copy go to the vision model."""
    import youtube as yt
    seg = r.get("segment") or (list(INTRO_SPAN) if _is_intro(r) else [0.0, 60.0])
    a, b = float(seg[0]), float(seg[1])
    span_txt = f"{int(a // 60)}:{int(a % 60):02d}-{int(b // 60)}:{int(b % 60):02d}"
    prompt = (_WATCH.replace("[ASK]", str(r.get("ask") or "")[:240]).replace("[ELEMENT]", str(r.get("element") or ""))
              .replace("[SPAN]", f"the stretch {span_txt}"))
    r["title"] = _yt_title(r["id"])
    errs = []
    for relay, key in ((False, "GEMINI_API_KEY"), (True, "OPENLUX_API_KEY")):
        if not yt._env(key):
            continue
        try:
            d = _json(yt._gemini_log(r["url"], prompt, span=(a, b), relay=relay))
            if d.get("recipe"):
                r.update(card=_clean_card(d), ok=True, by="gemini" if not relay else "openlux")
                return
            errs.append(f"{'OpenLux' if relay else 'Gemini'}: no recipe")
        except (Exception, SystemExit) as e:                     # noqa: BLE001 - the next lane
            errs.append(f"{'OpenLux' if relay else 'Gemini'}: {type(e).__name__}: {str(e)[:80]}")
    # no Gemini lane: frames of a small copy of the stretch, to the vision model
    try:
        low = yt._low_copy(r["id"], work, (a, b))
        frames = _frames(low, work / f"{r['id']}_{int(a)}", 8)
        txt = _vision(engine, prompt + "\nThese are frames of the stretch in time order (no sound).", frames)
        d = _json(txt)
        if d.get("recipe"):
            r.update(card=_clean_card(d), ok=True, by="frames")
            return
        errs.append("frames: no recipe")
    except (Exception, SystemExit) as e:                         # noqa: BLE001
        errs.append(f"frames: {type(e).__name__}: {str(e)[:80]}")
    r.update(ok=False, why="; ".join(errs)[:300] or "no Gemini or vision model to watch it")


def _clean_card(d: dict) -> dict:
    out = {"what": str(d.get("what") or "")[:200]}
    rec = d.get("recipe") or []
    out["recipe"] = [str(x)[:180] for x in (rec if isinstance(rec, list) else [rec])][:14]
    for k in ("text", "camera", "colour", "sound", "pace"):
        if d.get(k):
            out[k] = str(d[k])[:240]
    if isinstance(d.get("transitions"), list):
        out["transitions"] = [str(x)[:80] for x in d["transitions"]][:6]
    for k in ("seconds", "shots", "avg_shot_s"):
        try:
            out[k] = round(float(d.get(k)), 1)
        except (TypeError, ValueError):
            pass
    return out


def _yt_title(vid: str) -> str:
    try:
        import requests
        r = requests.get("https://www.youtube.com/oembed", params={"url": f"https://www.youtube.com/watch?v={vid}",
                                                                   "format": "json"}, timeout=5)
        if r.status_code == 200:
            return str(r.json().get("title") or "")[:160]
    except Exception:                                            # noqa: BLE001 - the title is a nicety
        pass
    return ""


def _frames(video: Path, out: Path, n: int = 8) -> list:
    import subprocess
    out.mkdir(parents=True, exist_ok=True)
    try:
        dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                    str(video)], capture_output=True, text=True, timeout=30).stdout.strip() or 0)
    except (ValueError, subprocess.TimeoutExpired):
        dur = 0
    got = []
    for i in range(n):
        t = (dur or 30) * (i + 0.5) / n
        p = out / f"f{i:02d}.jpg"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1",
                        "-vf", "scale=640:-2", "-q:v", "4", str(p)], capture_output=True, timeout=60)
        if p.is_file():
            got.append(p)
    return got


def _vision(engine, prompt: str, images: list) -> str:
    """One look at pictures: Gemini (Google's key, then the OpenLux relay; free / cheap), else Claude's vision."""
    errs = []
    try:
        import footjudge
        for relay, key in ((False, "GEMINI_API_KEY"), (True, "OPENLUX_API_KEY")):
            if footjudge._env(key):
                try:
                    return footjudge._gemini(prompt, [str(p) for p in images], relay=relay)
                except (Exception, SystemExit) as e:             # noqa: BLE001
                    errs.append(f"{type(e).__name__}: {str(e)[:60]}")
    except ImportError:
        pass
    if engine is not None and hasattr(engine, "claude_vision"):
        return engine.claude_vision(prompt + "\nAnswer with the JSON only.", [str(p) for p in images], max_tokens=1500)
    raise RuntimeError("; ".join(errs) or "no vision model")


_PICTURE_STYLE = """The creator of a new documentary points at this picture and wants to take this from it: "[ASK]"
(the thing to take: [ELEMENT]). Describe what a designer needs to rebuild THAT in different pictures — never who or
what is in it. Answer with JSON only:
{"what": "one line: what kind of picture it is",
 "palette": ["#hex", "... 4 to 6 colours, the dominant first"],
 "grade": "the colour grade and light (contrast, saturation, warmth, grain)",
 "composition": "framing, depth, where the subject sits, negative space",
 "text": "type in the picture (font kind, case, weight, colour, position) — or 'none'",
 "mood": "3-6 words",
 "recipe": ["4 to 8 short lines a designer follows to get this"]}"""

_PICTURE_CONTENT = """The creator of a new documentary uploaded this picture to be SHOWN in the video ("[ASK]"). Say
plainly what it shows so the editor knows where it belongs. Answer with JSON only:
{"what": "one line: what the picture shows", "people": <number of people>, "era": "the decade or 'today'",
 "recipe": ["2 to 4 short lines: where it fits in a documentary and how to show it (whole, never cropped tight)"]}"""


def _read_picture(engine, work: Path, r: dict, log) -> None:
    if r["kind"] == "photo":
        if not r.get("known"):
            r.update(ok=False, why="the photo is not on this computer (upload it again in the Studio)")
            return
        path = Path(r["path"])
    else:
        path = _download_picture(r["url"], work)
        r["path"] = str(path)
    tpl = _PICTURE_CONTENT if r.get("use") == "content" else _PICTURE_STYLE
    d = _json(_vision(engine, tpl.replace("[ASK]", str(r.get("ask") or "")[:240])
                      .replace("[ELEMENT]", str(r.get("element") or "")), [path]))
    if not d:
        r.update(ok=False, why="the vision model gave no answer")
        return
    card = {"what": str(d.get("what") or "")[:200],
            "recipe": [str(x)[:160] for x in (d.get("recipe") or [])][:8] if isinstance(d.get("recipe"), list) else []}
    for k in ("grade", "composition", "text", "mood", "era"):
        if d.get(k):
            card[k] = str(d[k])[:200]
    if isinstance(d.get("palette"), list):
        card["palette"] = [str(x)[:9] for x in d["palette"] if re.match(r"^#[0-9a-fA-F]{6}$", str(x).strip())][:6]
    r.update(card=card, ok=True)


def _download_picture(url: str, work: Path) -> Path:
    """A public picture link -> work/<sha>.jpg (at most 10 MB; never this computer or the local network)."""
    import io
    import ipaddress
    import socket
    from urllib.parse import urljoin, urlsplit

    import requests
    from PIL import Image
    dest = work / f"pic_{_sha(url)}.jpg"
    if dest.is_file():
        return dest
    for _ in range(6):
        u = urlsplit(url)
        if u.scheme.lower() not in ("http", "https") or not u.hostname:
            raise ValueError("not a web link")
        for info in socket.getaddrinfo(u.hostname, u.port or 443, proto=socket.IPPROTO_TCP):
            ip = ipaddress.ip_address(str(info[4][0]).split("%", 1)[0])
            ip = getattr(ip, "ipv4_mapped", None) or ip
            if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local:
                raise ValueError("the link points at a private address")
        resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (Frontier)"}, timeout=15, stream=True,
                            allow_redirects=False)
        if resp.status_code in (301, 302, 303, 307, 308) and resp.headers.get("location"):
            url = urljoin(url, resp.headers["location"])
            resp.close()
            continue
        break
    else:
        raise ValueError("too many redirects")
    try:
        if resp.status_code != 200:
            raise ValueError(f"HTTP {resp.status_code}")
        buf = bytearray()
        for chunk in resp.iter_content(65536):
            buf += chunk
            if len(buf) > 10 * 1024 * 1024:
                raise ValueError("over 10 MB")
    finally:
        resp.close()
    with Image.open(io.BytesIO(bytes(buf))) as im:
        im = im.convert("RGB")
        im.thumbnail((1600, 1600))
        work.mkdir(parents=True, exist_ok=True)
        im.save(dest, "JPEG", quality=90)
    return dest


# ── the block every designer reads ─────────────────────────────────────────────────────────────────────────────────
def block(job, data: dict = None) -> str:
    """The references as one prompt block — "" when the job has none (or none could be read)."""
    if data is None:
        try:
            data = json.loads((Path(job) / FILE).read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return ""
    lines = []
    for r in (data or {}).get("refs") or []:
        if not r.get("ok") or r.get("use") == "facts":
            continue
        lines.append(_block_line(r))
    if not lines:
        return ""
    return ("\n\nTHE CREATOR'S REFERENCES — they pointed at these in the extra instructions and said what to take "
            "from each. Take exactly that, where they said: the technique, the layout, the motion, the type, the "
            "colour, the rhythm — never the people, logos, words or footage of someone else's video. Everything they "
            "did not point at keeps this video's own look. They apply to the pictures and the edit, not to what the "
            "narration says.\n" + "\n".join(lines) + "\n")


def look_block(data: dict) -> str:
    """Only what a LOOK is made of (the ✨ look designer, autostyle.creator_brief): a tagged style's card, a reference
    video's type, colour, transitions, camera and pace (not its shot list), a picture's palette, grade, composition
    and type. "" when there is none."""
    lines = []
    for r in (data or {}).get("refs") or []:
        if not r.get("ok") or r.get("use") != "style":
            continue
        c = r.get("card") or {}
        want = f"for \"{r.get('element')}\""
        if r["kind"] == "style":
            lines.append(f"- @{r.get('label')} ({c.get('label') or r.get('style')}) {want}"
                         + (f": {c['about'][:200]}" if c.get("about") else ""))
        elif r["kind"] == "youtube":
            bits = [f"{k}: {', '.join(c[k]) if isinstance(c.get(k), list) else c[k]}"
                    for k in ("text", "colour", "transitions", "camera", "pace") if c.get(k)]
            lines.append(f"- a reference video {want}: " + " | ".join(bits)[:700])
        else:
            bits = (["palette " + " ".join(c["palette"])] if c.get("palette") else []) + \
                   [f"{k}: {c[k]}" for k in ("grade", "composition", "text", "mood") if c.get(k)]
            lines.append(f"- a reference picture {want}: " + " | ".join(bits)[:600])
    if not lines:
        return ""
    return ("\n\nTHE CREATOR'S REFERENCES FOR THE LOOK (take what they asked of each — technique, never their "
            "people, logos or words):\n" + "\n".join(lines) + "\n")


def _block_line(r: dict) -> str:
    c = r.get("card") or {}
    want = f"for \"{r.get('element')}\"" + (f" ({r.get('where')})" if r.get("where") and r.get("where") not in
                                             ("where it fits", "the whole video", "whole") else "")
    if r["kind"] == "style":
        s = f"- @{r.get('label')} = the Frontier style {c.get('label') or r.get('style')}, {want}."
        if r.get("family"):
            ids = ", ".join(t["id"] for t in r.get("templates") or [])
            s += (f" Its edit is the XEDIT family {str(r['family']).upper()} (templates {r['family']}.*): build "
                  f"those moments from its templates" + (f" — the closest: {ids}" if ids else "") + ".")
        elif c.get("about"):
            s += f" What it is: {c['about'][:240]}"
        return s
    if r["kind"] == "youtube":
        seg = r.get("segment") or []
        when = f" {_mmss(seg[0])}-{_mmss(seg[1])}" if len(seg) == 2 else ""
        head = "THE COLD OPEN must be rebuilt from this recipe" if _is_intro(r) else "Rebuild this from its recipe"
        name = f' "{r["title"][:80]}"' if r.get("title") else ""
        s = f"- A YouTube video{name}{when}, {want}. {head} with this film's own material"
        bits = []
        if c.get("what"):
            bits.append(c["what"])
        if c.get("recipe"):
            bits.append(" / ".join(c["recipe"]))
        for k in ("text", "transitions", "camera", "colour", "sound", "pace"):
            v = c.get(k)
            if v:
                bits.append(f"{k}: {', '.join(v) if isinstance(v, list) else v}")
        if c.get("avg_shot_s"):
            bits.append(f"about {c['avg_shot_s']:g} s a shot")
        return s + ": " + " | ".join(bits)[:1600]
    name = f"@photo-{r['id']}" if r["kind"] == "photo" else "a picture link"
    if r.get("use") == "content":
        return (f"- The creator's picture {name}, {want}: it shows {c.get('what') or 'what they described'}. "
                + " ".join(c.get("recipe") or []))[:600]
    bits = [c.get("what") or ""]
    if c.get("palette"):
        bits.append("palette " + " ".join(c["palette"]))
    for k in ("grade", "composition", "text", "mood"):
        if c.get(k):
            bits.append(f"{k}: {c[k]}")
    if c.get("recipe"):
        bits.append(" / ".join(c["recipe"]))
    return (f"- The creator's picture {name}, {want}: " + " | ".join(b for b in bits if b))[:900]


def _mmss(s) -> str:
    s = float(s or 0)
    return f"{int(s // 60)}:{int(s % 60):02d}"


# ── XEDIT: the tagged edit families join this video's palette ──────────────────────────────────────────────────────
def wanted_families(data: dict) -> list:
    """[{family, element, where, templates}] — the edit families the creator tagged, in the order they wrote them."""
    out, seen = [], set()
    for r in (data or {}).get("refs") or []:
        f = r.get("family") if r.get("kind") == "style" and r.get("ok") else ""
        if f and f not in seen:
            seen.add(f)
            out.append({"family": f, "element": r.get("element") or "", "where": r.get("where") or "",
                        "templates": [t["id"] for t in r.get("templates") or []]})
    return out


def _intro_ref(data: dict) -> dict:
    """The reference the creator asked the cold open of (a video, a picture or a style), or {}."""
    for r in (data or {}).get("refs") or []:
        if r.get("ok") and r.get("use") == "style" and _is_intro(r):
            return r
    return {}


def apply_xedit(engine, style: str, job, title: str = "", log=print):
    """This video's XEDIT palette gets the families the creator tagged (as its mix, with the templates that fit
    their words), and an edit style whose family has no palette of its own (META, PAGES, GALLERY, PORTRAIT FILE, CASE
    FOLDER fall back to COBRA in xedit/palette.choose) gets its family the same way. A look without XEDIT turns it on
    for these compositions (at the look's own voice pace and cut rhythm). A cold open asked of a reference other than
    PAGES replaces the PAGES cold open with one the director builds from it. Laid over the look in memory, again after
    every style reload (styles.OVERLAYS), and undone by the returned callable (the run's finally)."""
    import styles as S
    info = getattr(engine, "STYLE_INFO", {}) or {}
    st = info.get(style)
    if not isinstance(st, dict):
        return _noop
    try:
        data = json.loads((Path(job) / FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = {}
    tags = wanted_families(data)
    intro = _intro_ref(data)
    look = st.get("look") if isinstance(st.get("look"), dict) else {}
    v6 = look.get("v6") if isinstance(look.get("v6"), dict) else {}
    x0 = v6.get("xedit")
    own = str(x0.get("family") or "") if isinstance(x0, dict) and x0.get("off") is not True else ""
    try:
        from xedit import palette as P
        avail = set(P.available())
    except Exception as e:                                       # noqa: BLE001 - no XEDIT on this machine
        if tags:
            log(f"references: XEDIT is not on this computer — the tagged styles reach the designers as words only "
                f"({type(e).__name__})")
        return _noop
    lib_own = own if own and own != "auto" and own not in avail else ""
    if not tags and not lib_own and not (intro and x0):
        return _noop
    cfg = P.cfg_of(look) if x0 else {}
    families = [t["family"] for t in tags]
    if lib_own and lib_own not in families:
        families.insert(0, lib_own)
    if cfg:
        pal = copy.deepcopy(cfg.get("palette")) if isinstance(cfg.get("palette"), dict) else None
        primary = (pal or {}).get("family") or (own if own in avail else "")
    else:                                                        # XEDIT off: on for this video's compositions
        primary = next((f for f in families if f in avail), "")
        pal = None
    if not pal:
        try:
            pal = P.choose(title, None, getattr(engine, "_EXTRA", "") or "", style,
                           families=[primary] if primary else None, dlc_mode=True)
        except Exception as e:                                   # noqa: BLE001
            log(f"references: no XEDIT palette ({type(e).__name__}: {str(e)[:100]}) — the tags reach the designers "
                f"as words only")
            return _noop
    mix = [m for m in (pal.get("mix") or []) if m != pal.get("family")]
    for f in families:
        if f != pal.get("family") and f not in mix:
            mix.append(f)
    pal["mix"] = mix
    fams_av = P.available()
    ms = list(pal.get("mix_skills") or [])
    for t in tags:
        sk = (fams_av.get(t["family"]) or {}).get("skills") or {}
        if sk:
            ranked = _rank_skills(sk, t["element"])
            ms += [k for k in ranked[:4] if k not in ms]
    pal["mix_skills"] = ms
    pal["tags"] = tags
    pal["why"] = (str(pal.get("why") or "") + f"; the creator's tags mix in {', '.join(f.upper() for f in families)}"
                  if families else str(pal.get("why") or ""))[:400]
    new = dict(cfg) if cfg else {"share": 0.3, "by": "refs", "pace": False, "edit_pace": False, "intro": "none"}
    new["family"] = "auto"                                       # palette.for_look returns this palette as it is
    if own and own != "auto":
        new["pinned"] = own
    new["palette"] = pal
    if intro and not (intro.get("kind") == "style" and intro.get("family") == "pages"):
        new["intro"] = "director"                                # the director builds the cold open from the reference
    elif intro:
        new["intro"] = "pages"
    orig = copy.deepcopy(x0) if x0 is not None else _MISSING

    def lay(s: dict) -> None:
        lk = s.setdefault("look", {})
        if not isinstance(lk.get("v6"), dict):
            lk["v6"] = {"all": True} if lk.get("v6") is True else {}
        lk["v6"]["xedit"] = copy.deepcopy(new)

    lay(st)
    S.OVERLAYS[style] = lay
    log(f"references: XEDIT — {pal.get('family')} with {', '.join(m.upper() for m in mix) or 'nothing'} mixed in"
        + (f" (the creator's @tags: {', '.join(t['family'] + ' for ' + repr(t['element']) for t in tags)})" if tags
           else "")
        + (f"; {own.upper()} is this style's own edit" if lib_own else "")
        + ("; the cold open from the creator's reference" if new.get("intro") == "director" and intro else ""))

    def undo() -> None:
        S.OVERLAYS.pop(style, None)
        cur = (getattr(engine, "STYLE_INFO", {}) or {}).get(style)
        if not isinstance(cur, dict) or not isinstance(cur.get("look"), dict):
            return
        v = cur["look"].get("v6")
        if not isinstance(v, dict):
            return
        if orig is _MISSING:
            v.pop("xedit", None)
        else:
            v["xedit"] = copy.deepcopy(orig)

    return undo


_MISSING = object()


def own_family_line(engine, style: str) -> str:
    """For an edit style whose XEDIT family has no palette of its own (META, PAGES, GALLERY, PORTRAIT FILE, CASE
    FOLDER): the line that tells the director this video's edit is that family's ("" for every other look)."""
    st = (getattr(engine, "STYLE_INFO", {}) or {}).get(style) or {}
    x = (((st.get("look") or {}).get("v6") or {}) if isinstance((st.get("look") or {}).get("v6"), dict) else {}) \
        .get("xedit")
    fam = str((x or {}).get("pinned") or (x or {}).get("family") or "") if isinstance(x, dict) else ""
    try:
        from xedit import palette as P
        if not fam or fam == "auto" or fam in P.available():
            return ""
    except Exception:                                            # noqa: BLE001
        return ""
    label = _short(st.get("label") or style)
    return (f"\n\nTHIS STYLE'S EDIT — {label} is built on the XEDIT family {fam.upper()}: build most compositions from "
            f"its templates ({fam}.*), the other families only where none of them fits the moment.\n")


def _noop() -> None:
    return None


def _rank_skills(skills: dict, ask: str) -> list:
    words = set(re.findall(r"[a-z0-9]+", _fold(ask)))
    want = set()
    for _, ws in _CONCEPTS.items():
        bag = set(ws.split())
        if words & bag:
            want |= bag
    want |= {w for w in words if len(w) > 3}
    scored = []
    for k, c in skills.items():
        if not isinstance(c, dict) or c.get("black"):
            continue
        hay = set(re.findall(r"[a-z0-9]+", _fold(" ".join([k.replace("_", " "), str(c.get("note") or ""),
                                                           str(c.get("cat") or ""), str(c.get("role") or "")]))))
        scored.append((len(hay & want), k))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return [k for n, k in scored if n > 0] or [k for _, k in scored]
