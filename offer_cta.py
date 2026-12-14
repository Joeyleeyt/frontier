"""offer_cta.py — the host's book inside every video of a channel that sells one (`look.offer` on the style).

Attach a book with `python offer.py attach <offer> --style <channel>`; from then on each video of that channel:

  1. the SCRIPT mentions the book once, halfway, tied to the point being made — "that's lesson 41 in my book" —
     with the real lesson list in front of the writer, then "the code's on the screen", and one closing line;
  2. the VIDEO shows, on the words, four overlays (offer/cta.js):
       hold  the host holding the book in a taped photo, the lesson number burned into a plank
       pile  the lesson pages landing on the table while a counter runs up to the whole book
       card  the product card over his shoulder — cover, what it is, price, QR code, "scan or type domain/007"
       end   the card again for the closing line
  3. the DESCRIPTION starts with the book, the price and the video's own short link (domain/007).

The short link's number is the video's: Stripe stores it on every payment, so the creator sees which video sold.
Nothing here runs unless the style has `look.offer.slug` AND the offer has a domain — a video must never send
viewers to a page that does not exist yet.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

HERE = Path(__file__).resolve().parent
FPS = 30


def _log(msg: str) -> None:
    print(msg, flush=True)


def _style(name: str) -> dict:
    try:
        import styles
        st = (styles.STYLES or {}).get(name)
        if st:
            return st
    except Exception:                                       # noqa: BLE001
        pass
    f = HERE / "styles" / f"{name}.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    except ValueError:
        return {}


DEFAULTS = {"mention": True, "cta": True, "end_line": True, "fire": True, "plugs": 1}
WINDOWS = {1: [(0.35, 0.55)], 2: [(0.25, 0.40), (0.60, 0.75)]}     # where each plug may land, share of the video


def settings(style: str, slug: str = "", plugs: int = 0) -> dict:
    """How this video sells a product: the style's look.offer, overridden by the product picked for THIS video
    (the app's "Your product" step, make_video.set_offer). {} when the video sells nothing."""
    st = _style(style or "")
    v = ((st.get("look") or {}).get("offer")) if isinstance(st, dict) else None
    if not isinstance(v, dict) and isinstance(st, dict) and st.get("variant_of"):
        v = ((_style(st["variant_of"]).get("look") or {}).get("offer"))
    cfg = {**DEFAULTS, **(v if isinstance(v, dict) else {})}
    if slug:
        cfg["slug"] = slug
    if plugs:
        cfg["plugs"] = max(1, min(2, int(plugs)))
    return cfg if str(cfg.get("slug") or "").strip() else {}


def offer_for(style: str, slug: str = "", plugs: int = 0):
    """(offer dict, settings) when the product is ready to be sold in a video, else (None, why)."""
    cfg = settings(style, slug, plugs)
    if not cfg:
        return None, "no product picked"
    import offer as O
    try:
        o = O.load(cfg["slug"])
    except SystemExit:
        return None, f"the product '{cfg['slug']}' does not exist"
    if not O.site_domain(o):
        return None, f"product '{cfg['slug']}' has no domain yet (python offer.py set {cfg['slug']} site.domain=...)"
    if not O.lessons(cfg["slug"]):
        return None, f"product '{cfg['slug']}' has nothing written yet"
    return o, cfg


def unit(o: dict) -> tuple:
    """What one numbered piece of this product is called: ("lesson", "lessons"), ("recipe", "recipes")..."""
    p = o.get("product") or {}
    one = re.sub(r"[^a-z ]", "", str(p.get("unit") or "lesson").lower()).strip() or "lesson"
    many = re.sub(r"[^a-z ]", "", str(p.get("units") or "").lower()).strip() or (one + "s")
    return one, many


def plug_style(o: dict, cfg: dict) -> str:
    """"numbered" (James: "that's lesson 41", the code on screen) or "page" (Bertha: an early mention with the address
    said aloud, then "my book says…" / "page 259 of my book" through the video)."""
    import offer as O
    st = str(cfg.get("style") or o.get("plug") or O.kind_of(o)["plug"])
    return "page" if st == "page" else "numbered"


def pages_of(o: dict) -> dict:
    """{piece number: page} from the built PDF (offer_render.page_map)."""
    out = {}
    for k, v in (o.get("page_of") or {}).items():
        try:
            out[int(k)] = int(v["page"] if isinstance(v, dict) else v)
        except (TypeError, ValueError, KeyError):
            continue
    return out


def spoken_domain(d: str) -> str:
    """'berthascookbook.com' -> 'berthascookbook dot com': how the host says it, so the voice gets it right."""
    return re.sub(r"\.", " dot ", d or "").strip()


def _page_block(o: dict, cfg: dict, stage: str) -> str:
    import offer as O
    p = o.get("product") or {}
    per = o.get("persona") or {}
    one, many = unit(o)
    pg = pages_of(o)
    total = sum(1 for _ in O.plan_lessons(o))
    npages = next((v for k, v in (o.get("pages") or {}).items() if "Cheat Sheet" not in k), 0)
    what = p.get("format") or "book"
    lst = "; ".join(f"{les['title']} — page {pg[int(les['n'])]}" if int(les["n"]) in pg else
                    f"{les['title']} ({one} {les['n']})" for _, _, les in O.plan_lessons(o))
    dom = O.site_domain(o)
    place, back = (("this kitchen", "Back to the stove.") if one == "recipe" else ("the channel", "Back to it."))
    if stage == "outline":
        return (f"\n\nTHE HOST'S {what.upper()}: \"{p.get('title')}\" — {total} {many}"
                + (f", {npages} pages" if npages else "") + ". Plan a short mention right after the host introduces "
                f"themselves (8–20% in), and 2–4 places where a step or a dish of this video is in the {what}, so the "
                f"script can quote it or give its page. Its {many}: {lst}\n")
    return "\n".join([
        f"\n\nTHE HOST'S {what.upper()} — the way this channel talks about it",
        f"{per.get('name') or 'The host'} sells \"{p.get('title')}\": every {one} from {place} written down — "
        f"{total} {many}" + (f", {npages} pages" if npages else "") + f". Its {many}, with the page each starts on:\n{lst}\n",
        f"- EARLY, between 8% and 20% of the way through, right after the host says who they are — a quick aside "
        f"(\"Quick, while I have you\"): why the {what} exists ({p.get('quote_by') or 'the promise behind it'}), what "
        f"it is (every {one} and every measure, one {what}" + (f", {npages} pages" if npages else "") + "), the "
        f"address said aloud exactly as \"{spoken_domain(dom)}\", that the link is below, then straight back "
        f"(\"{back}\"). Under 50 words.",
        f"- THROUGH THE VIDEO, 2 to 4 times, where a step or a rule is in the {what}: \"My {what} says …\" followed by "
        f"the real rule, in the host's words, or \"<{one} name>, page <number> of my {what}\" when the video touches "
        f"a {one} that is in it. Only real pages from the list, said the way the script says numbers.",
        f"- If the dish this video makes is NOT in the {what}, say so once, plainly — honesty is why viewers trust it.",
        f"- One short line before the goodbye: the {what} is the first link in the description.",
        "- Nowhere else. Never the price, never a hard sell.\n"])


# ── 1. the script ────────────────────────────────────────────────────────────────
def script_block(style: str, stage: str = "script", slug: str = "", plugs: int = 0) -> str:
    """Appended to the outline and the script prompts of a video that sells a product."""
    o, cfg = offer_for(style, slug, plugs)
    if not o or not cfg.get("mention", True):
        return ""
    if plug_style(o, cfg) == "page":
        return _page_block(o, cfg, stage)
    import offer as O
    p = o.get("product") or {}
    per = o.get("persona") or {}
    one, many = unit(o)
    total = sum(1 for _ in O.plan_lessons(o))
    n_plugs = int(cfg.get("plugs") or 1)
    wins = cfg.get("windows") or WINDOWS.get(n_plugs) or WINDOWS[1]
    if n_plugs == 1 and cfg.get("at"):
        wins = [tuple(cfg["at"][:2])]
    pct = lambda w: f"{int(w[0] * 100)}% and {int(w[1] * 100)}%"
    toc = "; ".join(f"{les['n']}. {les['title']}" for _, _, les in O.plan_lessons(o))
    short = p.get("short") or f"my {p.get('format') or 'book'}"
    what = p.get("format") or "book"
    if stage == "outline":
        where = " and ".join(f"one between {pct(w)}" for w in wins)
        return (f"\n\nTHE HOST'S {what.upper()}: they sell \"{p.get('title')}\" ({total} {many}). Mark {len(wins)} "
                f"place(s) in the plan — {where} of the running time — where the point being made is exactly one of "
                f"its {many}; the script will mention it there. Its {many}: {toc}\n")
    lines = [
        f"\n\nTHE HOST'S {what.upper()} — mention it {('once' if n_plugs == 1 else 'twice')}, the way this channel always does",
        f"{per.get('name') or 'The host'} sells \"{p.get('title')}\": {total} {many}"
        + (", each with a drawing" if p.get("illustrated", True) else "") + f". They call it \"{short}\". "
        f"Its {many}, by number:\n{toc}\n",
        f"- MENTION 1, between {pct(wins[0])} of the way through, right after a point one of those {many} covers — in "
        f"their own voice, under 45 words, not slowing down: (1) that this is {one} <number> in the {what}, the "
        f"{one} that truly matches, its real number from the list, said the way the script says numbers; (2) that "
        f"people ask the same questions under every video, so it's all in one place — {total} {many}"
        + (" and a drawing for every one" if p.get("illustrated", True) else "") + "; (3) the exact words "
        "\"the code's on the screen\"; then straight back (\"Anyway.\" / \"Where was I.\").",
    ]
    if n_plugs >= 2:
        lines.append(f"- MENTION 2, between {pct(wins[1])} of the way through, SHORT (under 20 words): a different "
                     f"{one} that matches the point being made (\"that's {one} <number> in my {what}\") and the exact "
                     f"words \"the code's on the screen\" again.")
    lines.append(f"- Then ONE short sentence in the last lines, before the subscribe line: the {what} is the first "
                 f"link in the description.")
    lines.append(f"- Nowhere else. Never the price, never a hard sell, never a {one} that is not in the list.\n")
    return "\n".join(lines)


# ── 2. where the mention landed ─────────────────────────────────────────────────
_NUMW = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen "
                                     "fourteen fifteen sixteen seventeen eighteen nineteen".split())}
