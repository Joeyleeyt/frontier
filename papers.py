"""papers.py — real documents and technical drawings for a copied kit's document cards (kit.json "document_types").

GUNMETAL, the boss 2026-12-17: "missing documents" — the reference shows the board's report, the manual page, the cutaway
drawing. The web photo search refuses pictures with writing on them (and answers nothing at all on a rented server without a
search key), so papers come from where they are published:

  the web        Gemini with Google Search names the files (parliament papers, court rulings, manuals): GEMINI_API_KEY
  the archive    scanned books and manuals, page by page, from archive.org (no key)
  the patents    the drawings of the maker's own patents from patents.google.com (no key; kind "drawing")
  the photo search, where the machine has one (Wagami, Brave, Algrow, Wikimedia Commons)

A PDF page is photographed by the Chromium Frontier already uses. Claude then looks at what was found, six at a time, and
keeps the one that IS the document asked for, or none: the card is dropped rather than shown with the wrong paper.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import threading
from pathlib import Path

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"}
MAX_MB = 45

PICK_PROMPT = """These are [INSERT N HERE] pictures found for a documentary film. It wants to show, full screen, a REAL [INSERT KIND HERE]:
"[INSERT SUBJECT HERE]"

Where each picture comes from:
[INSERT CAPTIONS HERE]

Pick the one that works best, at most two, best first. It works when:
- it IS [INSERT IS HERE] — real, and about the weapon, the person, the firm or the case the film names. [INSERT ALSO HERE]
- it looks like paper or an official sheet: not a photograph of people or of a bare weapon, not a web page, an app, a slide, a meme,
  a shop listing, a video-game mod, an airsoft or toy manual, or a modern infographic;
- there is something to see at first glance: a letterhead, a title, a figure. A page of nothing but small print only when no other works;
- no watermark; about that subject — the manual of ANOTHER weapon is a no, and where the subject names a firm or an inventor, so is a
  patent or paper of another firm;
- sharp enough to fill a screen.

Return JSON only: {"picks": [{"n": 2, "box": [0.05, 0.1, 0.95, 0.9]}]} — {"picks": []} when none of them works.
"n" = the picture's number; "box" = [left, top, right, bottom] as fractions: [INSERT BOX HERE]"""

FIND_PROMPT = """Use Google Search. A documentary film needs to show a real [KIND] on screen: "[SUBJECT]" (search idea: [QUERY]).
Find up to six files that can be opened directly and that really exist: a PDF (a parliament paper, a ministry or audit report, a court
ruling, a contract notice, a manual, a brochure, a standard) or an image file of the page or drawing itself. Official sites, museums,
archives and the maker come first; never a shop, a stock library, a forum or a login page.
Answer with JSON only: [{"url": "https://…pdf", "page": 1, "what": "what it is, its issuer and year"}] — "page" = the page of the PDF
with the most to see for this subject (the title page when unsure). [] when you find none."""


