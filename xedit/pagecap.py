#!/usr/bin/env python3
"""xedit/pagecap.py — REAL page captures for the PAGES family (js/skills_pages.js): YouTube pages + X posts.

Screenshots of the live pages (never retyped), plus the element boxes the highlights land on (Playwright locators +
DOM Ranges: exact word / character rectangles), so a highlighter swipe sits on the real words, not on guesses.

    from xedit import pagecap
    with pagecap.Browser() as b:                       # ONE headless Chromium, behind Frontier's machine gate
        cap = b.capture("https://www.youtube.com/@MrBeast/videos", "pages/channel.png", theme="dark",
                        css=pagecap.YT_NO_CHROME, boxes={"avatar": "yt-decorated-avatar-view-model"},
                        texts={"subs": ("yt-content-metadata-view-model", "521M subscribers")})
        tw = b.tweet("https://x.com/MrBeast/status/1797057918153499065", "pages/tweet_1797057918153499065.png")
        ch = b.youtube_channel("@MrBeast", "pages/channel.png")                       # header + first grid rows
        wa = b.youtube_watch("plN7JMbadRg", "pages/watch.png", comments=["Netflix series"])   # + pages/watch_atlas.png
    pagecap.find_tweets("MrBeast", "passed T-Series most subscribed", n=3)

The YouTube recipes youtube_channel() / youtube_watch() are the capture scripts that made replicas/r14_mrbeast/pages
(tools/caps/c02_capture.py, c07_watch.py) folded into the tool.

Every capture writes <png> and <png>.json: {url, captured (UTC ISO), theme, scale, size [w, h] (PNG px),
boxes {name: [x, y, w, h]}, words {name: [[x, y, w, h, word], …]}, chars {name: [[x, y, w, h, ch], …]},
texts {name: "the text found"}} — all rectangles in PNG pixels — and appends {file, url, captured, shows} to
captions.json beside the PNG.

Rules (Robin): pages are real captures; the UI may be cropped or hidden with page CSS BEFORE the screenshot, never
painted over afterwards. X posts come through X's official oEmbed (no login): the blockquote is rendered by
platform.x.com/widgets.js and the rendered card is screenshotted. find_tweets() researches candidate posts with the
engine's Claude helper (web search) or BRAVE_API_KEY, then verifies every candidate through oEmbed.

CLI (from ~/Desktop/Frontier):
    python3 -m xedit.pagecap page URL OUT.png [--theme dark|light] [--full] [--wait 6]
    python3 -m xedit.pagecap tweet URL OUT.png [--theme dark|light]
    python3 -m xedit.pagecap find "SUBJECT" "TOPIC" [--n 3] [--handle MrBeast]
"""
from __future__ import annotations

import contextlib
import datetime as _dt
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
FRONTIER = HERE.parent
if str(FRONTIER) not in sys.path:
    sys.path.insert(0, str(FRONTIER))

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/141.0.0.0 Safari/537.36")
ARGS = ["--disable-gpu", "--force-color-profile=srgb", "--font-render-hinting=none", "--autoplay-policy=no-user-gesture-required"]
OEMBED = "https://publish.twitter.com/oembed"

# YouTube: consent answered (SOCS / CONSENT), English, US; PREF f6=400 = dark theme
YT_CONSENT = [{"name": "SOCS", "value": "CAESEwgDEgk0ODE3Nzk3MjQaAmVuIAEaBgiA_LyaBg", "domain": ".youtube.com", "path": "/"},
              {"name": "CONSENT", "value": "YES+cb", "domain": ".youtube.com", "path": "/"}]

# hide the masthead (logo, search, "Sign in") and the left guide; the page content takes the freed width
YT_NO_CHROME = """
#masthead-container, ytd-masthead, tp-yt-app-drawer#guide, #guide, ytd-mini-guide-renderer, #guide-wrapper,
tp-yt-paper-dialog, ytd-popup-container, #consent-bump, ytd-consent-bump-v2-lightbox, yt-mealbar-promo-renderer,
ytd-banner-promo-renderer, #ticket-shelf { display: none !important; }
ytd-app { --ytd-masthead-height: 0px !important; }
ytd-app ytd-page-manager, ytd-page-manager#page-manager { margin-top: 0 !important; margin-left: 0 !important; }
html, body { overflow-x: hidden !important; }
"""


# the watch page: the "Sign in to confirm you're not a bot" screen (a flagged machine) hides the whole player chain —
# hidden again here, the player made visible, the controls shown, the duration text hidden (a counter draws it)
YT_WATCH_CSS = YT_NO_CHROME + """
#error-screen, yt-playability-error-supported-renderers, ytd-player #error-screen, .ytp-error, .ytp-error-content, yt-player-error-message-renderer,
ytd-feed-nudge-renderer, yt-mealbar-promo-renderer { display: none !important; }
#player-container-outer, #player-container-inner, #player-container, ytd-player, ytd-player #container, #movie_player, .player-container-background,
.player-container-background-image, .ytp-cued-thumbnail-overlay, .ytp-cued-thumbnail-overlay-image, .html5-video-container { visibility: visible !important; }
.html5-video-player .ytp-chrome-bottom { display: block !important; opacity: 1 !important; visibility: visible !important; }
.html5-video-player .ytp-gradient-bottom { display: block !important; opacity: 1 !important; visibility: visible !important; }
.html5-video-player .ytp-time-duration { visibility: hidden !important; }
"""
JS_THREADS = r"""(n) => [...document.querySelectorAll('ytd-comment-thread-renderer')].slice(0, n).map((e, i) => {
  const R = x => { if (!x) return null; const r = x.getBoundingClientRect(); return [r.left + scrollX, r.top + scrollY, r.width, r.height]; };
  const a = e.querySelector('#author-text'), th = e.querySelector('#author-thumbnail'), c = e.querySelector('#content-text');
  return {i, author: a ? a.innerText.trim() : '', text: c ? c.innerText.trim() : '', thread: R(e), pinned: !!e.querySelector('#pinned-comment-badge'),
          likes: (e.querySelector('#vote-count-middle') || {}).innerText || ''}; })"""


