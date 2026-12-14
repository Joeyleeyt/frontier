"""offer_site.py — the website that sells the book, and the launch guide that puts it online.

site(slug)  -> <offer>/site/   a Vercel project, ready for `vercel --prod`:
    index.html            the long landing page (offer/PLAYBOOK.md §2, top to bottom)
    thanks.html           where Stripe sends the buyer; asks /api/download for their links
    terms / privacy / refund / 404 .html
    api/checkout.js       creates the Stripe Checkout session (the price comes from api/_offer.js)
    api/download.js       checks the payment with Stripe, returns the links
    api/live.js           the real "went to checkout in the last 24 hours" number, from Stripe
    api/_offer.js         prices, items, file paths — the only file that knows the secret folder
    d/<secret>/*.pdf      the books, in a folder nobody can guess
    vercel.json           short links /001, /002 ... -> the page with utm_campaign=001 (one rule, every video)
guide(slug) -> <offer>/LAUNCH-GUIDE.pdf
"""

from __future__ import annotations

import json
import re
import secrets
import shutil
import time
from pathlib import Path

import offer as O
from offer_render import (Browser, FONTS, FACES, TPL, esc, font_css, theme, title_case, num_word, slugify,
                          _pdf_pages, qr_svg)

log = O.log
GENERATED = ["index.html", "thanks.html", "terms.html", "privacy.html", "refund.html", "404.html", "assets", "d",
             "api", "style.css", "app.js", "vercel.json", "package.json", "robots.txt", "README-DEPLOY.md",
             "preview.mjs", ".vercelignore"]