def _read(p: Path, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _get(url: str, timeout=40, **kw):
    import requests
    return requests.get(url, headers=UA, timeout=timeout, **kw)


def pdf_page(data: bytes, page: int, dest: Path, width: int = 1800) -> Path | None:
    """One page of a PDF as a JPEG, photographed in Chromium's own viewer (the full browser, not the headless shell)."""
    import pypdf
    from PIL import Image
    rd = pypdf.PdfReader(io.BytesIO(data))
    page = max(1, min(int(page or 1), len(rd.pages)))
    box = rd.pages[page - 1].mediabox
    pw_, ph = float(box.width), float(box.height)
    if int(rd.pages[page - 1].get("/Rotate") or 0) % 180:
        pw_, ph = ph, pw_
    one = pypdf.PdfWriter()
    one.add_page(rd.pages[page - 1])
    dest.parent.mkdir(parents=True, exist_ok=True)
    src = dest.with_suffix(".pdf")
    with open(src, "wb") as f:
        one.write(f)
    h = max(600, min(3200, round(width * ph / max(1.0, pw_))))
    box_ = []

    def shoot():
        from playwright.sync_api import sync_playwright
        try:
            with sync_playwright() as pw:
                b = pw.chromium.launch(channel="chromium")
                pg = b.new_page(viewport={"width": width, "height": h})
                pg.goto(src.resolve().as_uri() + "#toolbar=0&navpanes=0&scrollbar=0&view=Fit", timeout=30000)
                pg.wait_for_timeout(2500)
                box_.append(pg.screenshot(type="png"))
                b.close()
        except Exception as e:                                # noqa: BLE001
            box_.append(e)
    th = threading.Thread(target=shoot, daemon=True)          # a kit render may hold a Playwright loop of its own
    th.start()
    th.join(90)
    src.unlink(missing_ok=True)
    if not box_ or isinstance(box_[0], Exception):
        raise RuntimeError(str(box_[0] if box_ else "the viewer did not answer")[:120])
    im = Image.open(io.BytesIO(box_[0])).convert("RGB")
    im = im.crop((14, 10, im.width - 14, im.height - 22))         # the viewer's dark rim
    if len(im.resize((48, 48)).convert("L").getcolors(maxcolors=2400) or [1] * 9) < 4:
        return None                                           # a blank page
    im.save(dest, "JPEG", quality=92)
    return dest


def _keys(*texts) -> list:
    """What a page must name to be about the subject: the model numbers in it, else its proper names."""
    words = re.findall(r"[A-Za-zÄÖÜäöüß0-9&-]{2,}", " ".join(str(t or "") for t in texts))
    key = [w.lower() for w in words if re.search(r"\d", w) and re.search(r"[A-Za-z]", w)]
    return list(dict.fromkeys(key or [w.lower() for w in words if w[0].isupper() and len(w) > 3]))[:6]


def right_page(data: bytes, page: int, keys: list) -> int:
    """The page of a PDF that is about the subject: the title page when it names it, else the page asked for, else the one that
    names it most; 0 when none does (a parliament's weekly volume once gave a page on social benefits for a film about a rifle).
    A scan without a text layer is taken at its word."""
    import pypdf
    texts = []
    for p in pypdf.PdfReader(io.BytesIO(data)).pages[:140]:
        try:
            texts.append((p.extract_text() or "").lower())
        except Exception:                                     # noqa: BLE001
            texts.append("")
    if not keys or sum(map(len, texts)) < 200:
        return max(1, page)
    hits = [sum(len(re.findall(r"(?<![a-z0-9])" + re.escape(k) + r"(?![0-9])", t)) for k in keys) for t in texts]
    if hits[0] or not max(hits):
        return 1 if hits[0] else 0
    if 1 <= page <= len(hits) and hits[page - 1] >= 2:
        return page
    return 1 + hits.index(max(hits))


def _from_line(data: bytes, page: int, keys: list) -> float:
    """How far down the page (0-1) its first line about the subject stands; 0 when it is near the top or cannot be told."""
    import pypdf
    p = pypdf.PdfReader(io.BytesIO(data)).pages[page - 1]
    h, rows = float(p.mediabox.height), {}

    def see(text, cm, tm, font, size):
        y = round(float(tm[5] if len(tm) > 5 else 0) * float(cm[3] or 1) + float(cm[5]))
        rows[y] = rows.get(y, "") + str(text or "").lower()
    try:
        p.extract_text(visitor_text=see)
    except Exception:                                         # noqa: BLE001
        return 0.0
    ys = [y for y, t in rows.items() if 0 < y < h and any(re.search(r"(?<![a-z0-9])" + re.escape(k) + r"(?![0-9])", t) for k in keys)]
    down = 1 - max(ys) / h if ys else 0.0
    return down if down > 0.3 else 0.0


def _save(r, page: int, dest: Path, keys: list = ()) -> Path | None:
    """A downloaded answer (PDF or picture) as a JPEG."""
    from PIL import Image
    if r.status_code != 200 or len(r.content) < 4000 or len(r.content) > MAX_MB * 1e6:
        return None
    if r.content[:5] == b"%PDF-":
        page = right_page(r.content, page, list(keys))
        got = pdf_page(r.content, page, dest) if page else None
        down = _from_line(r.content, page, list(keys)) if got and keys and page > 1 else 0.0
        if down:                                              # the card shows the top of the sheet: it opens on the passage meant
            im = Image.open(got).convert("RGB")
            im = im.crop((0, int(im.height * min(0.55, max(0.0, down - 0.09))), im.width, im.height))
            im.save(got, "JPEG", quality=92)
        return got
    if "image" not in str(r.headers.get("content-type") or ""):
        return None
    im = Image.open(io.BytesIO(r.content))
    if im.mode in ("RGBA", "LA", "P"):
        im = im.convert("RGBA")
        bg = Image.new("RGB", im.size, (255, 255, 255))
        bg.paste(im, (0, 0), im)
        im = bg
    im = im.convert("RGB")
    if max(im.size) < 640 or min(im.size) < 300:
        return None
    im.thumbnail((2600, 2600), Image.LANCZOS)
    dest.parent.mkdir(parents=True, exist_ok=True)
    im.save(dest, "JPEG", quality=92)
    return dest


def from_web(subject: str, query: str, kind: str, folder: Path, log, used: dict = None) -> list:
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        return []
    import requests
    ask = (FIND_PROMPT.replace("[KIND]", "technical drawing (cutaway, exploded view, parts diagram, patent drawing)" if kind == "drawing" else "document")
           .replace("[SUBJECT]", subject).replace("[QUERY]", query))
    if used:
        ask += "\nAlready shown in this film, find OTHERS: " + "; ".join(f"{t[:80]} <{u}>" for u, t in used.items())
    if kind == "drawing":
        ask += "\nOnly a drawing counts here: never a page of running text."
    rows = []
    for model in (os.environ.get("PAPERS_MODEL") or "gemini-3.5-flash,gemini-2.5-flash").split(","):
        try:
            r = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model.strip()}:generateContent",
                              headers={"x-goog-api-key": key}, timeout=120,
                              json={"contents": [{"parts": [{"text": ask}]}], "tools": [{"google_search": {}}]})
            if r.status_code != 200:
                continue
            txt = "".join(p.get("text", "") for p in r.json()["candidates"][0]["content"].get("parts") or [])
            m = re.search(r"\[.*\]", txt, re.S)
            rows = json.loads(m.group(0)) if m else []
            break
        except Exception as e:                                # noqa: BLE001 - the next model, then the other sources
            log(f"    papers: the web search — {type(e).__name__}")
    out = []
    for i, x in enumerate([x for x in rows if isinstance(x, dict) and str(x.get("url") or "").startswith("http")
                           and str(x.get("url")) not in (used or {})][:6]):
        try:
            p = _save(_get(str(x["url"]), timeout=60), int(x.get("page") or 1), folder / f"web_{i}.jpg", _keys(subject, query))
        except Exception:                                     # noqa: BLE001 - a dead link is left out
            p = None
        if p:
            out.append(({"title": str(x.get("what") or "")[:140], "url": str(x["url"]), "source": re.sub(r"^https?://([^/]+).*", r"\1", str(x["url"]))}, p))
    return out