def yt_cookies(theme: str = "dark") -> list:
    pref = "f6=400&hl=en&gl=US" if theme == "dark" else "hl=en&gl=US"
    return YT_CONSENT + [{"name": "PREF", "value": pref, "domain": ".youtube.com", "path": "/"}]


# ── DOM helpers (run in the page) ────────────────────────────────────────────────────────────────────────────────
JS_HELPERS = r"""
window.__pc = (function () {
  const doc = r => [r.left + window.scrollX, r.top + window.scrollY, r.width, r.height];
  function el(spec) {                          // "css" | {sel, nth, has} (has = a text the element must contain)
    if (!spec) return null;
    if (typeof spec === 'string') return document.querySelector(spec);
    const all = [...document.querySelectorAll(spec.sel)].filter(e => !spec.has || (e.innerText || e.textContent || '').includes(spec.has));
    return all[spec.nth || 0] || null;
  }
  function box(spec) { const e = el(spec); if (!e) return null; const r = e.getBoundingClientRect(); return r.width > 0 ? doc(r) : null; }
  function textNodes(root) { const out = []; const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    let n; while ((n = w.nextNode())) { if (n.nodeValue && n.nodeValue.length) out.push(n); } return out; }
  // the rectangles of `needle` (nth occurrence) inside root's text, one entry per word (several rects if it wraps)
  function find(rootSpec, needle, nth) {
    const root = el(rootSpec); if (!root) return null;
    const nodes = textNodes(root); let all = '', map = [];
    for (const n of nodes) { map.push([all.length, n]); all += n.nodeValue.replace(/\u00a0/g, ' '); }
    needle = String(needle).replace(/\u00a0/g, ' ');
    let idx = -1, from = 0; for (let k = 0; k <= (nth || 0); k++) { idx = all.indexOf(needle, from); if (idx < 0) return null; from = idx + 1; }
    const at = i => { let lo = 0; for (let k = 0; k < map.length; k++) if (map[k][0] <= i) lo = k; return [map[lo][1], i - map[lo][0]]; };
    const rangeRects = (a, b) => { const r = document.createRange(); const [n0, o0] = at(a), [n1, o1] = at(b - 1);
      r.setStart(n0, o0); r.setEnd(n1, o1 + 1); return [...r.getClientRects()].filter(q => q.width > 0.5).map(doc); };
    const words = [], re = /\S+/g; let m;
    while ((m = re.exec(needle))) { const a = idx + m.index, b = a + m[0].length;
      for (const q of rangeRects(a, b)) words.push(q.concat([m[0]])); }
    const chars = [];
    for (let i = idx; i < idx + needle.length; i++) { if (/\s/.test(all[i])) continue; const q = rangeRects(i, i + 1)[0]; if (q) chars.push(q.concat([all[i]])); }
    const rs = rangeRects(idx, idx + needle.length); let x0 = 1e9, y0 = 1e9, x1 = -1e9, y1 = -1e9;
    for (const q of rs) { x0 = Math.min(x0, q[0]); y0 = Math.min(y0, q[1]); x1 = Math.max(x1, q[0] + q[2]); y1 = Math.max(y1, q[1] + q[3]); }
    return { box: [x0, y0, x1 - x0, y1 - y0], words, chars, lines: rs, text: needle };
  }
  // the whole text of an element, word by word
  function allWords(rootSpec) { const e = el(rootSpec); if (!e) return null; const t = (e.innerText || e.textContent || '').trim();
    const first = t.split('\n')[0]; return first ? find(rootSpec, first, 0) : null; }
  function style(spec) { const e = el(spec); if (!e) return null; const s = getComputedStyle(e);
    return { font: s.font, family: s.fontFamily, size: s.fontSize, weight: s.fontWeight, color: s.color, bg: s.backgroundColor, lh: s.lineHeight }; }
  return { el, box, find, allWords, style };
})();
"""


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).replace(microsecond=0).isoformat()


def _scale_rect(r, k: float, ox: float = 0.0, oy: float = 0.0):
    return [round((r[0] - ox) * k, 1), round((r[1] - oy) * k, 1), round(r[2] * k, 1), round(r[3] * k, 1)] + list(r[4:])


