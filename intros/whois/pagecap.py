"""intros/whois/pagecap.py — photograph ONE real web page around its headline for the P12 WHO IS intro (used by pages.py).

The page is opened in Playwright Chromium (1440×900 viewport, device scale 6), ads are blocked by host, consent banners
and pop-ups are hidden — never accepted — sticky bars are taken out of the way, and the headline is found and measured
with Range.getClientRects on its text nodes: every visual line, the boxed word (the person's name or the key word),
the standfirst. Only a band of the page is kept: 160 CSS px above the headline's first line to 260 below its last line,
full width, shot from the viewport after scrolling that band to the top (no layout drift).

A page that answers with a bot check (Cloudflare "Just a moment", "Prove your humanity", Anubis, a captcha) is SKIPPED:
nothing is clicked, solved or waited out. Frontier's own lists (headlines.py: AD_HOSTS, HIDE_CSS, JS_CLEAN, JS_MEDIA) are
read from that file with ast, so nothing in it runs and nothing in it is edited.
"""
from __future__ import annotations

import ast
import math
import re
import time
import traceback
from pathlib import Path

import numpy as np

FRONTIER = Path(__file__).resolve().parents[2]
VIEW_W, VIEW_H = 1440, 900
DSF = 6
ABOVE, BELOW = 160, 260
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/141.0.0.0 Safari/537.36")
BOT_TITLE = re.compile(r"(not a bot|prove your humanity|just a moment|verify you are human|attention required|"
                       r"access denied|are you a robot|checking your browser|security check|captcha|"
                       r"one more step|please wait while we verify|ddos-guard|request blocked)", re.I)
BOT_BODY = re.compile(r"(verify you are human|prove your humanity|are you a robot|press and hold|unusual traffic|"
                      r"complete the security check|making sure you(?:'|’)re not a bot|enable javascript and cookies to continue|"
                      r"blocked by network security|checking if the site connection is secure)", re.I)


def _frontier_strings() -> dict:
    """AD_HOSTS, HIDE_CSS, JS_CLEAN, JS_MEDIA from headlines.py — literal values only (ast), the module never runs."""
    want = {"AD_HOSTS", "HIDE_CSS", "JS_CLEAN", "JS_MEDIA"}
    got = {}
    try:
        tree = ast.parse((FRONTIER / "headlines.py").read_text())
        for node in tree.body:
            if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) \
                    and node.targets[0].id in want:
                got[node.targets[0].id] = ast.literal_eval(node.value)
    except Exception:                                       # noqa: BLE001 - the fallbacks below still clear a page
        pass
    got.setdefault("AD_HOSTS", ("doubleclick.net", "googlesyndication.com", "googletagservices.com", "adservice.google",
                                "amazon-adsystem.com", "taboola.com", "outbrain.com", "criteo.", "pubmatic.com"))
    got.setdefault("HIDE_CSS", "#onetrust-banner-sdk,#onetrust-consent-sdk,.qc-cmp2-container,#didomi-host,"
                               "div[id^='sp_message_container'],#CybotCookiebotDialog,#usercentrics-root"
                               "{display:none!important}html,body{overflow:visible!important}")
    got.setdefault("JS_CLEAN", "() => { for (const el of document.querySelectorAll('body *')) { const cs = getComputedStyle(el);"
                               " if (cs.position === 'fixed') el.style.setProperty('display', 'none', 'important');"
                               " if (cs.position === 'sticky') el.style.setProperty('position', 'static', 'important'); } }")
    got.setdefault("JS_MEDIA", "async () => []")
    return got


_S = _frontier_strings()
AD_HOSTS, HIDE_CSS, JS_CLEAN, JS_MEDIA = _S["AD_HOSTS"], _S["HIDE_CSS"], _S["JS_CLEAN"], _S["JS_MEDIA"]