def from_archive(subject: str, query: str, kind: str, folder: Path, log) -> list:
    words = [w for w in dict.fromkeys(re.findall(r"[A-Za-z0-9&-]{2,}", f"{subject} {query}")) if re.search(r"[A-Z0-9]", w) and w.lower() not in
             {"the", "of", "and", "page", "manual", "drawing", "diagram", "report", "document", "cutaway", "exploded", "view", "parts", "patent", "on", "for", "rifle", "a", "operator", "technical"}]
    words = sorted(words, key=lambda w: not re.search(r"\d", w))[:2]      # the model's number first
    if not words:
        return []
    out = []
    try:
        docs = _get("https://archive.org/advancedsearch.php", params={
            "q": f"title:({' '.join(words)}) AND mediatype:texts AND (manual OR technical OR report OR handbook OR army)", "fl[]": ["identifier", "title"],
            "rows": 5, "sort[]": "downloads desc", "output": "json"}).json()["response"]["docs"]
        for i, d in enumerate(docs[:3]):
            for n in ((0, 2) if kind != "drawing" else (4, 8, 14)):
                try:
                    p = _save(_get(f"https://archive.org/download/{d['identifier']}/page/n{n}_w1400.jpg", timeout=60), 1, folder / f"ia_{i}_{n}.jpg")
                except Exception:                             # noqa: BLE001 - that page broke off: the others still count
                    continue
                if p:
                    out.append(({"title": f"{d.get('title')} (page {n + 1})"[:140], "url": f"https://archive.org/details/{d['identifier']}", "source": "archive.org"}, p))
    except Exception as e:                                    # noqa: BLE001
        log(f"    papers: archive.org — {type(e).__name__}")
    return out[:9]


