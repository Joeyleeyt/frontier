#!/usr/bin/env python3
"""headlines.py — the HEADLINES DLC: real articles on screen, the headline highlighted.

When the narration states something a news story or a reference page backs up, the video
cuts to that page: a browser window rises in, the camera pushes in on the headline, a
yellow marker sweeps across it and the source is credited in the corner.

    python headlines.py show https://apnews.com/article/...          # one page, the headline marked
    python headlines.py show https://en.wikipedia.org/wiki/Apollo_11 --claim "landed on the Moon in July 1969"
    python headlines.py find "European Central Bank interest rates"  # what the news search finds
    python headlines.py check                                        # capture + page, errors reported

How it works
------------
* Search is free and needs no key: Bing News for news, Wikipedia for everything else.
  Claude picks the page that actually says what the narration says.
* The page is opened in the same Chromium that renders the graphics. Cookie banners,
  pop-ups, sticky bars and ad slots are hidden (never accepted), the headline is found
  and measured line by line, and only the part of the page around it is photographed.
* A page that shows a captcha, a paywall or a different headline is skipped — the next
  candidate is tried. The headline is never edited: the marker is laid over the real text.
"""

import base64
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
import zlib
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import urlparse

from PIL import Image
import numpy as np


def _claude_kind(engine, kind: str, job=None):
    """Token diet: `with _claude_kind(engine, "<kind>"):` names the kind of the Claude calls inside (the engine's
    claude_step, which meters them per kind); nothing on an engine without it."""
    cs = getattr(engine, "claude_step", None)
    if isinstance(cs, type):
        try:
            return cs(kind, job=job) if job is not None else cs(kind)
        except Exception:                                    # noqa: BLE001 - naming a call never stops it
            pass
    import contextlib
    return contextlib.nullcontext()


# ── token diet A/B (plan V5.4): a safety check on Claude Haiku 5.5 — default OFF, README-TOKENS.md ─────────────────────
# FRONTIER_TOKEN_AB_HAIKU_<KIND> (the check's claude_step kind in capitals, "." -> "_"; e.g. HAIKU_HEADLINES_CHECK,
# HAIKU_SOUNDBITES_CLEAN, HAIKU_SAME_PERSON) =1: that check asks claude-haiku-5-5. The API routes and Claude Code's text
# route take the model from the call; Claude Code's picture route takes it from the engine (make_video._cc_route, which
# reads the same switch where the engine says HAIKU_AB_PER_KIND, and FRONTIER_TOKEN_AB_HAIKU_CHECKS=1 for every check).
# On Claude Code older than 2.1.293 (no Haiku 5.5) the check keeps its model. A Haiku answer that raised or did not
# parse is asked again on today's model, so the check itself is never lost.
HAIKU_MODEL = "claude-haiku-5-5"
_AB_SAID: set = set()


def _token_ab(name: str) -> str:
    """A/B lever (make_video._token_ab): OFF unless FRONTIER_TOKEN_AB_<NAME> is set ("1"/"on" -> "1", any other word as
    it is, lower case); FRONTIER_TOKEN_DIET=0 = off. "" = off."""
    if os.environ.get("FRONTIER_TOKEN_DIET", "1").strip() == "0":
        return ""
    v = (os.environ.get(f"FRONTIER_TOKEN_AB_{name}") or "").strip().lower()
    if v in ("", "0", "off", "no", "false"):
        return ""
    return "1" if v in ("1", "on", "yes", "true") else v


def _ab_haiku(engine, kind: str, vision: bool = False):
    """The model this safety check asks under FRONTIER_TOKEN_AB_HAIKU_<KIND>=1 (Claude Haiku 5.5), or None (its model,
    as before)."""
    flag = "HAIKU_" + re.sub(r"[^A-Z0-9]+", "_", str(kind).upper()).strip("_")
    if _token_ab(flag) != "1":
        return None
    say = getattr(engine, "log", print)
    if str(getattr(engine, "CLAUDE_PROVIDER", "") or "").lower() == "claudecode" and not getattr(engine, "_HANDOFF_DIR", None):
        try:
            feats = engine.cc_features() if callable(getattr(engine, "cc_features", None)) else {}
        except Exception:                                    # noqa: BLE001 - not known: not assumed
            feats = {}
        if not (isinstance(feats, dict) and feats.get("haiku55")):
            if flag not in _AB_SAID:
                _AB_SAID.add(flag)
                say(f"Claude: FRONTIER_TOKEN_AB_{flag} needs Claude Code 2.1.293 or newer for Haiku 5.5 (`claude update`) "
                    f"— this check keeps its model")
            return None
        if vision and not getattr(engine, "HAIKU_AB_PER_KIND", False) and _token_ab("HAIKU_CHECKS") != "1" \
                and flag + ":route" not in _AB_SAID:
            _AB_SAID.add(flag + ":route")
            say(f"Claude: FRONTIER_TOKEN_AB_{flag} — Claude Code's picture route takes its model from the engine, which "
                f"does not route this check by itself yet; FRONTIER_TOKEN_AB_HAIKU_CHECKS=1 sends every safety check "
                f"to Haiku 5.5")
    return HAIKU_MODEL


def _ab_ask(ask, model, parsed):
    """ask(extra keyword arguments) -> the reply: on `model` (Haiku, _ab_haiku) first when it is set — today's call when
    that raised or its reply does not parse; just today's call when model is None."""
    if model:
        try:
            raw = ask({"model": model})
            if parsed(raw):
                return raw
        except (Exception, SystemExit):                      # noqa: BLE001 - today's model below
            pass
    return ask({})


HERE = Path(__file__).resolve().parent
ASSETS = HERE / "assets" / "headlines"
W, H, FPS = 1920, 1080, 30

# ════════════════════════════════════════════════════════════════════════════
# CAPTURE — open the page, clear it, find the headline, photograph around it
# ════════════════════════════════════════════════════════════════════════════
VIEW_W, VIEW_H, SCALE = 1440, 1000, 2
UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/128.0.0.0 Safari/537.36")

# Requests to these never leave the machine: the page loads faster and the photograph has no ads.
AD_HOSTS = ("doubleclick.net", "googlesyndication.com", "googletagservices.com", "adservice.google",
            "amazon-adsystem.com", "taboola.com", "outbrain.com", "criteo.", "pubmatic.com", "rubiconproject.com",
            "openx.net", "adnxs.com", "moatads.com", "scorecardresearch.com", "quantserve.com", "teads.tv",
            "sharethrough.com", "revcontent.com", "mgid.com", "zergnet.com", "yieldmo.com", "smartadserver.com",
            "adform.net", "casalemedia.com", "indexww.com", "3lift.com", "sonobi.com", "gumgum.com", "media.net",
            "adsafeprotected.com", "doubleverify.com", "connatix.com", "primis.tech", "powerinbox.com",
            "googleadservices.com", "securepubads", "prebid", "id5-sync.com", "sascdn.com", "optimizely.com",
            "piano.io", "tinypass.com", "cxense.com", "permutive.com", "chartbeat.com", "hotjar.com")

# Consent platforms, pop-ups and ad slots: hidden, never clicked. Declining by hiding is
# the most private choice there is — nothing is stored and nothing is agreed to.
HIDE_CSS = """
#onetrust-banner-sdk,#onetrust-consent-sdk,.onetrust-pc-dark-filter,.qc-cmp2-container,#qc-cmp2-ui,#didomi-host,
div[id^="sp_message_container"],#truste-consent-track,.truste_overlay,#CybotCookiebotDialog,#usercentrics-root,
.fc-consent-root,.fc-dialog-overlay,#cmpbox,#cmpbox2,.cmp-root,#cookie-law-info-bar,.cc-window,.cookie-notice,
[id*="cookie-banner" i],[class*="cookie-banner" i],[id*="consent-banner" i],[class*="consent-banner" i],
iframe[id^="google_ads"],div[id^="google_ads"],ins.adsbygoogle,[id^="div-gpt-ad"],[class*="ad-slot" i],
[class*="adslot" i],[data-ad-slot],[class*="taboola" i],[id^="taboola"],.OUTBRAIN,[class*="outbrain" i],
[class*="newsletter-popup" i],[class*="piano" i][class*="modal" i],[class*="tp-modal"],.tp-backdrop
{display:none!important;visibility:hidden!important}
html,body{overflow:visible!important}
*,*::before,*::after{animation:none!important;transition:none!important;scroll-behavior:auto!important}
"""

JS_CLEAN = r"""
() => {
  const vw = innerWidth, vh = innerHeight;
  const words = /(cookie|consent|privacy|gdpr|partners|advertis|subscribe|sign up|newsletter|accept all|reject all)/i;
  for (const el of document.querySelectorAll('body *')) {
    const cs = getComputedStyle(el);
    /* a consent dialog left its blur on the page */
    if (cs.filter && cs.filter.includes('blur')) el.style.setProperty('filter', 'none', 'important');
    if (cs.position === 'fixed' || cs.position === 'sticky') {
      const r = el.getBoundingClientRect();
      /* a sticky site header scrolls away with the page like it would on paper */
      if (cs.position === 'sticky' && r.top < 160 && r.height < 180) { el.style.setProperty('position', 'static', 'important'); continue; }
      el.style.setProperty('display', 'none', 'important');
      continue;
    }
    const role = el.getAttribute('role'), modal = el.getAttribute('aria-modal');
    if ((role === 'dialog' || role === 'alertdialog' || modal === 'true') && words.test(el.innerText || '')) {
      el.style.setProperty('display', 'none', 'important');
    }
  }
  /* empty grey boxes an ad would have filled */
  for (const el of document.querySelectorAll('div, section, aside, figure')) {
    const t = (el.innerText || '').trim().toLowerCase();
    if ((t === 'advertisement' || t === 'ad' || t === 'sponsored' || t === 'anzeige' || t === 'reklama') &&
        el.getBoundingClientRect().height > 40) el.style.setProperty('display', 'none', 'important');
  }
  /* a consent dialog inside a web component (Reddit's) sits in a shadow root that body * never reaches */
  const inShadow = (root, depth) => { if (depth > 6) return; for (const el of root.querySelectorAll('*')) {
    if (!el.shadowRoot) continue;
    const text = el.shadowRoot.textContent || '';
    if (words.test(text) && [...el.shadowRoot.querySelectorAll('*')].some(x => ['fixed', 'sticky'].includes(getComputedStyle(x).position))) {
      el.style.setProperty('display', 'none', 'important'); continue; }
    inShadow(el.shadowRoot, depth + 1); } };
  inShadow(document, 0);
  /* ...or found by its own buttons: from "Accept all" up to the box floating over the page, across shadow roots */
  const buttons = [];
  const gather = (root, depth) => { if (depth > 6) return; for (const el of root.querySelectorAll('*')) {
    if (el.matches('button, [role=button], a') && /^(accept all|reject all|reject optional cookies|allow all)$/i.test((el.textContent || '').trim())) buttons.push(el);
    if (el.shadowRoot) gather(el.shadowRoot, depth + 1); } };
  gather(document, 0);
  for (const b of buttons) {
    let el = b, hops = 0;
    while (el && hops++ < 40) {
      const cs = el.nodeType === 1 ? getComputedStyle(el) : null;
      if (cs && (cs.position === 'fixed' || cs.position === 'absolute') && el.getBoundingClientRect().width > 200) {
        el.style.setProperty('display', 'none', 'important'); break; }
      el = el.parentElement || (el.getRootNode && el.getRootNode().host) || null;
    }
  }
  document.documentElement.style.setProperty('overflow', 'visible', 'important');
  document.body.style.setProperty('overflow', 'visible', 'important');
}
"""

JS_FIND = r"""
(expect) => {
  const norm = s => (s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const meta = p => (document.querySelector(`meta[property="${p}"], meta[name="${p}"]`) || {}).content || '';
  const og = meta('og:title') || document.title || '';
  const target = norm(expect || og);
  const words = new Set(target.split(' ').filter(w => w.length > 2));
  let best = null, bestScore = -1;
  const cands = [...document.querySelectorAll('h1, h2, [class*="headline" i], [class*="title" i], [itemprop="headline"]')]
    .filter(el => { const r = el.getBoundingClientRect(); const t = norm(el.innerText);
                    return r.width > 160 && r.height > 18 && t.length > 3 && t.length < 300 && getComputedStyle(el).visibility !== 'hidden'; });
  for (const el of cands) {
    const t = norm(el.innerText), tw = t.split(' ').filter(w => w.length > 2);
    const overlap = tw.length ? tw.filter(w => words.has(w)).length / Math.max(tw.length, Math.min(words.size, 12)) : 0;
    const fs = parseFloat(getComputedStyle(el).fontSize) || 16;
    const top = el.getBoundingClientRect().top + scrollY;
    const score = overlap * 4 + (el.tagName === 'H1' ? 1.2 : 0) + Math.min(fs, 64) / 32 - Math.max(0, top - 1400) / 700;
    if (score > bestScore) { bestScore = score; best = el; }
  }
  if (!best) return null;
  best.scrollIntoView({ block: 'center' });
  const range = document.createRange();
  range.selectNodeContents(best);
  const lines = [];
  for (const q of range.getClientRects()) {
    if (q.width < 4 || q.height < 6) continue;
    const y = q.top + scrollY, h = q.height, x = q.left + scrollX;
    const same = lines.find(l => Math.abs((l.y + l.h / 2) - (y + h / 2)) < h * 0.5);
    if (same) { const x1 = Math.min(same.x, x), x2 = Math.max(same.x + same.w, x + q.width); same.x = x1; same.w = x2 - x1;
                const y1 = Math.min(same.y, y), y2 = Math.max(same.y + same.h, y + h); same.y = y1; same.h = y2 - y1; }
    else lines.push({ x, y, w: q.width, h });
  }
  lines.sort((a, b) => a.y - b.y);
  const r = best.getBoundingClientRect();
  const text = best.innerText.replace(/\s+/g, ' ').trim();
  const tw = norm(text).split(' ').filter(w => w.length > 2);
  const match = tw.length && words.size ? tw.filter(w => words.has(w)).length / Math.max(tw.length, words.size) : 0;
  const body = (document.body.innerText || '').slice(0, 4000).toLowerCase();
  return {
    text, tag: best.tagName, match, og, site: meta('og:site_name'),
    date: meta('article:published_time') || meta('datePublished') || ((document.querySelector('time[datetime]') || {}).dateTime || ''),
    box: { x: r.left + scrollX, y: r.top + scrollY, w: r.width, h: r.height },
    fontSize: parseFloat(getComputedStyle(best).fontSize), lines,
    pageH: document.documentElement.scrollHeight,
    walled: /(verify you are human|are you a robot|unusual traffic|press and hold|access denied|subscribe to continue|to continue reading)/.test(body),
  };
}
"""


# The line in the ARTICLE that states the claim — for a reference page, whose headline is only
# the subject's name ("Vasco da Gama"), this is the part worth highlighting.
JS_SENTENCE = r"""
(claim) => {
  const norm = s => (s || '').toLowerCase().normalize('NFKD').replace(/[̀-ͯ]/g, '').replace(/[^\p{L}\p{N}]+/gu, ' ').trim();
  const stop = new Set('the and for that with was were are from this have has had his her its their into than then which who what when where after before about over also but not all one two its she him they them there these those been being would could should will just only very more most some such what while were thus upon unto jako jsou bylo byla byly ktery ktera ktere tak pro nebo jeho jeji jejich kdyz jenz take pouze velmi'.split(' '));
  const want = new Set(norm(claim).split(' ').filter(w => w.length > 2 && !stop.has(w)));
  const nums = (claim.match(/\d{3,4}/g) || []);
  const root = document.querySelector('#mw-content-text, article, main, [role="main"]') || document.body;
  const paras = [...root.querySelectorAll('p')].filter(p => (p.innerText || '').trim().length > 60).slice(0, 45);
  let best = null;
  for (const p of paras) {
    const text = p.textContent, re = /[^.!?]+(?:[.!?]+(?=\s|$)|$)/g;
    let m;
    while ((m = re.exec(text))) {
      const sentence = m[0];
      if (sentence.trim().length < 30) continue;
      const toks = norm(sentence).split(' ');
      const stems = new Set(toks.map(w => w.slice(0, 6)));
      let hit = 0;
      for (const w of want) if (stems.has(w.slice(0, 6))) hit++;
      let score = hit / Math.max(4, want.size);
      for (const n of nums) if (sentence.includes(n)) score += 0.25;
      if (!best || score > best.score) best = { p, start: m.index, end: m.index + sentence.length, score, text: sentence.trim() };
      if (m[0].length === 0) break;
    }
  }
  if (!best || best.score < 0.34) return null;
  const lead = best.p.textContent.slice(best.start).match(/^\s*/)[0].length;
  const S = best.start + lead, E = best.end;
  const walker = document.createTreeWalker(best.p, NodeFilter.SHOW_TEXT);
  let pos = 0, n, sn = null, so = 0, en = null, eo = 0;
  while ((n = walker.nextNode())) {
    const len = n.textContent.length;
    if (!sn && pos + len > S) { sn = n; so = S - pos; }
    if (pos + len >= E) { en = n; eo = E - pos; break; }
    pos += len;
  }
  if (!sn || !en) return null;
  best.p.scrollIntoView({ block: 'center' });
  const range = document.createRange();
  range.setStart(sn, so); range.setEnd(en, eo);
  const lines = [];
  for (const q of range.getClientRects()) {
    if (q.width < 3 || q.height < 6) continue;
    const y = q.top + scrollY, h = q.height, x = q.left + scrollX;
    const same = lines.find(l => Math.abs((l.y + l.h / 2) - (y + h / 2)) < h * 0.5);
    if (same) { const x1 = Math.min(same.x, x), x2 = Math.max(same.x + same.w, x + q.width); same.x = x1; same.w = x2 - x1;
                const y1 = Math.min(same.y, y), y2 = Math.max(same.y + same.h, y + h); same.y = y1; same.h = y2 - y1; }
    else lines.push({ x, y, w: q.width, h });
  }
  lines.sort((a, b) => a.y - b.y);
  if (!lines.length) return null;
  const x0 = Math.min(...lines.map(l => l.x)), y0 = lines[0].y, x1 = Math.max(...lines.map(l => l.x + l.w)), y1 = Math.max(...lines.map(l => l.y + l.h));
  return { text: best.text, score: best.score, lines, box: { x: x0, y: y0, w: x1 - x0, h: y1 - y0 },
           pageH: document.documentElement.scrollHeight };
}
"""

