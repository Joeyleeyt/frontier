#!/usr/bin/env python3
"""offer_vsl.py — the sales video (VSL) at the top of an offer's landing page: about two minutes, the channel's AI host
selling the product he wrote, with the real book on screen (Robin 10-23: "simple sales video jako VSL na tu landing
page … 2minutový video, kde prodá ten product").

    python offer_vsl.py make   <offer>      script → voice → host clips → product shots → vsl/vsl.mp4, then the page
    python offer_vsl.py script <offer>      only the script (vsl/script.json), to read or change before anything is paid
    python offer_vsl.py on|off <offer>      the option itself: the landing page shows the video only when it is on

It is an OPTION (offer.json "vsl": {"on": true}), off unless asked for: the Studio's "Sales video" switch on a product,
the box ticked before a channel's book is built, or `on` above. `offer.py all` makes it after the book when it is on.

The shape is the short VSL that sells these books: hook → the problem → the product as the answer → what is inside,
shown with the book's real cover, pages and drawings → who it is for and not for → the guarantee, honestly → the price
and the button under the video. Claude writes it from the offer's own copy, in the offer's language and the host's
voice, under the same rules as the page: the host is AI-generated and says so on screen, no invented reviews, sales
numbers, scarcity or countdowns, no promised results.

The host speaks through the channel's own presenter service (avatar.render_window: HeyGen when connected, else Pruna,
else Kling) in the channel's own voice (the offer's style); without a presenter service his portrait stands in, still.
The product shots are drawn frame by frame from offer/vsl.js in the book's colours and fonts (offer_render.Browser,
which takes the machine's gpu lock). Everything lands in <offer>/vsl/:

    script.json  audio.mp3 + subs.srt  timeline.json  avatar*.mp4 (host)  seg/  vsl.mp4 (1080p)  vsl-web.mp4 (720p)
    poster.jpg   captions.vtt   contact.jpg (a frame every few seconds)   meta.json (length, host seconds, cost)
"""

from __future__ import annotations

import argparse
import difflib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import offer as O

HERE = Path(__file__).resolve().parent
JS = HERE / "offer" / "vsl.js"
FPS = 30
W, H = 1920, 1080
log = O.log

# what each picture on screen is, for the script writer and the checks; "host" = the presenter talking to camera
SHOWS = {
    "host": "the host on camera, talking straight to the viewer",
    "holding": "the host holding the book up to the camera (a photograph)",
    "cover": "the book's cover, with its title and what it is",
    "card": "one numbered piece's drawing card — give its number in \"n\"",
    "pages": "real pages of the book, laid out",
    "count": "the drawing cards landing in a pile while a counter runs up to the whole book",
    "toc": "the contents: the parts of the book, one after another",
    "fit": "two lists: who it is for / who it is not for (fill \"for\" and \"not\")",
    "guarantee": "the money-back guarantee, as a stamp with the days",
    "offer": "the product card: cover, what you get, the price, the button under the video",
}
WORDS_PER_MIN = {"german": 128, "polish": 125, "czech": 128, "hungarian": 120, "finnish": 115, "dutch": 140,
                 "japanese": 0, "korean": 0, "chinese": 0}       # 0: count characters, not words
TARGET_S = 120


# ── the option ───────────────────────────────────────────────────────────────────
def vdir(slug: str) -> Path:
    return O.folder(slug) / "vsl"


def is_on(o: dict) -> bool:
    """The option, also when it came in as text (`offer.py set <name> vsl.on=false` writes the word)."""
    v = (o.get("vsl") or {}).get("on") if isinstance(o.get("vsl"), dict) else False
    return str(v).strip().lower() not in ("", "0", "false", "no", "off", "none") if isinstance(v, str) else bool(v)


def set_on(slug: str, on: bool) -> dict:
    o = O.load(slug)
    v = o.get("vsl") if isinstance(o.get("vsl"), dict) else {}
    v["on"] = bool(on)
    o["vsl"] = v
    O.save(slug, o)
    return v


def video_files(slug: str) -> dict:
    """{"mp4", "web", "poster", "vtt"} that exist for this offer's sales video ({} when none is made)."""
    d = vdir(slug)
    got = {k: d / n for k, n in (("mp4", "vsl.mp4"), ("web", "vsl-web.mp4"), ("poster", "poster.jpg"),
                                 ("vtt", "captions.vtt"))}
    return {k: p for k, p in got.items() if p.is_file() and p.stat().st_size > 0} if (d / "vsl.mp4").is_file() else {}


def status(slug: str) -> dict:
    """What the Studio shows: on/off, made or not, its length, and the last line of a making in progress."""
    o = O.load(slug)
    files = video_files(slug)
    meta = _read(vdir(slug) / "meta.json", {})
    logf = vdir(slug) / "make.log"
    lines = []
    if logf.is_file():
        lines = [ln for ln in logf.read_text(encoding="utf-8", errors="replace").splitlines()
                 if ln.strip() and "Warning" not in ln and "warnings.warn" not in ln and "mel_spec" not in ln
                 and not ln.startswith("objc[")][-12:]
    # being made by another process (the CLI, offer.py all): its log still grows and has not said it ended
    busy = bool(lines) and logf.is_file() and time.time() - logf.stat().st_mtime < 180 and not any(
        ln.startswith(("sales video:", "Traceback", "site:", "RuntimeError", "sales video ON", "sales video OFF"))
        for ln in lines[-3:])
    return {"on": is_on(o), "made": bool(files), "seconds": meta.get("seconds"), "host_s": meta.get("host_s"),
            "usd": meta.get("usd"), "provider": meta.get("provider"), "made_at": meta.get("made"),
            "lines": lines, "language": o.get("language") or "English", "busy": busy,
            # the step it is on (a top-level line), not the detail under it
            "step": next((ln.strip() for ln in reversed(lines) if not ln[:1].isspace()), "")}


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(p: Path, obj) -> None:
    O._write_durable(p, json.dumps(obj, indent=2, ensure_ascii=False) + "\n")


