"""kitcheck.py — a copied kit's planned cards held against the narration before they are drawn (kit.json "checks").

AGELESS, 2026-12-15 (the Linda Evans script): the director plans a long video in stretches and cannot see the others, so
the hook's preview showed "Avocado" (not one of the five foods) and left the eggs out, two year cards carried years nobody
says, a study's finding stood in quotation marks as the university's own words while the star's real quotes got no card,
and the closing recap came three times. Each rule is opt-in, by the name the kit gives the type:

  "quote":   quote_card — only words that stand in quotation marks in the script; every real quotation without a card
             gets one (Claude says once who speaks them)
  "year":    timeline_bar — only a year the narrator says within `NEAR` s
  "span":    span_timeline — both its years are said within a minute and a half (GUNMETAL's G36 film got "to 2026")
  "limit":   {type: most per film} — the surplus goes, those that show two things and those spread over the film stay
  "preview": numbered_tile_carousel — the first one, in the opening, lists the script's own first numbered run of
             chapters; a later one keeps only the items the narrator names there, and needs three
  "recap":   red_number_tiles — once, in the last two minutes
  "steps":   pill_list — three items or more; two become the plain list
  "figure":  spec_callout — a side whose value has no figure in it goes; with neither side left the card goes
  "swap":    {type: {"to": type with the same fields, "keep": n}} — the surplus of one look drawn as the other
  "mark":    the same for a typed line that becomes a highlighted one: Claude says once which words are marked
  "line":    keyword_caption — never the title of the chapter card it would stand beside

The preview, the step lists and the recap are what the viewer came for: once planned they are kept in
motion/kept_cards.json, and a re-plan (short footage draws the director a second time) that forgot one gets it back.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

NEAR = 16.0
_SMALL = {"the", "and", "with", "your", "for", "from", "into", "that", "this", "some", "her", "his", "its", "wild", "fresh"}
_N1 = re.compile(r"^(?:rule|step|tip|(?:[A-Za-z]+\s+)?number)\s+([A-Za-z]+|\d+)\s*[:.,\-–—]?\s*(.*)$", re.I)
_QUOTE = re.compile(r"[“\"]([^“”\"]{8,400})[”\"]")


def _n(w) -> str:
    return re.sub(r"[^a-z0-9]", "", str(w).lower().replace("’", "'"))


def _words(s) -> list:
    return [x for x in (_n(w) for w in re.split(r"[\s\-–—/]+", str(s))) if x]


def _same(a: str, b: str) -> bool:
    return a == b or (min(len(a), len(b)) >= 4 and (a.startswith(b[:-1]) or b.startswith(a[:-1])))


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def find_phrase(heard: list, words: list, near: float, window: float):
    """The second a phrase starts: the place near `near` where most of its first ten words come in order (a number the
    script spells and the voice log writes in digits costs one word, not the phrase)."""
    want = words[:10]
    best, score = None, 0.0
    for i, (w, t) in enumerate(heard):
        if abs(t - near) > window or not any(_same(w, x) for x in want[:4]):
            continue
        j, got = i, 0
        for x in want:
            k = next((k for k in range(j, min(j + 4, len(heard))) if _same(heard[k][0], x)), None)
            if k is not None:
                got, j = got + 1, k + 1
        if got > score:
            best, score = t, got
    return best if best is not None and score >= max(2, 0.6 * len(want)) else None


def first_run(chapters: list) -> list:
    """The names of the script's first numbered run ("Number one: Bone Broth — …" … "Number five: …")."""
    out = []
    for c in chapters:
        m = _N1.match(str(c.get("title") or ""))
        if not m:
            continue
        if out and re.match(r"^(one|1)$", m.group(1), re.I):
            break
        out.append(re.split(r"\s+[–—|]\s+|\s+-\s+", m.group(2))[0].strip(" .:"))
    return [x for x in out if x]