def from_patents(subject: str, query: str, folder: Path, log) -> list:
    out = []
    try:
        q = re.sub(r"\b(patent|drawing|diagram|technical|exploded|view|cutaway|cross|section|scan|parts|manual|page)s?\b", " ", query, flags=re.I)
        q = "+".join(re.findall(r"[\w&.-]+", q)[:6]).replace("&", "%26")
        rows = _get("https://patents.google.com/xhr/query", params={"url": f"q={q}&num=10"}).json()["results"]["cluster"][0].get("result") or []
        for i, x in enumerate(rows[:10]):
            p_ = x.get("patent") or {}
            fig = next((f.get("full") for f in p_.get("figures") or [] if f.get("full")), "")
            p = _save(_get("https://patentimages.storage.googleapis.com/" + fig), 1, folder / f"pat_{i}.jpg") if fig else None
            if p:
                out.append(({"title": f"patent {p_.get('publication_number')} — {re.sub('<[^>]+>', '', str(p_.get('title') or '')).strip()} ({p_.get('assignee') or ''})"[:140],
                             "url": f"https://patents.google.com/patent/{p_.get('publication_number')}", "source": "patents.google.com"}, p))
            if len(out) >= 5:
                break
    except Exception as e:                                    # noqa: BLE001
        log(f"    papers: patents.google.com — {type(e).__name__}")
    return out


def from_search(subject: str, query: str, folder: Path, log) -> list:
    """The photo search of this machine, when it has one."""
    import photofx
    try:
        cands = [x for x in photofx.image_search(query, log=log, trace={}) if not photofx._stock_site(x)]
        return photofx.fetch_candidates(query, folder / "s", min_side=420, keep=6, log=log, cands=cands, trace={}) if cands else []
    except Exception as e:                                    # noqa: BLE001
        log(f"    papers: photo search — {type(e).__name__}")
        return []


def find(mv, subject: str, query: str, folder: Path, kind: str = "page"):
    """The picture of the document (a path) or None; kept in doc.json, so a second render asks nobody."""
    import photofx
    from PIL import Image
    folder, subject, query = Path(folder), str(subject or query or "").strip(), str(query or subject or "").strip()
    if not query:
        return None
    used = {}                                                 # the papers the film's other cards show: never one twice
    for f in folder.parent.glob("*_doc/source.json"):
        if f.parent != folder:
            x = _read(f, {})
            used[str(x.get("url"))] = str(x.get("title") or "")
    known = _read(folder / "doc.json", {})
    if known.get("query") == [subject, query, kind] and (not known.get("photo") or Path(known["photo"]).exists()):
        return known.get("photo") or None
    drawing, log = kind == "drawing", mv.log
    sources = [lambda: from_web(subject, query, kind, folder, log, used), lambda: from_search(subject, query, folder, log),
               lambda: from_archive(subject, query, kind, folder, log)]
    if drawing:
        sources.insert(1, lambda: from_patents(subject, query, folder, log))
    photo, seen, looked = None, set(), 0
    for src in sources:                                       # the next source only when the one before had nothing
        rows = []
        for x, p in src():
            h = hashlib.md5(Path(p).read_bytes()).hexdigest()
            if h not in seen and str(x.get("url")) not in used:
                seen.add(h)
                rows.append((x, Path(p)))
        rows = rows[:6]
        if not rows:
            continue
        looked += len(rows)
        prompt = PICK_PROMPT
        for a, b in (("KIND", "technical drawing" if drawing else "document"), ("SUBJECT", subject),
                     ("IS", "a technical drawing, a cutaway, an exploded view, a parts diagram or a patent drawing" if drawing else
                      "a page, a cover or a sheet of such a document, printed, typed or scanned"),
                     ("ALSO", "A page of running text, a table or a photograph is NOT a drawing: never pick one;" if drawing else
                      "A neighbouring\n  document of the very same affair (another parliament paper about it, the maker's manual of the civilian version) is good too;"),
                     ("BOX", "tight around the drawing itself, without the page's margins and headers." if drawing else "the whole sheet of paper."),
                     ("CAPTIONS", photofx.captions([dict(x, size=list(Image.open(p).size)) for x, p in rows]))):
            prompt = prompt.replace(f"[INSERT {a} HERE]", b)
        try:
            picks = photofx.ask_picks(mv, prompt, [p for _, p in rows])
        except Exception as e:                                # noqa: BLE001
            log(f"    papers: nobody looked at {subject[:50]!r} — {type(e).__name__}")
            continue
        if not picks:
            continue
        n, box = picks[0]
        im = Image.open(rows[n][1]).convert("RGB")
        pad = 0.03 if drawing else 0.0
        x0, y0, x1, y1 = [max(0.0, box[0] - pad), max(0.0, box[1] - pad), min(1.0, box[2] + pad), min(1.0, box[3] + pad)]
        if (drawing and (x1 - x0) * (y1 - y0) > 0.12 or (x1 - x0) * (y1 - y0) < 0.55) and (x1 - x0) * im.width >= 420:   # a page keeps its margins
            im = im.crop((int(x0 * im.width), int(y0 * im.height), int(x1 * im.width), int(y1 * im.height)))
        photo = folder / "doc.jpg"
        im.save(photo, "JPEG", quality=93)
        log(f"    papers: {subject[:60]!r} — {rows[n][0]['title'][:80]} ({rows[n][0]['source']})")
        (folder / "source.json").write_text(json.dumps(rows[n][0], ensure_ascii=False, indent=1), encoding="utf-8")
        break
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "doc.json").write_text(json.dumps({"query": [subject, query, kind], "photo": str(photo) if photo else None, "seen": looked},
                                                ensure_ascii=False, indent=1), encoding="utf-8")
    if not photo:
        log(f"    papers: no real {kind} for {subject[:70]!r} ({looked} looked at)")
    return str(photo) if photo else None