def _mix(hex1: str, hex2: str, t: float) -> str:
    a = [int(hex1[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(hex2[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(a, b))


def _root_vars(o: dict) -> str:
    t = theme(o)
    v = dict(t)
    v["accent-light"] = _mix(t["accent"], "#FFFFFF", .45)
    v["muted"] = _mix(t["ink"], t["paper"], .42)
    v["line"] = _mix(t["paper"], t["ink"], .14)
    v["card"] = _mix(t["paper"], "#FFFFFF", .7)
    v["soft"] = _mix(t["paper"], t["ink"], .04)
    return ":root{" + ";".join(f"--{k}:{x}" for k, x in v.items()) + "}"


def _jpg(src: Path, dest: Path, width: int, quality: int = 84) -> str:
    from PIL import Image
    dest.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(dest, "JPEG", quality=quality, optimize=True, progressive=True)
    return dest.name


def _size(p: Path) -> str:
    b = p.stat().st_size
    return f"{b / 1e6:.1f} MB" if b > 1e6 else f"{b / 1e3:.0f} KB"


# ── what is for sale ─────────────────────────────────────────────────────────────
def _u(o: dict) -> tuple:
    """(One, Many, many, "illustrated ") — what this product's numbered pieces are called, for the page's words."""
    p = o.get("product") or {}
    kd = O.kind_of(o)
    one = str(p.get("unit") or kd["unit"]).strip() or "lesson"
    many = str(p.get("units") or kd["units"] or one + "s").strip()
    return one.title(), many.title(), many, ("illustrated " if p.get("illustrated", True) else "")


def items(o: dict, files: dict) -> tuple:
    """(items, default) for api/_offer.js. One volume sells as "book"; two or more as a bundle + each volume."""
    p = o.get("product") or {}
    pr = o.get("pricing") or O.default_pricing(len(o.get("volumes") or []))
    vols = o.get("volumes") or []
    name = title_case(p.get("title", "The Book"))
    extra = ["cheat"] if "cheat" in files else []
    if len(vols) <= 1:
        n = sum(1 for _ in O.plan_lessons(o))
        One, Many, many, adj = _u(o)
        return {"book": {"name": name, "description": f"{n} {adj}{many} · PDF", "amount": int(pr["single"]),
                         "files": ["v1"] + extra}}, "book"
    out = {}
    if pr.get("bundle"):
        out["bundle"] = {"name": f"{name} — all {len(vols)} volumes",
                         "description": f"{sum(1 for _ in O.plan_lessons(o))} {_u(o)[3]}{_u(o)[2]} · {len(vols)} PDFs",
                         "amount": int(pr["bundle"]), "files": [f"v{v['n']}" for v in vols] + extra}
    for v in vols:
        out[f"vol{v['n']}"] = {"name": f"{name} — {v.get('name')}",
                               "description": f"{_u(o)[1]} {v.get('first')}–{v.get('last')} · PDF",
                               "amount": int(pr["single"]), "files": [f"v{v['n']}"] + extra}
    return out, ("bundle" if pr.get("bundle") else "vol1")


def buy_box(o: dict, its: dict, mode: str, links: dict, pages: dict) -> str:
    pr = o.get("pricing") or {}
    cur = pr.get("currency", "usd")
    vols = o.get("volumes") or []
    total = sum(1 for _ in O.plan_lessons(o))

    def href(k):
        if mode == "links":
            return esc(links.get(k) or "#buy")
        return f"/api/checkout?item={k}"
    if "book" in its:
        it = its["book"]
        return (f"<div class='buy'><a class='opt main' data-buy='book' href='{href('book')}'><div>"
                f"<b>Get the {esc((o.get('product') or {}).get('format') or 'book')}</b><span>{total} {_u(o)[3]}{_u(o)[2]} · PDF</span></div>"
                f"<div class='pr'>{O.money(it['amount'], cur)}</div></a></div>")
    out = "<div class='buy'>"
    if "bundle" in its:
        save = int(pr.get("single", 0)) * len(vols) - int(pr["bundle"])
        out += (f"<a class='opt main' data-buy='bundle' href='{href('bundle')}'><div>"
                + (f"<div class='save'>Save {O.money(save, cur)}</div>" if save > 0 else "")
                + f"<b>{'Both' if len(vols) == 2 else 'All'} volumes</b><span>{total} {_u(o)[2]} · {len(vols)} PDFs</span>"
                f"</div><div class='pr'>{O.money(pr['bundle'], cur)}</div></a>")
    out += "<div class='singles'>"
    for v in vols:
        k = f"vol{v['n']}"
        out += (f"<a class='opt' data-buy='{k}' href='{href(k)}'><div><b>{esc(v.get('name'))}</b>"
                f"<span>{_u(o)[1]} {v.get('first')}–{v.get('last')}</span></div>"
                f"<div class='pr'>{O.money(pr['single'], cur)}</div></a>")
    return out + "</div></div>"


def ticks(o: dict, mode: str, has_cheat: bool, cheat_title: str) -> str:
    pr = o.get("pricing") or {}
    days = pr.get("guarantee_days", 14)
    rows = [f"<b>{days}-day money-back guarantee.</b> Write to us and you get your money back."]
    if has_cheat:
        rows.append(f"<b>Bonus:</b> {esc(O._title_case(cheat_title))} — one page "
                    f"to print, every number that matters")
    rows.append("Pay once · yours to keep · no subscription")
    rows.append("Card, Apple Pay or Google Pay · secure checkout by Stripe · download the moment you've paid"
                if mode == "stripe" else "Secure checkout · the PDF is sent to your email")
    return ("<ul class='ticks'>" + "".join(f"<li>{r}</li>" for r in rows) + "</ul>"
            "<p class='fine' style='margin:10px 0 0'>By buying you agree to the <a href='/terms'>Terms of Sale</a> and "
            "<a href='/refund'>Refund Policy</a>.</p>"
            "<p class='live'><i></i><b>0</b> people went to checkout in the last 24 hours</p>")


# ── testimonials: word for word, the creator's own channel only ─────────────────
_GOOD = re.compile(r"\b(thank|thanks|great|love|loved|best|awesome|helpful|learn|learned|appreciate|perfect|tried|"
                   r"worked|works|amazing|excellent|useful|clear|straight to the point|subscribed)\b", re.I)


def own_comments(slug: str, n: int = 6) -> list:
    f = O.folder(slug) / "research" / "research.json"
    try:
        r = json.loads(f.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    out = []
    for c in sorted(r.get("comments") or [], key=lambda c: -(c.get("likes") or 0)):
        t = str(c.get("text") or "").strip()
        words = len(t.split())
        if not c.get("own") or "?" in t or not (7 <= words <= 70) or not _GOOD.search(t) or "http" in t:
            continue
        out.append(c)
        if len(out) >= n:
            break
    return out


# ════════════════════════════════════════════════════════════════════════════════
# THE LANDING PAGE
# ════════════════════════════════════════════════════════════════════════════════
def _head(o: dict, title: str, desc: str, og: str, rel: str = "") -> str:
    dom = O.site_domain(o)
    og_url = f"https://{dom}/assets/{og}" if dom else f"/assets/{og}"
    return (f"<!doctype html><html lang='{O.lang_code(o)}'><head><meta charset='utf-8'>"
            f"<meta name='viewport' content='width=device-width,initial-scale=1'>"
            f"<title>{esc(title)}</title><meta name='description' content='{esc(desc)}'>"
            f"<meta property='og:title' content='{esc(title)}'><meta property='og:description' content='{esc(desc)}'>"
            f"<meta property='og:image' content='{esc(og_url)}'><meta property='og:type' content='website'>"
            f"<meta name='twitter:card' content='summary_large_image'>"
            f"<link rel='icon' href='/assets/favicon.svg' type='image/svg+xml'>"
            f"<style>{font_css('/assets/fonts/')}{_root_vars(o)}</style>"
            f"<link rel='stylesheet' href='/style.css'></head><body>")


def _nav(o: dict) -> str:
    p = o.get("product") or {}
    per = o.get("persona") or {}
    initials = ".".join(w[0] for w in (per.get("name") or "").split()[:3] if w) + "." if per.get("name") else ""
    yt = (o.get("site") or {}).get("youtube") or (o.get("channel") or {}).get("url") or ""
    links = ["<a href='/#inside'>Inside</a>"]
    if len(o.get("volumes") or []) > 1:
        links.append("<a href='/#vol2'>Volume Two</a>")
    links += [f"<a href='/#about'>About {esc((per.get('name') or 'the host').split(' ')[0])}</a>", "<a href='/#faq'>FAQ</a>"]
    if yt:
        links.append(f"<a href='{esc(yt)}' rel='noopener'>YouTube</a>")
    word = "books" if len(o.get("volumes") or []) > 1 else "book"
    return (f"<nav class='top'><div class='wrap'><a class='brand' href='/'>{esc(initials)} · {esc(p.get('title'))}</a>"
            f"<div class='links'>{''.join(links)}</div><a class='btn' href='/#buy'>Get the {word}</a></div></nav>")


def _footer(o: dict) -> str:
    p = o.get("product") or {}
    per = o.get("persona") or {}
    s = o.get("site") or {}
    sel = o.get("seller") or {}
    email = s.get("support_email") or ""
    yt = s.get("youtube") or (o.get("channel") or {}).get("url") or ""
    seller = (f"{esc(sel.get('name'))}" + (f", {esc(sel.get('country'))}" if sel.get("country") else "")
              if sel.get("name") else "<b style='color:#ffb4a0'>[SELLER — run: python offer.py set "
              f"{esc(o.get('slug'))} seller.name=&quot;Your legal name&quot; seller.country=&quot;Country&quot;]</b>")
    srcs = (o.get("checked") or {}).get("sources") or []
    return (
        "<footer><div class='wrap'><div class='fl'><a href='/terms'>Terms of Sale</a><a href='/privacy'>Privacy</a>"
        "<a href='/refund'>Refund Policy</a>" + (f"<a href='mailto:{esc(email)}'>Contact</a>" if email else "")
        + (f"<a href='{esc(yt)}' rel='noopener'>YouTube channel</a>" if yt else "") + "</div>"
        f"<p><span class='tag'>MADE WITH AI</span>{esc(per.get('name'))} is an AI-generated character. The text and "
        "illustrations were made with AI help; the methods are real" + (
            f" and the safety-related numbers were checked against {esc(', '.join(srcs[:2]))}." if srcs else ".")
        + "</p>"
        f"<p>© {time.strftime('%Y')} {esc(title_case(p.get('title', '')))}. Seller: {seller}."
        + (f" Questions: <a href='mailto:{esc(email)}'>{esc(email)}</a>" if email else "") + "</p>"
        "<p class='fine' style='color:#a99b88'>Educational content. Safety-sensitive methods follow official guidance "
        "current at the time of writing; check the current guidance where you live. Checkout and payment are handled "
        "by Stripe; we never see your card.</p></div></footer>")


def index_html(slug: str, o: dict, cp: dict, ctx: dict) -> str:
    p = o.get("product") or {}
    per = o.get("persona") or {}
    vols = o.get("volumes") or []
    total = sum(1 for _ in O.plan_lessons(o))
    ls = O.lessons(slug)
    counts = O.book_counts(o, ls)
    first = (per.get("name") or "").split(" ")[0]
    mode = ctx["mode"]
    bb = buy_box(o, ctx["items"], mode, ctx["links"], ctx["pages"])
    tk = ticks(o, mode, ctx["has_cheat"], ctx["cheat_title"])
    pages_line = " · ".join(f"{n} pages" for n in ctx["page_counts"]) if ctx["page_counts"] else ""
    one = len(vols) <= 1
    covers = "".join(
        f"<figure><img src='/assets/{c}' alt='{esc(p.get('title'))} — {esc(v.get('name'))} cover' width='800' "
        f"height='1200'>" + ("" if one else f"<figcaption>{esc(v.get('name'))}</figcaption>") + "</figure>"
        for c, v in zip(ctx["covers"], vols))
    chips = "".join(f"<span class='chip'>{esc(b)}</span>" for b in (o.get("badges") or [])[:3])

    # stats band
    yrs = str(per.get("years") or "")
    m = re.match(r"^\s*([\d,]+\s*\w*)\s+(.*)$", yrs)
    One, Many, many, adj = _u(o)
    stats = [(str(total), f"Numbered {many}"),
             ((str(counts["sections"]), "Parts") if one else (str(len(vols)), f"Volumes, {counts['sections']} parts")),
             ((m.group(1), m.group(2)) if m else (yrs, "")),
             (str(counts["problems_in_index"]), "Problems in the index"),
             (f"{counts['guarantee_days']} days", "Money-back guarantee")]
    stats_html = "".join(f"<div><b>{esc(a)}</b><span>{esc(b)}</span></div>" for a, b in stats if a)

    nr = cp.get("not_recipe") or {}
    parts = "".join(f"<div><b>{esc(x.get('name'))}</b><span>{esc(x.get('line'))}</span></div>"
                    for x in cp.get("parts") or [])
    diff = "".join(f"<div><h3>{esc(x.get('head'))}</h3><p>{esc(x.get('body'))}</p></div>" for x in cp.get("different") or [])
    ar = cp.get("arithmetic") if isinstance(cp.get("arithmetic"), dict) else None
    outs = "".join(f"<li>{esc(x)}</li>" for x in cp.get("outcomes") or [])
    vh = {int(x.get("n", 0)): x for x in cp.get("volume_heads") or [] if isinstance(x, dict)}
    vol_html = ""
    for v in vols:
        h = vh.get(int(v["n"])) or {}
        secs = "".join(f"<div><i>Part {num_word(int(s['n']))}</i><b>{esc(s['title'])}</b><span>{esc(s.get('blurb'))}</span></div>"
                       for s in v.get("sections") or [])
        vol_html += (f"<section class='s{' alt' if v['n'] % 2 == 0 else ''}' id='vol{v['n']}'><div class='wrap'>"
                     f"<div class='kicker'>{esc(h.get('kicker') or (v.get('name', '') + ' · ' + num_word(len(v.get('sections') or [])) + ' parts'))}</div>"
                     f"<h2>{esc(h.get('head') or v.get('title'))}</h2><p class='lead' style='max-width:780px'>"
                     f"{esc(h.get('intro') or v.get('lead'))}</p><div class='secs'>{secs}</div></div></section>")
    ins = cp.get("inside") or {}
    cards = "".join(f"<figure><img src='/assets/{c}' alt='{One} {n} drawing' loading='lazy' width='1200' height='750'>"
                    f"<figcaption>{One} {n}" + (f" · page {ctx['page_of'].get(n)}" if ctx.get("page_of", {}).get(n) else "")
                    + f" · {esc(t)}</figcaption></figure>" for c, n, t in ctx["cards"])
    pages = "".join(f"<img src='/assets/{pg}' alt='A page from the book' loading='lazy' width='816' height='1056'>"
                    for pg in ctx["pages_img"])
    org = cp.get("origin") or {}
    ab = cp.get("about") or {}
    toc = ""
    for v in vols:
        if not one:
            toc += f"<div class='v'>{esc(v.get('name'))}</div>"
        for s in v.get("sections") or []:
            toc += (f"<ol><h4>{esc(s['title'])}</h4>" + "".join(
                f"<li><i>{les['n']}</i>{esc(les['title'])}</li>" for les in s.get("lessons") or []) + "</ol>")
    com = ctx["comments"]
    com_html = ""
    if com:
        com_html = ("<section class='s alt'><div class='wrap'><div class='kicker'>From the comments</div>"
                    "<h2>What viewers say about the channel</h2><p class='lead' style='max-width:780px'>Word for word "
                    "from under the videos on YouTube. These are about the channel's advice — the book is new, and "
                    "reviews of it will go here once readers send them.</p><div class='comments'>" + "".join(
                        f"<figure><blockquote>“{esc(c['text'])}”</blockquote><figcaption><a href='https://www.youtube.com/"
                        f"watch?v={esc(c['video'])}' rel='noopener'>{esc(c['author'])}</a> · YouTube comment</figcaption>"
                        f"</figure>" for c in com) + "</div></div></section>")
    faq = "".join(f"<details><summary>{esc(x.get('q'))}</summary><p>{esc(x.get('a'))}</p></details>"
                  for x in cp.get("faq") or [])
    fin = cp.get("final") or {}
    pr = o.get("pricing") or {}
    cur = pr.get("currency", "usd")
    if "book" in ctx["items"]:
        mbar_l, mbar_s, mbar_k = O.money(pr["single"], cur), f"{total} {many} · PDF", "book"
    else:
        mbar_l = (f"{O.money(pr['bundle'], cur)} {'both' if len(vols) == 2 else 'all'}" if pr.get("bundle")
                  else O.money(pr["single"], cur))
        mbar_s, mbar_k = f"or one for {O.money(pr['single'], cur)}", ("bundle" if pr.get("bundle") else "vol1")
    mbar_href = esc(ctx["links"].get(mbar_k)) if mode == "links" else f"/api/checkout?item={mbar_k}"
    photo = ctx.get("portrait")
    meta = cp.get("meta") or {}
    vsl_html = vsl_section(o, ctx.get("vsl") or {}, mbar_k, mbar_href, mbar_l, one)
    cfg = {"mode": mode, "live": bool(ctx["live"]), "liveMin": int(ctx["live_min"])}
    return (
        _head(o, meta.get("title") or f"{title_case(p.get('title', ''))} — {per.get('name', '')}",
              meta.get("description") or p.get("promise", ""), "og.jpg")
        + f"<div class='ticker'>{esc(cp.get('ticker'))}</div>" + _nav(o)
        + vsl_html                                          # the sales video, when the offer has one and it is on
        # hero
        + f"<header class='hero'><div class='wrap'><div class='covers{' one' if one else ''}'>{covers}</div><div>"
        f"<div class='kicker'>{esc(p.get('kicker'))}</div><h1 class='title'>{esc(p.get('title'))}</h1>"
        f"<div class='subline'>{esc(p.get('subtitle'))}</div>"
        f"<div class='quote'>“{esc(p.get('quote'))}”<small>— {esc(p.get('quote_by'))}</small></div>"
        f"<p>{esc(cp.get('hero'))}</p><div class='chips'>{chips}</div><div id='buy'>{bb}{tk}</div>"
        + (f"<p class='fine' style='margin-top:12px'>{'PDF' if one else 'PDFs'} · {pages_line} · {total} illustrated "
           f"{many} · read on phone, tablet or computer, or print it</p>" if pages_line else "")
        + "</div></div></header>"
        + f"<div class='stats'><div class='wrap'>{stats_html}</div></div>"
        # what it is
        + f"<section class='s' id='inside'><div class='wrap'><div class='narrow' style='padding:0;margin:0'>"
        f"<div class='kicker'>{esc(nr.get('kicker'))}</div><h2>{esc(nr.get('head'))}</h2>"
        f"<p class='lead'>{esc(nr.get('body'))}</p></div><div class='parts'>{parts}</div></div></section>"
        + (f"<section class='s alt'><div class='wrap'><div class='kicker'>What makes it different</div>"
           f"<h2>Built for the day it goes wrong</h2><div class='grid2'>{diff}</div></div></section>" if diff else "")
        + (f"<section class='s'><div class='wrap'><div class='narrow' style='padding:0;margin:0'>"
           f"<div class='kicker'>{esc(ar.get('kicker') or 'The arithmetic')}</div><h2>{esc(ar.get('head'))}</h2>"
           f"<div class='math'><p class='lead' style='margin:0'>{esc(ar.get('body'))}</p>"
           f"<p class='fine' style='margin:12px 0 0'>{esc(ar.get('foot'))}</p></div></div></div></section>" if ar else "")
        + (f"<section class='s alt'><div class='wrap'><div class='narrow' style='padding:0;margin:0'>"
           f"<div class='kicker'>What you'll be able to do</div><h2>After the book</h2><ul class='outcomes'>{outs}</ul>"
           f"</div></div></section>" if outs else "")
        + vol_html
        + f"<section class='s'><div class='wrap'><div class='kicker'>From inside the book</div>"
        f"<h2>{esc(ins.get('head') or ('Every ' + One.lower() + ' has a drawing'))}</h2><p class='lead' style='max-width:780px'>"
        f"{esc(ins.get('body'))}</p><div class='cardsgrid'>{cards}</div><div class='pages'>{pages}</div></div></section>"
        + (f"<section class='s alt origin' id='why'><div class='narrow'><div class='kicker'>{esc(org.get('kicker'))}</div>"
           f"<blockquote>{esc(org.get('head'))}</blockquote>" + "".join(f"<p>{esc(x)}</p>" for x in org.get("body") or [])
           + f"<p class='sign'>{esc(org.get('sign'))}</p></div></section>" if org else "")
        + f"<section class='s' id='about'><div class='wrap'><div class='kicker'>{esc(ab.get('kicker') or 'Who is talking')}</div>"
        f"<h2>{esc(per.get('name'))}</h2><div class='about'>"
        + (f"<img src='/assets/{photo}' alt='{esc(per.get('name'))}' loading='lazy'>" if photo else "<div></div>")
        + "<div>" + "".join(f"<p>{esc(x)}</p>" for x in ab.get("body") or per.get("bio") or [])
        + f"<div class='ai'><b>Made with AI — so you know what you're buying</b>{esc(per.get('name'))} is an "
        f"AI-generated character, the host of the YouTube channel of the same name. The host, the videos and the "
        f"book's illustrations are made with AI. The methods are real, and every number that bears on safety was "
        f"checked against official guidance.</div>"
        + (f"<p class='pull'>“{esc(ab.get('quote'))}”</p>" if ab.get("quote") else "") + "</div></div></div></section>"
        + f"<section class='s alt'><div class='wrap'><div class='kicker'>All {total}</div><h2>What's inside</h2>"
        f"<div class='toc'>{toc}</div></div></section>"
        + com_html
        + f"<section class='s'><div class='wrap'><div class='kicker'>Straight answer</div><h2>Who this book is for</h2>"
        f"<div class='fit'><div><h3>It's for you if</h3><ul>" + "".join(f"<li>{esc(x)}</li>" for x in cp.get("for_you") or [])
        + "</ul></div><div><h3>It's not for you if</h3><ul class='no'>"
        + "".join(f"<li>{esc(x)}</li>" for x in cp.get("not_for_you") or []) + "</ul></div></div></div></section>"
        + (f"<section class='s'><div class='wrap'><div class='kicker'>How it works</div><h2>Paid, then yours in a minute</h2>"
           f"<div class='parts' style='grid-template-columns:repeat(3,1fr)'>"
           f"<div><b>1 · Pay once</b><span>Card, Apple Pay or Google Pay on Stripe's secure page. We never see your card.</span></div>"
           f"<div><b>2 · Download</b><span>The PDF opens the moment you've paid — phone, tablet or computer, or print it.</span></div>"
           f"<div><b>3 · Keep it</b><span>Bookmark the download page — it works any time. Lost it? Write to us with the email you paid with and we send it again.</span></div>"
           f"</div></div></section>" if mode == "stripe" else "")
        + f"<section class='s alt' id='faq'><div class='narrow'><div class='kicker'>Before you buy</div><h2>Questions</h2>"
        f"{faq}</div></section>"
        + f"<section class='s final'><div class='wrap'><h2>{esc(fin.get('head'))}</h2><p class='lead' "
        f"style='max-width:720px;margin:0 auto'>{esc(fin.get('body'))}</p>{bb}{tk}</div></section>"
        + _footer(o)
        + f"<div class='mbar'><div><b>{esc(mbar_l)}</b><span>{esc(mbar_s)}</span></div>"
        f"<a class='btn' data-buy='{mbar_k}' href='{mbar_href}'>Get the {'book' if one else 'books'}</a></div>"
        + f"<script>window.OFFER={json.dumps(cfg)};</script><script src='/app.js' defer></script></body></html>")


# the caption track's name in its own language (the page's other words are translated by offer.localize_html; an
# attribute is not, so the few languages a channel launches in are named here)
NATIVE = {"en": "English", "de": "Deutsch", "es": "Español", "pt": "Português", "fr": "Français", "it": "Italiano",
          "pl": "Polski", "cs": "Čeština", "nl": "Nederlands", "sv": "Svenska", "ro": "Română", "hu": "Magyar",
          "tr": "Türkçe", "el": "Ελληνικά", "ja": "日本語", "ko": "한국어", "hi": "हिन्दी", "id": "Bahasa Indonesia",
          "vi": "Tiếng Việt", "ar": "العربية", "sk": "Slovenčina", "da": "Dansk", "no": "Norsk", "fi": "Suomi"}


def vsl_section(o: dict, v: dict, k: str, href: str, price: str, one: bool) -> str:
    """The sales video at the very top (offer_vsl.py): its headline, the player — poster, no autoplay, captions as a
    track the viewer can switch off — and the buy button right under it, which is the button the host points to."""
    if not v.get("video"):
        return ""
    code = O.lang_code(o)
    secs = int(round(float(v.get("seconds") or 0)))
    length = f" · {secs // 60}:{secs % 60:02d}" if secs else ""
    word = "book" if one else "books"
    return (f"<section class='vsl' id='video'><div class='wrap'>"
            + (f"<h2 class='vsl-h'>{esc(v.get('headline'))}</h2>" if v.get("headline") else "")
            + f"<div class='vsl-box'><video id='vsl' controls playsinline preload='none' width='1280' height='720'"
            f" poster='/assets/{v.get('poster') or ''}'><source src='/assets/{v['video']}' type='video/mp4'>"
            + (f"<track kind='captions' src='/assets/{v['vtt']}' srclang='{code}' label='{esc(NATIVE.get(code, code))}'"
               f" default>" if v.get("vtt") else "")
            + f"</video><button class='vsl-play' type='button'><i></i><span>Watch the video{length}</span></button></div>"
            f"<div class='vsl-cta'><a class='btn' data-buy='{k}' href='{href}'>Get the {word} · {esc(price)}</a></div>"
            "</div></section>")


def thanks_html(o: dict) -> str:
    s = o.get("site") or {}
    email = s.get("support_email") or ""
    return (_head(o, "Your book — thank you", "Download your book", "og.jpg") + _nav(o)
            + "<main class='doc'><div class='narrow'><div class='kicker'>Thank you</div><h1>Your book is ready</h1>"
            "<p id='msg'>Checking your payment with Stripe…</p><div class='files' id='files'></div>"
            "<p class='fine'>Bookmark this page — the download links work from it any time. Stripe emails you a receipt. "
            "On a phone, tap a link and choose “Save to Files” or open it in Books."
            + (f" Trouble? Write to <a href='mailto:{esc(email)}'>{esc(email)}</a> with the email you paid with." if email else "")
            + "</p></div></main>" + _footer(o)
            + "<script>(async function(){var m=document.getElementById('msg'),f=document.getElementById('files');"
              "var id=new URLSearchParams(location.search).get('session_id');if(!id){m.textContent='This page needs the "
              "link Stripe sent you here with.';return;}try{var r=await fetch('/api/download?session_id='+"
              "encodeURIComponent(id));var d=await r.json();if(!r.ok){m.textContent=d.error||'Something went wrong.';"
              "return;}m.textContent='Paid — thank you'+(d.name?', '+d.name:'')+'. Here is everything you bought:';"
              "f.innerHTML=d.files.map(function(x){return '<a class=\"opt\" href=\"'+x.url+'\" download><div><b>'+x.label+"
              "'</b><span>'+x.size+' · PDF</span></div><div class=\"pr\">↓</div></a>'}).join('');}catch(e){m.textContent="
              "'Could not reach the shop. Refresh the page in a moment.';}})();</script></body></html>")


def _doc(o: dict, title: str, body: str) -> str:
    return (_head(o, f"{title} — {title_case((o.get('product') or {}).get('title', ''))}", title, "og.jpg") + _nav(o)
            + f"<main class='doc'><div class='narrow'><div class='kicker'>{esc(title_case((o.get('product') or {}).get('title', '')))}"
            f"</div><h1>{esc(title)}</h1>{body}<p class='fine' style='margin-top:40px'>Last updated "
            f"{time.strftime('%B %Y')}.</p></div></main>" + _footer(o) + "</body></html>")


def _who(o: dict) -> tuple:
    sel = o.get("seller") or {}
    s = o.get("site") or {}
    name = esc(sel.get("name") or "[seller's legal name]")
    country = esc(sel.get("country") or "[country]")
    addr = esc(sel.get("address") or "")
    email = esc(s.get("support_email") or "[support email]")
    return name, country, addr, email


def terms_html(o: dict) -> str:
    name, country, addr, email = _who(o)
    days = (o.get("pricing") or {}).get("guarantee_days", 14)
    per = esc((o.get("persona") or {}).get("name", "the host"))
    t = esc(title_case((o.get("product") or {}).get("title", "")))
    body = (
        f"<h2>Who sells it</h2><p>{t} is sold by {name}, {country}{(', ' + addr) if addr else ''} (“we”). "
        f"Contact: <a href='mailto:{email}'>{email}</a>.</p>"
        f"<h2>What you buy</h2><p>Digital books in PDF format, delivered by download right after payment. Nothing is "
        f"shipped. The price shown at checkout is the price you pay; where tax applies it is shown at checkout.</p>"
        f"<h2>Your licence</h2><p>You may read, print and keep the files for your own personal use, on all your own "
        f"devices. You may not share, resell, upload or redistribute them, in whole or in part.</p>"
        f"<h2>Payment</h2><p>Payments are processed by Stripe. We never see or store your card details.</p>"
        f"<h2>Refunds</h2><p>{days}-day money-back guarantee — see the <a href='/refund'>Refund Policy</a>. It does not "
        f"limit any statutory rights you have as a consumer.</p>"
        f"<h2>Made with AI</h2><p>{per} is an AI-generated character. The text and illustrations were made with the help "
        f"of AI and reviewed; the methods described are real.</p>"
        f"<h2>Educational content</h2><p>The books are educational. You are responsible for how you apply them and for "
        f"your own safety. Safety-related figures follow official guidance at the time of writing; always check the "
        f"current official guidance and local rules where you live.</p>"
        f"<h2>Liability</h2><p>To the extent the law allows, our liability for any claim relating to the books is "
        f"limited to the price you paid. Nothing here excludes liability that cannot be excluded by law.</p>"
        f"<h2>Governing law</h2><p>These terms are governed by the laws of {country}. If you are a consumer, you also "
        f"keep the protection of the mandatory laws of the country where you live.</p>")
    return _doc(o, "Terms of Sale", body)


def privacy_html(o: dict) -> str:
    name, country, addr, email = _who(o)
    body = (
        f"<p>This site is run by {name}, {country}. Contact: <a href='mailto:{email}'>{email}</a>.</p>"
        "<h2>What we collect</h2><p>When you buy, Stripe collects your payment details and shares with us your name, "
        "email address, country and what you bought, so we can deliver the book, answer you and keep the records the "
        "law requires. We do not see your card.</p><p>Our host (Vercel) keeps standard server logs, such as IP "
        "addresses, for security. If visitor statistics are turned on they are anonymous and use no cookies.</p>"
        "<p>The site remembers, in your browser tab only, which video you came from, so the order shows which video "
        "sent you. It sets no tracking cookies and shows no ads.</p>"
        "<h2>Who processes it</h2><p>Stripe (payments) and Vercel (hosting) process data for us under their own privacy "
        "terms. We never sell your data.</p>"
        "<h2>How long</h2><p>Order records are kept for as long as tax and accounting law requires, then deleted.</p>"
        "<h2>Your rights</h2><p>You can ask to see, correct or delete your data, or object to how it is used, by "
        f"writing to <a href='mailto:{email}'>{email}</a>. If you are in the EU or UK you may also complain to your "
        "data protection authority.</p>")
    return _doc(o, "Privacy", body)


def refund_html(o: dict) -> str:
    name, country, addr, email = _who(o)
    days = (o.get("pricing") or {}).get("guarantee_days", 14)
    body = (f"<p>If the book isn't useful to you, write to <a href='mailto:{email}'>{email}</a> within {days} days of "
            f"buying, from the email you paid with (or with your receipt). You get your money back — no questions, no "
            f"forms.</p><p>Refunds go back to the card or wallet you paid with, through Stripe. They usually show up "
            f"within 5–10 business days, depending on your bank.</p><p>This guarantee is on top of any rights you have "
            f"under the law where you live.</p>")
    return _doc(o, "Refund Policy", body)


def favicon_svg(o: dict) -> str:
    t = theme(o)
    letter = esc(((o.get("product") or {}).get("title") or "B").replace("THE ", "").strip()[:1])
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 64 64'><rect width='64' height='64' rx='12' "
            f"fill='{t['accent']}'/><text x='32' y='45' font-family='Georgia,serif' font-weight='700' font-size='38' "
            f"text-anchor='middle' fill='#fff'>{letter}</text></svg>")


def site(slug: str, new_token: bool = False) -> Path:
    o = O.load(slug)
    f = O.folder(slug)
    prod = f / "product"
    pdfs = sorted([x for x in prod.glob("*.pdf") if not x.name.startswith("._")]) if prod.exists() else []
    if not pdfs:
        import offer_render as R
        R.book(slug)
        o = O.load(slug)
        pdfs = sorted([x for x in prod.glob("*.pdf") if not x.name.startswith("._")])
    cp = O.copy_text(slug)
    s = o.setdefault("site", {})
    if new_token or not s.get("files_token"):
        s["files_token"] = secrets.token_hex(12)
        O.save(slug, o)
    token = s["files_token"]
    out = f / "site"
    out.mkdir(parents=True, exist_ok=True)
    for name in GENERATED:                                  # .vercel/ (the project link) and anything else stays
        p = out / name
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)        # exFAT keeps ._ twins that vanish mid-delete
        elif p.exists():
            p.unlink()
    a = out / "assets"
    (a / "fonts").mkdir(parents=True, exist_ok=True)
    for _, fn, _, _ in FACES:
        shutil.copyfile(FONTS / fn, a / "fonts" / fn)
    for lic in ("OFL-AlfaSlabOne.txt", "LICENSE-RobotoSlab.txt"):
        if (FONTS / lic).exists():
            shutil.copyfile(FONTS / lic, a / "fonts" / lic)
    vols = o.get("volumes") or []
    covers = [_jpg(f / "build" / "covers" / f"volume-{v['n']}.png", a / f"cover-{v['n']}.jpg", 800)
              for v in vols if (f / "build" / "covers" / f"volume-{v['n']}.png").exists()]
    ls = O.lessons(slug)
    by_n = {int(x["n"]): x for x in ls}
    step = max(1, len(ls) // 6)
    pick = [int(x["n"]) for x in ls[step // 2::step]][:6]
    cards = []
    for n in pick:
        src = f / "build" / "cards" / f"{n:03d}.png"
        if src.exists():
            cards.append((_jpg(src, a / f"lesson-{n:03d}.jpg", 1200, 82), n, by_n[n].get("title", "")))
    pages_img = [_jpg(p, a / f"page-{p.stem}.jpg", 900, 82) for p in sorted([x for x in (f / "build" / "pages").glob("*.png") if not x.name.startswith("._")])][:3]
    if (f / "build" / "og.png").exists():
        _jpg(f / "build" / "og.png", a / "og.jpg", 1200, 86)
    import offer_render as R
    photo = R.portrait_path(o)
    portrait = _jpg(photo, a / "host.jpg", 700) if photo.is_file() else ""
    (a / "favicon.svg").write_text(favicon_svg(o), encoding="utf-8")

    vsl = {}
    try:                                                    # the sales video: only when it is made AND switched on
        import offer_vsl
        vf = offer_vsl.video_files(slug)
        if offer_vsl.is_on(o) and vf:
            shutil.copyfile(vf.get("web") or vf["mp4"], a / "vsl.mp4")
            vsl = {"video": "vsl.mp4", "seconds": (offer_vsl._read(offer_vsl.vdir(slug) / "meta.json", {}) or {}).get("seconds"),
                   "headline": (offer_vsl._read(offer_vsl.vdir(slug) / "script.json", {}) or {}).get("headline") or ""}
            if vf.get("poster"):
                vsl["poster"] = _jpg(vf["poster"], a / "vsl-poster.jpg", 1280, 84)
            if vf.get("vtt"):
                shutil.copyfile(vf["vtt"], a / "vsl.vtt")
                vsl["vtt"] = "vsl.vtt"
    except Exception as e:                                  # noqa: BLE001 - the page without its video is still the page
        log(f"  ⚠ sales video not put on the page ({str(e)[:100]})")
        vsl = {}

    # the books, in the secret folder
    d = out / "d" / token
    d.mkdir(parents=True, exist_ok=True)
    files = {}
    for p in pdfs:
        safe = slugify(p.stem) + ".pdf"
        shutil.copyfile(p, d / safe)
        key = "cheat" if p.stem.endswith("Cheat Sheet") else None
        if not key:
            m = re.search(r"Volume (\w+)$", p.stem)
            key = f"v{['One', 'Two', 'Three', 'Four', 'Five'].index(m.group(1)) + 1}" if m and m.group(1) in (
                "One", "Two", "Three", "Four", "Five") else "v1"
        files[key] = {"label": p.stem, "url": f"/d/{token}/{safe}", "size": _size(p)}
    its, default = items(o, files)
    ck = o.get("checkout") or {}
    mode = "links" if ck.get("mode") == "links" else "stripe"
    links = ck.get("links") or {}
    sup = s.get("support_email") or ""
    live_min = int(s.get("live_min") or 5)
    cfg = {"slug": slug, "currency": (o.get("pricing") or {}).get("currency", "usd"), "items": its,
           "defaultItem": default, "files": files, "support": sup or "the seller"}
    api = out / "api"
    api.mkdir(parents=True, exist_ok=True)
    for js in [x for x in (TPL / "site" / "api").glob("*.js") if not x.name.startswith("._")]:
        shutil.copyfile(js, api / js.name)
    (api / "_offer.js").write_text("// Written by offer.py — prices, items and where the PDFs live. Rebuild with "
                                   "`python offer.py site <name>` rather than editing.\nexport const OFFER = "
                                   + json.dumps(cfg, indent=2, ensure_ascii=False) + ";\n", encoding="utf-8")
    shutil.copyfile(TPL / "site" / "style.css", out / "style.css")
    shutil.copyfile(TPL / "site" / "app.js", out / "app.js")
    shutil.copyfile(TPL / "site" / "preview.mjs", out / "preview.mjs")
    (out / ".vercelignore").write_text("preview.mjs\nREADME-DEPLOY.md\n", encoding="utf-8")
    (out / "vercel.json").write_text(json.dumps({
        "cleanUrls": True, "trailingSlash": False,
        "redirects": [{"source": "/:n(\\d{1,4})", "destination": "/?utm_source=youtube&utm_medium=video&utm_campaign=:n",
                       "permanent": False}],
        "headers": [{"source": "/d/(.*)", "headers": [{"key": "X-Robots-Tag", "value": "noindex, nofollow"},
                                                       {"key": "Cache-Control", "value": "private, max-age=0"}]},
                    {"source": "/(.*)", "headers": [{"key": "X-Content-Type-Options", "value": "nosniff"},
                                                     {"key": "Referrer-Policy", "value": "strict-origin-when-cross-origin"}]}],
    }, indent=2) + "\n", encoding="utf-8")
    (out / "package.json").write_text(json.dumps({"name": slug, "private": True, "type": "module",
                                                  "engines": {"node": ">=18"}}, indent=2) + "\n", encoding="utf-8")
    (out / "robots.txt").write_text("User-agent: *\nDisallow: /d/\nDisallow: /api/\nDisallow: /thanks\n", encoding="utf-8")
    try:
        ch = json.loads((f / "build" / "cheat.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        ch = {}
    try:
        import offer_cta
        page_of = offer_cta.pages_of(o)
    except Exception:                                       # noqa: BLE001
        page_of = {}
    ctx = {"mode": mode, "items": its, "links": links, "pages": o.get("pages") or {}, "page_of": page_of,
           "page_counts": [v for k, v in (o.get("pages") or {}).items() if "Cheat Sheet" not in k],
           "has_cheat": "cheat" in files, "cheat_title": ch.get("title") or "the cheat sheet", "covers": covers,
           "cards": cards, "pages_img": pages_img, "comments": own_comments(slug), "portrait": portrait,
           "live": mode == "stripe" and s.get("live_counter", True), "live_min": live_min, "vsl": vsl}
    (out / "index.html").write_text(index_html(slug, o, cp, ctx), encoding="utf-8")
    (out / "thanks.html").write_text(thanks_html(o), encoding="utf-8")
    (out / "terms.html").write_text(terms_html(o), encoding="utf-8")
    (out / "privacy.html").write_text(privacy_html(o), encoding="utf-8")
    (out / "refund.html").write_text(refund_html(o), encoding="utf-8")
    (out / "404.html").write_text(_doc(o, "Not here", "<p>This page doesn't exist. <a href='/'>Back to the book</a>.</p>"),
                                  encoding="utf-8")
    (out / "README-DEPLOY.md").write_text(deploy_readme(o), encoding="utf-8")
    if str(o.get("language") or "English").strip().lower() != "english":   # the page in the channel's language
        for name in ("index.html", "thanks.html", "terms.html", "privacy.html", "refund.html", "404.html"):
            pg = out / name
            if pg.exists():
                pg.write_text(O.localize_html(slug, o, pg.read_text(encoding="utf-8")), encoding="utf-8")
    missing = [k for k, v in {"seller.name": (o.get("seller") or {}).get("name"),
                              "seller.country": (o.get("seller") or {}).get("country"),
                              "site.support_email": sup, "site.domain": O.site_domain(o)}.items() if not v]
    log(f"site: {out}  ({len(files)} file(s) for sale in d/{token[:4]}…, {len(cards)} sample cards, "
        f"{len(ctx['comments'])} viewer comments, checkout: {mode}" + (", sales video on top" if vsl else "") + ")")
    if missing:
        log(f"  ⚠ before it goes live, set: {', '.join(missing)}  ->  python offer.py set {slug} "
            + " ".join(f'{m}="..."' for m in missing) + f"  then  python offer.py site {slug}")
    return out


def deploy_readme(o: dict) -> str:
    return f"""# Deploying this site

This folder is a complete Vercel project: a static page, three small serverless functions and the books.
The full walk-through with every click is in LAUNCH-GUIDE.pdf, one folder up. The short version:

```bash
npm i -g vercel                 # once
vercel login                    # once
vercel                          # first time: links this folder to a new Vercel project (framework: Other)
vercel env add STRIPE_SECRET_KEY production    # paste sk_test_... now, sk_live_... when you go live
vercel --prod                   # publish
```

See it first, on your own computer: `node preview.mjs` → http://localhost:3000 (without a Stripe key it pretends
to be Stripe, so you can click through a whole purchase for free).

Test with Stripe's test card 4242 4242 4242 4242, any future date, any CVC. Then switch the key to the live one
(`vercel env rm STRIPE_SECRET_KEY production`, add it again, `vercel --prod`).

- Short links: `/{'{'}number{'}'}` (e.g. /007) opens the page with `utm_campaign=007`; Stripe shows that number on the payment.
- Optional variables: `STRIPE_TAX=1` (Stripe Tax adds VAT / sales tax), `LIVE_COUNTER=0` (hide the checkout counter),
  `STRIPE_PRICE_BOOK` / `STRIPE_PRICE_BUNDLE` / `STRIPE_PRICE_VOL1` (use a Price you created in Stripe).
- Never put the Stripe key in a file in this folder. It lives only in Vercel's environment variables.
- Rebuild this folder from Frontier with `python offer.py site {o.get('slug')}` — don't edit the HTML by hand,
  edit offer.json / copy.json and rebuild. The `.vercel` folder (your project link) is kept.
"""


# ════════════════════════════════════════════════════════════════════════════════
# THE LAUNCH GUIDE
# ════════════════════════════════════════════════════════════════════════════════
GUIDE_CSS = """
@page{size:Letter;margin:.7in .8in .8in;@bottom-center{content:counter(page);font-family:'Slab';font-size:9pt;color:#8a7966}}
@page full{margin:0;@bottom-center{content:none}}
*{box-sizing:border-box}html{font-family:Book,Georgia,serif;font-size:10.6pt;line-height:1.55;color:var(--ink)}
body{margin:0}h1,h2,h3{font-family:Slab,Georgia,serif;margin:0;line-height:1.15}
.cover{page:full;width:8.5in;height:11in;background:var(--ink);color:var(--paper);padding:1.1in .9in;display:flex;
 flex-direction:column;break-after:page}
.cover .k{font-family:Cond;font-weight:700;letter-spacing:3pt;text-transform:uppercase;color:var(--accent-light);font-size:11pt}
.cover h1{font-family:Display;font-size:46pt;line-height:.95;text-transform:uppercase;margin:14pt 0}
.cover .s{font-family:Slab;font-size:14pt;max-width:5.6in}
.cover .meta{margin-top:auto;font-size:10pt;opacity:.85}
.cover table{border-collapse:collapse;margin-top:16pt;font-size:10pt}
.cover td{padding:3pt 14pt 3pt 0;vertical-align:top}.cover td:first-child{opacity:.7}
h2{font-size:19pt;margin:0 0 6pt;break-after:avoid}
.step{break-before:page}
.step .no{font-family:Display;font-size:34pt;color:var(--accent);line-height:1}
.step .k{font-family:Cond;font-weight:700;letter-spacing:2pt;text-transform:uppercase;color:#8a7966;font-size:9pt;margin-bottom:10pt}
h3{font-size:12pt;margin:14pt 0 4pt;break-after:avoid}
ol,ul{padding-left:18pt;margin:4pt 0 8pt}li{margin:3pt 0}
code,pre{font-family:'Courier New',monospace;font-size:9.4pt}
pre{background:#f4efe6;border:1pt solid #ddd2bf;border-radius:4pt;padding:8pt 10pt;white-space:pre-wrap;break-inside:avoid}
code{background:#f4efe6;padding:0 3pt;border-radius:2pt}
.tip,.warn{border-left:3pt solid var(--accent2);background:#f3f6f1;padding:7pt 10pt;margin:10pt 0;break-inside:avoid}
.warn{border-color:var(--accent);background:#fbf1ed}
.tip b,.warn b{font-family:Cond;letter-spacing:1.5pt;text-transform:uppercase;font-size:9pt}
table.t{width:100%;border-collapse:collapse;margin:8pt 0;font-size:9.8pt;break-inside:avoid}
table.t td,table.t th{border-bottom:1pt solid #e1d6c4;padding:4pt 6pt;text-align:left;vertical-align:top}
table.t th{font-family:Cond;letter-spacing:1.5pt;text-transform:uppercase;font-size:8.6pt;color:#8a7966}
.check li{list-style:none;position:relative;padding-left:4pt}.check li:before{content:"☐";position:absolute;left:-16pt}
.qr{float:right;width:1.25in;margin:0 0 8pt 14pt;border:1pt solid #ddd}
"""


def guide_html(slug: str, o: dict) -> str:
    f = O.folder(slug)
    p = o.get("product") or {}
    per = o.get("persona") or {}
    pr = o.get("pricing") or {}
    cur = pr.get("currency", "usd")
    vols = o.get("volumes") or []
    dom = O.site_domain(o) or "yourdomain.com"
    sel = o.get("seller") or {}
    pdfs = sorted([x for x in (f / "product").glob("*.pdf") if not x.name.startswith("._")]) if (f / "product").exists() else []
    t = esc(title_case(p.get("title", "")))
    st = esc(o.get("style") or "workshop")
    prices = (f"{O.money(pr.get('single', 3800), cur)} a volume" + (f", {O.money(pr['bundle'], cur)} for all"
              if pr.get("bundle") and len(vols) > 1 else ""))
    qr = qr_svg(f"https://{dom}/001").replace("<svg ", "<svg class='qr' ", 1)
    rows = "".join(f"<tr><td>{esc(x.name)}</td><td>{_pdf_pages(x)} pages · {_size(x)}</td></tr>" for x in pdfs)
    missing = [k for k, v in {"seller.name": sel.get("name"), "seller.country": sel.get("country"),
                              "site.support_email": (o.get("site") or {}).get("support_email"),
                              "site.domain": O.site_domain(o)}.items() if not v]
    miss = ("<div class='warn'><b>Still missing</b><br>" + ", ".join(f"<code>{m}</code>" for m in missing)
            + " — step 3 fills them in.</div>") if missing else ""
    S = []
    S.append(
        f"<section class='cover'><div class='k'>Launch guide</div><h1>{t}</h1><div class='s'>From the folder on your "
        f"computer to a page that takes payments and a link in every video — about an hour, most of it waiting for "
        f"Stripe.</div><div class='meta'><table><tr><td>Book</td><td>{t} — {sum(1 for _ in O.plan_lessons(o))} lessons, "
        f"{len(vols)} volume(s)</td></tr><tr><td>Host</td><td>{esc(per.get('name'))} (AI-generated character)</td></tr>"
        f"<tr><td>Prices</td><td>{esc(prices)} · {pr.get('guarantee_days', 14)}-day guarantee</td></tr>"
        f"<tr><td>Folder</td><td>{esc(str(f))}</td></tr><tr><td>Made</td><td>{time.strftime('%d %B %Y')}</td></tr>"
        f"</table></div></section>")
    S.append(
        "<section><div class='k' style='font-family:Cond;letter-spacing:2pt;text-transform:uppercase;color:#8a7966'>"
        "What you have</div><h2>Everything is already made</h2>"
        "<table class='t'><tr><th>Folder</th><th>What it is</th></tr>"
        "<tr><td><code>product/</code></td><td>The book(s) and the one-page cheat sheet — the files your buyers get.</td></tr>"
        "<tr><td><code>site/</code></td><td>The website: landing page, legal pages, Stripe checkout, download page. "
        "A Vercel project, ready to publish.</td></tr>"
        "<tr><td><code>check/CHECK-LOG.md</code></td><td>What the editor changed and every safety claim checked on the "
        "web, with its source.</td></tr>"
        "<tr><td><code>links/</code></td><td>One QR code per video (made as the videos are made).</td></tr>"
        "<tr><td><code>offer.json, copy.json, lessons/</code></td><td>The source. Change these (or ask Claude Code to), "
        "then rebuild.</td></tr></table>"
        f"<table class='t'><tr><th>File</th><th>Size</th></tr>{rows}</table>{miss}"
        "<h3>How the money flows</h3><ol><li>A viewer scans the QR code in your video, or taps the first link in the "
        f"description: <code>{esc(dom)}/007</code>.</li><li>They land on your page (Vercel) and press the buy button.</li>"
        "<li>Stripe takes the payment on its own secure page — card, Apple Pay, Google Pay.</li><li>Stripe sends them back "
        "to <code>/thanks</code>, which asks Stripe “was this paid?” and shows the download links.</li><li>Stripe pays "
        "the money out to your bank account, minus its fee (about 3% + 30¢ on a US card; see stripe.com/pricing).</li>"
        "</ol><p>The number in the link (<code>007</code>) is the video. Stripe stores it on every payment, so you can "
        "see which video sold each copy.</p></section>")
    S.append(
        "<section class='step'><div class='no'>1</div><div class='k'>15 minutes</div><h2>Read your book before anyone else does</h2>"
        "<p>The book was written, edited and fact-checked by AI. It is good — but it is your name on the shop. Open the PDF "
        "and read like a buyer.</p><ul class='check'><li>Open ten random lessons. Does each teach something real: a number, a "
        "test, a reason, a mistake?</li><li>Read <code>check/CHECK-LOG.md</code>: what was corrected, and the safety claims "
        "with their sources.</li><li>Look at every drawing in the PDF. A drawing that shows the wrong thing gets redrawn: "
        f"<code>python offer.py draw {esc(slug)} --only 14 --force</code>, then <code>python offer.py book {esc(slug)}</code>.</li>"
        "<li>Anything to change? Tell Claude Code in plain words: <i>“rewrite lesson 14 — it should say to wrap at 165°F, not "
        "170°F”</i>. It edits <code>lessons/014.json</code> and rebuilds.</li></ul>"
        "<div class='tip'><b>Tip</b><br>Print the cheat sheet. If it isn't something you'd tape inside a cabinet door, tell "
        "Claude Code what's wrong with it.</div></section>")
    S.append(
        "<section class='step'><div class='no'>2</div><div class='k'>5 minutes</div><h2>Say who sells it</h2>"
        "<p>The shop needs a real seller: the law (and Stripe) require a name, a country and a way to reach you. These go "
        "into the footer, the Terms of Sale and the Privacy page.</p>"
        f"<pre>python offer.py set {esc(slug)} seller.name=\"Your legal name or company\" seller.country=\"Country\"\n"
        f"python offer.py set {esc(slug)} site.support_email=\"support@{esc(dom)}\" site.domain=\"{esc(dom)}\"\n"
        f"python offer.py site {esc(slug)}</pre>"
        "<p>No domain yet? Leave <code>site.domain</code> for step 6 — but set it <b>before</b> the first video with a QR code "
        "goes out, because the code points at it.</p>"
        "<div class='tip'><b>Support email</b><br>Any address you read works. A matching one (support@yourdomain) looks better; "
        "your domain registrar or Google Workspace can forward it to your normal inbox.</div>"
        "<div class='warn'><b>The legal pages are templates</b><br>Terms, Privacy and Refund are sensible defaults for selling "
        "a digital book, not legal advice. If you sell a lot, or into a country with special rules, have them checked.</div>"
        "</section>")
    S.append(
        "<section class='step'><div class='no'>3</div><div class='k'>15 minutes + Stripe's review</div><h2>Stripe — the "
        "checkout</h2><ol><li>Create an account at <code>dashboard.stripe.com/register</code>. You can test straight away; "
        "Stripe reviews your business details before real money can arrive.</li>"
        "<li>Fill in <b>Settings → Business</b>: your legal name and country (the same as step 2), a short description "
        "(“digital books — PDF cooking guides”), the website (your domain) and your bank account for payouts.</li>"
        "<li><b>Settings → Customer emails</b>: turn on emails for successful payments, so buyers get a receipt.</li>"
        "<li><b>Settings → Branding</b>: your accent colour and an icon — the checkout page then looks like your shop.</li>"
        "<li><b>Settings → Public details</b>: the statement descriptor buyers see on their card statement, e.g. "
        f"<code>{esc(re.sub('[^A-Z0-9 ]', '', title_case(p.get('title', 'BOOK')).upper())[:22])}</code>.</li>"
        "<li><b>Developers → API keys</b>: while you test, Stripe is in <b>test mode</b> and the secret key starts "
        "<code>sk_test_</code>. Keep the page open for step 4. Never paste a key into a chat, an email or a file in the "
        "site folder.</li></ol>"
        "<div class='tip'><b>No Stripe product to set up</b><br>The price comes from the site itself (offer.json → pricing), "
        "so you don't create products in Stripe. Change a price with <code>python offer.py set "
        f"{esc(slug)} pricing.single=2900</code> (cents), rebuild the site and redeploy.</div>"
        "<div class='warn'><b>Tax</b><br>Selling digital products to consumers can mean VAT or sales tax (in the EU, VAT of "
        "the buyer's country). Stripe Tax can calculate and collect it: turn it on in the dashboard, then add "
        "<code>STRIPE_TAX=1</code> in Vercel (step 4). Ask an accountant what applies to you.</div>"
        "<div class='tip'><b>Stripe not available where you live?</b><br>Set <code>checkout.mode</code> to <code>links</code> "
        "in offer.json and paste product links from Lemon Squeezy, Gumroad, Whop or any other checkout into "
        "<code>checkout.links</code> (<code>book</code>, or <code>bundle</code>/<code>vol1</code>/<code>vol2</code>). "
        "That platform then delivers the PDF; upload the files from <code>product/</code> there.</div></section>")
    S.append(
        "<section class='step'><div class='no'>4</div><div class='k'>10 minutes</div><h2>Vercel — put the site online</h2>"
        "<ol><li>Create an account at <code>vercel.com/signup</code> (signing in with GitHub is easiest).</li>"
        "<li>Install Node.js from <code>nodejs.org</code> (the LTS version), then in a terminal:</li></ol>"
        f"<pre>npm i -g vercel\nvercel login\ncd \"{esc(str(f / 'site'))}\"\nvercel\n"
        "    → set up and deploy? yes · which scope? yours · link to existing project? no\n"
        f"    → project name: {esc(slug)} · directory: ./ · override settings? no\n"
        "vercel env add STRIPE_SECRET_KEY production\n    → paste the sk_test_... key from Stripe\n"
        "vercel --prod</pre>"
        "<p>Vercel prints your address, e.g. <code>https://" + esc(slug) + ".vercel.app</code>. Open it: the page should be "
        "there, with your covers.</p>"
        "<div class='tip'><b>Easier: ask Claude Code</b><br>In the Frontier folder, say <i>“deploy my offer site to "
        "Vercel”</i>. It runs these commands for you and stops when it needs your Stripe key — paste the key into the "
        "terminal prompt yourself, not into the chat.</div>"
        "<div class='warn'><b>Which Vercel plan</b><br>Vercel's free Hobby plan is for personal, non-commercial projects. A shop "
        "that takes payments is commercial — use the Pro plan (about $20 a month), or check Vercel's current fair-use "
        "rules before you launch.</div></section>")
    S.append(
        "<section class='step'><div class='no'>5</div><div class='k'>5 minutes</div><h2>Buy it yourself — in test mode</h2>"
        "<ul class='check'><li>Open your site and press the buy button. Stripe's checkout opens with your book and price.</li>"
        "<li>Pay with the test card <code>4242 4242 4242 4242</code>, any future date, any CVC, any postcode.</li>"
        "<li>You land on <code>/thanks</code> and see the download buttons. Download every file and open it.</li>"
        "<li>Open <code>/007</code> on your site, buy again: in Stripe → Payments, the payment shows "
        "<code>campaign: 007</code> in its metadata.</li><li>Open <code>/thanks</code> without paying (just the address): "
        "it must say it needs the payment link — the files are never shown without a paid checkout.</li></ul></section>")
    S.append(
        "<section class='step'><div class='no'>6</div><div class='k'>10 minutes + DNS</div><h2>Your own domain</h2>"
        "<ol><li>Buy a domain (in Vercel: Project → Settings → Domains → Buy, or at any registrar). Short and spoken-aloud "
        "friendly: the presenter will say it.</li><li>Project → Settings → Domains → Add → type it. If you bought it "
        "elsewhere, Vercel shows the exact DNS records to add at your registrar; it can take from minutes to a few hours.</li>"
        f"<li>Tell Frontier: <code>python offer.py set {esc(slug)} site.domain={esc(dom)}</code>, then "
        f"<code>python offer.py site {esc(slug)}</code> and <code>vercel --prod</code> from the site folder.</li></ol>"
        "</section>")
    S.append(
        "<section class='step'><div class='no'>7</div><div class='k'>5 minutes</div><h2>Go live</h2><ol>"
        "<li>When Stripe has approved your account, switch the dashboard out of test mode and copy the <b>live</b> secret "
        "key (<code>sk_live_</code>).</li>"
        "<li>Replace the key in Vercel and publish again:</li></ol>"
        "<pre>vercel env rm STRIPE_SECRET_KEY production\nvercel env add STRIPE_SECRET_KEY production\nvercel --prod</pre>"
        "<ul class='check'><li>Buy one copy with your own real card, download it, then refund yourself in Stripe → "
        "Payments → the payment → Refund. Now you know refunds work too.</li></ul></section>")
    S.append(
        "<section class='step'><div class='no'>8</div><div class='k'>once</div><h2>Put the book in every video</h2>"
        f"{qr}<p>Attach the book to your channel's style. From then on every video Frontier makes for that channel sells it:</p>"
        f"<pre>python offer.py attach {esc(slug)} --style {st}</pre>"
        "<ul><li><b>The first line of the description</b> is the book, its price and the video's own short link "
        f"(<code>{esc(dom)}/007</code>).</li><li><b>Halfway through</b>, the host mentions it once, tied to the point he is "
        "making — a real lesson number from the book.</li><li><b>On screen</b> during that mention: him holding the book, the "
        "lesson number on a plank, the pages landing on the table with a counter, and a card with the cover, the price and "
        "a QR code (like the one here, which opens video 001).</li><li><b>At the end</b>, one line before the subscribe line "
        "points to the description.</li></ul>"
        "<h3>Also, once</h3><ul><li>YouTube Studio → Customisation → Basic info → Links: add the site as the first link "
        "(“The book”).</li><li>Pin a comment under each video with the same line as the description.</li>"
        "<li>When you upload: YouTube asks about <b>altered or synthetic content</b>. A realistic AI presenter needs the "
        "“yes” box ticked — the label protects the channel.</li></ul></section>")
    S.append(
        "<section class='step'><div class='no'>9</div><div class='k'>every week</div><h2>See which video sells</h2>"
        "<ul><li><b>Stripe → Payments</b>: each payment's metadata has <code>campaign</code> = the video number. "
        f"<code>links.json</code> in the offer folder says which number is which video.</li><li><b>Vercel → your project → "
        "Analytics</b> (turn on Web Analytics): visits per short link.</li><li>Ask Claude Code: <i>“which videos sold the most "
        "books this month?”</i> — it can read both with your permission.</li></ul>"
        "<h3>Support and refunds</h3><ul><li>A buyer lost the file: find the payment in Stripe, copy its Checkout Session id "
        f"(<code>cs_live_…</code>) and send them <code>https://{esc(dom)}/thanks?session_id=cs_live_…</code>.</li>"
        f"<li>A refund request inside {pr.get('guarantee_days', 14)} days: refund it in Stripe, no questions. It is the "
        "promise on the page.</li></ul>"
        "<h3>The rules that keep it working</h3><ul><li>The page says the host is AI-generated. Keep it there.</li>"
        "<li>No invented reviews, sales numbers or countdown timers. The checkout counter on the page comes from Stripe's "
        "real numbers and hides itself until it is worth showing.</li><li>Real comments only, word for word, from your "
        "own channel — Frontier picks them; you can remove any.</li><li>Keep your own records for tax.</li></ul></section>")
    S.append(
        "<section class='step'><div class='no'>10</div><div class='k'>whenever</div><h2>Asking Claude Code</h2>"
        "<p>Open Claude Code in the Frontier folder and say what you want. Some that work well:</p><ul>"
        "<li><i>“Deploy my offer site to Vercel.”</i></li><li><i>“Lesson 22 is too vague about the wood — make it specific.”</i></li>"
        "<li><i>“Add a Volume Two with 60 more lessons: the pit itself, advanced cuts, feeding a crowd.”</i> (then a bundle "
        "price appears on the page)</li><li><i>“Change the price to $29 and the guarantee to 30 days.”</i></li>"
        "<li><i>“Make the QR card for my next video and show me the description line.”</i></li>"
        "<li><i>“Which of my videos sold books this month?”</i></li></ul></section>")
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>Launch guide — {t}</title><style>{font_css()}"
            f"{_root_vars(o)}{GUIDE_CSS}</style></head><body>{''.join(S)}</body></html>")


def guide(slug: str) -> Path:
    o = O.load(slug)
    f = O.folder(slug)
    out = f / "LAUNCH-GUIDE.pdf"
    with Browser() as br:
        br.pdf(guide_html(slug, o), f / "build" / "guide.html", out)
    log(f"guide: {out} ({_pdf_pages(out)} pages)")
    return out