# A video player never draws in a headless browser — no H.264, no autoplay, its media blocked —
# so a story that leads with a video photographs as a black box with a spinner. A reader sees
# the video's poster there: the player's own poster goes in, else, for the lead player, the
# picture the article shares itself with (og:image). A player already showing a picture is left alone.
JS_MEDIA = r"""
async ({ top, bottom }) => {
  const PLAYER = /(^|[\s_-])(video|player|jwplayer|jw-|brightcove|vjs|jasper|kaltura|vimeo|youtube|dailymotion|connatix|anvato)/i;
  const meta = n => ((document.querySelector(`meta[property="${n}"], meta[name="${n}"]`) || {}).content || '');
  const share = meta('og:image') || meta('twitter:image');
  const cands = [];
  for (const el of document.querySelectorAll('video, iframe, div, figure, section')) {
    const name = (typeof el.className === 'string' ? el.className : '') + ' ' + el.id;
    if (!(el.tagName === 'VIDEO' || el.tagName === 'IFRAME' || PLAYER.test(name))) continue;
    const r = el.getBoundingClientRect(), y = r.top + scrollY, cs = getComputedStyle(el);
    if (r.width < 320 || r.height < 180 || y > bottom || y + r.height < top) continue;
    if (cs.display === 'none' || cs.visibility === 'hidden' || +cs.opacity < 0.1) continue;
    cands.push(el);
  }
  const size = el => el.getBoundingClientRect();
  /* the outermost box of each player: the one that is the player's size */
  const slots = cands.filter(el => !cands.some(o => o !== el && o.contains(el) &&
      Math.abs(size(o).width - size(el).width) < 4 && Math.abs(size(o).height - size(el).height) < 40))
    .sort((a, b) => size(a).top - size(b).top);
  const painted = el => {
    const r = size(el), area = r.width * r.height;
    for (const im of el.querySelectorAll('img')) {
      const q = im.getBoundingClientRect(), cs = getComputedStyle(im);
      if (im.complete && im.naturalWidth > 64 && q.width * q.height > area * 0.5 && cs.visibility !== 'hidden' && +cs.opacity > 0.5) return true;
    }
    return [...el.querySelectorAll('video')].some(v => v.readyState >= 2);
  };
  const posterOf = el => {
    const v = el.tagName === 'VIDEO' ? el : el.querySelector('video[poster]');
    if (v && v.poster) return v.poster;
    const p = el.matches('[data-poster]') ? el : el.querySelector('[data-poster]');
    if (p) return p.getAttribute('data-poster');
    const jw = el.matches('[data-jw-media_id]') ? el : el.querySelector('[data-jw-media_id]');
    if (jw) return `https://cdn.jwplayer.com/v2/media/${jw.getAttribute('data-jw-media_id')}/poster.jpg?width=1280`;
    for (const d of el.querySelectorAll('.jw-preview, .vjs-poster, [class*="poster" i]')) {
      const m = getComputedStyle(d).backgroundImage.match(/url\(["']?(.*?)["']?\)/);
      if (m) return m[1];
    }
    return '';
  };
  const load = src => new Promise(res => {
    if (!src) return res('');
    const im = new Image();
    const t = setTimeout(() => res(''), 6000);
    im.onload = () => { clearTimeout(t); res(im.naturalWidth > 64 ? src : ''); };
    im.onerror = () => { clearTimeout(t); res(''); };
    im.src = src;
  });
  const filled = [];
  let lead = true;
  for (const el of slots) {
    if (painted(el)) { lead = false; continue; }
    const src = (await load(posterOf(el))) || (lead ? await load(share) : '');
    lead = false;
    if (!src) continue;
    if (getComputedStyle(el).position === 'static') el.style.setProperty('position', 'relative', 'important');
    const im = document.createElement('img');
    im.style.cssText = 'position:absolute!important;left:0!important;top:0!important;width:100%!important;' +
      'height:100%!important;max-width:none!important;margin:0!important;object-fit:cover!important;' +
      'display:block!important;opacity:1!important;z-index:2147483000!important';
    await new Promise(r => { im.onload = im.onerror = r; im.src = src; });
    el.appendChild(im);
    filled.push({ src: src.slice(0, 100), w: Math.round(size(el).width), h: Math.round(size(el).height) });
  }
  return filled;
}
"""


GENERIC_PAGE = re.compile(r"/(?:readingroom|search|results|index(?:\.\w+)?|home|document-type(?:/[^/]*)?|collections?(?:/[^/]*)?|library|archive|archives)/?$", re.I)


def _named_url(m: dict) -> str:
    """The moment's own page address, unless it is only a site's front page, search page or list of collections (the
    DECLASSIFIED test showed the CIA reading room's welcome page, its line marked, as a source): "" sends it to the search."""
    url = str(m.get("url") or "")
    if not url.startswith("http"):
        return ""
    path = urlparse(url).path
    return "" if (not path.strip("/") or GENERIC_PAGE.search(path)) else url


def _domain(url: str) -> str:
    return re.sub(r"^www\.", "", urlparse(url).netloc.lower())


def _fold(s) -> str:
    s = unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def capture(url: str, out_png: Path, expect: str = "", browser=None, claim: str = "") -> dict:
    """Open `url`, clear it and photograph the part around its headline — or, with a
    `claim`, around the sentence in the article that states it, when there is one.

    Returns {ok, url, domain, site, date, text, target, lines (image px), img_w, img_h} or
    {ok: False, why}. `expect` is the headline the search said this page has: a page
    whose headline turns out to be something else (a live blog that moved on) is refused."""
    from playwright.sync_api import sync_playwright
    own = browser is None
    pw = None
    if own:
        import motion
        with motion._PW_START:
            pw = sync_playwright().start()
        browser = pw.chromium.launch(args=["--disable-gpu", "--force-color-profile=srgb"])
    ctx = browser.new_context(viewport={"width": VIEW_W, "height": VIEW_H}, device_scale_factor=SCALE,
                              user_agent=UA, locale="en-US", color_scheme="light")
    page = ctx.new_page()
    page.route("**/*", lambda route: route.abort()
               if any(h in route.request.url for h in AD_HOSTS) or route.request.resource_type == "media"
               else route.continue_())
    out = {"ok": False, "url": url, "domain": _domain(url)}
    try:
        resp = page.goto(url, wait_until="domcontentloaded", timeout=30000)
        if resp is not None and resp.status >= 400:
            out["why"] = f"HTTP {resp.status}"
            return out
        try:
            page.wait_for_load_state("load", timeout=9000)
        except Exception:                                   # noqa: BLE001 - slow trackers never finish
            pass
        page.add_style_tag(content=HIDE_CSS)
        page.wait_for_timeout(1300)
        # a consent dialog the page draws inside a closed web component cannot be hidden from outside: the
        # privacy-preserving answer (reject what is optional) closes it — never "accept"
        for label in ("Reject Optional Cookies", "Reject all", "Reject All", "Decline optional cookies"):
            try:
                btn = page.get_by_role("button", name=label, exact=True)
                if btn.count() and btn.first.is_visible():
                    btn.first.click(timeout=1500)
                    page.wait_for_timeout(400)
                    break
            except Exception:                               # noqa: BLE001 - no dialog is the usual case
                pass
        page.evaluate(JS_CLEAN)
        page.wait_for_timeout(250)
        found = page.evaluate(JS_FIND, expect or "")
        if not found:
            out["why"] = "no headline on the page"
            return out
        if found["walled"] and found["match"] < 0.5:
            out["why"] = "a wall (captcha, paywall or 'access denied')"
            return out
        if expect and found["match"] < 0.45:
            out["why"] = f"the headline is something else: {found['text'][:90]!r}"
            return out
        target, kind = found, "headline"
        if claim:
            sent = page.evaluate(JS_SENTENCE, claim)
            if sent:
                target, kind = sent, "sentence"
        # Pictures below the first screen load only when scrolled to: ask for them now and
        # give them a moment, or the photograph has empty frames where the images go.
        page.evaluate("""() => { for (const im of document.images) { im.loading = 'eager';
                          if (im.dataset && im.dataset.src && !im.src) im.src = im.dataset.src; } }""")
        try:
            page.wait_for_function("""(y) => [...document.images].filter(im => { const r = im.getBoundingClientRect();
                                        const top = r.top + scrollY; return top < y + 1500 && top + r.height > y - 400 && r.width > 40; })
                                        .every(im => im.complete)""", arg=target["box"]["y"], timeout=6000)
        except Exception:                                   # noqa: BLE001 - a slow image is not worth the page
            pass
        try:
            y0 = max(0, target["box"]["y"] - 400)
            out["posters"] = page.evaluate(JS_MEDIA, {"top": y0, "bottom": y0 + 1600})
        except Exception:                                   # noqa: BLE001 - a black player is not worth the page
            pass
        page.evaluate(JS_CLEAN)                             # the scroll can bring new pop-ups
        if kind == "sentence":
            target = page.evaluate(JS_SENTENCE, claim) or target   # images that arrived may have moved the text
        box = target["box"]
        above = 300 if kind == "headline" else 380
        top = max(0, int(box["y"] - above))
        height = int(min(1500, box["h"] + above + 640, target["pageH"] - top))
        page.screenshot(path=str(out_png), full_page=True, clip={"x": 0, "y": top, "width": VIEW_W, "height": height})
        lines = [{"x": l["x"] * SCALE, "y": (l["y"] - top) * SCALE, "w": l["w"] * SCALE, "h": l["h"] * SCALE}
                 for l in target["lines"] if l["y"] + l["h"] > top]
        out.update({"ok": True, "text": found["text"], "target": kind, "quote": target["text"] if kind == "sentence" else "",
                    "site": found["site"], "date": found["date"], "match": round(found["match"], 3),
                    "lines": lines, "img_w": VIEW_W * SCALE, "img_h": height * SCALE})
        return out
    except Exception as e:                                  # noqa: BLE001 - one page is never worth the video
        out["why"] = f"{type(e).__name__}: {str(e)[:160]}"
        return out
    finally:
        ctx.close()
        if own:
            browser.close()
            pw.stop()


# ════════════════════════════════════════════════════════════════════════════
# THE WINDOW — the photograph under a browser bar, as one picture
# ════════════════════════════════════════════════════════════════════════════
BAR_H = 64          # CSS px of the browser bar, doubled in the picture


def _font(name: str, size: int):
    from PIL import ImageFont
    f = HERE / "assets" / "fonts" / name
    try:
        return ImageFont.truetype(str(f), size)
    except OSError:
        return ImageFont.load_default()


def compose_window(png: Path, info: dict, out_jpg: Path) -> dict:
    """The capture with a plain browser bar on top (dots, a padlock, the address), saved as
    one JPEG. Returns the picture's size and the headline lines moved under the bar."""
    from PIL import Image, ImageDraw
    shot = Image.open(png).convert("RGB")
    s = SCALE
    bar = BAR_H * s
    win = Image.new("RGB", (shot.width, shot.height + bar), (255, 255, 255))
    win.paste(shot, (0, bar))
    d = ImageDraw.Draw(win)
    d.rectangle([0, 0, win.width, bar], fill=(236, 238, 241))
    d.line([0, bar - 1, win.width, bar - 1], fill=(212, 215, 220), width=2)
    for i, c in enumerate(((255, 95, 87), (254, 188, 46), (40, 200, 64))):
        cx, cy, r = (30 + i * 24) * s, bar // 2, 7 * s
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c)
    x0, x1 = 200 * s, min(win.width - 200 * s, 1240 * s)
    d.rounded_rectangle([x0, 14 * s, x1, bar - 14 * s], radius=18 * s, fill=(255, 255, 255))
    # a small padlock, then the address in the channel-neutral UI face
    lx, ly = x0 + 22 * s, bar // 2
    d.rounded_rectangle([lx - 6 * s, ly - 2 * s, lx + 6 * s, ly + 8 * s], radius=2 * s, fill=(95, 99, 104))
    d.arc([lx - 4 * s, ly - 10 * s, lx + 4 * s, ly + 2 * s], 180, 360, fill=(95, 99, 104), width=2 * s)
    host = info.get("domain") or _domain(info.get("url", ""))
    path = urlparse(info.get("url", "")).path.rstrip("/")
    d.text((lx + 20 * s, ly), host, font=_font("Inter-SemiBold.ttf", 17 * s), fill=(32, 33, 36), anchor="lm")
    tw = d.textlength(host, font=_font("Inter-SemiBold.ttf", 17 * s))
    if path:
        room = x1 - (lx + 20 * s + tw) - 24 * s
        f2 = _font("Inter-SemiBold.ttf", 17 * s)
        shown = path
        while shown and d.textlength(shown, font=f2) > room:
            shown = shown[:-2]
        if shown != path and len(shown) > 3:
            shown = shown[:-1] + "…"
        if shown:
            d.text((lx + 20 * s + tw, ly), shown, font=f2, fill=(128, 134, 139), anchor="lm")
    win.save(out_jpg, "JPEG", quality=90, optimize=True)
    lines = [dict(l, y=l["y"] + bar) for l in info["lines"]]
    return {"img_w": win.width, "img_h": win.height, "lines": lines, "dark": _is_dark(win, lines)}


def _is_dark(img, lines: list) -> bool:
    """White type on a dark header (AP does this). A multiplied marker would only turn the
    letters yellow, so a dark page gets a lit bar behind the words and a line under them."""
    if not lines:
        return False
    from PIL import Image, ImageStat
    if not hasattr(img, "crop"):
        img = Image.open(img)
    x0, y0 = int(min(l["x"] for l in lines)), int(min(l["y"] for l in lines))
    x1, y1 = int(max(l["x"] + l["w"] for l in lines)), int(max(l["y"] + l["h"] for l in lines))
    if x1 <= x0 or y1 <= y0:
        return False
    return ImageStat.Stat(img.crop((x0, y0, x1, y1)).convert("L")).mean[0] < 110


# ════════════════════════════════════════════════════════════════════════════
# PAGE + RENDER
# ════════════════════════════════════════════════════════════════════════════
SKINS = {
    "default": {"marker": "rgba(242,208,39,0.86)", "dim": "6,8,12", "bg": "#07080a",
                "vignette": "radial-gradient(ellipse 70% 68% at 50% 46%, transparent 38%, rgba(0,0,0,.78) 100%)",
                "creditInk": "#ffffff", "creditSoft": "rgba(255,255,255,.62)"},
}
# autostyle v2 — a skin per title (look.headlines.skin, lookreg/objects.py describes them for the brain). A skin picks
# its own ways onto the page ("variants", rotated per page instead of by the job's name) and is drawn by
# assets/headlines/v2.js; "default" stays exactly today's page.js. "fonts" are embedded for the credit line.
SKINS.update({
    # fix round 10-03: both looked like today's skin once the camera was in close — the page itself now carries the
    # skin (newsprint: grey soft paper with its fibre and a falloff; desk lamp: the lamp lights the headline and the
    # rest of the page sinks into a warm dark, in the close-up too)
    "newsprint_dark": {
        "marker": "rgba(214,178,96,0.6)", "dim": "4,4,5", "bg": "#060607",
        "vignette": "radial-gradient(ellipse 66% 64% at 50% 46%, transparent 34%, rgba(0,0,0,.86) 100%)",
        "creditInk": "#ECE6D8", "creditSoft": "rgba(236,230,216,.6)", "variants": ["scan", "paper"],
        "page": "grayscale(1) sepia(.32) contrast(.94) brightness(.8)", "bgFilter": "blur(34px) brightness(.18) grayscale(1)",
        "desk": "radial-gradient(ellipse at 45% 40%, #26241f 0%, #131210 60%, #070707 100%)",
        "paperTex": 0.55, "pageVig": "radial-gradient(ellipse 78% 84% at 50% 45%, rgba(0,0,0,0) 48%, rgba(20,16,10,.42) 100%)",
        "mark": "highlighter", "markBlend": "multiply", "grain": 0.085, "ghost": False, "sheen": False, "dimA": 0.5,
        "creditFont": "700 25px/1.2 'Courier Prime', 'Courier New', monospace", "fonts": ["Courier Prime"],
        "press": {"page": "grayscale(1) sepia(.3) contrast(1.0) brightness(.84)", "grain": 0.11}},
    "desk_lamp": {
        "marker": "rgba(255,186,64,0.7)", "dim": "10,7,4", "bg": "#0b0806",
        "vignette": "radial-gradient(ellipse 58% 56% at 42% 40%, transparent 30%, rgba(0,0,0,.84) 100%)",
        "creditInk": "#F3E6CF", "creditSoft": "rgba(243,230,207,.62)", "variants": ["paper"],
        "page": "sepia(.34) saturate(.86) contrast(1.04) brightness(.96)",
        "desk": "repeating-linear-gradient(97deg, rgba(0,0,0,0) 0px, rgba(0,0,0,.10) 3px, rgba(0,0,0,0) 9px, "
                "rgba(255,220,170,.035) 14px, rgba(0,0,0,0) 22px), "
                "radial-gradient(ellipse 72% 62% at 38% 32%, #4b3825 0%, #251a11 46%, #0a0705 100%)",
        "lamp": "radial-gradient(ellipse 46% 50% at 46% 40%, rgba(255,214,150,.85) 0%, rgba(255,190,110,.35) 45%, rgba(0,0,0,0) 72%)",
        "lampShade": "radial-gradient(ellipse 62% 66% at 46% 42%, #FFFFFF 34%, #96704A 72%, #30200F 100%)",
        "mark": "highlighter", "markBlend": "multiply", "grain": 0.06, "ghost": False, "sheen": False, "dimA": 0.2,
        "creditFont": "500 32px/1.2 'EB Garamond', Georgia, serif", "fonts": ["EB Garamond"],
        "press": {"page": "sepia(.3) saturate(.8) contrast(1.06) brightness(.95)", "grain": 0.08,
                  "desk": "radial-gradient(ellipse 72% 62% at 38% 32%, #3a2b1d 0%, #1c140d 50%, #070504 100%)"}},
    "clean_web": {
        "marker": "#2F6FEB", "dim": "246,247,249", "bg": "#E8EBEF",
        "vignette": "radial-gradient(ellipse 80% 76% at 50% 46%, transparent 52%, rgba(20,24,30,.16) 100%)",
        "creditInk": "#1D2229", "creditSoft": "rgba(29,34,41,.6)", "variants": ["window", "scan"], "light": True,
        "bgFilter": "blur(44px) brightness(1.22) saturate(.35)", "mark": "underline", "grain": 0.0, "ghost": False,
        "sheen": False, "dimA": 0.5, "creditFont": "600 28px/1.2 'Inter SemiBold', Inter, sans-serif",
        "creditShadow": "none", "fonts": ["Inter SemiBold"]},
    "microfilm": {
        "marker": "rgba(190,255,230,0.92)", "dim": "0,0,0", "bg": "#020303",
        "vignette": "radial-gradient(ellipse 62% 62% at 50% 47%, transparent 36%, rgba(0,0,0,.9) 100%)",
        "creditInk": "#CFEDE4", "creditSoft": "rgba(207,237,228,.6)", "variants": ["scan"],
        "page": "grayscale(1) invert(1) contrast(1.32) brightness(.86) sepia(.35) hue-rotate(118deg) saturate(.55)",
        "bgFilter": "blur(30px) brightness(.12)", "mark": "box", "boxFill": "rgba(190,255,230,.10)",
        "scan": "rgba(200,255,238,.42)", "reader": True, "grain": 0.13, "ghost": False, "sheen": False, "dimA": 0.5,
        "creditFont": "400 24px/1.2 'Courier Prime', 'Courier New', monospace", "fonts": ["Courier Prime"],
        "press": {"page": "grayscale(1) invert(1) contrast(1.3) brightness(.86) sepia(.35) hue-rotate(118deg) saturate(.55)",
                  "grain": 0.14}},
    "red_pen": {
        "marker": "rgba(200,50,31,0.9)", "dim": "8,8,10", "bg": "#08090a",
        "vignette": "radial-gradient(ellipse 70% 68% at 50% 46%, transparent 38%, rgba(0,0,0,.78) 100%)",
        "creditInk": "#ffffff", "creditSoft": "rgba(255,255,255,.62)", "variants": ["paper", "scan"],
        "page": "sepia(.1) saturate(.92) contrast(1.03) brightness(.98)",
        "desk": "radial-gradient(ellipse at 45% 40%, #2c2f34 0%, #17191c 60%, #08090a 100%)",
        "mark": "pen", "pen": "#B8291D", "grain": 0.05, "ghost": False, "sheen": False, "dimA": 0.3,
        # an old newspaper keeps today's press look: framed tight on a headline + deck box, the pen's strokes ran off the
        # frame and over the body text (review 10-03) — the paper itself is the graphic there
        "press": {}},
})
SKIN_IDS = tuple(SKINS)