def _who(engine, job: Path, title: str, rows: list, log) -> dict:
    """{quote: {who, person, query}} for the quotations of the script — asked once, kept in motion/quotes.json."""
    f = job / "motion" / "quotes.json"
    known = _read(f, {})
    ask = [r for r in rows if r["quote"] not in known]
    if ask:
        prompt = (f'These quotations stand in the narration of the video "{title}". For each one: WHO said or wrote these '
                  "exact words, as the narration itself says it. Use only what the passage tells you.\n\n" +
                  "\n\n".join(f'{i + 1}. QUOTE: "{r["quote"]}"\n   PASSAGE: {r["around"]}' for i, r in enumerate(ask)) +
                  '\n\nAnswer with a JSON array only, one object per quotation: {"i": 1, "person": "full name", "who": '
                  '"full name, plus where it was said when the passage names it (max 45 characters)", "query": "an image '
                  'search for a photo of that person from about that time"}. "person" is null when it is no real person\'s '
                  "own words (a title, a nickname, the narrator's joke).")
        try:
            import kits
            with kits._claude_kind(engine, "kits.quotes"):
                got = engine.claude(prompt, engine.SCRIPT_BODY_MODEL, max_tokens=1800)
            for g in json.loads(got[got.index("["):got.rindex("]") + 1]):
                r = ask[int(g["i"]) - 1]
                known[r["quote"]] = {k: g.get(k) for k in ("person", "who", "query")}
            f.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception as e:                                # noqa: BLE001 - the video goes on without the extra cards
            log(f"  kits: the script's quotations were not read — {type(e).__name__}: {str(e)[:100]}")
    return known


MARK_PROMPT = """Lines of a documentary's narration, shown word by word over a dark picture. In each, one or two short phrases (1 to 4 words
each, copied exactly, in the order they stand) are marked with a highlighter: the words that carry the point.
[LINES]
Return JSON only, every line: {"1": ["phrase"], "2": ["phrase", "phrase"]}"""


def _swap(engine, kit: str, rules: dict, items: list, job: Path, log) -> list:
    """kit.json "figure" / "swap" / "mark" (GUNMETAL, the boss 2026-12-17: the planner kept to the looks it knew)."""
    out, t_f = [], str(rules.get("figure") or "")
    for it in items:
        if t_f and it.get("type") == t_f:
            for a, b in (("a_value", "a_label"), ("b_value", "b_label")):
                if not re.search(r"\d{2}|\d\s?(?:[.,]\d|mm|cm|m\b|kg|g\b|%|°|s\b)", str(it.get(a) or "")):
                    it.pop(a, None)
                    it.pop(b, None)
            if not it.get("a_value"):
                it["a_value"], it["a_label"] = it.pop("b_value", ""), it.pop("b_label", "")
            if not it["a_value"]:
                continue
        out.append(it)
    if len(out) < len(items):
        log(f"  kits: {len(items) - len(out)} {t_f} left out — no figure on it")
    for key in ("swap", "mark"):
        for t, r in (rules.get(key) or {}).items():
            mine = [i for i in out if i.get("type") == t]
            keep = int(r.get("keep") or 0)
            stay = {id(mine[round(k * (len(mine) - 1) / max(1, keep - 1))]) for k in range(keep)} if mine and keep else set()
            todo = [i for i in mine if id(i) not in stay]
            if key == "mark" and todo:
                f = job / "motion" / "marks.json"
                known = _read(f, {})
                ask = [i for i in todo if str(i.get("text")) not in known]
                if ask:
                    try:
                        raw = engine.claude(MARK_PROMPT.replace("[LINES]", "\n".join(f"{n}. {i.get('text')}" for n, i in enumerate(ask, 1))),
                                            engine.SCRIPT_BODY_MODEL, max_tokens=1500)
                        got = json.loads(re.search(r"\{.*\}", raw, re.S).group(0))
                        for n, i in enumerate(ask, 1):
                            ph = [str(p) for p in got.get(str(n)) or [] if str(p).lower() in str(i.get("text")).lower()][:2]
                            if ph:
                                known[str(i.get("text"))] = ph
                        f.parent.mkdir(parents=True, exist_ok=True)
                        f.write_text(json.dumps(known, ensure_ascii=False, indent=1), encoding="utf-8")
                    except Exception as e:                    # noqa: BLE001 - they stay typed lines
                        log(f"  kits: no words marked — {type(e).__name__}: {str(e)[:80]}")
                todo = [i for i in todo if str(i.get("text")) in known]
                for i in todo:
                    i["marks"] = known[str(i.get("text"))]
            for i in todo:
                i["type"] = str(r["to"])
            if todo:
                log(f"  kits: {len(todo)} {t} drawn as {r['to']}")
    return out