def _hms(v) -> int:
    """Seconds of '3479' / 'PT57M59S' / '57:59' / '1:02:03' (0 when not a length)."""
    s = str(v or "").strip()
    if re.fullmatch(r"\d{1,6}", s):
        return int(s)
    m = re.fullmatch(r"P?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s, re.I)
    if m and any(m.groups()):
        return int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60 + int(m.group(3) or 0)
    if re.fullmatch(r"\d{1,2}(?::\d{2}){1,2}", s):
        out = 0
        for p in s.split(":"):
            out = out * 60 + int(p)
        return out
    return 0


def watch_parts(out, rec: dict, color: str = "", pad: int = 6) -> dict:
    """A youtube_watch capture's counter parts in pages_prep's format {plate_img, plate_box, atlas_img, atlas_chars}:
    <out>.dur_atlas.png = the white-on-black glyph atlas (rec['atlas']) made RGBA in the read-out's colour (alpha =
    the glyphs), <out>.dur_plate.png = the page's own pixels round the hidden read-out (box 'dur'). No browser."""
    from PIL import Image, ImageOps
    out = Path(out)
    at = rec.get("atlas") or {}
    src = out.with_name(str(at.get("file") or ""))
    if not at.get("file") or not src.exists() or not at.get("chars"):
        raise ValueError("no duration atlas")
    rgb = [int(float(v)) for v in re.findall(r"[\d.]+", color or "")[:3]]
    rgb = rgb if len(rgb) == 3 else [255, 255, 255]
    atlas = Path(str(out) + ".dur_atlas.png")
    with Image.open(src) as im:
        a = ImageOps.autocontrast(im.convert("L"), cutoff=0)
    Image.merge("RGBA", tuple(Image.new("L", a.size, c) for c in rgb) + (a,)).save(atlas)
    parts = {"atlas_img": atlas.name, "atlas_chars": [list(q) for q in at["chars"]]}
    db = (rec.get("boxes") or {}).get("dur")
    if db and db[2] > 0 and db[3] > 0:
        with Image.open(out) as page:
            W, H = page.size
            x0, y0 = max(0, int(db[0] - pad)), max(0, int(db[1] - pad))
            x1, y1 = min(W, int(db[0] + db[2] + pad + 0.999)), min(H, int(db[1] + db[3] + pad + 0.999))
            if x1 > x0 and y1 > y0:
                plate = Path(str(out) + ".dur_plate.png")
                page.crop((x0, y0, x1, y1)).save(plate)
                parts.update({"plate_img": plate.name, "plate_box": [float(x0), float(y0), float(x1 - x0), float(y1 - y0)]})
    return parts


def _captions_add(png: Path, url: str, shows: str, extra: dict = None) -> None:
    f = png.parent / "captions.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else []
    except ValueError:
        d = []
    d = [e for e in d if e.get("file") != png.name]
    d.append(dict({"file": png.name, "url": url, "captured": _now(), "shows": shows}, **(extra or {})))
    f.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")


class Browser:
    """One gated headless Chromium for a batch of captures (closes on exit)."""

    def __init__(self, viewport=(1600, 900), scale: float = 2.0, locale: str = "en-US", browser=None):
        """browser: an already running Playwright browser to work in (no second Chromium is started)."""
        self.viewport, self.scale, self.locale = viewport, scale, locale
        self.browser, self.pw, self._own = browser, None, browser is None

    def __enter__(self):
        if not self._own:
            return self
        from playwright.sync_api import sync_playwright
        try:
            import motion
            gate = motion._PW_START                 # Frontier's machine-wide browser gate
        except Exception:                           # noqa: BLE001
            gate = contextlib.nullcontext()
        with gate:
            self.pw = sync_playwright().start()
            try:
                self.browser = self.pw.chromium.launch(args=ARGS)
            except BaseException:
                self.pw.stop()
                raise
        return self

    def __exit__(self, *a):
        if not self._own:
            return False
        for f in (lambda: self.browser.close(), lambda: self.pw.stop()):
            try:
                f()
            except Exception:                       # noqa: BLE001
                pass
        return False

    # ── a context + page ─────────────────────────────────────────────────────────────────────────────────────────
    def page(self, theme: str = "dark", scale: float = None, viewport=None, cookies=None):
        vp = viewport or self.viewport
        ctx = self.browser.new_context(viewport={"width": vp[0], "height": vp[1]}, device_scale_factor=scale or self.scale,
                                       locale=self.locale, user_agent=UA, color_scheme="dark" if theme == "dark" else "light")
        ctx.add_cookies(cookies if cookies is not None else yt_cookies(theme))
        pg = ctx.new_page()
        pg.set_default_timeout(60000)
        return ctx, pg

    @staticmethod
    def measure(pg, boxes: dict = None, texts: dict = None, styles: dict = None) -> dict:
        """boxes {name: spec}, texts {name: (root spec, needle[, nth]) | root spec (its first line)}, styles {name: spec}
        → {boxes, words, chars, lines, texts, styles} in CSS px, document coordinates."""
        pg.evaluate(JS_HELPERS)
        out = {"boxes": {}, "words": {}, "chars": {}, "lines": {}, "texts": {}, "styles": {}}
        for k, spec in (boxes or {}).items():
            r = pg.evaluate("(s)=>window.__pc.box(s)", spec)
            if r:
                out["boxes"][k] = r
        for k, spec in (texts or {}).items():
            if isinstance(spec, (list, tuple)):
                r = pg.evaluate("(a)=>window.__pc.find(a[0], a[1], a[2]||0)", list(spec))
            else:
                r = pg.evaluate("(s)=>window.__pc.allWords(s)", spec)
            if r:
                out["boxes"][k] = r["box"]
                out["words"][k], out["chars"][k], out["lines"][k], out["texts"][k] = r["words"], r["chars"], r["lines"], r["text"]
        for k, spec in (styles or {}).items():
            s = pg.evaluate("(s)=>window.__pc.style(s)", spec)
            if s:
                out["styles"][k] = s
        return out

    def shoot(self, pg, out, url: str, theme: str, m: dict, clip=None, full: bool = False, shows: str = "",
              scale: float = None, extra: dict = None, omit_background: bool = False) -> dict:
        """Screenshot (clip in CSS px, document coordinates) + the measured rectangles in PNG px → <out>.json."""
        out = Path(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        k = float(scale or self.scale)
        kw = {"path": str(out), "type": "png", "omit_background": omit_background}
        ox = oy = 0.0
        if clip:
            kw["clip"] = {"x": clip[0], "y": clip[1], "width": clip[2], "height": clip[3]}
            kw["full_page"] = True
            ox, oy = clip[0], clip[1]
        elif full:
            kw["full_page"] = True
        else:
            sx, sy = pg.evaluate("[window.scrollX, window.scrollY]")
            ox, oy = sx, sy
        pg.screenshot(**kw)
        from PIL import Image
        with Image.open(out) as im:
            size = list(im.size)
        rec = {"url": url, "captured": _now(), "theme": theme, "scale": k, "size": size, "origin_css": [ox, oy],
               "boxes": {n: _scale_rect(r, k, ox, oy) for n, r in m.get("boxes", {}).items()},
               "words": {n: [_scale_rect(r, k, ox, oy) for r in v] for n, v in m.get("words", {}).items()},
               "chars": {n: [_scale_rect(r, k, ox, oy) for r in v] for n, v in m.get("chars", {}).items()},
               "lines": {n: [_scale_rect(r, k, ox, oy) for r in v] for n, v in m.get("lines", {}).items()},
               "texts": m.get("texts", {}), "styles": m.get("styles", {})}
        if extra:
            rec.update(extra)
        Path(str(out) + ".json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
        _captions_add(out, url, shows, {"size": size})
        return rec

    def capture(self, url: str, out, theme: str = "dark", css: str = "", wait_s: float = 6.0, actions=None,
                boxes: dict = None, texts: dict = None, styles: dict = None, clip=None, full: bool = False,
                shows: str = "", scale: float = None) -> dict:
        """One page: load, consent cookies, page CSS, optional actions(pg) (click / scroll / pause), measure, shoot."""
        ctx, pg = self.page(theme, scale)
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=90000)
            time.sleep(wait_s)
            if css:
                pg.add_style_tag(content=css)
                time.sleep(0.8)
            if actions:
                actions(pg)
            m = self.measure(pg, boxes, texts, styles)
            c = clip(pg, m) if callable(clip) else clip
            return self.shoot(pg, out, url, theme, m, clip=c, full=full, shows=shows, scale=scale)
        finally:
            ctx.close()

    # ── YouTube recipes (r14_mrbeast: tools/caps/c02_capture.py + c07_watch.py) ─────────────────────────────────────
    def youtube_channel(self, handle: str, out, theme: str = "dark", items: int = 6, scale: float = None) -> dict:
        """A channel's Videos tab (masthead + guide hidden): the header and the first `items` grid items.
        boxes avatar, name, meta, banner, tabs, header, actions, thumb{k}, item{k}, badge{k}, meta{k};
        texts subs ("NNN subscribers"), handle, videos_n, title{k}. → the shoot record (+ "items": titles / meta)."""
        url = handle if handle.startswith("http") else f"https://www.youtube.com/{handle if handle.startswith('@') else '@' + handle}/videos"
        ctx, pg = self.page(theme, scale)
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=90000); time.sleep(7)
            pg.add_style_tag(content=YT_NO_CHROME); time.sleep(1.2)
            pg.evaluate("window.scrollTo(0, 600)"); time.sleep(1.5); pg.evaluate("window.scrollTo(0, 0)"); time.sleep(1.5)
            its = pg.evaluate("""(n) => [...document.querySelectorAll('ytd-rich-item-renderer')].slice(0, n).map((e, i) => {
                const h = e.querySelector('h3'), m = e.querySelector('yt-content-metadata-view-model'), r = e.getBoundingClientRect();
                return {i, title: h ? h.innerText.trim() : '', meta: m ? m.innerText.replace(/\\n/g, ' | ') : '', item: [r.left + scrollX, r.top + scrollY, r.width, r.height]}; })""", items)
            meta = pg.evaluate("() => { const m = document.querySelector('yt-content-metadata-view-model'); return m ? m.innerText : '' }")
            boxes = {"avatar": "yt-decorated-avatar-view-model", "name": "yt-dynamic-text-view-model", "meta": "yt-content-metadata-view-model",
                     "banner": "yt-image-banner-view-model", "tabs": "yt-tab-group-shape", "actions": "yt-flexible-actions-view-model", "header": "yt-page-header-view-model"}
            texts = {}
            for key, rx in (("subs", r"[\d.,]+[KMB]? subscribers"), ("handle", r"@[\w.-]+"), ("videos_n", r"[\d.,]+[KMB]? videos")):
                mm = re.search(rx, meta or "")
                if mm:
                    texts[key] = ("yt-content-metadata-view-model", mm.group(0))
            for it in its:
                k = it["i"]
                boxes.update({f"thumb{k}": {"sel": "ytd-rich-item-renderer yt-thumbnail-view-model", "nth": k}, f"item{k}": {"sel": "ytd-rich-item-renderer", "nth": k},
                              f"badge{k}": {"sel": "ytd-rich-item-renderer badge-shape", "nth": k}, f"meta{k}": {"sel": "ytd-rich-item-renderer yt-content-metadata-view-model", "nth": k}})
                if it["title"]:
                    texts[f"title{k}"] = ({"sel": "ytd-rich-item-renderer h3", "nth": k}, it["title"])
            m = self.measure(pg, boxes, texts)
            bottom = max([it["item"][1] + it["item"][3] for it in its] or [900]) + 36
            rec = self.shoot(pg, out, url, theme, m, clip=[0, 0, self.viewport[0], bottom], scale=scale,
                             shows=f"{handle} channel header + Videos tab ({theme}, masthead/guide hidden by CSS)")
            rec["items"] = its
            return rec
        finally:
            ctx.close()

    def youtube_watch(self, video: str, out, theme: str = "light", comments=(), desc_px: int = 132, poster: bool = True,
                      atlas: bool = True, threads: int = 10, scale: float = None) -> dict:
        """A watch page: description expanded and CSS-cropped to desc_px, the bot-check screen hidden, the player visible
        (YouTube's own thumbnail of the video as the cued poster when the player is empty), controls shown, the duration
        text hidden; the capture runs down to the last comment named in `comments` (substrings). boxes: player, bar,
        time_cur, dur, title_box, owner, info, views_el, desc, comments_head, c{k}_author / c{k}_thumb (for blurring);
        texts: title, views_word, date, comment{j} (the j-th entry of `comments`). atlas: <out stem>_atlas.png with the
        player's time-display glyphs 0-9 and ':' (white on black) + their boxes, for a duration counter — also as
        rec['parts'] (watch_parts: RGBA atlas + clean plate, the format pages_prep / progress_race read); rec['length']
        = the video's length in seconds. The sidecar is rewritten with both."""
        vid = re.sub(r".*(?:v=|youtu\.be/)([\w-]{6,}).*", r"\1", video)
        url = f"https://www.youtube.com/watch?v={vid}"
        ctx, pg = self.page(theme, scale)
        try:
            pg.goto(url, wait_until="domcontentloaded", timeout=90000); time.sleep(8)
            try:
                pg.click("tp-yt-paper-button#expand, #description-inline-expander #expand", timeout=6000); time.sleep(1.5)
            except Exception:                           # noqa: BLE001 - no "...more" (short description)
                pass
            for y in (900, 1700, 2600, 3400):           # the comments load lazily
                pg.evaluate(f"window.scrollTo(0, {y})"); time.sleep(1.8)
            time.sleep(2.0)
            pg.evaluate("window.scrollTo(0, 0)"); time.sleep(1.5)
            pg.add_style_tag(content=YT_WATCH_CSS + f"#description-inline-expander {{ max-height: {int(desc_px)}px !important; overflow: hidden !important; }}")
            time.sleep(0.8)
            if poster:
                pg.evaluate("""(vid) => { const mp = document.querySelector('#movie_player'); if (!mp || document.querySelector('#pg_poster')) return;
                    const im = document.createElement('img'); im.id = 'pg_poster'; im.src = `https://i.ytimg.com/vi/${vid}/maxresdefault.jpg`;
                    im.style.cssText = 'position:absolute;left:0;top:0;width:100%;height:100%;object-fit:cover;z-index:1;pointer-events:none;visibility:visible;border-radius:inherit';
                    mp.insertBefore(im, mp.firstChild); }""", vid)
                time.sleep(3.0)
            th = pg.evaluate(JS_THREADS, threads)
            boxes = {"player": "#movie_player", "bar": ".ytp-progress-bar", "chrome": ".ytp-chrome-bottom", "time_cur": ".ytp-time-current",
                     "time_sep": ".ytp-time-separator", "dur": ".ytp-time-duration", "time_display": ".ytp-time-display", "title_box": "ytd-watch-metadata h1",
                     "owner": "#owner", "owner_avatar": "#owner #avatar", "subs": "#owner-sub-count", "info": "#info-container",
                     "views_el": "#info-container yt-animated-rolling-number", "desc": "#description-inline-expander",
                     "comments_head": "ytd-comments-header-renderer #count", "comments": "ytd-comments#comments", "secondary": "#secondary"}
            title = pg.evaluate("() => (document.querySelector('ytd-watch-metadata h1') || {}).innerText || ''").strip()
            texts = {"title": ("ytd-watch-metadata h1", title), "views_word": ("#info-container", "views"), "comments_n": ("ytd-comments-header-renderer", "Comments")}
            info = pg.evaluate("() => { const e = document.querySelector('#info'); return e ? e.innerText : '' }")
            md = re.search(r"[A-Z][a-z]{2} \d{1,2}, \d{4}", (info or "").replace("\u00a0", " "))
            if md:
                texts["date"] = ("#info-container", md.group(0))
            end = None
            for j, want in enumerate(comments or ()):
                for t_ in th:
                    if want in t_["text"]:
                        texts[f"comment{j}"] = ({"sel": "ytd-comment-thread-renderer #content-text", "nth": t_["i"]}, t_["text"].split("\n")[0])
                        end = max(end or 0, t_["thread"][1] + t_["thread"][3] + 300)
            for k in range(len(th)):
                boxes[f"c{k}_author"] = {"sel": "ytd-comment-thread-renderer #author-text", "nth": k}
                boxes[f"c{k}_thumb"] = {"sel": "ytd-comment-thread-renderer #author-thumbnail", "nth": k}
            m = self.measure(pg, boxes, texts, {"title_style": "ytd-watch-metadata h1", "time_style": ".ytp-time-current"})
            # the video's real length (progress_race 'length'): the player response, else the page's microformat, else
            # the read-out's own text (10-16 social_pages)
            length = _hms(pg.evaluate("""() => { const p = window.ytInitialPlayerResponse, v = p && p.videoDetails;
                if (v && v.lengthSeconds) return String(v.lengthSeconds);
                const md = document.querySelector('meta[itemprop=duration]'); if (md && md.content) return md.content;
                return ((document.querySelector('.ytp-time-duration') || {}).textContent || '').trim(); }"""))
            end = end or 2300
            rec = self.shoot(pg, out, url, theme, m, clip=[0, 0, self.viewport[0], end], scale=scale,
                             shows=f"watch page of '{title}' ({theme}; description expanded + CSS-cropped; bot-check screen hidden, player shown"
                                   + (" with the video's own thumbnail as poster" if poster else "") + "; duration text hidden for a counter)",
                             extra=dict({"threads": th}, **({"length": length} if length else {})))
            if atlas:
                pg.evaluate("""() => { const d = document.querySelector('.ytp-time-duration'); if (!d) return;
                    d.textContent = '0123456789:'; d.style.setProperty('visibility', 'visible', 'important'); d.style.background = '#000'; d.style.color = '#fff'; d.style.padding = '0 2px'; }""")
                time.sleep(0.4)
                ma = self.measure(pg, {"atlas": ".ytp-time-duration"}, {"glyphs": (".ytp-time-duration", "0123456789:")})
                ab = ma["boxes"].get("atlas")
                if ab:
                    o2 = Path(out).with_name(Path(out).stem + "_atlas.png")
                    r2 = self.shoot(pg, o2, url, theme, ma, clip=[ab[0] - 1, ab[1] - 2, ab[2] + 2, ab[3] + 4], scale=scale,
                                    shows="duration glyph atlas (the player's own time-display font, white on black)")
                    rec["atlas"] = {"file": o2.name, "chars": r2["chars"].get("glyphs")}
                    # 10-16: the same atlas as pages_prep / skills_pages progress_race read it (rec['parts']): the glyphs
                    # in the read-out's own colour on transparency + a clean plate of the read-out's spot (the page's own
                    # pixels — the read-out was hidden before the screenshot)
                    try:
                        rec["parts"] = watch_parts(out, rec, (m.get("styles") or {}).get("time_style", {}).get("color", ""))
                    except Exception as e:              # noqa: BLE001 - the atlas record alone then
                        print(f"  pagecap: watch parts not made ({str(e)[:120]})", file=sys.stderr)
            Path(str(out) + ".json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
            return rec
        finally:
            ctx.close()

    # ── X posts through oEmbed ───────────────────────────────────────────────────────────────────────────────────
    def number_parts(self, pg, out, rec: dict, root, needle: str, pad: int = 6, tail: int = 40, glyphs: str = "0123456789,.%") -> dict:
        """After shoot(): what a counter needs to count a printed number up IN THE PAGE'S OWN GLYPHS (skills_pages number_race):
        <out>.num_plate.png = the number's own pixels with its digits made transparent (same background, `tail` px of what
        follows), <out>.num_atlas.png = `glyphs` in the number's font (RGBA, its colour); rec['parts'] + the sidecar rewritten.
        root / needle as in measure(texts=...): the text node holding the number. Call it LAST: it changes the page."""
        from PIL import Image, ImageOps
        out = Path(out)
        k = float(rec.get("scale") or self.scale)
        ox, oy = rec.get("origin_css") or [0.0, 0.0]
        pg.evaluate(JS_HELPERS)
        info = pg.evaluate("""(a) => { const root = window.__pc.el(a[0]); if (!root) return null;
          const w = document.createTreeWalker(root, NodeFilter.SHOW_TEXT); let n;
          while ((n = w.nextNode())) { const i = n.nodeValue.replace(/\u00a0/g, ' ').indexOf(a[1]); if (i < 0) continue;
            const r = n.splitText(i); r.splitText(a[1].length); const s = document.createElement('span'); s.id = '__pc_num'; s.style.color = 'transparent';
            r.parentNode.insertBefore(s, r); s.appendChild(r); const cs = getComputedStyle(s.parentNode), b = s.getBoundingClientRect();
            return {box: [b.left + scrollX, b.top + scrollY, b.width, b.height], color: cs.color, font: [cs.fontFamily, cs.fontSize, cs.fontWeight, cs.lineHeight, cs.letterSpacing, cs.fontFeatureSettings]}; }
          return null; }""", [root, needle])
        if not info:
            raise RuntimeError(f"pagecap.number_parts: {needle!r} not found")
        time.sleep(0.3)
        b = info["box"]
        plate_css = [b[0] - pad, b[1] - pad, b[2] + 2 * pad + tail, b[3] + 2 * pad]
        plate = Path(str(out) + ".num_plate.png")
        pg.screenshot(path=str(plate), clip={"x": plate_css[0], "y": plate_css[1], "width": plate_css[2], "height": plate_css[3]}, full_page=True)
        f = info["font"]
        pg.evaluate("""(a) => { const d = document.createElement('div'); d.id = '__pc_atlas'; d.textContent = a[0];
          d.style.cssText = `position:absolute;left:20px;top:${window.scrollY + 20}px;z-index:2147483647;background:#000;color:#fff;padding:6px 10px;` +
            `font-family:${a[1][0]};font-size:${a[1][1]};font-weight:${a[1][2]};line-height:${a[1][3]};letter-spacing:${a[1][4]};font-feature-settings:${a[1][5]}`;
          document.body.appendChild(d); }""", [glyphs, f])
        time.sleep(0.3)
        m = self.measure(pg, boxes={"atlas": "#__pc_atlas"}, texts={"glyphs": ("#__pc_atlas", glyphs)})
        ab = m["boxes"]["atlas"]
        atlas = Path(str(out) + ".num_atlas.png")
        pg.screenshot(path=str(atlas), clip={"x": ab[0], "y": ab[1], "width": ab[2], "height": ab[3]}, full_page=True)
        rgb = [int(v) for v in re.findall(r"[\d.]+", info["color"])[:3]] or [32, 33, 34]
        a = Image.open(atlas).convert("L")
        Image.merge("RGBA", tuple(Image.new("L", a.size, c) for c in rgb) + (ImageOps.autocontrast(a, cutoff=0),)).save(atlas)
        chars = [_scale_rect(r, k, ab[0], ab[1]) for r in m["chars"].get("glyphs", [])]
        rec["parts"] = {"plate_img": plate.name, "plate_box": _scale_rect(plate_css, k, ox, oy), "atlas_img": atlas.name, "atlas_chars": chars,
                        "num_box": _scale_rect(b, k, ox, oy), "color": info["color"]}
        Path(str(out) + ".json").write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
        return rec

    def tweet(self, url: str, out, theme: str = "dark", width: int = 550, scale: float = None, shows: str = "") -> dict:
        """The rendered embed card of one X post (no login): oEmbed blockquote → widgets.js → element screenshot
        (transparent outside the card) + boxes of the text words, author, handle and date inside the card. The post
        text's words are stored as 'text' and as 'hl' (the key post_over_page's post slot reads)."""
        o = oembed(url, theme)
        bg = "transparent"
        html = (f"<!doctype html><html><head><meta charset='utf-8'></head><body style='margin:0;background:{bg}'>"
                f"<div id='wrap' style='width:{width}px;padding:16px'>{o['html']}</div></body></html>")
        ctx, pg = self.page(theme, scale, viewport=(width + 64, 1400), cookies=[])
        try:
            pg.set_content(html, wait_until="load", timeout=60000)
            pg.wait_for_selector("iframe[id^='twitter-widget']", timeout=45000)
            fr = None
            for _ in range(90):
                fr = next((f for f in pg.frames if "embed/Tweet" in f.url or "embed/tweet" in f.url.lower()), None)
                if fr is not None:
                    try:
                        if fr.evaluate("()=>!!document.querySelector('article') && document.body.innerText.length > 20"):
                            break
                    except Exception:                   # noqa: BLE001 - still loading
                        pass
                time.sleep(0.5)
            time.sleep(2.5)                               # images / avatar settle
            ifr = pg.locator("iframe[id^='twitter-widget']").first
            ib = ifr.bounding_box()
            m = {"boxes": {}, "words": {}, "chars": {}, "lines": {}, "texts": {}}
            if fr is not None:
                fr.evaluate(JS_HELPERS)
                info = fr.evaluate(r"""() => {
                  const art = document.querySelector('article') || document.body;
                  const txt = art.querySelector('[data-testid="tweetText"]') || art.querySelector('[lang]');
                  const tm = art.querySelector('time');
                  const links = [...art.querySelectorAll('a')].map(a => a.innerText.trim()).filter(Boolean);
                  return {text: txt ? txt.innerText : '', date: tm ? (tm.getAttribute('datetime') || tm.innerText) : '',
                          date_shown: tm ? tm.innerText : '', links};
                }""")
                tx = (info.get("text") or "").strip()
                first = tx.split("\n")[0] if tx else ""
                specs = {"text": ("[data-testid='tweetText'], article [lang]", first)} if first else {}
                for k, spec in specs.items():
                    r = fr.evaluate("(a)=>window.__pc.find(a[0], a[1], 0)", list(spec))
                    if r:
                        m["boxes"][k], m["words"][k], m["chars"][k], m["lines"][k], m["texts"][k] = r["box"], r["words"], r["chars"], r["lines"], r["text"]
                if "text" in m["words"]:                  # 10-16: the PAGES templates read the post text as 'hl'
                    for grp in ("boxes", "words", "chars", "lines", "texts"):   # (post_over_page's post slot)
                        if "text" in m[grp]:
                            m[grp]["hl"] = m[grp]["text"]
                for k, sel in (("article", "article"), ("time", "article time"), ("author", "article a[href*='/" + o["handle"] + "'] span")):
                    r = fr.evaluate("(s)=>window.__pc.box(s)", sel)
                    if r:
                        m["boxes"][k] = r
                # frame coordinates → page coordinates (the iframe sits at ib)
                for grp in ("boxes", "words", "chars", "lines"):
                    for k, v in m[grp].items():
                        if grp == "boxes":
                            m[grp][k] = [v[0] + ib["x"], v[1] + ib["y"], v[2], v[3]]
                        else:
                            m[grp][k] = [[q[0] + ib["x"], q[1] + ib["y"], q[2], q[3]] + list(q[4:]) for q in v]
            else:
                info = {}
            clip = [ib["x"], ib["y"], ib["width"], ib["height"]]
            rec = self.shoot(pg, out, url, theme, m, clip=clip, shows=shows or f"X post by @{o['handle']}", scale=scale,
                             omit_background=True,
                             extra={"author": o["author"], "handle": o["handle"], "date": o["date"], "text": o["text"],
                                    "date_rendered": info.get("date") or "", "date_shown": info.get("date_shown") or "",
                                    "text_rendered": info.get("text") or ""})
            return rec
        finally:
            ctx.close()


# ── X: oEmbed + research ────────────────────────────────────────────────────────────────────────────────────────
def oembed(url: str, theme: str = "dark") -> dict:
    """X's official oEmbed for a post URL → {url, author, handle, date, text, html}; raises when the post is gone."""
    import html as _html
    import requests
    r = requests.get(OEMBED, params={"url": url, "dnt": "true", "theme": theme, "omit_script": "false"}, timeout=25,
                     allow_redirects=True, headers={"User-Agent": UA})
    r.raise_for_status()
    d = r.json()
    h = d.get("html") or ""
    m = re.search(r"&mdash;\s*(.*?)\s*\(@(\w+)\)\s*<a[^>]*>([^<]+)</a>", h)
    p = re.search(r"<p[^>]*>(.*?)</p>", h, re.S)
    text = _html.unescape(re.sub(r"<[^>]+>", "", p.group(1))).strip() if p else ""
    return {"url": d.get("url") or url, "author": d.get("author_name") or (m.group(1) if m else ""),
            "handle": m.group(2) if m else (d.get("author_url") or "").rstrip("/").split("/")[-1],
            "date": m.group(3).strip() if m else "", "text": text, "html": h}


STATUS_RE = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/(\w{1,15})/status(?:es)?/(\d{8,25})")


def _search_claude(subject: str, topic: str, n: int, mv=None) -> list:
    """Candidate post URLs from the engine's Claude helper with web search (make_video.claude_research)."""
    if mv is None:
        try:
            import make_video as mv            # noqa: F811 - the engine module (heavy import, only when needed)
        except Exception:                      # noqa: BLE001
            return []
    ask = (f"Find up to {n * 3} real posts on X (Twitter) about {subject} — topic: {topic}. Prefer posts by "
           f"{subject}'s own official account, then official accounts of organisations or public figures; never "
           f"private individuals. Reply with ONLY the full status URLs (https://x.com/<handle>/status/<id>), one per "
           f"line, that you saw in search results or pages. No commentary.")
    try:
        txt = mv.claude_research(ask)
    except Exception as e:                     # noqa: BLE001
        print(f"  pagecap: claude research failed ({str(e)[:120]})", file=sys.stderr)
        return []
    return STATUS_RE.findall(txt or "")


def _search_brave(subject: str, topic: str, n: int) -> list:
    key = (os.environ.get("BRAVE_API_KEY") or "").strip()
    if not key:
        try:
            from dotenv import dotenv_values
            key = (dotenv_values(FRONTIER / ".env").get("BRAVE_API_KEY") or "").strip()
        except Exception:                      # noqa: BLE001
            key = ""
    if not key:
        return []
    import requests
    found = []
    for q in (f"site:x.com {subject} {topic}", f"site:twitter.com {subject} {topic}", f"{subject} tweet {topic}"):
        try:
            r = requests.get("https://api.search.brave.com/res/v1/web/search", params={"q": q, "count": 20},
                             headers={"X-Subscription-Token": key, "Accept": "application/json"}, timeout=20)
            if r.ok:
                found += STATUS_RE.findall(r.text)
        except Exception:                      # noqa: BLE001
            pass
        if len(found) >= n * 3:
            break
    return found


def find_tweets(subject: str, topic: str, n: int = 3, handles=None, mv=None, verify: bool = True) -> list:
    """Real X posts about `subject`/`topic`: research (Claude web search → Brave) → oEmbed verification.
    handles: preferred authors (the subject's own accounts) ranked first. → [{url, author, handle, date, text}]."""
    cands = _search_claude(subject, topic, n, mv) or _search_brave(subject, topic, n)
    seen, out = set(), []
    pref = [h.lower().lstrip("@") for h in (handles or [])]
    for handle, sid in cands:
        if sid in seen:
            continue
        seen.add(sid)
        url = f"https://x.com/{handle}/status/{sid}"
        if not verify:
            out.append({"url": url, "handle": handle})
            continue
        try:
            o = oembed(url)
        except Exception:                      # noqa: BLE001 - deleted / private / not a post
            continue
        o.pop("html", None)
        o["own"] = o["handle"].lower() in pref
        out.append(o)
    out.sort(key=lambda o: (not o.get("own"), 0))
    return out[:n]


def main(argv: list) -> int:
    import argparse
    ap = argparse.ArgumentParser(prog="pagecap")
    sub = ap.add_subparsers(dest="cmd")
    a1 = sub.add_parser("page"); a1.add_argument("url"); a1.add_argument("out"); a1.add_argument("--theme", default="dark")
    a1.add_argument("--full", action="store_true"); a1.add_argument("--wait", type=float, default=6.0)
    a1.add_argument("--keep-chrome", action="store_true")
    a2 = sub.add_parser("tweet"); a2.add_argument("url"); a2.add_argument("out"); a2.add_argument("--theme", default="dark")
    a3 = sub.add_parser("find"); a3.add_argument("subject"); a3.add_argument("topic"); a3.add_argument("--n", type=int, default=3)
    a3.add_argument("--handle", action="append", default=[])
    a = ap.parse_args(argv)
    if a.cmd == "page":
        with Browser() as b:
            r = b.capture(a.url, a.out, a.theme, css="" if a.keep_chrome or "youtube.com" not in a.url else YT_NO_CHROME,
                          wait_s=a.wait, full=a.full)
        print(json.dumps({k: r[k] for k in ("url", "size", "captured")}))
    elif a.cmd == "tweet":
        with Browser() as b:
            r = b.tweet(a.url, a.out, a.theme)
        print(json.dumps({k: r.get(k) for k in ("url", "author", "handle", "date", "text", "size")}, ensure_ascii=False))
    elif a.cmd == "find":
        print(json.dumps(find_tweets(a.subject, a.topic, a.n, a.handle), indent=1, ensure_ascii=False))
    else:
        ap.print_help()
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