# ── money as the market writes it ────────────────────────────────────────────────
SYM = {"eur": "€", "usd": "$", "gbp": "£", "pln": "zł", "czk": "Kč", "sek": "kr", "huf": "Ft", "ron": "lei",
       "brl": "R$", "try": "₺", "jpy": "¥", "krw": "₩", "inr": "₹", "cad": "CA$", "aud": "A$", "idr": "Rp",
       "vnd": "₫", "chf": "CHF"}
_PREFIX = {"usd", "gbp", "brl", "jpy", "krw", "inr", "cad", "aud", "idr", "try"}


def money(cents: int, currency: str = "usd", language: str = "English") -> str:
    """27,00 € → '27 €' for a German page, '$29' for an English one, 'R$ 29,90' for a Brazilian one."""
    cur = (currency or "usd").lower()
    if str(language or "English").strip().lower() == "english":
        return O.money(cents, cur)
    amount = (cents or 0) / 100
    num = f"{amount:,.0f}" if float(amount).is_integer() else f"{amount:,.2f}"     # 1,234.50
    num = num.replace(",", "§").replace(".", ",").replace("§", ".")                  # 1.234,50
    sym = SYM.get(cur, cur.upper())
    return f"{sym} {num}" if cur in _PREFIX and len(sym) > 1 else f"{sym}{num}" if cur in _PREFIX else f"{num} {sym}"


# ── what the video may say and show ──────────────────────────────────────────────
def facts(slug: str, o: dict = None) -> dict:
    """Everything true about the product the script may use: names, counts, the real numbered pieces and which of
    them have a drawing card, the price as the market writes it."""
    o = o or O.load(slug)
    f = O.folder(slug)
    p = o.get("product") or {}
    per = o.get("persona") or {}
    kd = O.kind_of(o)
    one = str(p.get("unit") or kd["unit"]).strip() or "lesson"
    many = str(p.get("units") or kd["units"] or one + "s").strip()
    rows = O.plan_lessons(o)
    by_n = {int(x["n"]): x for x in O.lessons(slug)} if (f / "lessons").exists() else {}
    units = []
    for v, s, les in rows:
        n = int(les.get("n") or 0)
        units.append({"n": n, "title": (by_n.get(n) or les).get("title") or les.get("title") or "",
                      "part": s.get("title") or "",
                      # a card with its drawing: a card typeset while the image service was down has none
                      "drawn": (f / "build" / "cards" / f"{n:03d}.png").is_file() and (f / "art" / f"{n:03d}.png").is_file()})
    try:
        counts = O.book_counts(o, list(by_n.values()))
    except Exception:                                       # noqa: BLE001 - a book still being written
        counts = {}
    pages = next((v for k, v in (o.get("pages") or {}).items() if "Cheat Sheet" not in k), 0)
    pr = o.get("pricing") or {}
    lang = str(o.get("language") or "English").strip() or "English"
    cheat = _read(f / "build" / "cheat.json", {})
    return {
        "title": O._title_case(p.get("title") or ""), "subtitle": p.get("subtitle") or "", "promise": p.get("promise") or "",
        "audience": p.get("audience") or "", "format": p.get("format") or "book", "kicker": p.get("kicker") or "",
        "unit": one, "units": many, "total": len(units), "parts": [s.get("title") for _, s, _ in _first_of_part(rows)],
        "pieces": units, "pages": pages, "problems": counts.get("problems_in_index") or 0,
        "cheat": cheat.get("title") or "", "guarantee_days": int(pr.get("guarantee_days") or 14),
        "price": money(int(pr.get("single") or 3800), pr.get("currency", "usd"), lang),
        "bundle": money(int(pr["bundle"]), pr.get("currency", "usd"), lang) if pr.get("bundle") else "",
        "volumes": len(o.get("volumes") or []), "host": per.get("name") or "", "host_voice": per.get("voice") or "",
        "host_bio": " ".join((per.get("bio") or [])[:4]) if isinstance(per.get("bio"), list) else str(per.get("bio") or ""),
        "host_years": per.get("years") or "", "channel": ((o.get("channel") or {}).get("name") or ""),
        "language": lang, "niche": o.get("niche") or "",
    }


def _first_of_part(rows: list) -> list:
    seen, out = set(), []
    for v, s, les in rows:
        k = (v.get("n"), s.get("n"), s.get("title"))
        if k not in seen:
            seen.add(k)
            out.append((v, s, les))
    return out


def _copy_bits(slug: str) -> dict:
    cp = _read(O.folder(slug) / "copy.json", {})
    keep = {}
    for k in ("hero", "not_recipe", "outcomes", "for_you", "not_for_you", "final", "faq", "origin", "different"):
        if cp.get(k):
            keep[k] = cp[k]
    if isinstance(keep.get("faq"), list):
        keep["faq"] = keep["faq"][:5]
    return keep


def target_words(language: str) -> int:
    wpm = WORDS_PER_MIN.get(str(language or "").strip().lower(), 145)
    return round(wpm * TARGET_S / 60) if wpm else 0