def check(engine, kit: str, rules: dict, items: list, job: Path, total: float, title: str, quote_s: float, log=print) -> list:
    job = Path(job)
    heard = []
    for h in _read(job / "words_heard.json", []):
        try:
            for w in _words(h[0]):
                heard.append((w, float(h[1])))
        except (TypeError, ValueError, IndexError):
            continue
    try:
        script = (job / "script.txt").read_text(encoding="utf-8")
    except OSError:
        script = ""
    if not heard or not script:
        return items
    chapters = _read(job / "chapters.json", [])
    t_q, t_y, t_p, t_r, t_s, t_l = (str(rules.get(k) or "") for k in ("quote", "year", "preview", "recap", "steps", "line"))
    at_of = lambda it: float(it.get("at_s") or 0)                                            # noqa: E731
    # the script's quotations: text, where it is said, the passage round it
    quotes, seen = [], set()
    for m in _QUOTE.finditer(script) if t_q else ():
        q = re.sub(r"\s+", " ", m.group(1)).strip(" ,")
        key = " ".join(_words(q))
        if len(key.split()) < 3 or key in seen:
            continue
        seen.add(key)
        near = total * len(script[:m.start()].split()) / max(1, len(script.split()))
        quotes.append({"quote": q, "key": key, "at": find_phrase(heard, key.split(), near, 45.0),
                       "around": re.sub(r"\s+", " ", script[max(0, m.start() - 320):m.end() + 60])})
    out, dropped, covered = [], [], set()
    items = sorted((dict(i) for i in items if isinstance(i, dict)), key=at_of)
    t_span = str(rules.get("span") or "")
    items = _swap(engine, kit, rules, items, job, log)
    for t, most in (rules.get("limit") or {}).items():
        mine = [i for i in items if i.get("type") == t]
        stay = []
        while mine and len(stay) < int(most):
            # the one farthest from those that stay; a card of two things before a card of one
            best = max(mine, key=lambda i: (min([abs(at_of(i) - at_of(k)) for k in stay] or [total]) *
                                            (1.5 if len(i.get("items") or []) > 1 else 1.0)))
            stay.append(best)
            mine.remove(best)
        if mine:
            items = [i for i in items if not any(i is m for m in mine)]
            dropped.append(f"{len(mine)} {t} over the {most} a film takes")
    recaps = [i for i in items if i.get("type") == t_r and at_of(i) >= total - 130 and len(i.get("items") or []) >= 2]
    run, shown = first_run(chapters), False
    for it in items:
        t, at = str(it.get("type") or ""), at_of(it)
        why = ""
        if t and t == t_q:
            k = " ".join(_words(it.get("quote")))
            hit = next((q for q in quotes if k and (k in q["key"] or q["key"] in k)), None)
            if hit is None:
                why = "not a quotation in the script"
            else:
                covered.add(hit["key"])
        elif t and t == t_y:
            y = re.search(r"\d{3,4}", str(it.get("year") or ""))
            if not y or not any(w.startswith(y.group(0)) and abs(s - at) <= NEAR for w, s in heard):
                why = f"nobody says {it.get('year')!r} there"
        elif t and t == t_span:
            ys = [re.search(r"\d{4}", str(it.get(k) or "")) for k in ("from", "to")]
            if not all(y and any(w.startswith(y.group(0)) and abs(x - at) <= 90 for w, x in heard) for y in ys):
                why = f"{it.get('from')}-{it.get('to')} is not what is said there"
        elif t and t == t_p:
            if not shown and at < 100 and len(run) >= 3:
                it["items"] = run[:6]
            else:
                near = {w for w, s in heard if at - 6 <= s <= at + 30}
                said = lambda x: all(any(_same(w, h) for h in near) for w in _words(x)                    # noqa: E731
                                     if len(w) > 2 and w not in _SMALL)
                it["items"] = [x for x in (it.get("items") or []) if said(x)][:6]
                if len(it["items"]) < 3:
                    why = "its items are not named there"
            shown = True
        elif t and t == t_r:
            if not recaps or it is not recaps[-1]:
                why = "the recap comes once, at the end"
        elif t and t == t_s:
            if len(it.get("items") or []) < 3:
                it["type"] = "bullet_list"
                it.pop("icons", None)
        elif t and t == t_l:
            for c in chapters:
                if c.get("t") is not None and -2 <= at - float(c["t"]) <= 9:
                    ct, lt = set(_words(c.get("title"))), _words(f"{it.get('keyword') or ''} {it.get('line') or ''}")
                    if lt and sum(w in ct for w in lt) >= 0.7 * len(lt):
                        why = "the chapter card says it"
        if why:
            dropped.append(f"{t} at {at:.0f} s ({why})")
        else:
            out.append(it)
    # every real quotation gets its card; a plain list or a typed line in its way goes
    todo = [q for q in quotes if q["key"] not in covered and q["at"] is not None and 4 < q["at"] < total - quote_s]
    added = 0
    if todo:
        who = _who(engine, job, title, todo, log)
        soft = {t_l, t_y, "bullet_list", "label_chip_split", "blur_fill_band", "wave_line_ground", "paper_grid_collage"}
        for q in todo:
            w = who.get(q["quote"]) or {}
            a, b = q["at"] - 1.0, q["at"] - 1.0 + quote_s
            if not w.get("person") or any(c.get("t") is not None and a < float(c["t"]) + 4 and b > float(c["t"]) for c in chapters):
                continue
            hit = [i for i in out if at_of(i) < b + 0.4 and at_of(i) + float(i.get("dur") or 5.0) > a]
            if any(i.get("type") not in soft for i in hit):
                continue
            text = q["quote"]
            if len(text.split()) > 30:                        # a card holds about 30 words: whole sentences of it
                keep = []
                for s in re.split(r"(?<=[.!?])\s+", text):
                    if keep and len(" ".join(keep + [s]).split()) > 30:
                        break
                    keep.append(s)
                text = " ".join(keep)
            out = [i for i in out if i not in hit]
            # "words" stays out: the card opens a second BEFORE the quotation, at at_s
            out.append({"type": t_q, "quote": text[:1].upper() + text[1:], "who": w.get("who") or w["person"],
                        "subject": w["person"], "query": w.get("query") or w["person"], "at_s": round(a, 2), "words": ""})
            added += 1
    back = _keep(job, out, {t for t in (t_p, t_s, t_r) if t}, t_r,
                 {t_l, t_y, "bullet_list", "label_chip_split", "blur_fill_band", "wave_line_ground", "paper_grid_collage"},
                 f"{len(heard)}:{heard[-1][1]:.1f}", total)
    if back:
        log(f"kits: {kit} — {back} card(s) an earlier plan had and this one forgot are back (steps, preview, recap)")
    if dropped or added:
        log(f"kits: {kit} checked against the narration — {len(dropped)} card(s) left out"
            + (": " + "; ".join(dropped[:8]) if dropped else "") + (f"; {added} real quotation(s) got a card" if added else ""))
    return sorted(out, key=at_of)