def _v2_js_crc() -> int:
    """crc32 of assets/headlines/v2.js — part of a skinned page's stamp, so a renderer change re-renders it."""
    try:
        return zlib.crc32((ASSETS / "v2.js").read_bytes())
    except OSError:
        return 0

_PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>__FONTS__
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:__W__px;height:__H__px;overflow:hidden;background:__BG__}
#stage{position:relative;width:__W__px;height:__H__px;overflow:hidden;background:__BG__}
#bg{position:absolute;left:-6%;top:-6%;width:112%;height:112%;object-fit:cover;
  filter:blur(34px) brightness(.30) saturate(.75);transform-origin:50% 45%}
#win{position:absolute;left:0;top:0;border-radius:18px;overflow:hidden;background:#fff;
  box-shadow:0 60px 140px rgba(0,0,0,.65),0 0 0 1px rgba(255,255,255,.08);will-change:transform}
#shot,#dof{position:absolute;left:0;top:0;width:100%;height:100%;display:block}
#dof{filter:blur(7px);opacity:0;will-change:opacity;pointer-events:none}
.ghost{position:absolute;left:0;top:0;display:none;border-radius:18px;pointer-events:none;mix-blend-mode:screen}
#ghostR{filter:sepia(1) saturate(9) hue-rotate(-50deg)}
#ghostC{filter:sepia(1) saturate(9) hue-rotate(140deg)}
.bar{position:absolute;transform-origin:0 50%;mix-blend-mode:multiply}
#dim{position:absolute;border-radius:14px;pointer-events:none}
#sheen{position:absolute;inset:0;pointer-events:none;mix-blend-mode:screen;
  background:linear-gradient(105deg,transparent 38%,rgba(255,255,255,.42) 50%,transparent 62%)}
#vig{position:absolute;inset:0;pointer-events:none;background:__VIG__}
#grain{position:absolute;left:0;top:0;width:2432px;height:1592px;opacity:.055;mix-blend-mode:overlay;
  image-rendering:pixelated;pointer-events:none}
#credit{position:absolute;left:84px;bottom:70px;font:600 30px/1.2 'Inter Semi Bold',Inter,sans-serif;
  color:__CINK__;letter-spacing:.5px;opacity:0;padding-left:22px;border-left:5px solid __MARK__;
  text-shadow:0 3px 16px rgba(0,0,0,.7)}
</style></head><body>
<div id="stage">
  <img id="bg" alt="">
  <img id="ghostR" class="ghost" alt=""><img id="ghostC" class="ghost" alt="">
  <div id="win"><img id="shot" alt=""><img id="dof" alt=""><div id="dim"></div><div id="sheen"></div></div>
  <div id="vig"></div>
  <canvas id="grain"></canvas>
  <div id="credit"></div>
</div>
<script>const SCENE=__SCENE__;const PAL=__PAL__;const W=__W__,H=__H__;</script>
<script>__JS__</script>
</body></html>"""


def build_html(scene: dict) -> str:
    try:
        import maps                                             # shares the font embedder when the MAPS DLC is here
        fonts = maps._font_css("'Inter Semi Bold',Inter,sans-serif")
    except Exception:                                           # noqa: BLE001
        fonts = _font_css()
    pal = dict(SKINS.get(scene.get("skin", "default")) or SKINS["default"])
    if scene.get("marker"):
        pal["marker"] = scene["marker"]
    js = ASSETS / "page.js"
    if (scene.get("v") == 2 or scene.get("skin", "default") != "default") and (ASSETS / "v2.js").exists():
        # autostyle v2: the skin's page (v2.js), its credit face embedded too (pods have no system fonts)
        js = ASSETS / "v2.js"
        try:
            import photofx
            fonts += photofx.font_css(pal.get("fonts") or [])
        except Exception:                                       # noqa: BLE001 - the fallback face then
            pass
    return (_PAGE.replace("__FONTS__", fonts)
            .replace("__SCENE__", json.dumps(scene, separators=(",", ":")))
            .replace("__PAL__", json.dumps(pal))
            .replace("__JS__", js.read_text(encoding="utf-8"))
            .replace("__VIG__", pal["vignette"]).replace("__BG__", pal["bg"])
            .replace("__CINK__", pal["creditInk"]).replace("__MARK__", pal["marker"])
            .replace("__W__", str(W)).replace("__H__", str(H)))


def _font_css() -> str:
    f = HERE / "assets" / "fonts" / "Inter-SemiBold.ttf"
    if not f.exists():
        return ""
    b64 = base64.b64encode(f.read_bytes()).decode()
    return f"@font-face{{font-family:'Inter Semi Bold';src:url(data:font/ttf;base64,{b64});font-display:block}}"


def render(jobs: list, workers: int = 2, fps: int = FPS) -> list:
    """jobs = [(scene, out_mp4)] — the frame-by-frame Chromium loop every Frontier scene uses."""
    import motion
    from playwright.sync_api import sync_playwright
    tmp = Path(tempfile.mkdtemp(prefix="headlines_"))
    prepared = [(build_html(sc), float(sc.get("duration", 6.5)), Path(out), tmp / f"f{i:03d}")
                for i, (sc, out) in enumerate(jobs)]
    workers = max(1, min(workers, len(prepared)))

    def one(chunk):
        last = None
        for attempt in range(3):
            pw = None
            try:
                with motion._PW_START:
                    pw = sync_playwright().start()
                browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu",
                                                   "--font-render-hinting=none"])
                for html, dur, out, fdir in chunk:
                    if out.exists() and out.stat().st_size > 10_000:
                        continue
                    fdir.mkdir(parents=True, exist_ok=True)
                    page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=1)
                    page.set_content(html, wait_until="load")
                    page.wait_for_function("window.__ready===true", timeout=60000)
                    for k in range(max(1, int(round(dur * fps)))):
                        page.evaluate("(t)=>window.renderFrame(t)", k / fps)
                        page.screenshot(path=str(fdir / f"f_{k:05d}.jpg"), type="jpeg", quality=93,
                                        clip={"x": 0, "y": 0, "width": W, "height": H})
                    motion._frames_to_mp4(fdir, out, fps)
                    shutil.rmtree(fdir, ignore_errors=True)
                    page.close()
                browser.close()
                return
            except Exception as e:                              # noqa: BLE001 - driver flakiness
                last = e
                time.sleep(3.0 * (attempt + 1))
            finally:
                if pw is not None:
                    try:
                        pw.stop()
                    except Exception:                           # noqa: BLE001
                        pass
        raise RuntimeError(f"headlines: rendering failed: {last}")

    try:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            list(ex.map(one, [prepared[i::workers] for i in range(workers)]))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    return [Path(o) for _, o in jobs]


def _credit(info: dict) -> str:
    site = (info.get("site") or "").strip() or (info.get("outlet") or "").strip() or info.get("domain", "")
    if info.get("target") == "sentence" and info.get("text") and info.get("text", "").lower() not in site.lower():
        site = f"{site} — {info['text'][:60]}"
    date = ""
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", info.get("date") or "")
    if m:
        months = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                  "October", "November", "December"]
        date = f"{int(m.group(3))} {months[int(m.group(2)) - 1]} {m.group(1)}"
    return f"{site}  ·  {date}" if date and info.get("target") != "sentence" else site


def scene_from_capture(info: dict, jpg: Path, geo: dict, duration: float = 6.5, hit: float = 1.4,
                       seed: int = 7, skin: str = "default") -> dict:
    import motion
    return {"image": motion.image_data_uri(jpg), "img_w": geo["img_w"], "img_h": geo["img_h"],
            "lines": geo["lines"], "duration": float(duration), "hit": float(hit), "seed": int(seed),
            "credit": info.get("credit_text") or _credit(info), "skin": skin, "target": info.get("target", "headline"),
            "dark": bool(geo.get("dark")), "source_url": str(info.get("url") or "")}


# ════════════════════════════════════════════════════════════════════════════
# SEARCH — free, no key: Bing News for news, Wikipedia for reference
# ════════════════════════════════════════════════════════════════════════════
# Pages that are never worth photographing: portals, social networks, video pages, paywalls.
SKIP_DOMAINS = ("msn.com", "bing.com", "youtube.com", "facebook.com", "x.com", "twitter.com", "instagram.com",
                "tiktok.com", "reddit.com", "google.com", "yahoo.com", "apple.news", "linkedin.com", "pinterest.",
                "nytimes.com", "wsj.com", "ft.com", "bloomberg.com", "economist.com", "washingtonpost.com",
                "theathletic.com", "barrons.com", "newyorker.com", "telegraph.co.uk", "thetimes.co.uk", "haaretz.com")
_HTTP_UA = {"User-Agent": UA, "Accept-Language": "en-US,en;q=0.8"}
_ALLOW_DOMAINS = [()]        # set per job from look.headlines.allow_domains


def _get(url: str, timeout: float = 15.0) -> str:
    import urllib.request
    with urllib.request.urlopen(urllib.request.Request(url, headers=_HTTP_UA), timeout=timeout) as r:
        return r.read().decode("utf-8", "replace")


def bing_news(query: str, lang: str = "en", n: int = 8) -> list:
    """[{title, url, outlet, date}] from Bing News' RSS feed, skipping portals and paywalls."""
    import html as _html
    import urllib.parse
    cc = {"en": "US", "cs": "CZ", "sk": "SK", "de": "DE", "fr": "FR", "es": "ES", "it": "IT", "pl": "PL"}.get(lang, "US")
    try:
        x = _get("https://www.bing.com/news/search?format=rss&setlang=" + lang + "&cc=" + cc +
                 "&q=" + urllib.parse.quote(query))
    except Exception:                                           # noqa: BLE001 - no results, not a crash
        return []
    out = []
    for it in re.findall(r"<item>(.*?)</item>", x, re.S):
        def tag(name):
            m = re.search(rf"<{name}>(.*?)</{name}>", it, re.S)
            return _html.unescape(m.group(1)).strip() if m else ""
        link = tag("link")
        url = urllib.parse.parse_qs(urllib.parse.urlparse(link).query).get("url", [link])[0]
        dom = _domain(url)
        if not url.startswith("http"):
            continue
        allow = _ALLOW_DOMAINS[0]
        if not any(dom == a or dom.endswith("." + a) for a in allow) \
                and any(dom == d or dom.endswith("." + d) or d in dom for d in SKIP_DOMAINS):
            continue
        out.append({"title": re.sub(r"<[^>]+>", "", tag("title")), "url": url, "outlet": tag("News:Source") or dom,
                    "date": tag("pubDate")})
        if len(out) >= n:
            break
    return out


def wikipedia(query: str, lang: str = "en", n: int = 4) -> list:
    import urllib.parse
    try:
        data = json.loads(_get(f"https://{lang}.wikipedia.org/w/api.php?action=query&list=search&format=json"
                               f"&srlimit={n}&srsearch=" + urllib.parse.quote(query)))
    except Exception:                                           # noqa: BLE001
        return []
    return [{"title": r["title"], "url": f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(r["title"].replace(" ", "_")),
             "outlet": "Wikipedia", "date": ""} for r in (data.get("query") or {}).get("search", [])]


# ════════════════════════════════════════════════════════════════════════════
# TIMELINE — the moments, the pages, the scenes
# ════════════════════════════════════════════════════════════════════════════
HL_DUR = 6.5
LEAD_S = 1.3                # the window rises and the camera pushes in; the marker starts on the words
HL_EVERY_S = float(os.environ.get("HEADLINES_EVERY_S", "60"))
HL_GAP_S = float(os.environ.get("HEADLINES_GAP_S", "25"))
PROTECTED = ("introcap", "map_", "headline_", "strip_", "tilt_", "press_", "spot_", "objects_",     # scenes a DLC placed on
             "match_", "textcut_", "vox_")                                                       # a word: nobody removes them

MOMENTS_PROMPT = """You are the researcher for a documentary-style YouTube video. At some moments the edit
shows a REAL published page on screen — a news story or an encyclopedia article — with the line that
backs up the narration highlighted in yellow. It makes the video feel researched.

Below is the full voiceover as timed subtitles, one cue per line: #number [minute:second] text.

Pick the moments where a real page would back up what is said:
- a specific event, announcement, decision, lawsuit, deal, record, study or official report;
- a fact with a date, a number or a named source ("according to Reuters", "a 2019 Harvard study");
- a documented statement by a public figure;
- a historical or scientific fact an encyclopedia states plainly.
Never for: opinions, advice, the narrator's own reasoning, a fictional or hypothetical story, common
knowledge nobody would look up, or anything the narration only hints at.

At most [INSERT MAX HERE] moments, at least [INSERT GAP HERE] seconds apart. Fewer is fine — an empty
array is the right answer for a video that makes no checkable claims.

Return a JSON array, one object per moment:
{"cue": 12, "words": "addressed the UN General Assembly", "kind": "news",
 "query": "Netanyahu UN General Assembly speech September 2026",
 "claim": "Netanyahu addressed the UN General Assembly in September 2026.",
 "lang": "en"}

- "cue": the number of the cue in which the claim is SPOKEN.
- "words": 2 to 6 words exactly as written in that cue, copied letter for letter (keep the language).
- "kind": "news" when news outlets reported it (recent or long ago); "reference" when it is background
  an encyclopedia states (history, science, geography, a biography).
- "query": what to type into a news search (for news) or into Wikipedia (for reference). Name the
  people, places and the year. For reference: just the article's subject, e.g. "Vasco da Gama".
- "claim": the fact the page has to state, one plain sentence in English.
[INSERT LANG RULE HERE]

TRANSCRIPT:
[INSERT TRANSCRIPT HERE]
"""


def video_lang(mv, job=None, style: str = "") -> str:
    """The code of the video's language ("pl"): engine._job_language (job/language.json, found from any folder inside
    the job), else the run's; "en" when nothing says."""
    try:
        import langs
        st = style or str(getattr(mv, "_STYLE_NOW", "") or "")
        fn = getattr(mv, "_job_language", None)
        lang = fn(job, st) if callable(fn) and job is not None else (getattr(mv, "STYLE_LANGUAGE", {}) or {}).get(st)
        return langs.code(lang) or "en"
    except Exception:                                            # noqa: BLE001
        return "en"


def lang_rule(code: str) -> str:
    """MOMENTS_PROMPT's "lang" bullet: the page the viewer reads is in the video's language or in English — never a
    third one (German Wikipedia and press pages in a Polish video about Hamhung, 10-16)."""
    import langs
    if not code or code == "en":
        return '- "lang": "en" — the page is in English, the language of this video.'
    L = langs.name(code) or code
    return (f'- "lang": "{code}" when a {L} page reports it ({L} press, {L} Wikipedia — this video is in {L}), else '
            f'"en". Never a third language: the viewer has to read the page.')