# Find the headline element (headlines.py's JS_FIND scoring; it marks the element) and measure everything in DOCUMENT
# CSS px: the key span, every visual line, the standfirst, the styles, a picture behind the headline, a post's author/body.
JS_MEASURE = r"""
({ expect, keyRe, sel, post }) => {
  const norm = s => (s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const meta = p => (document.querySelector(`meta[property="${p}"], meta[name="${p}"]`) || {}).content || '';
  const vis = el => { const cs = getComputedStyle(el); const r = el.getBoundingClientRect();
                      return cs.display !== 'none' && cs.visibility !== 'hidden' && +cs.opacity > 0.05 && r.width > 0 && r.height > 0; };
  let hl = document.querySelector('[data-kyj-hl]');
  if (!hl && sel) hl = [...document.querySelectorAll(sel)].find(vis) || null;
  let match = 1;
  const target = norm(expect || meta('og:title') || document.title || '');
  const words = new Set(target.split(' ').filter(w => w.length > 2));
  if (!hl) {
    let best = null, bestScore = -1;
    const cands = [...document.querySelectorAll('h1, h2, [class*="headline" i], [class*="title" i], [itemprop="headline"]')]
      .filter(el => { const r = el.getBoundingClientRect(); const t = norm(el.innerText);
                      return r.width > 160 && r.height > 18 && t.length > 3 && t.length < 300 && vis(el); });
    for (const el of cands) {
      const t = norm(el.innerText), tw = t.split(' ').filter(w => w.length > 2);
      const overlap = tw.length ? tw.filter(w => words.has(w)).length / Math.max(tw.length, Math.min(words.size, 12)) : 0;
      const fs = parseFloat(getComputedStyle(el).fontSize) || 16;
      const top = el.getBoundingClientRect().top + scrollY;
      const score = overlap * 4 + (el.tagName === 'H1' ? 1.2 : 0) + Math.min(fs, 64) / 32 - Math.max(0, top - 1400) / 700;
      if (score > bestScore) { bestScore = score; best = el; }
    }
    hl = best;
  }
  if (!hl) return null;
  hl.setAttribute('data-kyj-hl', '1');
  { const tw = norm(hl.innerText).split(' ').filter(w => w.length > 2);
    match = tw.length && words.size ? tw.filter(w => words.has(w)).length / Math.max(tw.length, Math.min(words.size, 14)) : 0; }

  const textNodes = root => { const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); const out = []; let n, full = '';
    while ((n = w.nextNode())) { if (!n.textContent) continue; const pe = n.parentElement; if (pe && !vis(pe)) continue; out.push({ n, start: full.length }); full += n.textContent; }
    return { nodes: out, full }; };
  const at = (nodes, i, end) => { for (const x of nodes) { const L = x.n.textContent.length;
      if (end ? i <= x.start + L : i < x.start + L) return [x.n, i - x.start]; }
    const last = nodes[nodes.length - 1]; return [last.n, last.n.textContent.length]; };
  const docRect = q => ({ x: q.left + scrollX, y: q.top + scrollY, w: q.width, h: q.height });
  const linesOf = root => {
    const { nodes } = textNodes(root); const toks = [];
    for (const x of nodes) { const t = x.n.textContent, re = /\S+/g; let m;
      while ((m = re.exec(t))) { const r = document.createRange(); r.setStart(x.n, m.index); r.setEnd(x.n, m.index + m[0].length);
        const rs = [...r.getClientRects()].filter(q => q.width > 0.5 && q.height > 4);
        if (rs.length === 1) toks.push({ t: m[0], ...docRect(rs[0]) });
        else for (const q of rs) toks.push({ t: m[0] + '…', ...docRect(q) }); } }
    const lines = [];
    for (const k of toks) { const cy = k.y + k.h / 2;
      const L = lines.find(l => Math.abs(l.cy - cy) < Math.max(l.h, k.h) * 0.5);
      if (L) L.toks.push(k); else lines.push({ cy, h: k.h, toks: [k] }); }
    return lines.map(l => { l.toks.sort((a, b) => a.x - b.x);
      let text = ''; let prev = null;
      for (const k of l.toks) { text += (prev && k.x - (prev.x + prev.w) < 0.8) ? k.t : (prev ? ' ' : '') + k.t; prev = k; }
      const x0 = Math.min(...l.toks.map(k => k.x)), y0 = Math.min(...l.toks.map(k => k.y));
      const x1 = Math.max(...l.toks.map(k => k.x + k.w)), y1 = Math.max(...l.toks.map(k => k.y + k.h));
      return { text, x: x0, y: y0, w: x1 - x0, h: y1 - y0 }; }).sort((a, b) => a.y - b.y);
  };
  const style = el => { const cs = getComputedStyle(el);
    let bg = '', e = el;
    while (e && e.nodeType === 1) { const c = getComputedStyle(e).backgroundColor; if (c && !/rgba\(.*,\s*0\)$/.test(c) && c !== 'transparent') { bg = c; break; } e = e.parentElement; }
    let op = 1; e = el; while (e && e.nodeType === 1) { op *= +getComputedStyle(e).opacity || 0; e = e.parentElement; }
    return { font_family: cs.fontFamily, font_weight: cs.fontWeight, font_style: cs.fontStyle, font_size_css: parseFloat(cs.fontSize),
             line_height: cs.lineHeight, letter_spacing: cs.letterSpacing, text_transform: cs.textTransform, font_stretch: cs.fontStretch,
             color: cs.color, background_color: bg || 'rgb(255, 255, 255) (canvas default)', opacity: op }; };
  /* a picture behind the headline (hero-photo-over-headline layouts) */
  const heroBehind = el => {
    const r = el.getBoundingClientRect();
    for (const fx of [0.5, 0.15, 0.85]) {
      const x = r.left + r.width * fx, y = r.top + r.height * 0.5;
      if (x < 0 || y < 0 || x > innerWidth || y > innerHeight) continue;
      for (const e of document.elementsFromPoint(x, y)) {
        if (e === el || el.contains(e)) continue;
        if (['IMG', 'VIDEO', 'PICTURE', 'CANVAS'].includes(e.tagName)) return e.tagName.toLowerCase();
        const bi = getComputedStyle(e).backgroundImage, er = e.getBoundingClientRect();
        if (bi && bi.startsWith('url(') && er.width > 300 && er.height > 120) return 'background-image';
      }
    }
    return '';
  };
  const { nodes, full } = textNodes(hl);
  const keys = [];
  if (keyRe && nodes.length) {
    const re = new RegExp(keyRe, 'giu'); let m;
    while ((m = re.exec(full))) {
      if (!m[0]) { re.lastIndex++; continue; }
      const [sn, so] = at(nodes, m.index, false), [en, eo] = at(nodes, m.index + m[0].length, true);
      const r = document.createRange(); r.setStart(sn, so); r.setEnd(en, eo);
      const rs = [...r.getClientRects()].filter(q => q.width > 1 && q.height > 4).map(docRect);
      const merged = [];
      for (const q of rs) { const L = merged.find(l => Math.abs((l.y + l.h / 2) - (q.y + q.h / 2)) < Math.max(l.h, q.h) * 0.5);
        if (L) { const x0 = Math.min(L.x, q.x), x1 = Math.max(L.x + L.w, q.x + q.w), y0 = Math.min(L.y, q.y), y1 = Math.max(L.y + L.h, q.y + q.h);
                 Object.assign(L, { x: x0, y: y0, w: x1 - x0, h: y1 - y0 }); }
        else merged.push({ ...q }); }
      const host = sn.parentElement;
      keys.push({ text: m[0].replace(/\s+/g, ' '), rects: merged, one_line: merged.length === 1, style: host ? style(host) : null });
    }
  }
  const hb = hl.getBoundingClientRect(), hfs = parseFloat(getComputedStyle(hl).fontSize) || 30;
  const sfCands = [...document.querySelectorAll('p, h2, h3, div, span')]
    .filter(el => !hl.contains(el) && !el.contains(hl) && vis(el))
    .filter(el => { const r = el.getBoundingClientRect(); return r.top >= hb.bottom - 4 && r.top < hb.bottom + 220 && r.width > 240 && r.height > 12 && r.height < 260
                    && r.left < hb.right && r.right > hb.left; })
    .filter(el => { const t = (el.innerText || '').replace(/\s+/g, ' ').trim();
                    return t.length >= 40 && t.length <= 700 && !/^(by |updated|published|posted|\d{1,2}\s\w+\s\d{4}|share|listen|advertisement|see more of our coverage)/i.test(t)
                      && !/(published|updated):?\s/i.test(t.slice(0, 60))
                      && (parseFloat(getComputedStyle(el).fontSize) || 16) < hfs * 0.9; })
    .filter(el => ![...el.children].some(c => (c.innerText || '').trim().length > 0.9 * (el.innerText || '').trim().length && c.matches('p, h2, h3, div, span')));
  sfCands.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top);
  const sf = sfCands[0] || null;
  let postInfo = null;
  if (post) {
    let author = null, bestD = 1e9;
    for (const a of document.querySelectorAll('a[href*="/profile/"], a.hnuser, a[href^="user?id="], a[href*="/user/"], a[href*="/u/"]')) {
      const t = (a.innerText || '').trim(); if (!t || !vis(a)) continue;
      const r = a.getBoundingClientRect(); if (r.top < hb.top - 220 || r.top > hb.bottom + 320) continue;
      const d = Math.abs(r.top - hb.bottom); if (d < bestD) { bestD = d; author = a; } }
    let body = null;
    for (const el of document.querySelectorAll('p, div, span')) {
      if (hl.contains(el) || el.contains(hl) || !vis(el)) continue;
      const r = el.getBoundingClientRect(); if (r.top < hb.bottom || r.top > hb.bottom + 420 || r.left > hb.right || r.right < hb.left) continue;
      const t = (el.innerText || '').replace(/\s+/g, ' ').trim(); if (t.length < 80) continue;
      if ([...el.children].some(c => (c.innerText || '').trim().length > 0.9 * t.length)) continue;
      if (!body || r.top < body.getBoundingClientRect().top) body = el; }
    postInfo = { author: author ? { text: (author.innerText || '').trim().slice(0, 80), ...docRect(author.getBoundingClientRect()) } : null,
                 body: body ? { text: (body.innerText || '').replace(/\s+/g, ' ').trim().slice(0, 700), lines: linesOf(body).slice(0, 4) } : null };
  }
  const bodyText = (document.body.innerText || '');
  return {
    tag: hl.tagName, cls: (typeof hl.className === 'string' ? hl.className : '').slice(0, 120),
    text: (hl.innerText || '').replace(/\s+/g, ' ').trim(), match,
    og: meta('og:title'), site: meta('og:site_name'),
    date: meta('article:published_time') || meta('datePublished') || ((document.querySelector('time[datetime]') || {}).dateTime || ''),
    box: docRect(hl.getBoundingClientRect()), lines: linesOf(hl), keys, style: style(hl), hero: heroBehind(hl),
    standfirst: sf ? { text: (sf.innerText || '').replace(/\s+/g, ' ').trim(), box: docRect(sf.getBoundingClientRect()),
                       lines: linesOf(sf), style: style(sf) } : null,
    post: postInfo, pageH: document.documentElement.scrollHeight, body: bodyText.slice(0, 60000),
    walled: /(subscribe to continue|to continue reading|create a free account to continue|sign in to continue reading)/i.test(bodyText.slice(0, 6000)),
  };
}
"""