VSL_PROMPT = """You write the script of a short sales video (a VSL) that plays at the top of the landing page of a digital
product. The product's own host — an AI-generated presenter who hosts the YouTube channel the product comes from —
speaks it to camera, in the first person, in his own voice: [VOICE]. It must make a viewer who clicked through from a
video want the product, in about two minutes, and every word must be true.

THE PRODUCT (facts — use only these numbers, names and piece titles; never invent others):
[FACTS]

THE PAGE'S OWN COPY (what the landing page already says — the video agrees with it):
[COPY]

THE SHAPE — a proven short VSL, in this order:
1. hook (one or two sentences, under 10 seconds): name the viewer's exact wish or trouble so they think "that's me".
   No greeting, no "hi I'm", no question about subscribing.
2. problem (15-25 s): why it usually goes wrong — the real reason, concrete, from the copy above. No blame.
3. answer (10-15 s): the product by its name — what it is, made of what (the number of [UNITS], the parts).
4. inside (30-40 s): three real pieces BY NUMBER AND TITLE from the list, one sentence each on what the viewer will
   be able to do with it. Then what else is there (the index of problems, the cheat sheet, the page count) if listed.
5. who (10-15 s): who it is for, and honestly who it is NOT for.
6. guarantee (8-12 s): [DAYS] days, write to us, money back — plainly, no conditions invented.
7. offer (10-15 s): the price ([PRICE]), one payment, the PDF to download right after paying — and "the button right
   under this video". Price said once.
8. close (one or two short sentences): a warm last line in the host's voice, then the button once more.

LENGTH: [LENGTH]. Spoken words only — no stage directions inside "say".

RULES (they keep Stripe, YouTube and the buyers on our side):
- No invented testimonials, reviews, buyer counts, sales numbers, "best-selling", ratings or star counts.
- No scarcity or urgency: no "only today", "price goes up", "limited", countdowns, bonuses that expire.
- No promised results ("guaranteed", "you will earn", "never fail again", health or money outcomes). Say what the
  book teaches and shows, not what will happen to the viewer.
- The host may speak from his persona's story (the facts above), never claims about real people, studies or press.
- Natural spoken [LANG]: short sentences, contractions where natural, numbers as a speaker says them.
- Standard [LANG] spelling that a voice engine reads cleanly and a viewer reads in the captions: the host's flavour
  comes from his word choice, rhythm and a few regional words — never from dialect spelling of whole sentences.
- Call the numbered pieces what the book calls them ([UNITS]) and the product by its exact title.

THE PICTURE: split the script into 9-16 scenes. Each scene is one picture while its words are said. Pictures ("show"):
[SHOWS]
- Start and end on "host". Use "host" for hook, problem and close, and at least once in the middle; never two host
  scenes in a row; no other picture twice in a row. A scene says 1-3 sentences (host scenes up to 4).
- "card" only for a piece in the list marked drawn=true, and only while its number is said in that scene.
- Use each of these exactly once: "cover" (at the answer), "fit" (at who), "guarantee", "offer" (at the price).
- "fit": "for" = 3 short lines (max 7 words each), "not" = 2 short lines, in [LANG].

Return ONE JSON object:
{"headline": "the landing page's line above the video, max 12 words, in [LANG], no hype words",
 "labels": {"ai": "on-screen tag for an AI-generated host, 2-4 words", "role": "the host's role line, max 6 words",
            "for": "heading 'It's for you if', max 5 words", "not": "heading 'Not for you if', max 5 words",
            "days": "the word 'days' as on a stamp", "guarantee": "'money-back guarantee', max 4 words",
            "once": "'one payment · PDF · instant download', max 7 words", "button": "the buy button's text, max 4 words",
            "below": "'the button is right below the video', max 7 words", "inside": "'What's inside', max 3 words",
            "pages": "the word 'pages' (as in '57 pages')",
            "unit": "the singular word for one [UNIT] as printed on a label", "units": "its plural"},
 "scenes": [{"beat": "hook|problem|answer|inside|who|guarantee|offer|close", "show": "...", "n": 0,
             "say": "…", "for": [], "not": []}]}
Every label and every "say" in [LANG]; labels in standard spelling (they are printed on screen)."""


def _shows_text(f: dict, have: dict) -> str:
    out = []
    for k, v in SHOWS.items():
        if k == "holding" and not have.get("holding"):
            continue
        if k == "pages" and not have.get("pages"):
            continue
        if k in ("card", "count") and not have.get("cards"):
            continue
        out.append(f"- {k}: {v}")
    return "\n".join(out)


def _facts_text(f: dict) -> str:
    lines = [f"Title: {f['title']}", f"Subtitle: {f['subtitle']}", f"Promise: {f['promise']}",
             f"Who it serves: {f['audience']}", f"Format: {f['format']} (PDF)",
             f"{f['units'].title()}: {f['total']} numbered" + (f", in {f['volumes']} volumes" if f['volumes'] > 1 else ""),
             f"Parts: {' · '.join(x for x in f['parts'] if x)}"]
    if f["pages"]:
        lines.append(f"Pages: {f['pages']}")
    if f["problems"]:
        lines.append(f"Problems in the look-up index at the back: {f['problems']}")
    if f["cheat"]:                                          # its title may still be the template's English: not quoted
        lines.append("Bonus: a one-page cheat sheet to print, with the book's key numbers")
    lines.append(f"Price: {f['price']}" + (f" (all volumes {f['bundle']})" if f["bundle"] else "") + ", one payment, PDF")
    lines.append(f"Guarantee: {f['guarantee_days']} days, money back on request by email")
    lines.append(f"Host: {f['host']}" + (f", {f['host_years']}" if f["host_years"] else "")
                 + " — an AI-generated presenter (the page and the video say so)")
    if f["host_bio"]:
        lines.append(f"Host's story (persona): {f['host_bio']}")
    if f["channel"]:
        lines.append(f"Channel: {f['channel']}")
    lines.append(f"The {f['units']} (n · title · part · drawn):")
    for u in f["pieces"]:
        lines.append(f"  {u['n']} · {u['title']} · {u['part']} · drawn={'true' if u['drawn'] else 'false'}")
    return "\n".join(lines)


def _have(slug: str) -> dict:
    f = O.folder(slug)
    return {"holding": (f / "art" / "holding.png").is_file(), "cover": (f / "build" / "covers" / "volume-1.png").is_file(),
            "pages": bool([x for x in (f / "build" / "pages").glob("*.png") if not x.name.startswith("._")])
            if (f / "build" / "pages").is_dir() else False,
            "cards": bool([x for x in (f / "build" / "cards").glob("[0-9][0-9][0-9].png") if (f / "art" / x.name).is_file()])
            if (f / "build" / "cards").is_dir() else False}


def _count(text: str, language: str) -> int:
    """Spoken length: words, or characters / 2.2 for the languages written without spaces."""
    return len(re.sub(r"\s", "", text)) // 2 if not WORDS_PER_MIN.get(language.lower(), 1) else len(text.split())