def source_lang(asked, video: str) -> str:
    """The language a page is searched in: the one asked when it is the video's or English, else the video's (English
    is searched beside it anyway)."""
    a = str(asked or "en")[:2].lower()
    v = str(video or "en")[:2].lower() or "en"
    return a if a in (v, "en") else v


PRESS_NOTE = """
This channel shows the newspapers of the day. A third kind is open to you:
- "press": the papers of the time reported it — an event, decision, death, record or announcement from
  before the internet era, where the printed page of that week is the natural document. Add "year": the
  year the paper would have carried it, and "subject": who or what the story is about.
Use "press" for anything older than roughly 2005 and "news" only for a page the web still carries.
"""

HOOK_NOTE = """
THE OPENING. The first [INSERT HOOK S HERE] seconds are the video's showcase and must not run bare:
at least [INSERT HOOK N HERE] of the moments you return have to be spoken inside them — pick the
opening's strongest checkable facts, and there [INSERT HOOK GAP HERE] seconds apart is close enough.
Take them from the earliest cues; do not stretch a claim the narration does not make.
"""

PICK_PROMPT = """For each moment below: the fact the narration states, and the pages a search found
(title, outlet, date). Choose the pages that state THAT fact — the same event and the same claim, not
merely the same topic. Prefer established outlets and the original report; avoid live blogs, opinion
columns, press releases, video pages, sports scores and aggregators. For a "reference" moment choose the
encyclopedia article about the subject.

Return a JSON array, one object per moment: {"moment": 1, "pick": [3, 1]} — up to 3 page numbers,
best first, or "pick": [] when none of them states the fact.

[INSERT MOMENTS HERE]
"""