JS_EAGER = """() => { for (const im of document.images) { im.loading = 'eager';
  if (im.dataset && im.dataset.src && !im.src) im.src = im.dataset.src; } }"""
JS_IMGS_DONE = """(y) => [...document.images].filter(im => { const r = im.getBoundingClientRect();
  const top = r.top + scrollY; return top < y + 1200 && top + r.height > y - 500 && r.width > 40; }).every(im => im.complete)"""


def ink_box(im: np.ndarray, r: dict) -> dict:
    """The glyphs' own pixels inside a text rect (PNG px): connected components that cross the rect's middle band, so a
    descender of the line above or an ascender of the line below never stretches the box (i/j dots may be left out)."""
    x0, y0 = max(0, int(r["x"]) - 3), max(0, int(r["y"]) - 3)
    x1, y1 = min(im.shape[1], int(r["x"] + r["w"]) + 4), min(im.shape[0], int(r["y"] + r["h"]) + 4)
    crop = im[y0:y1, x0:x1].astype(np.int32)
    if crop.size == 0:
        return {}
    border = np.concatenate([crop[0], crop[-1], crop[:, 0], crop[:, -1]])
    vals, counts = np.unique(border.reshape(-1, 3), axis=0, return_counts=True)
    bg = vals[counts.argmax()]
    mask = np.abs(crop - bg).sum(axis=2) > 150
    H = crop.shape[0]
    mid0, mid1 = int(H * 0.40), int(H * 0.60)
    try:
        from scipy import ndimage
        lab, _n = ndimage.label(mask)
        keep = np.zeros_like(mask)
        for i, sl in enumerate(ndimage.find_objects(lab), start=1):
            if sl is not None and sl[0].start <= mid1 and sl[0].stop >= mid0:
                keep |= (lab == i)
    except Exception:                                       # noqa: BLE001 - no scipy: rows/cols of all ink
        keep = mask
    yy, xx = np.where(keep)
    if not len(xx):
        return {"bg_rgb": [int(v) for v in bg]}
    return {"x": x0 + int(xx.min()), "y": y0 + int(yy.min()), "w": int(xx.max() - xx.min() + 1),
            "h": int(yy.max() - yy.min() + 1), "bg_rgb": [int(v) for v in bg]}