def clean_script(got: dict, f: dict, have: dict) -> tuple:
    """(script, problems): the model's answer with every picture checked against what exists — a card for a piece
    that has no drawing becomes the pages (or the cover), a missing picture becomes the host — and the list of what
    still breaks the shape (asked again when not empty)."""
    probs = []
    drawn = {u["n"] for u in f["pieces"] if u["drawn"]}
    allowed = {k for k in SHOWS if (k != "holding" or have.get("holding")) and (k != "pages" or have.get("pages"))
               and (k not in ("card", "count") or have.get("cards")) and (k != "cover" or have.get("cover"))}
    scenes = []
    for sc in got.get("scenes") or []:
        if not isinstance(sc, dict):
            continue
        say = re.sub(r"\s+", " ", str(sc.get("say") or "")).strip()
        if not say:
            continue
        show = str(sc.get("show") or "host").strip().lower()
        try:
            n = int(sc.get("n") or 0)
        except (TypeError, ValueError):
            n = 0
        if show == "card" and n not in drawn:
            show = "pages" if "pages" in allowed else ("cover" if "cover" in allowed else "host")
        if show not in allowed:
            show = "host"
        row = {"beat": str(sc.get("beat") or "").strip().lower()[:12], "show": show, "say": say}
        if show == "card":
            row["n"] = n
        if show == "fit":
            row["for"] = [str(x).strip()[:80] for x in (sc.get("for") or []) if str(x).strip()][:3]
            row["not"] = [str(x).strip()[:80] for x in (sc.get("not") or []) if str(x).strip()][:2]
            if not row["for"]:
                probs.append("the 'fit' scene has no 'for' lines")
        scenes.append(row)
    # never the same picture twice in a row: two host scenes become one (their words joined)
    merged = []
    for sc in scenes:
        if merged and merged[-1]["show"] == sc["show"] and sc["show"] not in ("card",):
            merged[-1]["say"] += " " + sc["say"]
            continue
        merged.append(sc)
    scenes = merged
    if not scenes:
        probs.append("no scenes came back")
        return {"scenes": []}, probs
    if scenes[0]["show"] != "host":
        probs.append("the first scene must be the host on camera (the hook)")
    if scenes[-1]["show"] != "host":
        probs.append("the last scene must be the host on camera (the close)")
    if len(scenes) < 9:
        probs.append(f"only {len(scenes)} scenes — split the script into 9-16 (a picture changes every 6-15 seconds)")
    if len(scenes) > 2 and not any(s["show"] == "host" for s in scenes[1:-1]):
        probs.append("the host must also be on camera once in the middle (e.g. at the answer or who it is for)")
    for need in ("offer", "guarantee"):
        if not any(s["show"] == need for s in scenes):
            probs.append(f"there is no '{need}' scene")
    long_ = [i + 1 for i, s in enumerate(scenes) if s["show"] != "host" and _count(s["say"], f["language"]) > 32]
    if long_:                                               # ~15 s on one still picture is where people leave
        probs.append(f"scene(s) {', '.join(map(str, long_))} say more than 32 words over one picture — split them "
                     f"(another picture, or the host) so the picture changes every 6-12 seconds")
    words = sum(_count(s["say"], f["language"]) for s in scenes)
    want = target_words(f["language"]) or 260
    if words < 0.72 * want or words > 1.3 * want:
        probs.append(f"the script is {words} words; it must be {round(0.85 * want)}-{round(1.12 * want)} "
                     f"(about two minutes spoken)")
    labels = got.get("labels") if isinstance(got.get("labels"), dict) else {}
    lab = {k: re.sub(r"\s+", " ", str(labels.get(k) or "")).strip()[:60] for k in
           ("ai", "role", "for", "not", "days", "guarantee", "once", "button", "below", "inside", "pages", "unit",
            "units")}
    for k, d in (("ai", "AI-generated host"), ("for", "It's for you if"), ("not", "Not for you if"), ("days", "days"),
                 ("guarantee", "money-back guarantee"), ("once", "One payment · PDF · instant download"),
                 ("button", "Get it now"), ("below", "The button is right below the video"), ("inside", "What's inside"),
                 ("pages", "pages"),
                 ("unit", f["unit"]), ("units", f["units"])):
        if not lab[k]:
            lab[k] = d
    out = {"headline": re.sub(r"\s+", " ", str(got.get("headline") or f["promise"] or f["title"])).strip()[:140],
           "labels": lab, "scenes": scenes, "words": words, "language": f["language"]}
    return out, probs


def script(slug: str, force: bool = False) -> dict:
    """vsl/script.json — written once; `--force` writes it again."""
    out = vdir(slug) / "script.json"
    if out.is_file() and not force:
        got = _read(out, {})
        if got.get("scenes"):
            log(f"cached: {out}")
            return got
    o = O.load(slug)
    O.set_language(o.get("language") or "")
    f = facts(slug, o)
    have = _have(slug)
    if not f["pieces"]:
        raise RuntimeError("the product has no planned pieces yet — build the book first")
    want = target_words(f["language"])
    length = (f"{round(0.9 * want)}-{round(1.05 * want)} spoken words in total (about two minutes)" if want else
              "about 520-600 characters of speech in total (about two minutes)")
    prompt = (VSL_PROMPT.replace("[FACTS]", _facts_text(f))
              .replace("[COPY]", json.dumps(_copy_bits(slug), ensure_ascii=False)[:9000] or "(not written yet)")
              .replace("[SHOWS]", _shows_text(f, have)).replace("[LENGTH]", length)
              .replace("[VOICE]", f["host_voice"] or "plain and warm")
              .replace("[PRICE]", f["price"]).replace("[DAYS]", str(f["guarantee_days"]))
              .replace("[UNITS]", f["units"]).replace("[UNIT]", f["unit"]).replace("[LANG]", f["language"]))
    log(f"Claude: the sales video's script ({f['language']}, ~{TARGET_S} s)...")
    got, probs = clean_script(O.ask(prompt, max_tokens=8000), f, have)
    if probs:
        log(f"  the script breaks the shape ({'; '.join(probs)}) — asking once more")
        again = prompt + "\n\nYOUR LAST ANSWER BROKE THESE RULES — fix every one:\n- " + "\n- ".join(probs)
        got2, probs2 = clean_script(O.ask(again, max_tokens=8000), f, have)
        if len(probs2) <= len(probs) and got2.get("scenes"):
            got, probs = got2, probs2
        if probs:
            log(f"  ⚠ kept with: {'; '.join(probs)}")
    if not got.get("scenes"):
        raise RuntimeError("no usable script came back")
    got["made"] = time.time()
    _write(out, got)
    log(f"script: {len(got['scenes'])} scenes, {got['words']} words -> {out}")
    return got