def _stamp_s(sec: float) -> str:
    sec = max(0, int(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def _find_cue(entries: list, n: int, words: str) -> int:
    key = _fold(words)
    if not key:
        return n if 0 <= n < len(entries) else -1
    order = sorted(range(max(0, n - 6), min(len(entries), n + 7)), key=lambda i: abs(i - n))
    for i in order:
        if key in _fold(entries[i][2]):
            return i
    for i in order:
        if i + 1 < len(entries) and key in _fold(entries[i][2] + " " + entries[i + 1][2]):
            return i
    return -1


def _word_time(words: str, cue: tuple, mv) -> float:
    st, en, txt = cue
    timed = mv._cue_words(txt, st, en)
    want = [_fold(w) for w in str(words or "").split() if _fold(w)]
    if not timed or not want:
        return st
    folded = [_fold(w["w"]) for w in timed]
    for i in range(len(folded)):
        if folded[i:i + len(want)] == want:
            return float(timed[i]["t"])
    for i, f in enumerate(folded):
        if f and f == want[0]:
            return float(timed[i]["t"])
    return st


def _settings(style: str, mv) -> dict:
    look = ((getattr(mv, "STYLE_INFO", {}) or {}).get(style) or {}).get("look") or {}
    cfg = look.get("headlines") if isinstance(look.get("headlines"), dict) else {}
    return {"on": look.get("headlines") is not False and cfg.get("enabled", True) is not False,
            "every_s": float(cfg.get("every_s") or HL_EVERY_S), "gap_s": float(cfg.get("gap_s") or HL_GAP_S),
            "marker": str(cfg.get("marker") or ""),
            # "press": old newspapers — a real scanned page or clipping when one is found, else a typeset wire story
            "press": bool(cfg.get("press")),
            # "real_only": only a REAL page is shown; with none, the moment gets no newspaper. A wire story written
            # for the moment and set (or drawn) as the day's paper is a made-up record on a channel that promises
            # real archive (ALMANAC)
            "real_only": bool(cfg.get("real_only")),
            # Domains the blocklist would drop but this channel wants anyway. X is on the
            # list because a social page is a bad substitute for an article — but on a
            # channel about AI the launch IS the post, and a screenshot of the real one
            # beats a news site writing about it a day later.
            "allow_domains": tuple(str(x).lower().strip() for x in (cfg.get("allow_domains") or []) if str(x).strip()),
            # "smooth": no projector stutter and no RGB flicker on landing. The chop is
            # deliberate on a history channel; on a channel about this week it reads as
            # a dropped frame, so a modern style turns it off.
            "smooth": bool(cfg.get("smooth")),
            # the opening: how many pages belong inside the first hook_s seconds (0 = wherever the story has them)
            "hook_n": int(float(cfg.get("hook_n") or 0)), "hook_s": float(cfg.get("hook_s") or 120.0),
            # autostyle v2: the title's skin (SKINS, "default" = today's rotation) and the newspaper section a typeset
            # or drawn old paper is filed under ("" = the wire story's own)
            "skin": str(cfg.get("skin") or "default") if str(cfg.get("skin") or "default") in SKINS else "default",
            "section": re.sub(r"[^\w &'.-]+", "", str(cfg.get("section") or ""), flags=re.UNICODE).strip()[:24]}


def plan_moments(srt: Path, job: Path, style: str, force: bool, total: float, mv) -> list:
    out_dir = job / "headlines"
    out_dir.mkdir(parents=True, exist_ok=True)
    cache = out_dir / "moments.json"
    if cache.exists() and not force:
        try:
            return json.loads(cache.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            pass
    cfg = _settings(style, mv)
    _ALLOW_DOMAINS[0] = cfg["allow_domains"]
    entries = mv._parse_srt_full(srt.read_text(encoding="utf-8"))
    most = max(2, int(total / cfg["every_s"]))
    extra = (PRESS_NOTE if cfg["press"] else "")
    if cfg["hook_n"] > 0:
        extra += (HOOK_NOTE.replace("[INSERT HOOK S HERE]", f"{cfg['hook_s']:.0f}")
                  .replace("[INSERT HOOK N HERE]", str(cfg["hook_n"]))
                  .replace("[INSERT HOOK GAP HERE]", str(max(12, int(cfg["hook_s"] / (cfg["hook_n"] + 1))))))
    prompt = (MOMENTS_PROMPT.replace("[INSERT MAX HERE]", str(most))
              .replace("[INSERT GAP HERE]", str(int(cfg["gap_s"])))
              .replace("[INSERT LANG RULE HERE]", lang_rule(video_lang(mv, job, style)))
              .replace("TRANSCRIPT:", extra + "TRANSCRIPT:")
              .replace("[INSERT TRANSCRIPT HERE]",
                       "\n".join(f"#{i + 1} [{_stamp_s(st)}] {txt}" for i, (st, en, txt) in enumerate(entries))))
    mv.log(f"headlines: Claude is looking for claims a real article backs up (up to {most})...")
    with _claude_kind(mv, "headlines.moments"):
        moments = [m for m in mv._json_items(prompt, max_tokens=max(3000, most * 350)) if isinstance(m, dict)]
    if cfg["hook_n"] > 0:
        at = lambda m: entries[max(0, min(len(entries) - 1, int(float(m.get("cue") or 1)) - 1))][0]
        early = [m for m in moments if at(m) < cfg["hook_s"]]
        mv.log(f"headlines: {len(early)} of {len(moments)} pages fall in the opening"
               + ("" if len(early) >= cfg["hook_n"] else f" — the narration there offers fewer than {cfg['hook_n']}"))
    cache.write_text(json.dumps(moments, indent=2, ensure_ascii=False), encoding="utf-8")
    return moments


def find_pages(moments: list, job: Path, force: bool, mv) -> list:
    """For every moment, the candidate pages in the order to try them. Cached in picks.json."""
    return _find_pages(moments, job, force, mv)[0]


def _find_pages(moments: list, job: Path, force: bool, mv, defer: bool = False) -> tuple:
    """(picks, the moments new to the plan, the ones left for later): find_pages. HEADLINES_MOMENT_KEYS (e3_short):
    picks.json is kept per moment (picks.keys.json) — a moment the plan had before keeps its pages wherever it is
    numbered now and only a moment new to the plan is searched; with `defer` (stage 3's HEADLINES_NEW_BUDGET_S) not
    even that here: such a moment is looked up only when the timeline reaches it with room for a page (_lookup_one),
    its picks None until then."""
    cache = job / "headlines" / "picks.json"
    keys = [moment_key(m) for m in moments] if _keys_on() else []
    known, known_w = {}, {}
    if cache.exists() and not force:
        try:
            old = json.loads(cache.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            old = None
        if isinstance(old, list) and not _keys_on():
            return old, set(), set()
        if isinstance(old, list):
            old_keys = _read_list(job / "headlines" / PICK_KEYS)
            if old_keys is not None and len(old_keys) == len(old):
                if old_keys == keys:
                    return old, set(), set()
                known = {k: p for k, p in zip(old_keys, old) if k and isinstance(p, list)}
            else:
                # picks.json from before the keys: numbered by the plan it was searched for — the first plan when the
                # short-footage re-plan has run since (director.before_short.json), else the plan on disk
                first = _first_plan_moments(job)
                try:
                    newer = cache.stat().st_mtime >= (job / "director.json").stat().st_mtime
                except OSError:
                    newer = False
                if len(old) == len(moments) and (first is None or newer):
                    return old, set(), set()           # looked up for the plan on disk: numbered as it is
                if first is not None and len(first) == len(old):
                    known_w = {w: p for w, p in zip(first, old) if isinstance(p, list)}
    picks, todo = [None] * len(moments), []
    for i, m in enumerate(moments):
        if keys and keys[i] in known:
            picks[i] = known[keys[i]]
        elif keys and _wid(m) in known_w:
            picks[i] = known_w[_wid(m)]
        else:
            todo.append(i)
    if keys and len(todo) < len(moments):
        mv.log(f"  headlines: {len(moments) - len(todo)} of {len(moments)} moment(s) keep the pages found for them "
               f"before (the plan renumbered them), {len(todo)} new to look up"
               + (" when the timeline reaches them" if defer else "") + " (HEADLINES_MOMENT_KEYS=0: by number)")
    cands, later = {}, set()
    want = video_lang(mv, job)                # pages in the video's language or English, never a third one
    for i in todo:
        m = moments[i]
        if str(m.get("kind")) == "press":
            cands[i] = []                     # an old newspaper: found as a picture, or typeset (press_page)
            continue
        if _named_url(m):
            # the page itself is named (a subreddit, a forum thread, a company's post): photograph that one
            cands[i] = [{"title": "", "url": str(m["url"]), "outlet": _domain(str(m["url"])), "date": ""}]
            continue
        if defer:
            later.add(i)                      # e3_short: looked up when the timeline reaches it (_lookup_one)
            continue
        cands[i] = _search_pages(m, want)
    asked = [i for i in todo if i not in later]             # every moment, numbered as before, without keys
    for i, got in zip(asked, _pick_pages([(moments[i], cands[i]) for i in asked], mv)):
        picks[i] = got
    _save_picks(job, picks, keys, later)
    return picks, set(todo), later


def _search_pages(m: dict, want: str) -> list:
    """The pages a search finds for one moment (Wikipedia for a reference, else the news), up to 10, no repeats."""
    q, lang = str(m.get("query") or m.get("claim") or ""), source_lang(m.get("lang"), want)
    if str(m.get("kind")) == "reference":
        found = wikipedia(q, lang) + (wikipedia(q, "en") if lang != "en" else [])
    else:
        found = bing_news(q, lang) + (bing_news(q, "en") if lang != "en" else [])
        if len(found) < 3 and m.get("claim"):
            found += bing_news(str(m["claim"])[:120], "en")
    seen, uniq = set(), []
    for c in found:
        if c["url"] not in seen:
            seen.add(c["url"])
            uniq.append(c)
    return uniq[:10]


def _named(m: dict) -> bool:
    return bool(_named_url(m)) or str(m.get("kind")) == "press"


def _pick_pages(items: list, mv) -> list:
    """[(moment, its candidate pages)] -> the pages to try for each, best first (up to 3): Claude chooses, in one call,
    for every moment that does not name its own page."""
    blocks = []
    for j, (m, cs) in enumerate(items, 1):
        rows = "\n".join(f"  {n}. {c['title']} — {c['outlet']}{(' — ' + c['date'][:16]) if c['date'] else ''}"
                         for n, c in enumerate(cs, 1)) or "  (nothing found)"
        blocks.append(f"MOMENT {j} ({m.get('kind', 'news')}): {m.get('claim', '')}\n{rows}")
    named = {j for j, (m, _cs) in enumerate(items, 1) if _named(m)}
    if any(cs for _m, cs in items) and len(named) < len(items):
        mv.log(f"headlines: Claude is choosing among {sum(len(cs) for _m, cs in items)} pages...")
        with _claude_kind(mv, "headlines.pick"):
            answer = mv._json_items(PICK_PROMPT.replace("[INSERT MOMENTS HERE]", "\n\n".join(blocks)), max_tokens=2000)
        by = {int(a.get("moment", 0)): a.get("pick") or [] for a in answer if isinstance(a, dict)}
        out = []
        for j, (m, cs) in enumerate(items, 1):
            order = cs[:1] if j in named else [cs[k - 1] for k in by.get(j, []) if isinstance(k, int) and 1 <= k <= len(cs)]
            out.append(order[:3])
        return out
    return [cs[:1] if j in named else [] for j, (_m, cs) in enumerate(items, 1)]


def _save_picks(job: Path, picks: list, keys: list, later=()) -> None:
    """picks.json (+ picks.keys.json with the keys): a moment not looked up yet (`later`) is saved without its key, so
    the next lookup searches it."""
    cache = job / "headlines" / "picks.json"
    cache.write_text(json.dumps([p if isinstance(p, list) else [] for p in picks], indent=2, ensure_ascii=False),
                     encoding="utf-8")
    if keys:
        _write_list(job / "headlines" / PICK_KEYS, ["" if i in later else k for i, k in enumerate(keys)])


def _lookup_one(k: int, moments: list, picks: list, later: set, job: Path, mv) -> list:
    """e3_short: moment k, new to the plan, looked up now that the timeline has room for its page — the search and
    Claude's pick for it alone (what _find_pages does for every moment at once), saved with its key."""
    picks[k] = _pick_pages([(moments[k], _search_pages(moments[k], video_lang(mv, job)))], mv)[0]
    later.discard(k)
    keys = [moment_key(m) for m in moments] if _keys_on() else []
    _save_picks(job, picks, keys, later)
    return picks[k]


# ── e3_short (10-24): a page belongs to its MOMENT, not to its number ──
# Concorde 10-22 (MEASURED, ~/FrontierLocal/vs_vidreaper/…/why-concorde-really-died): the short-footage re-plan rewrote
# headlines/moments.json (10 -> 41 moments; all 8 headlines and both newspapers of the first plan kept) while
# picks.json, cap_NN.json and press_NN/ stayed numbered by the first plan: 31 moments said "no page states …" without
# any search, and moment 7 ("Concorde was never profitable", 6:03) was shown moment 7 of the FIRST plan's capture — a
# note.com page about the Gonesse crash — in the delivered film. HEADLINES_MOMENT_KEYS (default on, a bug fix; =0:
# numbered as before): every pick, capture and old-newspaper folder carries its moment's key (what the moment is
# about: kind, claim, query, url, language, subject, year — never its time), a renumbered moment finds its own again,
# a moment new to the plan is looked up, and another moment's page is never shown for it. In stage 3 a moment new to
# the plan is looked up — its search, Claude's pick for it alone (Concorde's pick for 10 moments: 2.5 s,
# claude_usage.jsonl) and its capture — only when the timeline reaches it with room for a page, in time order, within
# HEADLINES_NEW_BUDGET_S (120 s; 0 = no budget, every new moment searched up front): the code before looked none of
# them up (or showed another moment's page), so a page found inside it is a gain; a moment once started is finished,
# so no search or pick is paid for a page never captured, and a moment the timeline has no room for is never searched.
# HEADLINES_PRESS_BUDGET_S (default 0 = off, 300 suggested): the same for stage 3's searches of old newspapers NEW to
# the plan (Mac mini q7 10-23: 15 min of newspaper searches on Bing junk) — off by default because the code before
# searched every one.
PICK_KEYS = "picks.keys.json"
KEYED = "keyed"                         # headlines/keyed/<key>.json + .jpg: each moment's capture, whatever its number
_MKEY_FIELDS = ("kind", "claim", "query", "url", "lang", "subject", "year")


def _keys_on() -> bool:
    return os.environ.get("HEADLINES_MOMENT_KEYS", "1") != "0"


def moment_key(m: dict) -> str:
    """What a moment's page depends on (not where it sits in the plan, nor its time)."""
    import hashlib
    body = {f: re.sub(r"\s+", " ", str((m or {}).get(f) or "")).strip() for f in _MKEY_FIELDS}
    return hashlib.sha1(json.dumps(body, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()[:16]


def _wid(m: dict) -> tuple:
    """A moment as the director's scene list names it (director.json "scenes": tool + words) — for files from before
    the keys."""
    return str((m or {}).get("kind")) == "press", _fold((m or {}).get("words"))


def _first_plan_moments(job: Path):
    """[_wid] of the plan this job's pages were first looked up for, when the short-footage re-plan has run since
    (director.before_short.json: the director writes its scenes and headlines/moments.json in the same order) — else
    None (no re-plan: the numbers never changed)."""
    try:
        d = json.loads((Path(job) / "director.before_short.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict):
        return None
    return [(str(s.get("tool")) == "press", _fold(s.get("words"))) for s in d.get("scenes") or []
            if isinstance(s, dict) and s.get("tool") in ("headline", "press")]


def _legacy_slot_ok(job: Path, k: int, m: dict, path: Path = None, urls=()) -> bool:
    """A cap_NN.json / press_NN/press.json (`path`) from before the keys is moment k's: no re-plan since, the first
    plan had the same moment at k, or it was made for the plan on disk (not older than director.json) from this
    moment itself. That last test differs by file: press_page searched with the moment itself (press.json), but the
    code before the keys captured a page from picks.json — still numbered by the FIRST plan after a re-plan — so a
    page capture counts only when its URL is one of this moment's own picks (`urls`), and a newspaper capture only
    when its press_NN/press.json was searched for the plan on disk too."""
    first = _first_plan_moments(job)
    if first is None:
        return True
    if 0 <= k < len(first) and first[k] == _wid(m):
        return True
    if path is None or not _for_plan_on_disk(job, path):
        return False
    path = Path(path)
    if path.name == "press.json":
        return True
    try:
        info = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(info, dict):
        return False
    if info.get("press"):
        return _for_plan_on_disk(job, path.parent / f"press_{k:02d}" / "press.json")
    return str(info.get("url") or "") in set(urls or ())


def _for_plan_on_disk(job: Path, path: Path) -> bool:
    """`path` was written after the plan on disk (director.json) was."""
    try:
        return Path(path).stat().st_mtime >= (Path(job) / "director.json").stat().st_mtime
    except OSError:
        return False


def _read_list(p: Path):
    try:
        got = json.loads(Path(p).read_text(encoding="utf-8"))
        return got if isinstance(got, list) else None
    except (OSError, ValueError):
        return None


def _write_list(p: Path, rows: list) -> None:
    try:
        tmp = Path(p).with_suffix(".tmp")
        tmp.write_text(json.dumps(rows, indent=1), encoding="utf-8")
        tmp.replace(p)
    except OSError:
        pass


class _nullctx:
    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class _Budget:
    """Seconds of live web work (searches, captures, newspaper searches) one stage-3 headlines step may spend on one
    kind of moment; 0 = no budget."""
    def __init__(self, name: str, seconds: float):
        self.name, self.s, self.spent, self.skipped = name, max(0.0, float(seconds or 0.0)), 0.0, 0

    def left(self) -> bool:
        return self.s <= 0 or self.spent < self.s

    def timing(self):
        b = self

        class _T:
            def __enter__(self):
                self.t0 = time.time()

            def __exit__(self, *a):
                b.spent += time.time() - self.t0
                return False
        return _T()


def _budget(name: str, default: str, mv):
    """Stage 3's budget `name` (seconds), or None outside stage 3 (make_video._with_scene_dlcs) / without the keys."""
    if not _keys_on() or not getattr(mv, "_STAGE3_SCENES", False):
        return None
    try:
        s = float(os.environ.get(name, default) or 0)
    except ValueError:
        s = float(default)
    return _Budget(name, s) if s > 0 else None


def _own_capture(out_dir: Path, k: int, m: dict, picks_k: list, job: Path):
    """The capture cap_k.json/.jpg holds for moment `m` (its key) — taken from headlines/keyed/ when the plan numbered
    it differently — or None. A capture from before the keys counts when its slot is provably this moment's
    (_legacy_slot_ok) or, for a news moment (its page photographed round the headline, whatever the claim), when it is
    one of this moment's own picks — in cap_k or in another cap_NN of that page."""
    key = moment_key(m)
    meta, jpg = out_dir / f"cap_{k:02d}.json", out_dir / f"cap_{k:02d}.jpg"
    urls = {str(c.get("url") or "") for c in picks_k or [] if isinstance(c, dict)} - {""}
    news = str(m.get("kind")) not in ("press", "reference")

    def read(p_):
        try:
            got_ = json.loads(p_.read_text(encoding="utf-8")) if p_.exists() and p_.with_suffix(".jpg").exists() else None
        except (OSError, ValueError):
            got_ = None
        return got_ if isinstance(got_, dict) else None

    def take(got_, src_jpg):
        got_ = dict(got_, mkey=key)
        if Path(src_jpg) != jpg:
            shutil.copyfile(src_jpg, jpg)
        meta.write_text(json.dumps(got_, indent=1, ensure_ascii=False), encoding="utf-8")
        _keep(out_dir, got_, jpg)
        return got_
    info = read(meta)
    if info is not None:
        if info.get("mkey") == key:
            return info
        if not info.get("mkey") and (_legacy_slot_ok(job, k, m, meta, urls) or
                                     (news and not info.get("press") and info.get("target", "headline") == "headline"
                                      and info.get("url") in urls)):
            return take(info, jpg)
    got = read(out_dir / KEYED / f"{key}.json")
    if got is not None:
        return take(got, out_dir / KEYED / f"{key}.jpg")
    if news and urls:                          # a page of this moment's picks captured under another number before
        for other in sorted(out_dir.glob("cap_*.json")):
            o = read(other)
            if o is not None and other != meta and not o.get("mkey") and not o.get("press") and \
                    o.get("target", "headline") == "headline" and o.get("url") in urls:
                return take(o, other.with_suffix(".jpg"))
    return None


def _keep(out_dir: Path, info: dict, jpg: Path) -> None:
    """headlines/keyed/<key>: a copy of a moment's capture that survives the plan renumbering its cap_NN."""
    key = str((info or {}).get("mkey") or "")
    if not key or not Path(jpg).exists():
        return
    try:
        d = out_dir / KEYED
        d.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(jpg, d / f"{key}.jpg")
        (d / f"{key}.json").write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _press_dir(out_dir: Path, k: int, m: dict, job: Path) -> Path:
    """The folder an old-newspaper moment's search and page live in: press_k<key> (HEADLINES_MOMENT_KEYS) — a numbered
    press_NN from before the keys is taken over when it is provably this moment's: its own number's (_legacy_slot_ok),
    or the one the first plan gave this same moment, searched for that plan (older than director.json) — else
    press_NN."""
    old = out_dir / f"press_{k:02d}"
    if not _keys_on():
        return old
    d = out_dir / f"press_k{moment_key(m)}"
    if (d / "press.json").exists():
        return d
    src = old if (old / "press.json").exists() and _legacy_slot_ok(job, k, m, old / "press.json") else None
    first = _first_plan_moments(job) if src is None else None
    if first and first.count(_wid(m)) == 1 and first.index(_wid(m)) != k:
        was = out_dir / f"press_{first.index(_wid(m)):02d}"
        if (was / "press.json").exists() and not _for_plan_on_disk(job, was / "press.json"):
            src = was                                   # renumbered by the re-plan: its search is not made again
    if src is not None:
        try:
            d.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src / "press.json", d / "press.json")      # its picture stays where it is (never searched
        except OSError:                                                # into again: new searches use press_k<key>)
            return src
    return d


def _overlaps(a0, a1, windows, margin=3.0) -> bool:
    return any(a0 < w1 + margin and w0 - margin < a1 for w0, w1 in windows)


def add_to_timeline(segs: list, srt: Path, job: Path, style: str, force: bool, total: float = 0.0,
                    workers: int = 2, engine=None) -> list:
    """The HEADLINES DLC's entry point from the engine: real pages at the words they back up.

    A regular graphic in the way gives way; the opening caption and any scene another DLC
    placed on a word (a map) do not — a headline that would land on one is dropped."""
    if engine is None:
        import make_video as engine
    mv = engine
    if not (ASSETS / "page.js").exists() or not srt.exists():
        return segs
    cfg = _settings(style, mv)
    _ALLOW_DOMAINS[0] = cfg["allow_domains"]
    if not cfg["on"]:
        return segs
    total = float(total or mv._audio_dur(job / "audio.mp3"))
    out_dir = job / "headlines"
    out_dir.mkdir(parents=True, exist_ok=True)
    blocked = [(float(s), float(s) + float(d)) for s, p, d in segs if Path(p).name.startswith(PROTECTED)]
    # a directed video (director.py) spaced its scenes itself: only a real collision counts
    pad = 0.0 if (job / "director.json").exists() else 3.0
    moments = plan_moments(srt, job, style, force, total, mv)
    if not moments:
        mv.log("headlines: no claim in this narration needs a source on screen")
        return segs
    # e3_short: stage 3's budgets for moments NEW to the plan (None outside stage 3 / with HEADLINES_MOMENT_KEYS=0 / set
    # to 0) — only once this job has looked pages up before: a first lookup is never cut short. With the new-moment
    # budget such a moment is looked up only when the timeline below reaches it (`later`)
    again = (out_dir / "picks.json").exists() and not force
    bud_new = _budget("HEADLINES_NEW_BUDGET_S", "120", mv) if again else None
    bud_press = _budget("HEADLINES_PRESS_BUDGET_S", "0", mv) if again else None
    picks, fresh, later = _find_pages(moments, job, force, mv, defer=bud_new is not None)
    entries = mv._parse_srt_full(srt.read_text(encoding="utf-8"))

    timed = []
    for k, m in enumerate(moments):
        try:
            n = int(m.get("cue") or 0) - 1
        except (TypeError, ValueError):
            n = -1
        i = _find_cue(entries, n, m.get("words") or "")
        # the director already timed this moment word by word (director.py): trust it over a text match
        if m.get("at_s") is not None:
            try:
                _t = float(m["at_s"])
                i = next((c for c, e in enumerate(entries) if e[0] - 0.05 <= _t < e[1] + 0.05), len(entries) - 1)
            except (TypeError, ValueError):
                _t = None
        else:
            _t = None
        if i < 0:
            mv.log(f"  headlines: skipped {m.get('words')!r} — not found in the subtitles near cue {n + 1}")
            continue
        press = str(m.get("kind")) == "press" and cfg["press"]
        if not press and k not in later and (k >= len(picks) or not picks[k]):
            mv.log(f"  headlines: no page states {str(m.get('claim'))[:80]!r}")
            continue
        timed.append((_t if _t is not None else _word_time(m.get("words") or "", entries[i], mv), k,
                      dict(m, _press=press, **({"_section": cfg["section"]} if cfg["section"] else {}))))
    timed.sort()
    if _keys_on() and not force:
        # e3_short: every moment takes its own capture back before any is made again (a renumbered moment's page may
        # sit in the cap_NN another moment is about to overwrite) — files only, no browser
        for _at, k, m in timed:
            try:
                _own_capture(out_dir, k, m, (picks[k] if k < len(picks) else None) or [], job)
            except OSError:
                pass

    from playwright.sync_api import sync_playwright
    import motion
    scenes, last_end = [], -1e9
    with motion._PW_START:
        pw = sync_playwright().start()
    browser = pw.chromium.launch(args=["--disable-gpu", "--force-color-profile=srgb"])
    try:
        for at, k, m in timed:
            start = max(0.3, at - LEAD_S)
            hit = at - start
            # a page squeezed between two scenes (the director's plan says how long it has) runs shorter
            hl_dur = min(HL_DUR, max(3.4, float(m.get("dur") or HL_DUR)))
            if _overlaps(start, start + hl_dur, blocked, pad):
                # a map already sits on these words: the page may follow it, a few seconds late at most
                after = max(w1 for w0, w1 in blocked if start < w1 + 3.0 and w0 - 3.0 < start + hl_dur) + 3.0
                if after - start <= 5.0 and not _overlaps(after, after + hl_dur, blocked, pad):
                    start, hit = after, LEAD_S
                else:
                    mv.log(f"  headlines: skipped {_stamp_s(at)} — another scene is on screen there")
                    continue
            end = start + hl_dur
            if end > total - 0.3:
                continue
            # the director spaced its scenes itself (two pages may follow each other): only a real overlap counts
            if start < last_end + (0.3 if m.get("at_s") is not None else cfg["gap_s"]):
                mv.log(f"  headlines: skipped {_stamp_s(at)} — too close to the page before it")
                continue
            png, jpg, meta = out_dir / f"cap_{k:02d}.png", out_dir / f"cap_{k:02d}.jpg", out_dir / f"cap_{k:02d}.json"
            info = None
            keyed = _keys_on()
            pdir = _press_dir(out_dir, k, m, job) if str(m.get("kind")) == "press" else out_dir / f"press_{k:02d}"
            if keyed and not force:                         # e3_short: this moment's own capture, whatever its number
                try:
                    info = _own_capture(out_dir, k, m, (picks[k] if k < len(picks) else None) or [], job)
                except OSError:                             # a full disk: this moment is captured afresh, or not
                    info = None
            elif meta.exists() and jpg.exists() and not force:
                try:
                    info = json.loads(meta.read_text(encoding="utf-8"))
                except (ValueError, OSError):
                    info = None
            if info is not None and cfg["real_only"] and info.get("press") and _made_up(info, pdir):
                mv.log(f"  headlines: {_stamp_s(at)} gets no newspaper — no real page was found, and this channel "
                       f"prints no made-up one")
                continue
            if info is None and m.get("_press"):
                known = press_none_get(job, m, cfg["real_only"])    # S3-10: this run looked for it already
                if known:
                    mv.log(f"  headlines: no old newspaper for {str(m.get('claim'))[:60]!r} — {known[:100]} "
                           f"(this run looked already)")
                    continue
                if bud_press is not None and k in fresh and not bud_press.left() and not (pdir / "press.json").exists():
                    bud_press.skipped += 1                  # e3_short: stage 3's newspaper search budget is spent
                    mv.log(f"  headlines: no old newspaper for {str(m.get('claim'))[:60]!r} — stage 3's newspaper "
                           f"search budget is spent (HEADLINES_PRESS_BUDGET_S={bud_press.s:.0f})")
                    continue
                try:
                    with (bud_press.timing() if bud_press is not None and k in fresh else _nullctx()):
                        info = press_page(mv, m, pdir, jpg, browser, real_only=cfg["real_only"])
                    if keyed:
                        info["mkey"] = moment_key(m)
                    meta.write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
                except Exception as e:                          # noqa: BLE001 - one paper is never worth the rest
                    mv.log(f"  headlines: no old newspaper for {str(m.get('claim'))[:60]!r} — {str(e)[:120]}")
                    if str(e).startswith("no real page about it") and not getattr(e, "degraded", False):
                        press_none_put(job, m, cfg["real_only"], str(e))   # the search ran and every source said none
                    continue
            if info is None and bud_new is not None and k in fresh and not m.get("_press") and (k in later or picks[k]):
                # e3_short: a moment new to the plan, reached with room for its page — looked up now (search, Claude's
                # pick, capture) while stage 3's budget lasts; one started is finished
                if not bud_new.left():
                    bud_new.skipped += 1
                    mv.log(f"  headlines: {_stamp_s(at)} not looked up — stage 3's budget for moments new to the plan "
                           f"is spent (HEADLINES_NEW_BUDGET_S={bud_new.s:.0f}; 0: no budget)")
                    continue
                if k in later:
                    try:
                        with bud_new.timing():
                            _lookup_one(k, moments, picks, later, job, mv)
                    except Exception as e:                  # noqa: BLE001 - one page is never worth the others placed
                        mv.log(f"  headlines: {_stamp_s(at)} not looked up — {type(e).__name__}: {str(e)[:120]}")
                        continue
                    if not picks[k]:
                        mv.log(f"  headlines: no page states {str(m.get('claim'))[:80]!r}")
                        continue
            if info is None:
                claim = str(m.get("claim") or "") if str(m.get("kind")) == "reference" else ""
                for c in picks[k]:
                    # Frontier 6 (FRONTIER_FAST_NEG_CACHE): a page that refused us last time is not opened again
                    known = _neg_get("capture", c["url"], c.get("title", ""))
                    if known:
                        mv.log(f"  headlines: skipped {c['url'][:70]} — {known} (remembered from an earlier run)")
                        continue
                    with (bud_new.timing() if bud_new is not None and k in fresh else _nullctx()):
                        got = capture(c["url"], png, c.get("title", ""), browser=browser, claim=claim)
                    if got["ok"]:
                        info = dict(got, outlet=c.get("outlet", ""))
                        info.update(compose_window(png, info, jpg))
                        if keyed:
                            info["mkey"] = moment_key(m)
                        meta.write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
                        png.unlink(missing_ok=True)
                        break
                    _neg_put("capture", str(got.get("why") or ""), c["url"], c.get("title", ""),
                             days=capture_neg_days(str(got.get("why") or "")))
                    mv.log(f"  headlines: skipped {c['url'][:70]} — {got.get('why')}")
            if info is None:
                continue
            if "dark" not in info:                          # captured before pages were told apart
                info["dark"] = _is_dark(jpg, info.get("lines") or [])
                meta.write_text(json.dumps(info, indent=1, ensure_ascii=False), encoding="utf-8")
            if keyed:
                _keep(out_dir, info, jpg)
            sc = scene_from_capture(info, jpg, info, hl_dur, hit, seed=31 + k * 7)
            # never the same move twice in a row: a window, a printed page, a scan (page.js)
            sc["variant"] = ("window", "paper", "scan")[(k + zlib.crc32(job.name.encode("utf-8"))) % 3]
            if cfg["skin"] != "default":
                # autostyle v2: the skin's own ways onto a page, in turn — chosen by the look, not by the job's name
                vs = SKINS[cfg["skin"]].get("variants") or ["window", "paper", "scan"]
                sc.update(skin=cfg["skin"], v=2, variant=vs[len(scenes) % len(vs)])
            if info.get("press"):
                sc["variant"], sc["press"] = "press", True
            if cfg["marker"]:
                sc["marker"] = cfg["marker"]
            if cfg["smooth"]:
                sc["smooth"] = True
            scenes.append((round(start, 3), k, sc))
            last_end = end
    finally:
        browser.close()
        pw.stop()
    for b_ in (bud_new, bud_press):                     # e3_short: what stage 3's budgets spent and held back
        if b_ is not None and (b_.spent >= 1 or b_.skipped):
            mv.log(f"  headlines: {b_.name} — {b_.spent:.0f} of {b_.s:.0f} s of live lookups spent"
                   + (f", {b_.skipped} moment(s) left without a page" if b_.skipped else ""))
            try:
                mv._speed_event("headlines_budget", job, name=b_.name, budget=b_.s, spent=round(b_.spent, 1),
                                skipped=b_.skipped)
            except Exception:                           # noqa: BLE001 - a note only
                pass
    if not scenes:
        mv.log("headlines: no page could be shown this time")
        return segs

    jobs, placed = [], []
    for start, k, sc in scenes:
        stem = f"press_{k:02d}" if sc.get("press") else f"headline_{k:02d}"
        mp4, stamp_f = out_dir / f"{stem}.mp4", out_dir / f"{stem}.stamp"
        if sc.get("press"):
            mp4.with_suffix(".sfx.json").write_text(json.dumps([[0.0, "paper", -3.0], [float(sc["hit"]), "hit", -10.0],
                                                                [float(sc["duration"]), "whoosh_out", -12.0]]), encoding="utf-8")
        if sc.get("source_url"):       # look.source_tags: a page the web gave us carries its number (make_video._source_tags_ass)
            mp4.with_suffix(".source.json").write_text(json.dumps({"url": sc["source_url"], "label": str(sc.get("credit") or "")},
                                                                  ensure_ascii=False), encoding="utf-8")
        stamp = {x: sc.get(x) for x in ("lines", "duration", "hit", "credit", "img_w", "img_h", "marker", "dark", "target")}
        if sc.get("v") == 2:
            # a skinned page re-renders when its skin, its way onto the page or the skin's palette changes
            stamp["v2"] = {"skin": sc.get("skin"), "variant": sc.get("variant"), "smooth": bool(sc.get("smooth")),
                           "press": bool(sc.get("press")), "pal": zlib.crc32(json.dumps(
                               SKINS.get(sc.get("skin")) or {}, sort_keys=True).encode("utf-8")),
                           # ... and when the skin renderer itself changes
                           "js": _v2_js_crc()}
        stamp = json.dumps(stamp, sort_keys=True)
        if force or not mp4.exists() or not stamp_f.exists() or stamp_f.read_text(encoding="utf-8") != stamp:
            mp4.unlink(missing_ok=True)
            stamp_f.write_text(stamp, encoding="utf-8")
            jobs.append((sc, mp4))
        placed.append((start, mp4, float(sc["duration"])))
    if jobs:
        mv.log(f"headlines: rendering {len(jobs)} page scene(s) in Chromium...")
        render(jobs, workers=workers)
    placed = [p for p in placed if p[1].exists()]
    kept = [(s, p, d) for s, p, d in segs
            if Path(p).name.startswith(PROTECTED) or not _overlaps(float(s), float(s) + float(d),
                                                                  [(a, a + b) for a, _, b in placed], pad)]
    mv.log(f"headlines: {len(placed)} page(s) on screen — " +
           ", ".join(f"{_stamp_s(s)} {json.loads((out_dir / f'cap_{k:02d}.json').read_text(encoding='utf-8')).get('domain', '')}"
                     for s, k, _ in scenes[:6]))
    return sorted(kept + [(s, str(p), d) for s, p, d in placed], key=lambda x: float(x[0]))


# ════════════════════════════════════════════════════════════════════════════
# OLD NEWSPAPERS — a real scan or clipping when the web has one, a typeset wire story when it does not
# ════════════════════════════════════════════════════════════════════════════
PRESS_PICK_PROMPT = """These are [INSERT N HERE] pictures an image search found for: "[INSERT QUERY HERE]". A documentary
needs ONE real old newspaper page or clipping about [INSERT SUBJECT HERE] — the article that reported:
"[INSERT CLAIM HERE]". The camera pushes in on its headline.

What the web says each picture is:
[INSERT CAPTIONS HERE]

Choose the pictures that are a REAL printed newspaper — a scanned page, a clipping, a photograph of a paper —
about that subject, best first: first the article that reported this very fact; failing that, any real page or
clipping about [INSERT SUBJECT HERE] from those years (a real page about the person beats none — the film shows the
paper, the narration carries the fact). Never a website screenshot, a mock-up, a poster, a meme, a trading card,
a book page or a magazine cover; never a page about someone else. A watermark from an archive site in a corner is
fine.

Return JSON only:
{"picks": [{"n": 3, "box": [0.05, 0.12, 0.62, 0.22], "paper": "The Oregonian", "date": "April 11, 1972", "about_claim": true}]}
- "n": the picture's number (1 = the first image you read).
- "about_claim": true only when the page reports THIS fact (the event the claim states), false for another story about the person.
- "box": the headline of THAT article — [left, top, right, bottom] as fractions (0.0 to 1.0) of the picture;
  when the whole picture is the clipping, the box is its headline lines.
- "paper" and "date": as printed on the page or named in its caption/address ("the-los-angeles-times-…" is The Los
  Angeles Times), or "" when neither says.
- At most 2 picks. {"picks": []} when none of them is the real thing."""

PRESS_WRITE_PROMPT = """Write the short wire-service report that a newspaper of the day would have printed about this
fact, for a typeset page in a documentary. The fact, as the narration states it: "[INSERT CLAIM HERE]".
Context from the narration: "[INSERT LINE HERE]". Subject: [INSERT SUBJECT HERE]. Year: [INSERT YEAR HERE].

Rules: only facts in the claim and the context, or facts about this subject you are certain of — nothing
invented, no invented quotes, no invented figures. Period newspaper style, plain and factual, past tense,
in [INSERT LANGUAGE HERE] — the language of the documentary (the headline, the deck, the section, the dateline,
the date and the body; names stay as they are spelled). Return ONLY one JSON object:
{"headline": "4 to 8 words, the way [INSERT DESK HERE] would set it", "deck": "one short line under it, or empty",
 "section": "[INSERT SECTION ASK HERE]",
 "dateline": "CITY (AP) —", "date": "Month day, year (the real date of the event, as far as you know)",
 "body": ["3 or 4 short paragraphs of 2 to 3 sentences each"]}"""

PRESS_HTML = """<!doctype html><html><head><meta charset="utf-8"><style>
__FONTS__
*{box-sizing:border-box;margin:0;padding:0}
html,body{width:1600px;height:2000px;overflow:hidden}
body{background:#E8E1CF;font-family:'Doc Serif','EB Garamond',Georgia,serif;color:#1B1914;position:relative}
#paper{position:absolute;inset:0;padding:70px 80px 60px;
  background:
    radial-gradient(ellipse at 20% 10%, rgba(255,250,236,.55) 0%, rgba(0,0,0,0) 45%),
    radial-gradient(ellipse at 85% 90%, rgba(120,95,50,.18) 0%, rgba(0,0,0,0) 50%),
    linear-gradient(#E9E2D0,#E3DBC7)}
#grain{position:absolute;inset:0;opacity:.35;mix-blend-mode:multiply;background-size:300px 300px;pointer-events:none}
#top{display:flex;justify-content:space-between;align-items:baseline;font-family:'Doc Sans','Roboto Condensed',sans-serif;
  font-size:26px;letter-spacing:.14em;text-transform:uppercase;color:#2a2620;padding-bottom:12px;border-bottom:3px double #2a2620}
#top b{font-weight:700}
#hl{font-size:__HLSIZE__px;line-height:.98;font-weight:800;letter-spacing:-.01em;margin:44px 0 0;max-width:1440px}
#deck{font-size:38px;font-style:italic;margin:26px 0 0;color:#2a2620}
#rule{height:2px;background:#2a2620;margin:34px 0 30px;opacity:.85}
#cols{column-count:3;column-gap:44px;column-rule:1px solid rgba(42,38,32,.35);font-size:27px;line-height:1.32;text-align:justify;hyphens:auto}
#cols p{margin:0 0 18px;text-indent:1.6em}
#cols p:first-child{text-indent:0}
#cols p:first-child b{font-weight:700}
figure{break-inside:avoid;margin:0 0 22px;width:100%}
figure img{width:100%;display:block;filter:grayscale(1) contrast(1.12) brightness(1.02);}
figure .half{position:relative}
figure .half:after{content:"";position:absolute;inset:0;background:radial-gradient(circle,rgba(0,0,0,.28) 0.9px,transparent 1.3px) 0 0/4px 4px;mix-blend-mode:multiply;opacity:.8}
figcaption{font-family:'Doc Sans','Roboto Condensed',sans-serif;font-size:22px;line-height:1.25;margin-top:10px;color:#2a2620;text-align:left}
#foot{position:absolute;left:80px;right:80px;bottom:44px;border-top:1px solid #2a2620;padding-top:10px;display:flex;justify-content:space-between;
  font-family:'Doc Sans','Roboto Condensed',sans-serif;font-size:22px;letter-spacing:.1em;text-transform:uppercase;color:#2a2620}
</style></head><body><div id="paper">
<div id="top"><span><b>__SECTION__</b></span><span>__DATE__</span><span>__TAG__</span></div>
<h1 id="hl">__HEADLINE__</h1>
__DECK__
<div id="rule"></div>
<div id="cols">__FIG____BODY__</div>
<div id="foot"><span>Associated Press</span><span>Page 3</span></div>
</div><div id="grain"></div>
<script>
(function(){const c=document.createElement('canvas');c.width=c.height=300;const x=c.getContext('2d');const im=x.createImageData(300,300);
 let s=97;for(let i=0;i<im.data.length;i+=4){s=(s*16807)%2147483647;const v=200+(s&63);im.data[i]=im.data[i+1]=im.data[i+2]=v;im.data[i+3]=255}
 x.putImageData(im,0,0);document.getElementById('grain').style.backgroundImage='url('+c.toDataURL()+')'})();
</script></body></html>"""


def bing_images(browser, q: str, n: int = 20, trace=None) -> list:
    """[{url, thumb, title, source}] — Bing Images, read through the same Chromium the scenes render in (its HTML
    endpoint answers a plain request with unrelated results). Old newspaper clippings live here: newspapers.com
    clips, a paper's own archive scans, library collections. `trace` (a dict) gets "degraded": True when no result
    showed up and the page does not say there are none (a consent wall, a captcha, a slow page)."""
    from urllib.parse import quote
    if _bing_resting():                                         # Bing served this process junk again and again
        if trace is not None:
            trace["degraded"] = True
        return []
    ctx = browser.new_context(user_agent=UA, viewport={"width": 1400, "height": 1000})
    out = []
    try:
        page = ctx.new_page()
        page.goto(f"https://www.bing.com/images/search?q={quote(q)}&form=HDRSC2&first=1", wait_until="domcontentloaded",
                  timeout=30000)
        try:
            page.wait_for_selector("a.iusc", timeout=12000)
        except Exception:                                       # noqa: BLE001 - nothing found, or a consent wall
            if not _bing_says_none(page):
                if trace is not None:
                    trace["degraded"] = True
                _bing_note(False)
            return []
        rows = page.evaluate("() => [...document.querySelectorAll('a.iusc')].map(a => a.getAttribute('m')).filter(Boolean)")
        for r in rows:
            try:
                d = json.loads(r)
            except ValueError:
                continue
            if d.get("murl"):
                out.append({"url": d["murl"], "thumb": d.get("turl") or d["murl"], "title": d.get("t") or "",
                            "source": _domain(d.get("purl") or "") or _domain(d["murl"]), "page": d.get("purl") or ""})
    finally:
        ctx.close()
    if out and _bing_unrelated(q, out):
        if trace is not None:
            trace["degraded"] = True                            # a page that never answered the question
        _bing_note(False)
        return []
    _bing_note(bool(out))
    return out[:n]


# Mac mini 10-23 (fix2 bench): with Bing serving junk, every press moment still opened three Bing pages (and waited 12 s
# on each empty one) in stage 2 AND again in stage 3 — an unremembered "degraded" search is asked again. After
# FRONTIER_BING_JUNK_STREAK (3) junk or empty pages in a row Bing rests for FRONTIER_BING_JUNK_REST_S (1800 s) in this
# process; a real answer ends a streak. Part of FRONTIER_FAST_BING_SANITY.
_BING_STATE = {"streak": 0, "until": 0.0}
_BING_LOCK = threading.Lock()


def _bing_resting() -> bool:
    if (os.environ.get("FRONTIER_FAST_BING_SANITY") or "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    with _BING_LOCK:
        return time.time() < _BING_STATE["until"]


def _bing_note(ok: bool) -> None:
    """One Bing page's outcome: a real answer ends the streak, junk / an empty page that does not say "no results"
    adds to it."""
    if (os.environ.get("FRONTIER_FAST_BING_SANITY") or "1").strip().lower() in ("0", "false", "no", "off"):
        return
    try:
        need = max(1, int(float(os.environ.get("FRONTIER_BING_JUNK_STREAK") or 3)))
        rest = float(os.environ.get("FRONTIER_BING_JUNK_REST_S") or 1800)
    except ValueError:
        need, rest = 3, 1800.0
    with _BING_LOCK:
        if ok:
            _BING_STATE["streak"] = 0
            return
        _BING_STATE["streak"] += 1
        if _BING_STATE["streak"] < need or time.time() < _BING_STATE["until"]:
            return
        _BING_STATE["until"] = time.time() + rest
        _BING_STATE["streak"] = 0
    print(f"    Bing Images: {need} pages in a row answered nothing or pictures unrelated to the query — Bing is left out "
          f"for {rest / 60:.0f} min in this run (FRONTIER_BING_JUNK_REST_S; FRONTIER_FAST_BING_SANITY=0: off)", flush=True)


def _bing_words(text: str) -> set:
    """The words of a query or a result that can tie them together: ASCII-folded, lower case, 3+ letters or a number."""
    t = unicodedata.normalize("NFKD", str(text or "")).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]+", t) if len(w) >= 3 or w.isdigit()} - _BING_COMMON


_BING_COMMON = {"the", "and", "for", "with", "photo", "photos", "image", "images", "picture", "portrait", "young",
                "old", "career", "1970s", "from", "his", "her", "who", "was", "what", "how", "why", "when", "jpg",
                "png", "www", "com", "html", "https", "http", "org", "net"}


def _bing_unrelated(q: str, rows: list) -> bool:
    """Bing's answer to a suspected robot (10-23, Mac mini: 'Al Capone' gave a jet-engine bicycle, fighter jets, a
    football stadium and Czech wiring diagrams): results none of whose titles or pages share a word with the query.
    Then they are no answer at all — nothing is downloaded or shown to Claude. FRONTIER_FAST_BING_SANITY=0: off."""
    if (os.environ.get("FRONTIER_FAST_BING_SANITY") or "1").strip().lower() in ("0", "false", "no", "off"):
        return False
    want = _bing_words(q)
    if not want:
        return False
    hits = sum(1 for r in rows if want & _bing_words(" ".join((r.get("title") or "", r.get("page") or "",
                                                                  r.get("url") or ""))))
    return hits == 0


def _bing_says_none(page) -> bool:
    """Bing's own "there are no results" page (then an empty answer is real), not a wall or a page that never loaded."""
    try:
        text = page.evaluate("() => (document.body && document.body.innerText || '').slice(0, 4000)")
    except Exception:                                           # noqa: BLE001
        return False
    return bool(re.search(r"there are no results for|no results found for|we didn.t find any results", text or "", re.I))


def _fetch_via_browser(browser, cands: list, folder: Path, min_side: int = 700, keep: int = 10) -> list:
    """Download candidates the way a browser would (the page as referer; an archive's image server refuses a bare
    request), falling back to Bing's own copy at a usable size: [(candidate, path)]."""
    folder.mkdir(parents=True, exist_ok=True)
    ctx = browser.new_context(user_agent=UA)
    got = []
    try:
        for k, c in enumerate(cands):
            if len(got) >= keep:
                break
            for url, hdr in ((c["url"], {"Referer": c.get("page") or c["url"]}),
                             ((c.get("thumb") or "") + ("&w=1800&h=1800&c=7" if "bing.net" in (c.get("thumb") or "") else ""), {})):
                if not url:
                    continue
                try:
                    r = ctx.request.get(url, headers=hdr, timeout=30000)
                    if r.status != 200:
                        continue
                    im = Image.open(io.BytesIO(r.body())).convert("RGB")
                except Exception:                               # noqa: BLE001 - not an image, blocked
                    continue
                if min(im.size) < min_side and max(im.size) < 1200:
                    continue
                pth = folder / f"cand_{k:02d}.jpg"
                im.save(pth, "JPEG", quality=93)
                got.append((dict(c, size=list(im.size)), pth))
                break
    finally:
        ctx.close()
    return got


# ── Frontier 6 speed (N10): "nothing there" remembered across phases and runs, in photofx's cache folder ──
def _neg_get(kind: str, *parts) -> str:
    try:
        import photofx
        return photofx.neg_get(kind, *parts) if hasattr(photofx, "neg_get") else ""
    except Exception:                                             # noqa: BLE001 - no cache, the lookup runs
        return ""


def _neg_put(kind: str, why: str, *parts, days: float = None) -> None:
    try:
        import photofx
        if hasattr(photofx, "neg_put"):
            photofx.neg_put(kind, why, *parts, days=days)
    except Exception:                                             # noqa: BLE001
        pass


# S3-10 (night plan 10-23): "no real page about this claim" remembered IN THE JOB for this pipeline run (prewarm ->
# stage 3 -> self-review). Concorde: 2 of stage 3's 3 newspaper searches were for claims that had found nothing in the
# prewarm (the moments renumbered 8 -> 38, so press_NN/press.json did not match, and a search that raised was never put
# in the cross-job cache). Only a search that RAN and found no real page is remembered (never "the page kept for it is
# not a real one": that folder's press.json may be another moment's after a renumbering), keyed by the claim's own
# words and the run: make_video.run_pipeline sets HEADLINES_PRESS_RUN afresh at every run (the self-review child
# inherits it), so the next run — a re-render after a script edit, in the same app process too — searches again; at most
# HEADLINES_PRESS_NEG_H = 6 h either way. HEADLINES_PRESS_NEG_CACHE=0: every search runs, as before.
_PRESS_RUN_ENV = "HEADLINES_PRESS_RUN"


def _press_run() -> str:
    """This pipeline run's id (run_pipeline sets it; a direct caller gets one for its process)."""
    return os.environ.setdefault(_PRESS_RUN_ENV, f"{os.getpid()}-{int(time.time())}")


def _press_none_key(m: dict, real_only: bool) -> str:
    import hashlib
    claim = re.sub(r"\s+", " ", str((m or {}).get("claim") or (m or {}).get("subject") or "")).strip().lower()
    return hashlib.sha1(f"{claim}|{bool(real_only)}".encode("utf-8")).hexdigest()[:16]


def press_none_get(job: Path, m: dict, real_only: bool) -> str:
    """Why this run already found no real page for the claim ("" = search)."""
    if os.environ.get("HEADLINES_PRESS_NEG_CACHE", "1") == "0":
        return ""
    try:
        got = json.loads((Path(job) / "headlines" / "press_none.json").read_text(encoding="utf-8"))
        rec = got.get(_press_none_key(m, real_only)) if isinstance(got, dict) else None
        fresh = isinstance(rec, dict) and rec.get("run") == _press_run() and \
            time.time() - float(rec.get("t") or 0) <= 3600.0 * float(os.environ.get("HEADLINES_PRESS_NEG_H") or 6)
        return str(rec.get("why") or "no real page") if fresh else ""
    except (OSError, ValueError, AttributeError, TypeError):
        return ""


def press_none_put(job: Path, m: dict, real_only: bool, why: str) -> None:
    if os.environ.get("HEADLINES_PRESS_NEG_CACHE", "1") == "0":
        return
    f = Path(job) / "headlines" / "press_none.json"
    try:
        got = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        got = got if isinstance(got, dict) else {}
        got[_press_none_key(m, real_only)] = {"run": _press_run(), "t": round(time.time(), 1), "why": str(why)[:200],
                                             "claim": str((m or {}).get("claim") or "")[:120]}
        f.parent.mkdir(parents=True, exist_ok=True)
        tmp = f.with_suffix(".tmp")
        tmp.write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(f)
    except (OSError, ValueError):
        pass


def _press_neg(m: dict) -> tuple:
    """What a newspaper search for a press moment depends on: its subject, search, year and claim."""
    return tuple(str((m or {}).get(k) or "") for k in ("subject", "query", "year", "claim"))


def capture_neg_days(why: str) -> float:
    """How long a page that could not be photographed stays skipped: a missing page or another story for a week, a
    wall or a refusal for a day, a timeout, a server error or a rate limit not at all (they pass)."""
    why = str(why or "")
    m = re.match(r"HTTP (\d+)", why)
    if m:
        code = int(m.group(1))
        return 7.0 if code in (404, 410, 451) else 1.0 if code in (401, 403) else 0.0
    if why.startswith("the headline is something else"):
        return 7.0
    if why.startswith("no headline on the page"):
        return 2.0
    if why.startswith("a wall"):
        return 1.0
    return 0.0


def _image_search(photofx, q: str, log, trace) -> list:
    if "trace" in getattr(getattr(photofx.image_search, "__code__", None), "co_varnames", ()):
        return photofx.image_search(q, n=10, log=log, trace=trace)
    return photofx.image_search(q, n=10, log=log)                 # a photofx from before Frontier 6


def _press_search(mv, m: dict, folder: Path, browser=None, trace=None) -> dict:
    """A real scanned page or clipping about the moment, chosen by Claude — or None. `trace` (a dict) gets
    "degraded": True when a source or Claude gave no real answer (then None does not mean "no such page")."""
    import photofx
    subject = str(m.get("subject") or "").strip()
    query = str(m.get("query") or m.get("claim") or subject).strip()
    year = str(m.get("year") or "").strip()
    qs = list(dict.fromkeys(q for q in (f"{subject} {year} newspaper clipping".strip(), f"{query} newspaper",
                                        f'"{subject}" newspapers.com {year}'.strip()) if q.strip()))
    found = []
    if browser is not None:
        for q in qs:
            try:
                found += bing_images(browser, q, 20, trace=trace)
            except Exception as e:                                # noqa: BLE001
                mv.log(f"    headlines: Bing images failed — {str(e)[:80]}")
                if trace is not None:
                    trace["degraded"] = True
    with ThreadPoolExecutor(max_workers=2) as ex:
        found += [c for part in ex.map(lambda q: _image_search(photofx, q, mv.log, trace), qs[:2]) for c in part]
    # a page this video already shows (another press moment's pick) is never chosen twice
    seen = set()
    for other in folder.parent.glob("press_*/press.json"):
        try:
            u = json.loads(other.read_text(encoding="utf-8")).get("url") or ""
            if u:
                seen.add(u)
        except (OSError, ValueError):
            pass
    cands = []
    shown = set(seen)
    for c in found:
        if c["url"] in shown and trace is not None:
            trace["degraded"] = True              # the answer depends on this video's other pages: not remembered
        if c["url"] not in seen:
            seen.add(c["url"])
            cands.append(c)
    if not cands:
        return None
    # a clipping site or an archive first, a stock photo of the man last
    papery = re.compile(r"newspapers?\.com|clipping|newspaper|front page|headline|archive|gazette|times|post|herald|tribune|press", re.I)
    cands.sort(key=lambda c: 0 if papery.search((c.get("source") or "") + " " + (c.get("title") or "")) else 1)
    got = _fetch_via_browser(browser, cands[:16], folder / "found") if browser is not None else \
        photofx.fetch_candidates(query, folder / "found", min_side=560, keep=10, log=mv.log, cands=cands[:18])
    if not got:
        if trace is not None:                    # pages were found and none downloaded: that proves nothing
            trace["fetch_failed"] = trace["degraded"] = True
        return None
    # a clipping site's address names the paper ("/article/the-los-angeles-times-bill-bridges-fight/…"): Claude reads it
    for c, _ in got:
        pg = str(c.get("page") or "")
        if "newspapers.com/article/" in pg:
            c["title"] = f"{c.get('title') or ''} — {pg.split('/article/', 1)[1][:80]}"
    prompt = (PRESS_PICK_PROMPT.replace("[INSERT QUERY HERE]", query).replace("[INSERT SUBJECT HERE]", subject or query)
              .replace("[INSERT CLAIM HERE]", str(m.get("claim") or "")).replace("[INSERT CAPTIONS HERE]",
                                                                                 photofx.captions([c for c, _ in got])))
    views = []
    for k, (_c, pth) in enumerate(got):
        v = pth.with_name(pth.stem + "_view.jpg")
        im = photofx.load_rgb(pth)
        im.thumbnail((1024, 1024))
        im.save(v, "JPEG", quality=88)
        views.append(v)
    with _claude_kind(mv, "headlines.press_pick"):
        raw = mv.claude_vision(prompt.replace("[INSERT N HERE]", str(len(got))), views, max_tokens=700)
    if trace is not None and not isinstance(photofx._json_obj(raw).get("picks"), list):
        trace["degraded"] = True                                  # prose or a cut-off reply: nothing was refused
    for pk in (photofx._json_obj(raw).get("picks") or [])[:2]:
        try:
            n = int(pk.get("n"))
            box = [min(1.0, max(0.0, float(v))) for v in pk.get("box")][:4]
        except (TypeError, ValueError):
            continue
        if not (1 <= n <= len(got) and len(box) == 4 and box[2] > box[0] and box[3] > box[1]):
            continue
        cand, pth = got[n - 1]
        im = photofx.load_rgb(pth)
        if im.width < 700:
            continue
        return {"photo": str(pth), "box": box, "source": cand["source"], "url": cand["url"], "size": list(im.size),
                "paper": str(pk.get("paper") or ""), "date": str(pk.get("date") or ""),
                "about_claim": bool(pk.get("about_claim", True))}
    return None


PRESS_IMAGE_PROMPT = """A photograph of a real American newspaper page from [INSERT YEAR HERE], [INSERT SECTION HERE] section, scanned flat:
yellowed newsprint with a fine paper texture, black ink, the page a hair askew. Across the top, a large bold serif
headline that reads exactly: "[INSERT HEADLINE HERE]". Under it a smaller italic deck: "[INSERT DECK HERE]". Then three
narrow columns of small justified body text in a period newspaper typeface; the first column begins with the dateline
"[INSERT DATELINE HERE]" and the columns contain ONLY these sentences, word for word, in this order — nothing added, no
other names, numbers, quotes or claims; if the columns need more text, continue with these same sentences again:
"[INSERT BODY HERE]". [INSERT PHOTO HERE]Thin rules between
columns, a folio line at the top with only the word "[INSERT FOLIO HERE]" and the date "[INSERT DATE HERE]" — no newspaper name anywhere,
no masthead. Everything looks printed and scanned — halftone dots
in the photograph, slight ink spread — nothing digital, no modern fonts, no colour except the paper's yellow. The whole
page fills the frame."""

PRESS_READ_PROMPT = """This is a generated picture of a newspaper page. Three checks:
1. Does its main headline read, letter for letter, "[INSERT HEADLINE HERE]"?
2. Is the page a believable printed newspaper — real-looking typography, columns, no garbled letters in the headline,
   the deck or the first lines of the body?
3. Read the body text. It may only contain the sentences below (in any amount). Does it state ANY fact that is not in
   them — a different number, an extra name, an age, a quote, a court's vote, a date? If so the page is wrong.
   The sentences: "[INSERT BODY HERE]"
Return ONLY JSON: {"ok": true, "box": [left, top, right, bottom]} with the headline's box as fractions of the picture
(0.0 to 1.0), or {"ok": false, "why": "..."}."""


def press_section(m: dict, story: dict = None) -> str:
    """The section an old paper files the story under: the look's (look.headlines.section), else the one the wire
    story names, else "News" — never a COURTSIDE leftover "Sports" on a story that is not about sport."""
    for v in ((m or {}).get("_section"), (story or {}).get("section")):
        v = re.sub(r"[^\w &'.-]+", "", str(v or ""), flags=re.UNICODE).strip()[:24]
        if v:
            return v[:1].upper() + v[1:]
    return "News"


def _press_write_prompt(m: dict) -> str:
    """PRESS_WRITE_PROMPT's desk and section ask: the look's section when it has one, else the writer names it."""
    sec = press_section(m) if (m or {}).get("_section") else ""
    return (PRESS_WRITE_PROMPT.replace("[INSERT DESK HERE]", f"the {sec.lower()} desk" if sec else "the paper's desk")
            .replace("[INSERT SECTION ASK HERE]", sec if sec else "the section of the paper that ran it, one or two "
                     "words: News, World, Nation, Business, Science, Metro, Sports, Arts"))


def _press_generate(mv, m: dict, folder: Path, story: dict, photo) -> dict:
    """The page drawn by the image model (gpt-image-2) from the wire story, the real photo of the subject as its
    reference, then read back by Claude: the headline must be right, letter for letter. None when it is not."""
    if not hasattr(mv, "image_gen"):
        return None
    subject = str(m.get("subject") or "").strip()
    year = str(m.get("year") or story.get("date") or "").strip()
    body = " ".join(str(x) for x in (story.get("body") or [])[:4])[:900]
    refs = []
    if photo:
        try:
            url = mv.host_image(Path(photo))
            if url:
                refs = [url]
        except Exception:                                       # noqa: BLE001 - drawn without the picture then
            refs = []
    photo_line = (f"Beside the text, a black-and-white halftone newspaper photograph of {subject} — image 1 is the real "
                  f"photograph to print, keep the person exactly as they are. " if refs else "")
    prompt = (PRESS_IMAGE_PROMPT.replace("[INSERT YEAR HERE]", year or "the 1970s").replace("[INSERT HEADLINE HERE]", str(story.get("headline") or ""))
              .replace("[INSERT DECK HERE]", str(story.get("deck") or "")).replace("[INSERT DATELINE HERE]", str(story.get("dateline") or ""))
              .replace("[INSERT BODY HERE]", body).replace("[INSERT PHOTO HERE]", photo_line)
              .replace("[INSERT DATE HERE]", str(story.get("date") or year))
              .replace("[INSERT SECTION HERE]", press_section(m, story).lower())
              .replace("[INSERT FOLIO HERE]", press_section(m, story).upper()))
    out = folder / "drawn.jpg"
    import photofx
    # a rejected page (a garbled word in a column, a wrong headline) is drawn once more before the typeset
    # fallback — Robin wants the drawn page, the HTML one is the last resort
    why = ""
    for attempt in range(2):
        ask = prompt if not why else prompt + (f"\n\nThe previous drawing was rejected: {why[:160]}. Every word of the "
                                               f"headline and of the columns must be spelled exactly as given, legibly.")
        try:
            mv.image_gen(ask, out, label=f"newspaper {subject[:24]}", ref_urls=refs or None)
        except (Exception, SystemExit) as e:                    # noqa: BLE001
            mv.log(f"    headlines: page not drawn — {str(e)[:100]}")
            return None
        if not out.exists():
            return None
        try:
            read = (PRESS_READ_PROMPT.replace("[INSERT HEADLINE HERE]", str(story.get("headline") or ""))
                    .replace("[INSERT BODY HERE]", body))
            with _claude_kind(mv, "headlines.check"):           # token diet A/B: Haiku with HAIKU_HEADLINES_CHECK
                raw = _ab_ask(lambda kw: mv.claude_vision(read, [out], max_tokens=300, **kw),
                              _ab_haiku(mv, "headlines.check", vision=True), lambda r: bool(photofx._json_obj(r)))
            got = photofx._json_obj(raw)
            box = [min(1.0, max(0.0, float(v))) for v in (got.get("box") or [])][:4]
            if got.get("ok") and len(box) == 4 and box[2] > box[0] and box[3] > box[1]:
                break
            why = str(got.get("why") or "headline unreadable")
            mv.log(f"    headlines: drawn page rejected — {why[:80]}" + (" — drawing it again" if attempt == 0 else ""))
        except Exception as e:                                  # noqa: BLE001
            mv.log(f"    headlines: drawn page not checked — {str(e)[:80]}")
            return None
    else:
        return None
    im = photofx.load_rgb(out)
    return {"photo": str(out), "box": box, "source": "drawn", "url": "", "size": list(im.size), "paper": "",
            "date": str(story.get("date") or ""), "drawn": True}


def _press_typeset(mv, m: dict, folder: Path, browser) -> dict:
    """A wire story typeset on newsprint, with the real photo of the subject when one is found: the page as a
    JPEG and where its headline sits."""
    import docgfx
    import photofx
    subject = str(m.get("subject") or "").strip()
    year = str(m.get("year") or "").strip()
    line = str(m.get("line") or m.get("words") or "")
    import langs
    prompt = (_press_write_prompt(m).replace("[INSERT LANGUAGE HERE]", langs.name(video_lang(mv, folder)) or "English")
              .replace("[INSERT CLAIM HERE]", str(m.get("claim") or line)).replace("[INSERT LINE HERE]", line)
              .replace("[INSERT SUBJECT HERE]", subject or "the subject").replace("[INSERT YEAR HERE]", year or "unknown"))
    with _claude_kind(mv, "headlines.press_write"):
        raw = mv.claude(prompt, mv.SCRIPT_MODEL, max_tokens=900)
    story = photofx._json_obj(raw)
    if not story.get("headline") or not story.get("body"):
        raise ValueError("no story came back for the page")
    # the picture on a 1969 page is a 1969 picture: the year goes into the search
    photo = photofx.source_photo(mv, subject, f"{subject} {year}".strip(), folder / "photo") if subject else None
    # the page as the image model prints it — a scanned paper, not a web layout — with the real photo on it
    drawn = _press_generate(mv, m, folder, story, photo)
    if drawn:
        (folder / "story.json").write_text(json.dumps(story, indent=1, ensure_ascii=False), encoding="utf-8")
        mv.log(f"    headlines: page drawn by the image model — {str(story.get('headline'))[:60]!r}")
        return drawn
    esc = lambda x: str(x or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
    fig = ""
    if photo:
        import motion
        fig = (f'<figure><div class="half"><img src="{motion.image_data_uri(photo, 900)}" alt=""></div>'
               f"<figcaption>{esc(subject)}</figcaption></figure>")
    body = [esc(x) for x in (story.get("body") or []) if str(x).strip()][:4]
    dateline = esc(story.get("dateline") or "")
    if body:
        body[0] = f"<b>{dateline}</b> {body[0]}" if dateline else body[0]
    hl = esc(story.get("headline"))
    size = 104 if len(hl) <= 26 else 88 if len(hl) <= 40 else 72
    html = (PRESS_HTML.replace("__FONTS__", docgfx._font_css()).replace("__HLSIZE__", str(size))
            .replace("__DATE__", esc(story.get("date") or year)).replace("__TAG__", "Final Edition")
            .replace("__SECTION__", esc(press_section(m, story)))
            .replace("__HEADLINE__", hl).replace("__DECK__", f'<div id="deck">{esc(story["deck"])}</div>' if story.get("deck") else "")
            .replace("__FIG__", fig).replace("__BODY__", "".join(f"<p>{x}</p>" for x in body)))
    folder.mkdir(parents=True, exist_ok=True)
    page = browser.new_page(viewport={"width": 1600, "height": 2000}, device_scale_factor=1)
    try:
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(300)
        box = page.evaluate("(()=>{const r=document.getElementById('hl').getBoundingClientRect();"
                            "return [r.left/1600,r.top/2000,r.right/1600,r.bottom/2000]})()")
        out = folder / "page.jpg"
        page.screenshot(path=str(out), type="jpeg", quality=92, full_page=False)
    finally:
        page.close()
    (folder / "story.json").write_text(json.dumps(story, indent=1, ensure_ascii=False), encoding="utf-8")
    return {"photo": str(out), "box": [float(v) for v in box], "source": "typeset", "url": "", "size": [1600, 2000],
            "paper": "", "date": str(story.get("date") or ""), "typeset": True, "section": press_section(m, story)}


def _trim_real_page(mv, got: dict, folder: Path):
    """A real page as the web has it is often a photograph of the paper lying on a table, or a scan padded out to a
    square: the paper is cut out of its background (the headline box moved with it) and a paper that is then too
    small to read on a 1080p screen is not used — the camera once drifted off a tiny clipping onto white."""
    import photofx
    try:
        im = photofx.load_rgb(got["photo"])
    except Exception:                                             # noqa: BLE001
        return got
    w, h = im.size
    a = np.asarray(im, dtype=np.int16)
    ring = np.concatenate([a[: max(2, h // 60)].reshape(-1, 3), a[-max(2, h // 60):].reshape(-1, 3),
                           a[:, : max(2, w // 60)].reshape(-1, 3), a[:, -max(2, w // 60):].reshape(-1, 3)])
    bg = np.median(ring, axis=0)
    content = np.abs(a - bg).sum(axis=2) > 60
    ys, xs = np.where(content)
    if len(xs) < 100:
        return got
    x0, x1, y0, y1 = int(xs.min()), int(xs.max()) + 1, int(ys.min()), int(ys.max()) + 1
    if (x1 - x0) * (y1 - y0) < 0.8 * w * h:
        mx, my = int((x1 - x0) * 0.015), int((y1 - y0) * 0.015)
        x0, y0, x1, y1 = max(0, x0 - mx), max(0, y0 - my), min(w, x1 + mx), min(h, y1 + my)
        crop = im.crop((x0, y0, x1, y1))
        out = folder / "real_trim.jpg"
        crop.save(out, "JPEG", quality=92)
        b = got.get("box") or [0, 0, 1, 1]
        cw, ch = crop.size
        got = dict(got, photo=str(out), size=[cw, ch],
                   box=[min(1, max(0, (b[0] * w - x0) / cw)), min(1, max(0, (b[1] * h - y0) / ch)),
                        min(1, max(0, (b[2] * w - x0) / cw)), min(1, max(0, (b[3] * h - y0) / ch))])
        w, h = cw, ch
    if w < 900:
        mv.log(f"    headlines: the real page is a small photo ({w} px across) — printing the story instead")
        return None
    return got


def _made_up(info: dict, folder: Path) -> bool:
    """A press page Frontier made itself — the wire story typeset, or drawn by the image model — not a real one."""
    if info.get("typeset") or info.get("drawn"):
        return True
    try:
        got = json.loads((folder / "press.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return bool(got.get("typeset") or got.get("drawn"))


def press_page(mv, m: dict, folder: Path, out_jpg: Path, browser, real_only: bool = False) -> dict:
    """The old newspaper for a press moment: the real scan when the web has one (cached in press.json), else the
    typeset wire story. Returns the capture-shaped info the scene builder reads (lines in image pixels).
    `real_only`: a real page about this fact or nothing (ValueError) — never a story written for the moment."""
    folder.mkdir(parents=True, exist_ok=True)
    meta = folder / "press.json"
    got = None
    if meta.exists():
        try:
            got = json.loads(meta.read_text(encoding="utf-8"))
            if not Path(got.get("photo", "")).exists():
                got = None
            elif got.get("typeset") and (m or {}).get("_section") and got.get("section") \
                    and got["section"] != press_section(m):
                got = None                  # the look files the story under another section now: set the folio again
        except (OSError, ValueError, AttributeError):
            got = None
    if real_only and got is not None and (got.get("drawn") or got.get("typeset") or not got.get("about_claim", True)):
        raise ValueError("the page kept for it is not a real one (this channel prints no made-up newspaper)")
    if got is None:
        # Frontier 6 (FRONTIER_FAST_NEG_CACHE): a newspaper the web did not have last time — this run's other phase, a
        # re-plan, a re-render — is not searched for again for a week (Bing in Chromium, two image searches, Claude)
        neg = _press_neg(m)
        known = _neg_get("press", *neg)
        trace = {}
        if known:
            mv.log(f"    headlines: {known} for {str(m.get('claim'))[:60]!r} — remembered from an earlier search")
        else:
            try:
                got = _press_search(mv, m, folder, browser, trace=trace)
                if got is None and trace.get("fetch_failed") and trace.get("cached") and not trace.get("live"):
                    # the cross-job search cache gave pages that no longer download: once more, live
                    mv.log("    headlines: no cached page downloads any more — searching live once")
                    trace = {"live": True}
                    got = _press_search(mv, m, folder, browser, trace=trace)
            except Exception as e:                                # noqa: BLE001
                mv.log(f"    headlines: newspaper search failed — {str(e)[:100]}")
                got = None
                trace["degraded"] = True
            if got is not None and not (got.get("drawn") or got.get("typeset")):
                got = _trim_real_page(mv, got, folder)
            if got is None and not trace.get("degraded"):
                _neg_put("press", "no real page about it was found", *neg)
        if real_only and (got is None or not got.get("about_claim", True) or got.get("drawn") or got.get("typeset")):
            err = ValueError("no real page about it was found (this channel prints no made-up newspaper)")
            err.degraded = bool(trace.get("degraded"))         # S3-10: a search that did not really answer
            raise err
        if got is not None and not got.get("about_claim", True):
            # a real page about the person but not about this fact: the page the image model prints from the wire
            # story says what the narration says — the real one stays as the fallback
            mv.log(f"    headlines: the real page found is not about {str(m.get('claim'))[:50]!r} — printing the story instead")
            try:
                drawn = _press_typeset(mv, m, folder, browser)
                if drawn and (drawn.get("drawn") or drawn.get("typeset")):
                    got = drawn if drawn.get("drawn") else got
            except Exception as e:                                # noqa: BLE001
                mv.log(f"    headlines: story not printed — {str(e)[:80]}; the real page stays")
        if got is None:
            mv.log(f"    headlines: no real page found for {str(m.get('claim'))[:60]!r} — printing the wire story")
            got = _press_typeset(mv, m, folder, browser)
        meta.write_text(json.dumps(got, indent=1, ensure_ascii=False), encoding="utf-8")
    import photofx
    im = photofx.load_rgb(got["photo"])
    if im.width > 2200:
        im = im.resize((2200, round(im.height * 2200 / im.width)), Image.LANCZOS)
    im.save(out_jpg, "JPEG", quality=92)
    w, h = im.size
    b = got["box"]
    line = {"x": b[0] * w, "y": b[1] * h, "w": (b[2] - b[0]) * w, "h": (b[3] - b[1]) * h}
    site = got.get("paper") or ("Associated Press" if (got.get("typeset") or got.get("drawn")) else got.get("source", ""))
    date = got.get("date") or ""
    return {"ok": True, "url": got.get("url", ""), "domain": got.get("source", ""), "site": site, "date": "",
            "text": "", "target": "headline", "lines": [line], "img_w": w, "img_h": h, "dark": False, "press": True,
            "outlet": site, "credit_text": f"{site}  ·  {date}" if date else site, "typeset": bool(got.get("typeset")),
            "drawn": bool(got.get("drawn"))}


# ════════════════════════════════════════════════════════════════════════════
# SKIN SHEETS — every autostyle v2 skin on a real captured page (python headlines.py demo FIXTURES)
# ════════════════════════════════════════════════════════════════════════════
DEMO_STORY = {"headline": "Crippled Apollo 13 Heads For Home", "deck": "Astronauts ride the lunar module around the moon",
              "dateline": "HOUSTON (AP) —", "date": "April 14, 1970", "section": "Science",
              "body": ["An oxygen tank aboard Apollo 13 exploded on the way to the moon, crippling the spacecraft's "
                       "service module and ending the planned landing.",
                       "Astronauts James Lovell, John Swigert and Fred Haise moved into the lunar module Aquarius and "
                       "used it as a lifeboat while the spacecraft swung around the moon.",
                       "Flight controllers in Houston worked through the night on a plan to bring the crew home."]}


def _snap(items: list, scale: float = 0.5) -> list:
    """[(scene, [t, ...])] -> [[frame, ...]] — chosen frames of headline scenes, no clip encoded."""
    from playwright.sync_api import sync_playwright
    out = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"])
        try:
            for sc, times in items:
                page = browser.new_page(viewport={"width": W, "height": H}, device_scale_factor=scale)
                errors = []
                page.on("pageerror", lambda e: errors.append(str(e)))
                page.set_content(build_html(sc), wait_until="load")
                page.wait_for_function("window.__ready===true", timeout=60000)
                frames = []
                for t in times:
                    page.evaluate("(t)=>window.renderFrame(t)", float(t))
                    raw = page.screenshot(type="jpeg", quality=92, clip={"x": 0, "y": 0, "width": W, "height": H})
                    frames.append(Image.open(io.BytesIO(raw)).convert("RGB"))
                page.close()
                if errors:
                    raise RuntimeError(f"headline page error: {errors[0][:200]}")
                out.append(frames)
        finally:
            browser.close()
    return out


def _typeset_demo(folder: Path, story: dict = None) -> tuple:
    """(page.jpg, capture-shaped info) of a typeset old paper set offline from a fixed story — no Claude, no web."""
    import docgfx
    from playwright.sync_api import sync_playwright
    story = dict(story or DEMO_STORY)
    folder.mkdir(parents=True, exist_ok=True)
    esc = lambda x: str(x or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    body = [esc(x) for x in story["body"]]
    body[0] = f"<b>{esc(story['dateline'])}</b> {body[0]}"
    hl = esc(story["headline"])
    html = (PRESS_HTML.replace("__FONTS__", docgfx._font_css()).replace("__HLSIZE__", str(104 if len(hl) <= 26 else 88 if len(hl) <= 40 else 72))
            .replace("__DATE__", esc(story["date"])).replace("__TAG__", "Final Edition")
            .replace("__SECTION__", esc(press_section({}, story)))
            .replace("__HEADLINE__", hl).replace("__DECK__", f'<div id="deck">{esc(story["deck"])}</div>')
            .replace("__FIG__", "").replace("__BODY__", "".join(f"<p>{x}</p>" for x in body)))
    out = folder / "typeset.jpg"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-gpu", "--force-color-profile=srgb"])
        try:
            page = browser.new_page(viewport={"width": 1600, "height": 2000}, device_scale_factor=1)
            page.set_content(html, wait_until="load")
            page.wait_for_timeout(300)
            box = page.evaluate("(()=>{const r=document.getElementById('hl').getBoundingClientRect();"
                                "return [r.left,r.top,r.right-r.left,r.bottom-r.top]})()")
            page.screenshot(path=str(out), type="jpeg", quality=92)
        finally:
            browser.close()
    info = {"lines": [{"x": box[0], "y": box[1], "w": box[2], "h": box[3]}], "img_w": 1600, "img_h": 2000, "dark": False,
            "credit_text": f"Associated Press  ·  {story['date']}", "target": "headline"}
    return out, info


def demo(out: Path, fixtures=None, only: str = "", work: Path = None) -> list:
    """Contact sheets of every headline skin (autostyle v2): sheet_headline_skins (each skin x each of its ways onto a
    news page) and sheet_headline_press (each skin on a real old newspaper, plus a typeset page whose folio now names
    the story's section). fixtures: a folder with hl_news.jpg/.json and hl_press.jpg/.json (captures from real jobs)."""
    import photofx
    out = Path(out)
    fx = Path(fixtures) if fixtures else None
    made = []
    want = {x.strip() for x in str(only or "").split(",") if x.strip()}
    if fx is None or not (fx / "hl_news.json").exists():
        print("  headlines demo: needs a fixtures folder with hl_news.jpg/.json (a captured page)")
        return made

    def scene(name, variant, skin, press=False, k=0, extra=None):
        info = json.loads((fx / f"{name}.json").read_text(encoding="utf-8")) if isinstance(name, str) else name[1]
        jpg = fx / f"{name}.jpg" if isinstance(name, str) else name[0]
        sc = scene_from_capture(info, jpg, info, HL_DUR, LEAD_S, seed=31 + k * 7, skin=skin)
        sc["variant"] = variant
        if press:
            sc["press"] = True
        if skin != "default":
            sc["v"] = 2
        sc.update(extra or {})
        return sc
    if not want or "headline_skins" in want:
        rows = []
        for skin in SKIN_IDS:
            vs = SKINS[skin].get("variants") or ["window", "paper", "scan"]
            for k, v in enumerate(vs):
                sc = scene("hl_news", v, skin, k=k)
                rows.append((f"headline skin: {skin}" + ("  (today)" if skin == "default" else "") + f" / {v}   t = 0.6 / 2.2 / 4.6",
                             _snap([(sc, [0.6, 2.2, 4.6])])[0]))
        made.append(photofx.contact_sheet(rows, out / "sheet_headline_skins.jpg", "HEADLINES v2 - skins on a real news page", tile_w=480))
    if (not want or "headline_press" in want) and (fx / "hl_press.json").exists():
        rows = []
        for skin in SKIN_IDS:
            if skin == "clean_web":
                continue                             # a clean web page skin leaves old papers as they are today
            sc = scene("hl_press", "press", skin, press=True, extra={"smooth": True} if skin == "default" else None)
            rows.append((f"old newspaper (real scan) under: {skin}" + ("  (today, smooth)" if skin == "default" else "") +
                         "   t = 0.5 / 2.6 / 5.2", _snap([(sc, [0.5, 2.6, 5.2])])[0]))
        jpg, info = _typeset_demo((Path(work) if work else out / "work") / "typeset")
        sc = scene((jpg, info), "press", "default", press=True, extra={"smooth": True})
        rows.append(("typeset wire page: the folio names the story's own section (Science), no 'Sports' leftover",
                     _snap([(sc, [0.5, 2.6, 5.2])])[0]))
        made.append(photofx.contact_sheet(rows, out / "sheet_headline_press.jpg", "HEADLINES v2 - old newspapers per skin", tile_w=480))
    return made


# ════════════════════════════════════════════════════════════════════════════
# CLI
# ════════════════════════════════════════════════════════════════════════════
def check(out: Path = None) -> int:
    """A reference page and a news search, straight through capture, the window and a few
    rendered frames: reports any script error in seconds. Writes preview/_headlines_check.png."""
    from playwright.sync_api import sync_playwright
    out = Path(out or HERE / "preview")
    out.mkdir(parents=True, exist_ok=True)
    bad = 0
    png, jpg = out / "_headlines_check_page.png", out / "_headlines_check_page.jpg"
    info = capture("https://en.wikipedia.org/wiki/Moon_landing", png, "Moon landing",
                   claim="Apollo 11 was the first crewed mission to land on the Moon, in July 1969.")
    print(f"  {'ok  ' if info['ok'] else 'FAIL'} capture: {info.get('target') or info.get('why')}"
          f" — {(info.get('quote') or info.get('text') or '')[:80]!r}")
    if not info["ok"]:
        return 1
    geo = compose_window(png, info, jpg)
    sc = scene_from_capture(info, jpg, geo, 6.5, 1.3)
    news = bing_news("central bank interest rates", "en", 3)
    print(f"  {'ok  ' if news else 'FAIL'} news search: {len(news)} results" + (f", e.g. {news[0]['title'][:60]!r}" if news else ""))
    bad += not news
    with sync_playwright() as pw:
        browser = pw.chromium.launch(args=["--disable-gpu", "--force-color-profile=srgb"])
        page = browser.new_page(viewport={"width": W, "height": H})
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.set_content(build_html(sc), wait_until="load")
        try:
            page.wait_for_function("window.__ready===true", timeout=60000)
            for t in (0.4, 0.7, 2.2, 4.8):
                page.evaluate("(t)=>window.renderFrame(t)", t)
            page.screenshot(path=str(out / "_headlines_check.png"))
        except Exception as e:                                  # noqa: BLE001
            errors.append(str(e))
        browser.close()
    print(f"  {'ok  ' if not errors else 'FAIL'} page: " + (str(errors[0])[:200] if errors else "renders"))
    png.unlink(missing_ok=True)
    return bad + bool(errors)


def _cli() -> None:
    import argparse
    ap = argparse.ArgumentParser(description="HEADLINES DLC")
    ap.add_argument("cmd", choices=["show", "find", "check", "demo"])
    ap.add_argument("what", nargs="?", default="", help="show: a page address · find: a search · demo: a fixtures folder")
    ap.add_argument("--only", default="", help="demo: headline_skins,headline_press")
    ap.add_argument("--claim", default="", help="show: highlight the sentence that states this instead of the headline")
    ap.add_argument("--expect", default="")
    ap.add_argument("--reference", action="store_true", help="find: search Wikipedia instead of the news")
    ap.add_argument("--lang", default="en")
    ap.add_argument("--seconds", type=float, default=6.5)
    ap.add_argument("--hit", type=float, default=1.3)
    ap.add_argument("--out", default=str(HERE / "preview"))
    ap.add_argument("--work", default="", help="demo: where the typeset page's files go (default: OUT/work)")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    if a.cmd == "check":
        sys.exit(1 if check(out) else 0)
    if a.cmd == "demo":
        for p in demo(out, a.what or None, a.only, a.work or None):
            print(f"  {p}")
        return
    if a.cmd == "find":
        for c in (wikipedia if a.reference else bing_news)(a.what, a.lang):
            print(f"  {c['outlet'][:24]:24s} {c['date'][:16]:16s} {c['title'][:90]}\n  {'':24s} {c['url']}")
        return
    stem = "headline_" + re.sub(r"[^a-z0-9]+", "_", _domain(a.what))[:40]
    png, jpg, mp4 = out / f"{stem}.png", out / f"{stem}.jpg", out / f"{stem}.mp4"
    t0 = time.time()
    info = capture(a.what, png, a.expect, claim=a.claim)
    if not info["ok"]:
        sys.exit(f"  could not use that page: {info.get('why')}")
    print(f"  captured in {time.time() - t0:.1f}s: {info['target']} {(info.get('quote') or info['text'])[:90]!r}")
    geo = compose_window(png, info, jpg)
    sc = scene_from_capture(info, jpg, geo, a.seconds, a.hit)
    mp4.unlink(missing_ok=True)
    render([(sc, mp4)], workers=1)
    png.unlink(missing_ok=True)
    print(f"  {mp4}  ({time.time() - t0:.0f}s)")


if __name__ == "__main__":
    _cli()