def _domain(url: str) -> str:
    return re.sub(r"^www\.", "", re.sub(r"^https?://([^/]+).*", r"\1", url).lower())


def _fail(out: dict, why: str, page=None, shot: Path = None) -> dict:
    out["ok"] = False
    out["why"] = why
    if page is not None and shot is not None:
        try:
            page.screenshot(path=str(shot), type="jpeg", quality=55, scale="css")
        except Exception:                                   # noqa: BLE001
            pass
    return out


def capture(browser, url: str, out_png: Path, *, key_re: str, name_re: str = "", expect: str = "", sel: str = "",
            post: bool = False, dsf: int = DSF, above: int = ABOVE, below: int = BELOW, timeout_s: float = 30.0) -> dict:
    """Open `url`, find its headline (`expect` = the title the search reported; `sel` = a known headline selector),
    box `key_re` (a JS regex, flags giu) inside it and photograph the band around it to `out_png` at `dsf`.

    Returns the capture record (all rects in PNG px of out_png) or {"ok": False, "why": ...}. `name_re` is measured as
    well (extra_key_rects["name"]) and used to tell whether the headline names the person."""
    out = {"ok": False, "url": url, "domain": _domain(url)}
    ctx = browser.new_context(viewport={"width": VIEW_W, "height": VIEW_H}, device_scale_factor=dsf, user_agent=UA,
                              locale="en-US", color_scheme="light",
                              extra_http_headers={"Accept-Language": "en-US,en;q=0.9"})
    page = ctx.new_page()
    page.route("**/*", lambda route: route.abort()
               if any(h in route.request.url for h in AD_HOSTS) or route.request.resource_type == "media"
               else route.continue_())
    fail_jpg = out_png.with_suffix(".fail.jpg")
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=int(timeout_s * 1000))
        out["http_status"] = resp.status if resp else None
        if resp is not None and resp.status >= 400:
            return _fail(out, f"HTTP {resp.status}")
        title0 = page.title()
        if BOT_TITLE.search(title0 or ""):
            return _fail(out, f"bot check: {title0[:80]!r}", page, fail_jpg)          # skipped, never solved
        try:
            page.wait_for_load_state("load", timeout=8000)
        except Exception:                                   # noqa: BLE001 - slow trackers never finish
            pass
        page.add_style_tag(content=HIDE_CSS)
        page.wait_for_timeout(1200)
        page.evaluate(JS_CLEAN)
        page.wait_for_timeout(250)
        # Banners are hidden, never accepted. A dialog inside a closed component that hiding cannot reach is DECLINED.
        for label in ("Reject Optional Cookies", "Reject all", "Reject All", "Decline optional cookies"):
            try:
                btn = page.get_by_role("button", name=label, exact=True)
                if btn.count() and btn.first.is_visible():
                    btn.first.click(timeout=1500)
                    out["consent_declined"] = label
                    page.wait_for_timeout(400)
                    break
            except Exception:                               # noqa: BLE001
                pass
        if BOT_TITLE.search(page.title() or ""):
            return _fail(out, "bot check after load", page, fail_jpg)
        page.evaluate(JS_EAGER)
        page.evaluate("async () => { await document.fonts.ready; }")

        def measure(rx=key_re):
            return page.evaluate(JS_MEASURE, {"expect": expect, "keyRe": rx, "sel": sel, "post": post})

        m = measure()
        if not m:
            return _fail(out, "no headline element", page, fail_jpg)
        if BOT_BODY.search(m["body"][:4000]):
            return _fail(out, "bot check (page text)", page, fail_jpg)
        if m["walled"] and m["match"] < 0.5:
            return _fail(out, "paywall / sign-in wall", page, fail_jpg)
        if expect and m["match"] < 0.45:
            return _fail(out, f"the headline is something else: {m['text'][:90]!r}", page, fail_jpg)
        if not m["keys"]:
            return _fail(out, f"key not in the headline: {m['text'][:90]!r}", page, fail_jpg)
        page.evaluate("() => { const h = document.querySelector('[data-kyj-hl]'); if (h) h.scrollIntoView({block: 'center'}); }")
        page.wait_for_timeout(600)
        try:
            page.wait_for_function(JS_IMGS_DONE, arg=m["box"]["y"], timeout=5000)
        except Exception:                                   # noqa: BLE001
            pass
        try:
            out["posters"] = page.evaluate(JS_MEDIA, {"top": max(0, m["box"]["y"] - 600), "bottom": m["box"]["y"] + 900})
        except Exception:                                   # noqa: BLE001
            pass
        page.evaluate(JS_CLEAN)

        def clip_of(mm):
            ls = mm["lines"] or [mm["box"]]
            t = min(l["y"] for l in ls)
            b = max(l["y"] + l["h"] for l in ls)
            top = max(0, int(math.floor(t - above)))
            bottom = min(int(mm["pageH"]), int(math.ceil(b + below)))
            return {"x": 0, "y": top, "w": VIEW_W, "h": bottom - top}

        m = measure()
        clip = clip_of(m)
        for _ in range(4):                                  # the band at the top of the screen, until the layout holds
            page.evaluate(f"window.scrollTo(0, {clip['y']})")
            page.wait_for_timeout(500)
            page.evaluate(JS_CLEAN)                         # a header that turns fixed on scroll goes too
            page.evaluate("async () => { await document.fonts.ready; }")
            page.wait_for_timeout(250)
            m = measure()
            new = clip_of(m)
            stable = new["y"] == clip["y"] and abs(new["h"] - clip["h"]) <= 1
            clip = new
            if stable:
                break
        if not m["keys"]:
            return _fail(out, "key vanished after scrolling", page, fail_jpg)
        sy = page.evaluate("scrollY")
        vy = clip["y"] - sy
        out_png.parent.mkdir(parents=True, exist_ok=True)
        if 0 <= vy and vy + clip["h"] <= VIEW_H:
            page.screenshot(path=str(out_png), clip={"x": 0, "y": vy, "width": clip["w"], "height": clip["h"]})
            out["shot_mode"] = f"viewport, scrollY={sy}"
        else:
            page.screenshot(path=str(out_png), full_page=True,
                            clip={"x": 0, "y": clip["y"], "width": clip["w"], "height": clip["h"]})
            out["shot_mode"] = "full_page"
        m2 = measure()
        out["drift_after_shot"] = round(abs(m2["box"]["y"] - m["box"]["y"]) + abs(m2["box"]["x"] - m["box"]["x"]), 2)
        names = measure(name_re) if name_re and name_re != key_re else m

        def px(r):
            return {"x": round((r["x"] - clip["x"]) * dsf, 1), "y": round((r["y"] - clip["y"]) * dsf, 1),
                    "w": round(r["w"] * dsf, 1), "h": round(r["h"] * dsf, 1)}

        key = m["keys"][0]
        sf = m["standfirst"]
        from PIL import Image
        im = np.asarray(Image.open(out_png).convert("RGB"))
        key_rects = [{"text": key["text"], **px(r)} for r in key["rects"]]
        ink = [{"text": r["text"], **ink_box(im, r)} for r in key_rects]
        out.update({
            "ok": True, "final_url": page.url, "outlet": m["site"] or _domain(page.url), "domain": _domain(page.url),
            "date": m["date"], "og_title": m["og"], "headline_text": m["text"], "headline_tag": m["tag"],
            "headline_class": m["cls"], "headline_match": round(m["match"], 3),
            "standfirst_text": sf["text"] if sf else "", "dsf": dsf,
            "clip": clip, "png_size": [clip["w"] * dsf, clip["h"] * dsf],
            "key_rects": key_rects, "key_ink_rects": ink, "key_one_line": key["one_line"],
            "key_occurrences": len(m["keys"]),
            "line_rects": [{"text": l["text"], **px(l)} for l in m["lines"]],
            "standfirst_rects": [{"text": l["text"], **px(l)} for l in sf["lines"]] if sf else [],
            **{k: m["style"][k] for k in ("font_family", "font_weight", "font_style", "color", "background_color")},
            "font_size_css": m["style"]["font_size_css"], "line_height": m["style"]["line_height"],
            "text_transform": m["style"]["text_transform"], "font_stretch": m["style"]["font_stretch"],
            "headline_opacity": round(m["style"]["opacity"], 3),
            "key_style": key["style"], "standfirst_style": sf["style"] if sf else None,
            "headline_box_css": m["box"], "hero_behind_headline": m["hero"],
            "background_rgb_sampled": ink[0].get("bg_rgb") if ink else None,
            "extra_key_rects": {"name": [{"text": names["keys"][0]["text"], **px(r)} for r in names["keys"][0]["rects"]]}
            if names and names["keys"] else {},
            "body_text_sample": m["body"][:20000],
            "captured_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        })
        if post and m.get("post"):
            p = m["post"]
            if p.get("author"):
                out["header_rects"] = [{"name": "author", "text": p["author"]["text"], **px(p["author"])}]
            if p.get("body"):
                out["body_text"] = p["body"]["text"]
                out["body_rects"] = [{"text": l["text"], **px(l)} for l in p["body"]["lines"]]
                if not out["standfirst_rects"]:
                    out["standfirst_text"] = p["body"]["text"]
                    out["standfirst_rects"] = out["body_rects"][:2]
        return out
    except Exception as e:                                  # noqa: BLE001 - one page is never worth the batch
        out["trace"] = traceback.format_exc()[-600:]
        return _fail(out, f"{type(e).__name__}: {str(e)[:160]}", page, fail_jpg)
    finally:
        try:
            ctx.close()
        except Exception:                                   # noqa: BLE001
            pass