# ── the voice ────────────────────────────────────────────────────────────────────
def _all_styles() -> dict:
    """Every style by name — styles.STYLES is empty until something has read the style files."""
    import styles
    if not styles.STYLES and hasattr(styles, "load_all"):
        try:
            styles.load_all()
        except Exception as e:                              # noqa: BLE001 - a broken style folder: no style found
            log(f"  styles not read ({str(e)[:90]})")
    return styles.STYLES or {}


def style_of(o: dict) -> str:
    """The channel style whose voice reads the video: the offer's own style, else the style whose presenter is the
    offer's host (a channel launched from AI Avatars → Channels), else ''."""
    have = _all_styles()
    st = str(o.get("style") or "")
    if st in have:
        return st
    who = str((o.get("persona") or {}).get("presenter") or "")
    if who:
        for name, info in have.items():
            av = ((info or {}).get("look") or {}).get("avatar") if isinstance(info, dict) else None
            if isinstance(av, dict) and av.get("id") == who:
                return name
    return ""


def spoken_text(sc: dict) -> str:
    return " ".join(s["say"] for s in sc["scenes"])


def voice(slug: str, force: bool = False) -> tuple:
    """(audio.mp3, subs.srt) in the channel's own voice — the engine's voiceover, so every voice service, its
    fallbacks and the subtitle clean-up are the videos' own."""
    o = O.load(slug)
    sc = script(slug)
    d = vdir(slug)
    st = style_of(o)
    if not st:
        raise RuntimeError("no channel style for the voice — set one: python offer.py set "
                           f"{slug} style=<the channel's style>")
    mv = O.engine()
    if st not in (getattr(mv, "STYLE_VOICE", None) or {}) and st not in (getattr(mv, "STYLE_INFO", None) or {}):
        # a process of its own (the Studio starts one): the channel's voice reaches the engine the way app.py puts it
        import motion
        import styles
        styles.apply_to_engine(mv, motion)
    text = spoken_text(sc)
    sig = f"{st}|{text}"
    old = _read(d / "voice.json", {})
    if old.get("sig") != sig and (d / "audio.mp3").exists():
        force = True                                       # a new script or another voice: record it again
    log(f"voice: {st}'s voice reads {len(text.split())} words...")
    mp3, srt = mv.generate_voiceover(text, d, force, style=st)
    _write(d / "voice.json", {"sig": sig, "style": st})
    return Path(mp3), Path(srt)


# ── when each scene is said ──────────────────────────────────────────────────────
def _norm(w: str) -> str:
    return re.sub(r"[^\w]", "", O.ascii_fold(w).lower())


def heard_words(d: Path, srt: Path) -> list:
    """[(word, start, end)] in speaking order, on the voice's own clock (whisper through the engine's _word_clock),
    else the subtitle cues' words spread by their letters."""
    mv = O.engine()
    try:
        cues = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    except (OSError, AttributeError):
        return []
    clock = {}
    try:
        clock = mv._word_clock(d, srt) or {}
    except Exception as e:                                  # noqa: BLE001 - the letters estimate stays
        log(f"  word timing: {str(e)[:90]} — by letters")
    out = []
    for k, (a, b, txt) in enumerate(cues):
        ws = txt.split()
        times = clock.get(k) or []
        if len(times) != len(ws):
            tot = sum(len(w) + 1 for w in ws) or 1
            acc, times = 0, []
            for w in ws:
                s0 = a + (b - a) * acc / tot
                acc += len(w) + 1
                times.append((s0, a + (b - a) * acc / tot))
        out += [(w, float(t[0]), float(t[1])) for w, t in zip(ws, times)]
    return out


def scene_times(scenes: list, words: list, total: float) -> list:
    """[(start, end)] for every scene: a scene starts in the pause before its first word is said (the middle of the
    gap, at most 0.25 s before the word), the first at 0 and the last ends with the audio. The script's words are
    matched to what was heard in order (difflib), so a number read as words or a re-spelled name still lines up."""
    if not scenes:
        return []
    toks, first = [], []
    for sc in scenes:
        first.append(len(toks))
        toks += [_norm(w) for w in sc["say"].split() if _norm(w)]
    heard = [_norm(w[0]) for w in words]
    pos = [None] * len(toks)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, toks, heard, autojunk=False).get_opcodes():
        if tag in ("equal", "replace"):
            for i, j in zip(range(i1, i2), range(j1, j2)):
                pos[i] = j
    starts = [0.0]
    for k in range(1, len(scenes)):
        i = first[k]
        j = next((pos[x] for x in range(i, min(len(toks), i + 6)) if pos[x] is not None), None)
        if j is None or not words:
            frac = i / max(1, len(toks))                    # nothing heard to hold on to: by the script's share
            t = total * frac
        else:
            w0 = words[j][1]
            prev_end = words[j - 1][2] if j > 0 else 0.0
            t = max(prev_end, w0 - 0.25, (prev_end + w0) / 2) if w0 > prev_end else w0
        starts.append(max(starts[-1] + 0.5, min(t, total - 0.5)))
    ends = starts[1:] + [total]
    return [(round(a, 3), round(b, 3)) for a, b in zip(starts, ends)]


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def timeline(slug: str, mp3: Path, srt: Path) -> list:
    sc = script(slug)
    total = _dur(mp3)
    words = heard_words(vdir(slug), srt)
    times = scene_times(sc["scenes"], words, total)
    rows = [dict(s, start=a, end=b) for s, (a, b) in zip(sc["scenes"], times)]
    _write(vdir(slug) / "timeline.json", {"total": total, "scenes": rows})
    return rows