def library_things(job, name: str, folder: Path, log=print) -> list:
    """[(candidate, path)] for photofx.source_thing(own=…): photographs of one object from the film's own photo library, the
    clean side views first, then Wikimedia Commons. "HK416 rifle" needs "HK416" in a picture's title or description."""
    import shutil

    import reallib
    folder = Path(folder)
    norm = lambda s: re.sub(r"[^a-z0-9]+", " ", re.sub(r"(?<=\d)[x×](?=\d)", "x", str(s).lower()))          # noqa: E731
    words = norm(name).split()
    key = [w for w in words if re.search(r"\d", w)] or [w for w in words if len(w) > 3 and w not in
                                                        {"rifle", "pistol", "machine", "assault", "heckler", "koch", "german", "army"}][:2] or words[:1]
    clean = re.compile(r"nobg|no bg|side view|side on|clean|studio|display|museum|on white|carpet|cartridge|complete", re.I)
    used = re.compile(r"soldier|marine|firing|aiming|police|holding|parade|officer|airman|commando|trainee|man |woman", re.I)
    rows = []
    for p in reallib.load(job).get("photos") or []:
        t = f"{p.get('title')} {p.get('shows')}"
        toks = norm(t).split()
        toks += [a + b for a, b in zip(toks, toks[1:])]       # "HK 416" is "HK416", but "G36" is no "G3"
        if all(k in toks for k in key) and Path(str(p.get("path"))).exists():
            s = (3 if re.search("nobg", norm(t).replace(" ", "")) else 0) + (2 if clean.search(t) else 0) - (4 if used.search(t) else 0) + float(p.get("q") or 0) / 5
            rows.append((s, p))
    rows = [p for s, p in sorted(rows, key=lambda x: -x[0]) if s > 0][:6]
    out = []
    folder.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(rows):
        f = folder / f"own_{i}.jpg"
        shutil.copy(p["path"], f)
        out.append(({"title": f"{p['title']} — {p.get('shows') or ''}", "url": p.get("page") or "", "source": "commons.wikimedia.org"}, f))
    if len(out) < 3:
        try:
            for i, p in enumerate(reallib.candidates({"searches": [name, f"{name} side view"], "categories": [name], "cands": 8})[:8 - len(out)]):
                u = str(p.get("thumb") or "")
                u = re.sub(r"/\d+px-", "/1280px-", u) if int(p.get("w") or 0) > 1280 else str(p.get("url") or u)
                f = reallib._fetch(u, folder / f"com_{i}.img")
                if f:
                    from PIL import Image
                    im = Image.open(f)
                    if im.mode in ("RGBA", "LA", "P"):
                        im = im.convert("RGBA")
                        bg = Image.new("RGB", im.size, (235, 235, 235))
                        bg.paste(im, (0, 0), im)
                        im = bg
                    g = folder / f"com_{i}.jpg"
                    im.convert("RGB").save(g, "JPEG", quality=92)
                    out.append(({"title": f"{p['title']} — {p.get('about') or ''}"[:140], "url": p.get("page") or "", "source": "commons.wikimedia.org"}, g))
        except Exception as e:                                # noqa: BLE001
            log(f"    papers: Commons has no {name!r} — {type(e).__name__}")
    return out