def _keep(job: Path, out: list, types: set, once: str, soft: set, sig: str, total: float) -> int:
    """Puts the key cards of earlier plans of this very voice back into `out` (in place) where nothing as good stands;
    returns how many."""
    f = job / "motion" / "kept_cards.json"
    old = _read(f, {})
    kept = [k for k in (old.get("items") or []) if isinstance(k, dict)] if old.get("sig") == sig else []
    at_of = lambda it: float(it.get("at_s") or 0)                                            # noqa: E731
    span = lambda it: float(it.get("dur") or 5.5)                                            # noqa: E731
    back = 0
    for k in kept:
        a, b, t = at_of(k), at_of(k) + span(k), k.get("type")
        if t not in types or b > total or any(i.get("type") == t and (t == once or abs(at_of(i) - a) < 9) for i in out):
            continue
        hit = [i for i in out if at_of(i) < b + 0.4 and at_of(i) + span(i) > a]
        if any(i.get("type") not in soft for i in hit):
            continue
        for i in hit:
            out.remove(i)
        out.append(dict(k))
        back += 1
    now = [i for i in out if i.get("type") in types]
    kept = now + [k for k in kept if not any(i.get("type") == k.get("type") and abs(at_of(i) - at_of(k)) < 9 for i in now)]
    try:
        f.write_text(json.dumps({"sig": sig, "items": sorted(kept, key=at_of)}, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return back


# ── pictures of the cards ────────────────────────────────────────────────────────────────────────────────────────────
def studio_item(engine, thing: str, job: Path) -> str:
    """One listed item (a food, a supplement) as a glossy studio picture on white — the path, "" when it cannot be
    drawn. For a kit whose cards are product pictures (kit.json "item_photo_draw"): an image search for one bare word
    gave a village for "Kale" and an inedible wild plant for "Berries" (AGELESS, 2026-12-15). Drawn from words alone, no
    package and no brand; the same item is drawn once per video."""
    from PIL import Image
    folder = Path(job) / "photofx" / "items"
    folder.mkdir(parents=True, exist_ok=True)
    slug = "-".join(_words(thing))[:50] or "item"
    raw, out = folder / f"{slug}_raw.jpg", folder / f"{slug}.jpg"
    if out.exists() and out.stat().st_size > 2000:
        return str(out)
    if not raw.exists():
        engine.image_gen(f"A glossy, appetising studio photograph of {thing}: only {thing}, fresh and instantly "
                         "recognisable, the way a food magazine shows it (a broth or a drink steaming in a plain bowl or "
                         "mug, a fish as raw fillets, leaves as a fresh bunch, berries as a mixed heap, a supplement as a "
                         "small heap of plain capsules). Centred, whole in the frame with white room all round, on a "
                         "seamless pure white background, soft even light, crisp focus, natural colours. No package, no "
                         "label, no brand, no text, no hands, no other food.", raw, label=f"item {thing[:30]}")
    im = Image.open(raw).convert("RGB")
    w, h = im.size
    e = max(4, min(w, h) // 40)
    px = [im.crop(b).resize((1, 1)).getpixel((0, 0)) for b in ((0, 0, e, e), (w - e, 0, w, e), (0, h - e, e, h), (w - e, h - e, w, h))]
    white = [max(170, sorted(p[k] for p in px)[1] - 3) for k in range(3)]          # the ground becomes the card's white
    im = Image.merge("RGB", [b.point(lambda v, m=m: min(255, int(v * 255 / m))) for b, m in zip(im.split(), white)])
    box = im.convert("L").point(lambda v: 255 if v < 238 else 0).getbbox()
    if box and (box[2] - box[0]) > w * 0.15:
        pad = int(0.03 * w)
        im = im.crop((max(0, box[0] - pad), max(0, box[1] - pad), min(w, box[2] + pad), min(h, box[3] + pad)))
    im.thumbnail((1100, 800), Image.LANCZOS)
    im.save(out, "JPEG", quality=92)
    return str(out)


def _print(path) -> int:
    from PIL import Image
    g = Image.open(path).convert("L").resize((9, 8))
    v = list(g.getdata())
    return sum(1 << i for i, (r, k) in enumerate((r, k) for r in range(8) for k in range(8)) if v[r * 9 + k] > v[r * 9 + k + 1])


def fresh_photo(engine, who: str, query: str, folder: Path, seen: list):
    """A real photo of `who` that no earlier card of this video shows, compared by what is in the picture. The checked
    photos of every search go into one pool for the video (motion runs in one thread per job); when all of them were
    shown, the one shown longest ago comes back — a quote card keeps its face."""
    import photofx
    pool_f = Path(folder).parent / f"pool_{'-'.join(_words(who))[:40]}.json"
    pool = _read(pool_f, {"photos": [], "asked": []})
    photos = [p for p in pool["photos"] if Path(p).exists()]

    def pick():
        for p in photos:
            try:
                h = _print(p)
            except Exception:                                 # noqa: BLE001
                continue
            if all(bin(h ^ x).count("1") > 9 for x, _ in seen):
                seen.append((h, p))
                return p
        return None
    got = pick()
    for n, q in enumerate(dict.fromkeys([query or who, f"{who} portrait", f"{who} interview", f"{who} red carpet", f"{who} 1980s", who])):
        if got:
            return got
        if q in pool["asked"] or len(pool["asked"]) >= 8:
            continue
        pool["asked"].append(q)
        try:
            found = photofx.source_photos(engine, who, q, Path(folder) if not n else Path(f"{folder}_{n}"), n=5)
            photos += [g["photo"] for g in found if g["photo"] not in photos]
        except Exception as e:                                # noqa: BLE001 - the next search may have one
            engine.log(f"    photofx: {who!r} / {q!r} — {str(e)[:80]}")
        try:
            pool_f.write_text(json.dumps({"photos": photos, "asked": pool["asked"]}, indent=1), encoding="utf-8")
        except OSError:
            pass
        got = pick()
    if got:
        return got
    if not seen:
        return None
    seen.append(seen.pop(0))
    return seen[-1][1]