# ── the host on camera ───────────────────────────────────────────────────────────
def host_clips(slug: str, rows: list, mp3: Path) -> dict:
    """{scene index: clip} — the presenter speaking each host scene, drawn by the channel's presenter service.
    {} (the portrait stands in) when the offer has no presenter or no service can draw one."""
    o = O.load(slug)
    who = str((o.get("persona") or {}).get("presenter") or "")
    if not who:
        log("host: the offer has no presenter — his portrait stands in")
        return {}
    import avatar
    st = style_of(o)
    asked = ""
    try:
        av = ((_all_styles().get(st) or {}).get("look") or {}).get("avatar") or {}
        asked = str(av.get("provider") or "") if isinstance(av, dict) else ""
    except Exception:                                       # noqa: BLE001
        pass
    prov, why = avatar.resolve_provider(asked)
    if not prov or prov == "loop":
        log(f"host: no presenter service ({why}) — his portrait stands in")
        return {}
    log(f"host: {why}")
    out, k = {}, 0
    for i, r in enumerate(rows):
        if r["show"] != "host":
            continue
        k += 1
        try:
            meta = avatar.render_window(vdir(slug), mp3, who, r["start"], r["end"], idx=k, provider=prov,
                                        log=log, fps=FPS)
            out[i] = {"clip": meta["clip"], "provider": meta.get("provider"), "usd": meta.get("usd") or 0}
        except Exception as e:                              # noqa: BLE001 - this scene shows his portrait instead
            log(f"  ⚠ host scene {i + 1}: {str(e)[:140]} — his portrait stands in")
    return out


# ── the pictures ─────────────────────────────────────────────────────────────────
def _uri(p: Path) -> str:
    return p.resolve().as_uri() if p and Path(p).is_file() else ""


def scene_spec(slug: str, o: dict, f: dict, sc: dict, r: dict, k: int, first_host: bool) -> dict:
    """What vsl.js draws for one scene."""
    import offer_render as R
    fo = O.folder(slug)
    lab = sc["labels"]
    cover = fo / "build" / "covers" / "volume-1.png"
    show = r["show"]
    spec = {"scene": show, "dur": round(r["end"] - r["start"], 3), "palette": R.theme(o), "labels": lab,
            "title": f["title"], "subtitle": f["subtitle"], "cover": _uri(cover), "seed": k}
    unit = lab.get("unit") or f["unit"]
    units = lab.get("units") or f["units"]
    if show == "host":
        photo = R.portrait_path(o)
        spec.update(photo=_uri(photo if photo.is_file() else Path((o.get("persona") or {}).get("photo") or "")),
                    name=f["host"], lower=first_host)
    elif show == "holding":
        spec["photo"] = _uri(fo / "art" / "holding.png")
    elif show == "card":
        n = int(r.get("n") or 0)
        u = next((x for x in f["pieces"] if x["n"] == n), {"title": ""})
        spec.update(img=_uri(fo / "build" / "cards" / f"{n:03d}.png"), kicker=f"{unit} {n}", head=u["title"],
                    part=u.get("part") or "")
    elif show == "pages":
        pages = sorted(x for x in (fo / "build" / "pages").glob("*.png") if not x.name.startswith("._"))[:3]
        spec["pages"] = [_uri(x) for x in pages]
    elif show == "count":
        cards = sorted(c for c in (fo / "build" / "cards").glob("[0-9][0-9][0-9].png") if (fo / "art" / c.name).is_file())
        step = max(1, len(cards) // 10)
        spec.update(sheets=[_uri(x) for x in cards[::step][:10]], total=f["total"], unit=units)
    elif show == "toc":
        spec.update(head=lab.get("inside") or "", parts=[x for x in f["parts"] if x][:8])
    elif show == "fit":
        spec.update(yes=r.get("for") or [], no=r.get("not") or [])
    elif show == "guarantee":
        spec.update(days=f["guarantee_days"])
    elif show == "offer":
        what = f"{f['total']} {units}" + (f" · {f['pages']} {lab.get('pages') or 'pages'}" if f["pages"] else "") + " · PDF"
        spec.update(what=what, price=f["price"], fine=lab.get("ai") or "")
    elif show == "cover":
        # the channel's name over the title (the format word — "cookbook" — is the template's English)
        spec.update(what=f"{f['total']} {units} · PDF", kicker=f.get("channel") or f.get("kicker") or "")
    return spec


def _page(spec: dict) -> str:
    import offer_render as R
    js = JS.read_text(encoding="utf-8")
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{R.font_css()}</style></head><body>"
            f"<script>window.S={json.dumps(spec, ensure_ascii=False)};</script><script>{js}</script></body></html>")


def _ffmpeg(cmd: list) -> None:
    r = subprocess.run(["ffmpeg", "-v", "error", "-y"] + cmd, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"ffmpeg: {(r.stderr or '').strip()[-400:]}")


ENC = ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p", "-r", str(FPS),
       "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709"]


def draw_frames(br, spec: dict, frames: int, out_dir: Path, transparent: bool = False) -> Path:
    """Every frame of one scene (JPEG, or PNG with alpha for an overlay)."""
    shutil.rmtree(out_dir, ignore_errors=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    pg = br.open(_page(spec), out_dir.parent / f"{out_dir.name}.html", W, H)
    try:
        pg.wait_for_function("window.__ready === true", timeout=20000)
    except Exception:                                       # noqa: BLE001 - a slow image is not a broken scene
        pass
    for i in range(frames):
        pg.evaluate(f"window.renderFrame({i / FPS:.4f})")
        if transparent:
            pg.screenshot(path=str(out_dir / f"{i:05d}.png"), omit_background=True)
        else:
            pg.screenshot(path=str(out_dir / f"{i:05d}.jpg"), type="jpeg", quality=92)
    pg.close()
    return out_dir


def _face_at(clip: Path) -> tuple:
    """Where the host's face is in the frame, (x, y) as shares of the width and height — for the tighter second
    camera; the upper middle when it cannot tell."""
    try:
        import avatar
        box = avatar._face_box(clip)
        size = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                               "-of", "csv=p=0", str(clip)], capture_output=True, text=True).stdout.strip().split(",")
        vw, vh = float(size[0]), float(size[1])
        if box and vw > 0 and vh > 0:
            return max(0.15, min(0.85, box[0] / vw)), max(0.15, min(0.7, box[1] / vh))
    except Exception:                                       # noqa: BLE001
        pass
    return 0.5, 0.38