_TENS = {w: 10 * i for i, w in enumerate("_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()) if w != "_"}


def _num(tokens: list) -> int:
    """'41' / 'forty-one' / 'forty one' / 'a hundred and two' -> int, or 0. The number has to START the tokens:
    in "60 lessons in one place" the word after "lessons" is "in", and reading on to "one" made it lesson 1."""
    s = " ".join(tokens).lower().replace("-", " ")
    m = re.match(r"^\s*(\d{1,3})\b", s)
    if m:
        return int(m.group(1))
    first = (re.findall(r"[a-z]+", s) or [""])[0]
    if first not in _NUMW and first not in _TENS and first != "a":
        return 0
    total, cur, seen = 0, 0, False
    ws = re.findall(r"[a-z]+", s)
    for k, w in enumerate(ws):
        if w == "a" and not seen and k + 1 < len(ws) and ws[k + 1] == "hundred":
            cur, seen = 1, True
            continue
        if w in _NUMW:
            cur += _NUMW[w]
            seen = True
        elif w in _TENS:
            cur += _TENS[w]
            seen = True
        elif w == "hundred" and seen:
            cur *= 100
        elif w == "and" and seen:
            continue
        else:
            if seen:
                break
    total += cur
    return total if seen else 0


def _words(job: Path) -> list:
    for name in ("words_heard.json", "words.json"):
        try:
            w = json.loads((job / name).read_text(encoding="utf-8"))
            rows = [(str(x[0]), float(x[1]), float(x[2])) for x in w if isinstance(x, (list, tuple)) and len(x) >= 3]
            if rows:
                return rows
        except (OSError, ValueError, TypeError):
            continue
    return []


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9']", "", w.lower().replace("’", "'"))


def _find(words: list, phrase: str, start: int = 0) -> int:
    want = [_norm(x) for x in phrase.split()]
    for i in range(start, len(words) - len(want) + 1):
        if all(_norm(words[i + k][0]) == want[k] for k in range(len(want))):
            return i
    return -1


def _sentence_start(words: list, i: int) -> int:
    j = i
    while j > 0 and not re.search(r"[.!?]$", words[j - 1][0].strip()) and i - j < 40:
        j -= 1
    return j


def beats_page(job: Path, o: dict, cfg: dict) -> dict:
    """Bertha's way: {"total", "early": t (the address said aloud), "tags": [{"t", "page", "n", "title"}], "end"}."""
    import offer as O
    words = _words(job)
    total = words[-1][2] if words else 0.0
    out = {"total": total, "tags": []}
    if not words:
        return out
    by_n = {int(les["n"]): les for _, _, les in O.plan_lessons(o)}
    pg = pages_of(o)
    by_page = sorted((p, n) for n, p in pg.items())
    early_end = int(len(words) * 0.35)
    for i, w in enumerate(words[:early_end]):              # the address: "….com", "dot com", or "link(s) below"
        t = _norm(w[0])
        if t.endswith("com") and ("." in w[0] or (i and _norm(words[i - 1][0]) == "dot")):
            out["early"] = round(words[_sentence_start(words, i)][1], 2)
            break
    if "early" not in out:
        for i in range(early_end):
            if _norm(words[i][0]) in ("link", "links") and any(_norm(x[0]) in ("below", "description")
                                                              for x in words[i + 1:i + 4]):
                out["early"] = round(words[_sentence_start(words, i)][1], 2)
                break
    last = -1e9
    for i, w in enumerate(words):                          # "page 259", "page two fifty nine"
        if _norm(w[0]) == "page" and i + 1 < len(words):
            p = _num([x[0] for x in words[i + 1:i + 5]])
            if not p or not by_page:
                continue
            n = next((n for q, n in reversed(by_page) if q <= p and p - q <= 4), None)
            t = words[i][1]
            if n and t - last >= 6.0 and len(out["tags"]) < 5:
                out["tags"].append({"t": round(t - 0.2, 2), "page": p, "n": n, "title": by_n[n]["title"]})
                last = t
    for i in range(len(words) - 2):                        # "my book says": the book itself, when no page is said
        if _norm(words[i][0]) == "my" and _norm(words[i + 1][0]) in ("book", "cookbook") and \
                _norm(words[i + 2][0]) in ("says", "said"):
            t = words[i][1]
            if all(abs(t - g["t"]) >= 6.0 for g in out["tags"]) and len(out["tags"]) < 5:
                out["tags"].append({"t": round(t - 0.2, 2), "page": 0, "n": 0, "title": ""})
    out["tags"].sort(key=lambda g: g["t"])
    for ph in ("in the description", "first link", "description"):
        k = _find(words, ph, int(len(words) * 0.75))
        if k >= 0:
            out["end"] = round(words[_sentence_start(words, k)][1], 2)
            break
    return out


def beats(job: Path, o: dict, cfg: dict) -> dict:
    """Times of the overlays, from what the voice actually said (whisper's words):
    {"total", "plugs": [{"hold", "n", "title", "pile", "card"}...], "end"}. The first plug gets the whole sequence,
    a second one the photograph and the card only."""
    import offer as O
    words = _words(job)
    total = words[-1][2] if words else 0.0
    out = {"total": total, "plugs": []}
    if not words:
        return out
    by_n = {int(les["n"]): les for _, _, les in O.plan_lessons(o)}
    one, _many = unit(o)
    want = max(1, min(2, int(cfg.get("plugs") or 1)))
    # every "the code's on the screen" — whisper may write code's / code is / codes, with or without "the"
    codes = [i for i, w in enumerate(words)
             if _norm(w[0]).startswith("code") and any(_norm(x[0]) == "screen" for x in words[i + 1:i + 5])]
    prev_end = 0
    for k, code in enumerate(codes[:want]):
        plug = {"card": round(words[code][1] - 0.2, 2)}
        # the FIRST "<unit> <n>" after the previous plug and before this code line, singular only
        for i in range(prev_end, code):
            if _norm(words[i][0]) == one and i + 1 < len(words) and code - i < 90:
                n = _num([x[0] for x in words[i + 1:i + 5]])
                if n in by_n:
                    plug.update(hold=round(words[_sentence_start(words, i)][1] - 0.1, 2), n=n,
                                title=by_n[n]["title"])
                    break
        if k == 0:
            start = max(prev_end, code - 90)
            for ph in ("same questions", "same forty", "in one place", "a drawing for", "drawing for every"):
                f = _find(words, ph, start)
                if 0 <= f < code:
                    t = words[_sentence_start(words, f)][1]
                    if "hold" in plug and t < plug["hold"] + 2.6:   # never on top of the photograph's first seconds
                        t = min(words[f][1], plug["hold"] + 2.6)
                    plug["pile"] = round(t, 2)
                    break
        out["plugs"].append(plug)
        prev_end = code + 1
    # no code line at all, but a unit mention in the window: the card goes in on it
    if not out["plugs"]:
        for i, w in enumerate(words):
            if _norm(w[0]) == one and _num([x[0] for x in words[i + 1:i + 5]]) in by_n:
                n = _num([x[0] for x in words[i + 1:i + 5]])
                out["plugs"].append({"hold": round(words[_sentence_start(words, i)][1] - 0.1, 2), "n": n,
                                     "title": by_n[n]["title"], "card": round(words[i][1] + 6.0, 2)})
                break
    # the closing line: "first link in the description" near the end
    for ph in ("in the description", "first link", "description"):
        k = _find(words, ph, int(len(words) * 0.75))
        if k >= 0:
            out["end"] = round(words[_sentence_start(words, k)][1], 2)
            break
    return out


# ── 3. the overlays ──────────────────────────────────────────────────────────────
def _page(scene: dict, o: dict) -> str:
    import offer_render as R
    t = R.theme(o)
    scene = dict(scene, palette=t)
    js = (HERE / "offer" / "cta.js").read_text(encoding="utf-8")
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{R.font_css()}</style></head><body>"
            f"<script>window.S={json.dumps(scene)};</script><script>{js}</script></body></html>")


def _render(scene: dict, o: dict, out_dir: Path, fps: int = FPS) -> Path:
    """Every frame of one overlay as a transparent PNG (out_dir/%04d.png)."""
    import offer_render as R
    if out_dir.exists():
        shutil.rmtree(out_dir, ignore_errors=True)   # exFAT drives keep ._ twins that vanish mid-delete
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("[0-9]*.png"):
        old.unlink()
    n = int(round(scene["dur"] * fps))
    with R.Browser() as br:
        pg = br.open(_page(scene, o), out_dir.parent / f"{out_dir.name}.html", 1920, 1080)
        try:
            pg.wait_for_function("window.__ready === true", timeout=20000)
        except Exception:                                   # noqa: BLE001
            pass
        for i in range(n):
            pg.evaluate(f"window.renderFrame({i / fps:.4f})")
            # hold and pile fill the frame (paper, a table) — captions underneath must not show through them;
            # the card sits over the presenter, so only its own pixels are drawn
            pg.screenshot(path=str(out_dir / f"{i:04d}.png"), omit_background=scene["scene"] in ("card", "end", "tag"))
        pg.close()
    return out_dir


def _price(o: dict) -> str:
    import offer as O
    pr = o.get("pricing") or {}
    vols = o.get("volumes") or []
    if pr.get("bundle") and len(vols) > 1:
        return f"{O.money(pr['bundle'], pr.get('currency', 'usd'))} both · {O.money(pr['single'], pr.get('currency', 'usd'))} each"
    return O.money(pr.get("single", 3800), pr.get("currency", "usd"))


def scenes_page(job: Path, o: dict, cfg: dict, link: dict, b: dict) -> list:
    """Bertha's way on screen: the product card with the QR code while the address is said, a page tag on every
    "page 259" / "my book says", the card again for the closing line."""
    import offer as O
    import offer_render as R
    f = O.folder(cfg["slug"])
    p = o.get("product") or {}
    one, many = unit(o)
    total = sum(1 for _ in O.plan_lessons(o))
    pages = (o.get("pages") or {})
    npages = next((v for k, v in pages.items() if "Cheat Sheet" not in k), 0)
    cover = f / "build" / "covers" / "volume-1.png"
    adj = "illustrated " if p.get("illustrated", True) else ""
    what = f"{total} {adj}{many}" + (f"<br>{npages} pages · PDF" if npages else "<br>PDF — phone, tablet or print")
    card = {"scene": "card", "dur": float(cfg.get("card_s", 7.0)), "cover": cover.as_uri(),
            "title": R.esc(R.title_case(p.get("title", ""))), "what": what, "price": _price(o),
            "qr": R.qr_svg(link["url"]), "short": R.esc(link["short"]), "fire": bool(cfg.get("fire", True))}
    out = []
    if "early" in b:
        out.append((card, b["early"]))
    fmt = (p.get("format") or "book").upper()
    for g in b.get("tags") or []:
        art = f / "build" / "cards" / f"{int(g['n']):03d}.png" if g.get("n") else cover
        out.append(({"scene": "tag", "dur": 3.8, "img": (art if art.exists() else cover).as_uri(),
                     "tall": not g.get("n"), "kicker": f"From my {p.get('format') or 'book'}",
                     "big": f"Page {g['page']}" if g.get("page") else f"My {p.get('format') or 'book'} says",
                     "title": R.esc(g.get("title") or R.title_case(p.get("title", "")))}, g["t"]))
    if "end" in b and cfg.get("end_line", True):
        dur = min(5.0, b.get("total", b["end"] + 5.0) + 0.3 - b["end"])
        if dur >= 2.5:
            out.append((dict(card, scene="end", dur=round(dur, 2), fire=False), b["end"]))
    return out


def scenes(job: Path, o: dict, cfg: dict, link: dict, b: dict) -> list:
    """[(scene dict, start seconds)] for this video."""
    import offer as O
    import offer_render as R
    slug = cfg["slug"]
    f = O.folder(slug)
    one, many = unit(o)
    total = sum(1 for _ in O.plan_lessons(o))
    p = o.get("product") or {}
    pages = (o.get("pages") or {})
    npages = next((v for k, v in pages.items() if "Cheat Sheet" not in k), 0)
    cover = f / "build" / "covers" / "volume-1.png"
    adj = "illustrated " if p.get("illustrated", True) else ""
    what = f"{total} {adj}{many}" + (f"<br>{npages} pages · PDF" if npages else "<br>PDF — phone, tablet or print")
    card = {"scene": "card", "dur": float(cfg.get("card_s", 7.0)), "cover": cover.as_uri(),
            "title": R.esc(R.title_case(p.get("title", ""))), "what": what, "price": _price(o),
            "qr": R.qr_svg(link["url"]), "short": R.esc(link["short"]), "fire": bool(cfg.get("fire", True))}
    hold_img = f / "art" / "holding.png"
    photo = hold_img if hold_img.exists() else cover
    out = []
    for k, plug in enumerate(b.get("plugs") or []):
        if "hold" in plug:
            nxt = plug.get("pile") or plug.get("card") or plug["hold"] + 3.6
            dur = max(2.6, min(4.2, nxt - plug["hold"]))
            out.append(({"scene": "hold", "dur": dur, "photo": photo.as_uri(), "tall": photo == cover,
                         "label": cfg.get("label") or f"In my {p.get('format') or 'book'}",
                         "plank": f"{one.title()} {plug['n']}", "plank_at": min(1.15, dur * 0.4)}, plug["hold"]))
        if k == 0 and "pile" in plug:
            dur = max(3.5, min(9.0, (plug.get("card") or plug["pile"] + 6) - plug["pile"]))
            cards = sorted((f / "build" / "cards").glob("[0-9][0-9][0-9].png"))
            step = max(1, len(cards) // 12)
            sheets = [c.as_uri() for c in cards[::step][:12]]
            if sheets:
                out.append(({"scene": "pile", "dur": dur, "sheets": sheets, "total": total, "unit": many.title()},
                            plug["pile"]))
        if "card" in plug:
            out.append((card, plug["card"]))
    if "end" in b and cfg.get("end_line", True):
        dur = min(5.0, b.get("total", b["end"] + 5.0) + 0.3 - b["end"])   # the last line is near the very end
        if dur >= 2.5:
            out.append((dict(card, scene="end", dur=round(dur, 2), fire=False), b["end"]))
    return out


def _dur(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def burn(final: Path, parts: list, dest: Path) -> Path:
    """Lay the rendered overlays (dir, start, dur) on the finished video. The audio is copied untouched."""
    cmd = ["ffmpeg", "-v", "error", "-y", "-i", str(final)]
    for d, _, _ in parts:
        cmd += ["-framerate", str(FPS), "-i", str(d / "%04d.png")]
    fc, last = [], "0:v"
    for i, (d, t0, dur) in enumerate(parts, 1):
        fc.append(f"[{i}:v]format=rgba,setpts=PTS-STARTPTS+{t0:.3f}/TB[o{i}]")
        fc.append(f"[{last}][o{i}]overlay=0:0:eof_action=pass:format=auto:"
                  f"enable='between(t,{t0:.3f},{t0 + dur:.3f})'[v{i}]")
        last = f"v{i}"
    fc.append(f"[{last}]format=yuv420p[vout]")
    cmd += ["-filter_complex", ";".join(fc), "-map", "[vout]", "-map", "0:a?", "-c:v", "libx264", "-preset", "medium",
            "-crf", "18", "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "copy", "-movflags", "+faststart", str(dest)]
    subprocess.run(cmd, check=True)
    a, b = _dur(final), _dur(dest)
    if abs(a - b) > 0.5:                                    # ffmpeg exits 0 on a truncated file: the length is the proof
        raise RuntimeError(f"the book overlay came out {b:.1f}s, expected {a:.1f}s")
    return dest


def apply(final: Path, job: Path, style: str, title: str, force: bool = False, slug: str = "",
          plugs: int = 0) -> Path:
    """Put the product into a finished video (after the presenter). Forgiving: any failure returns the film as it was."""
    final, job = Path(final), Path(job)
    o, cfg = offer_for(style, slug, plugs)
    if not o:
        if cfg and cfg != "no product picked":
            _log(f"  book: not in this video — {cfg}")
        return final
    if not cfg.get("cta", True):
        return final
    import offer as O
    done_f = job / "offer_applied.json"
    nobook = job / "video_nobook.mp4"                     # the film as it was before the book went in
    src = final
    try:
        st = final.stat()
        prev = json.loads(done_f.read_text(encoding="utf-8"))
        if prev.get("stamp") == [st.st_size, int(st.st_mtime)]:
            if not force:
                _log("book: already in this video")
                return final
            if nobook.exists():
                src = nobook                               # lay it in again on the clean film, never twice
            else:
                _log("  book: already in this video and its clean copy is gone — render the video again to redo it")
                return final
    except (OSError, ValueError):
        pass
    try:
        link = O.video_link(cfg["slug"], title)
        if plug_style(o, cfg) == "page":
            b = beats_page(job, o, cfg)
            if "early" not in b and not b.get("tags"):
                _log("  book: the voice never said the address or a page — the card goes in at 15% instead")
                b["early"] = round((b.get("total") or _dur(final)) * 0.15, 2)
            plan = scenes_page(job, o, cfg, link, b)
        else:
            b = beats(job, o, cfg)
            plan = None
        if plan is None and not b.get("plugs"):
            share = float((cfg.get("at") or WINDOWS[1][0])[0])
            _log("  book: the voice never said the mention (no \"the code's on the screen\") — the card goes in at "
                 f"{int(100 * share)}% instead")
            b["plugs"] = [{"card": round((b.get("total") or _dur(final)) * share, 2)}]
        if plan is None:
            plan = scenes(job, o, cfg, link, b)
        work = job / "offer_cta"
        parts = []
        for k, (sc, t0) in enumerate(plan):
            d = _render(sc, o, work / f"{k}_{sc['scene']}")
            parts.append((d, float(t0), float(sc["dur"])))
            _log(f"  book: {sc['scene']} at {t0:.1f}s for {sc['dur']:.1f}s")
        tmp = final.with_name(f"{final.stem}_book_tmp{final.suffix}")
        burn(src, parts, tmp)
        if src == final:
            shutil.copyfile(final, nobook)
        # the presenter pass recognises its own output by size + mtime: keep its stamp true, or a re-run would
        # take this file for a fresh plain cut and lay the presenter over it a second time
        av = job / "avatar_applied.json"
        av_ok = False
        try:
            a = json.loads(av.read_text(encoding="utf-8"))
            av_ok = a.get("stamp") == [final.stat().st_size, int(final.stat().st_mtime)]
        except (OSError, ValueError):
            a = None
        os.replace(tmp, final)
        st = final.stat()
        if av_ok and a is not None:
            a["stamp"] = [st.st_size, int(st.st_mtime)]
            av.write_text(json.dumps(a, indent=2), encoding="utf-8")
        done_f.write_text(json.dumps({"stamp": [st.st_size, int(st.st_mtime)], "link": link, "beats": b}, indent=2),
                          encoding="utf-8")
        shutil.rmtree(work, ignore_errors=True)
        if "plugs" in b:
            said = ", ".join(f"{unit(o)[0]} {pl['n']}" for pl in b["plugs"] if pl.get("n")) or "no number"
            _log(f"book: in the video — {len(b['plugs'])} mention(s) ({said}), card + QR for {link['short']}")
        else:
            said = ", ".join(f"page {g['page']}" if g.get("page") else "my book says" for g in b.get("tags") or [])
            _log(f"book: in the video — card on the address, {len(b.get('tags') or [])} page tag(s) ({said or '-'}), "
                 f"QR for {link['short']}")
    except Exception as e:                                  # noqa: BLE001 - the book never costs the video
        _log(f"  ⚠ book overlay skipped — {str(e)[:200]}")
    return final


# ── 4. the description ───────────────────────────────────────────────────────────
def description_line(style: str, title: str, slug: str = "") -> str:
    """The first line of the description, or "" when this video sells nothing (yet)."""
    o, cfg = offer_for(style, slug)
    if not o:
        return ""
    import offer as O
    try:
        return O.video_link(cfg["slug"], title)["line"]
    except Exception:                                       # noqa: BLE001
        return ""


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="Put the attached book into a finished video (normally automatic).")
    ap.add_argument("video")
    ap.add_argument("--job", required=True, help="the video's working folder (has words_heard.json)")
    ap.add_argument("--style", required=True)
    ap.add_argument("--title", required=True)
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--product", default="", help="the product to sell (offers/<name>), else the style's own")
    ap.add_argument("--plugs", type=int, default=0, help="1 or 2 mentions")
    a = ap.parse_args()
    apply(Path(a.video), Path(a.job), a.style, a.title, force=a.force, slug=a.product, plugs=a.plugs)