def host_cuts(r: dict, words: list, frames: int, piece_s: float = 11.0) -> list:
    """A long host scene as 2-3 camera set-ups: [frame counts], cut in the pauses between his words nearest to even
    pieces (a talking head held 30 s is where a sales video loses people). One piece when it is short."""
    dur = frames / FPS
    n = max(1, min(3, int(dur // piece_s + (1 if dur % piece_s > piece_s * 0.25 else 0))))
    if n <= 1 or dur < 13:
        return [frames]
    a0 = r["start"]
    gaps = [((w0[2] + w1[1]) / 2 - a0) for w0, w1 in zip(words, words[1:])
            if a0 < w0[2] and w1[1] < a0 + dur and w1[1] - w0[2] >= 0.12]
    cuts, last = [], 0.0
    for j in range(1, n):
        ideal = dur * j / n
        ok = [g for g in gaps if g - last >= 4.0 and dur - g >= 4.0]
        if not ok:
            break
        g = min(ok, key=lambda x: abs(x - ideal))
        cuts.append(g)
        last = g
    edges = [0] + [round(c * FPS) for c in cuts] + [frames]
    return [b - a for a, b in zip(edges, edges[1:]) if b > a]


def host_segment(clip: Path, frames: int, dest: Path, tight: bool, overlay: Path = None, over_frames: int = 0,
                 start_s: float = 0.0) -> Path:
    """The presenter's clip as this scene's picture: 1920x1080 at 30 fps, exactly `frames` long (the clip's last frame
    held if it is a hair short), every second host scene a tighter camera on his face, the name label laid on top."""
    zoom = 1.22 if tight else 1.0
    fx, fy = _face_at(clip) if tight else (0.5, 0.38)
    cw, ch = round(W / zoom / 2) * 2, round(H / zoom / 2) * 2
    # the face a little above the middle of the tighter frame, never past the picture's edge
    cx = f"max(0,min(iw-{cw},{fx:.3f}*iw-{cw}/2))"
    cy = f"max(0,min(ih-{ch},{fy:.3f}*ih-{ch}*0.42))"
    vf = (f"fps={FPS},scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},"
          + (f"crop={cw}:{ch}:'{cx}':'{cy}',scale={W}:{H}:flags=lanczos," if tight else "")
          + f"tpad=stop_mode=clone:stop_duration={frames / FPS + 1:.2f},setsar=1")
    cmd = (["-ss", f"{start_s:.3f}"] if start_s > 0 else []) + ["-i", str(clip)]
    if overlay and over_frames:
        cmd += ["-framerate", str(FPS), "-i", str(overlay / "%05d.png")]
        fc = f"[0:v]{vf}[b];[1:v]format=rgba[o];[b][o]overlay=0:0:eof_action=pass:format=auto[v]"
        cmd += ["-filter_complex", fc, "-map", "[v]"]
    else:
        cmd += ["-vf", vf]
    _ffmpeg(cmd + ["-an", "-frames:v", str(frames)] + ENC + [str(dest)])
    return dest


def render(slug: str, force: bool = False) -> Path:
    """vsl/vsl.mp4 (1080p master) + vsl-web.mp4 (720p for the page) + poster.jpg + captions.vtt + contact.jpg."""
    import offer_render as R
    o = O.load(slug)
    d = vdir(slug)
    sc = script(slug)
    mp3, srt = voice(slug)
    rows = timeline(slug, mp3, srt)
    clips = host_clips(slug, rows, mp3)
    f = facts(slug, o)
    seg = d / "seg"
    seg.mkdir(parents=True, exist_ok=True)
    total = _dur(mp3)
    grid = [round(r["start"] * FPS) for r in rows] + [round(total * FPS)]
    words = heard_words(d, srt)                             # cached by now: where his pauses are
    parts, cam, first_host = [], 0, True
    log(f"render: {len(rows)} scenes, {total:.1f} s, {len(clips)} host clip(s)")
    with R.Browser() as br:
        for i, r in enumerate(rows):
            frames = max(1, grid[i + 1] - grid[i])
            out = seg / f"{i:02d}.mp4"
            spec = scene_spec(slug, o, f, sc, r, i, first_host)
            if r["show"] == "host" and i in clips:
                pieces = host_cuts(r, words, frames)
                off = 0
                for k, fr_n in enumerate(pieces):
                    ov, ovn = None, 0
                    if first_host and k == 0:
                        ovn = min(fr_n, int(5.2 * FPS))
                        ov = draw_frames(br, dict(spec, scene="lower", dur=ovn / FPS), ovn, seg / f"{i:02d}_ov", True)
                    piece = out if len(pieces) == 1 else seg / f"{i:02d}_{k}.mp4"
                    host_segment(Path(clips[i]["clip"]), fr_n, piece, tight=cam % 2 == 1, overlay=ov,
                                 over_frames=ovn, start_s=off / FPS)
                    cam += 1                                    # wide, tight, wide… across every host piece
                    off += fr_n
                    if len(pieces) > 1:
                        parts.append(piece)
                if len(pieces) > 1:
                    shutil.rmtree(seg / f"{i:02d}_ov", ignore_errors=True)
                    log(f"  scene {i + 1}/{len(rows)} host      {r['start']:6.2f}–{r['end']:6.2f} s ({len(pieces)} set-ups)")
                    first_host = False
                    continue
            else:
                if r["show"] == "host":
                    spec["scene"] = "photo"                 # no clip: his portrait, slowly closer, the label on it
                fr = draw_frames(br, spec, frames, seg / f"{i:02d}_f")
                _ffmpeg(["-framerate", str(FPS), "-i", str(fr / "%05d.jpg"), "-frames:v", str(frames)] + ENC + [str(out)])
                shutil.rmtree(fr, ignore_errors=True)
            if r["show"] == "host":
                first_host = False
            shutil.rmtree(seg / f"{i:02d}_ov", ignore_errors=True)
            parts.append(out)
            log(f"  scene {i + 1}/{len(rows)} {r['show']:<9} {r['start']:6.2f}–{r['end']:6.2f} s")
    lst = seg / "list.txt"
    lst.write_text("".join(f"file '{p.name}'\n" for p in parts), encoding="utf-8")
    silent = seg / "picture.mp4"
    _ffmpeg(["-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy", str(silent)])
    final = d / "vsl.mp4"
    _ffmpeg(["-i", str(silent), "-i", str(mp3), "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
             "-b:a", "160k", "-ar", "48000", "-shortest", "-movflags", "+faststart", str(final)])
    got = _dur(final)
    if abs(got - total) > 0.6:                              # ffmpeg exits 0 on a truncated file: the length is the proof
        raise RuntimeError(f"the sales video came out {got:.1f} s, the voice is {total:.1f} s")
    web = d / "vsl-web.mp4"
    _ffmpeg(["-i", str(final), "-vf", "scale=1280:720:flags=lanczos", "-c:v", "libx264", "-preset", "slow", "-crf", "24",
             "-pix_fmt", "yuv420p", "-profile:v", "high", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
             str(web)])
    first = next((r for r in rows if r["show"] == "host"), rows[0])
    # his face looking at the viewer once the name label has gone (the page's play button sits on the poster); a short
    # first shot: early in it
    span = first["end"] - first["start"]
    poster_at = first["start"] + (6.0 if span >= 7.5 else min(1.6, span * 0.4))
    _ffmpeg(["-ss", f"{poster_at:.2f}", "-i", str(final), "-frames:v", "1", "-vf", "scale=1280:720", "-q:v", "3",
             str(d / "poster.jpg")])
    (d / "captions.vtt").write_text(srt_to_vtt(srt.read_text(encoding="utf-8")), encoding="utf-8")
    contact(final, d / "contact.jpg", rows)
    host_s = sum(r["end"] - r["start"] for i, r in enumerate(rows) if i in clips)
    usd = round(sum(c.get("usd") or 0 for c in clips.values()), 2)
    _write(d / "meta.json", {"seconds": round(got, 2), "scenes": len(rows), "host_s": round(host_s, 1),
                             "provider": next((c["provider"] for c in clips.values()), "") or "portrait",
                             "usd": usd, "made": time.strftime("%Y-%m-%d %H:%M"),
                             "web_mb": round(web.stat().st_size / 1e6, 1)})
    shutil.rmtree(seg, ignore_errors=True)
    log(f"sales video: {final} ({got:.1f} s; host on camera {host_s:.0f} s, ~${usd:.2f}) · page copy {web.name} "
        f"{web.stat().st_size / 1e6:.1f} MB")
    return final


def srt_to_vtt(srt_text: str) -> str:
    """The voice's subtitles as WebVTT — the page's <track>: the browser draws them at the bottom, the viewer can hide
    them, and nothing is burned into the picture."""
    out = ["WEBVTT", ""]
    for block in re.split(r"\n\s*\n", srt_text.strip()):
        lines = [ln for ln in block.strip().splitlines() if ln.strip()]
        if len(lines) >= 2 and lines[0].strip().isdigit():
            lines = lines[1:]
        if not lines or "-->" not in lines[0]:
            continue
        out.append(lines[0].replace(",", "."))
        out += lines[1:]
        out.append("")
    return "\n".join(out)


def contact(video: Path, dest: Path, rows: list, cols: int = 4) -> Path:
    """A frame from the middle of every scene, labelled with its time and picture — to look at it at a glance."""
    from PIL import Image, ImageDraw
    tmp = dest.parent / "_contact"
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True, exist_ok=True)
    tiles = []
    for i, r in enumerate(rows):
        t = (r["start"] + r["end"]) / 2
        p = tmp / f"{i:02d}.jpg"
        try:
            _ffmpeg(["-ss", f"{t:.2f}", "-i", str(video), "-frames:v", "1", "-vf", "scale=480:270", str(p)])
            tiles.append((p, f"{int(t // 60)}:{t % 60:04.1f}  {r['show']}"))
        except RuntimeError:
            continue
    rows_n = (len(tiles) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * 480, rows_n * 300), "#111")
    dr = ImageDraw.Draw(sheet)
    for k, (p, label) in enumerate(tiles):
        x, y = (k % cols) * 480, (k // cols) * 300
        sheet.paste(Image.open(p).convert("RGB"), (x, y))
        dr.text((x + 8, y + 276), label, fill="#ddd")
    sheet.save(dest, "JPEG", quality=86)
    shutil.rmtree(tmp, ignore_errors=True)
    return dest


def make(slug: str, force: bool = False, site: bool = True) -> Path:
    """The whole sales video, then the landing page again so it shows it (only when the option is on)."""
    o = O.load(slug)
    O.set_language(o.get("language") or "")
    if force:
        for name in ("script.json", "voice.json"):
            (vdir(slug) / name).unlink(missing_ok=True)
    script(slug, force=force)
    out = render(slug, force=force)
    if site and is_on(O.load(slug)):
        import offer_site
        offer_site.site(slug)
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description="The sales video (VSL) at the top of an offer's landing page.")
    ap.add_argument("cmd", choices=["make", "script", "on", "off", "status"])
    ap.add_argument("slug")
    ap.add_argument("--force", action="store_true", help="write the script again (and record and draw it again)")
    ap.add_argument("--no-site", action="store_true", help="do not rebuild the landing page afterwards")
    a = ap.parse_args(argv)
    if a.cmd == "on" or a.cmd == "off":
        set_on(a.slug, a.cmd == "on")
        log(f"sales video {'ON' if a.cmd == 'on' else 'OFF'} for {a.slug}"
            + (" — not made yet: python offer_vsl.py make " + a.slug if a.cmd == "on" and not video_files(a.slug) else ""))
        if video_files(a.slug):
            import offer_site
            offer_site.site(a.slug)
        return
    if a.cmd == "status":
        print(json.dumps(status(a.slug), indent=2, ensure_ascii=False))
        return
    if a.cmd == "script":
        O.set_language(O.load(a.slug).get("language") or "")
        got = script(a.slug, force=a.force)
        for s in got["scenes"]:
            print(f"[{s['show']}{(' ' + str(s['n'])) if s.get('n') else ''}] {s['say']}")
        return
    make(a.slug, force=a.force, site=not a.no_site)


if __name__ == "__main__":
    main()
