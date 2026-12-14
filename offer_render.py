"""offer_render.py — everything offer.py typesets: covers, lesson cards, the PDFs, the landing page, the launch guide.

Every page is HTML rendered in Chromium (the same Playwright Frontier renders its scenes with), with the fonts from
assets/fonts, so a cover or a PDF comes out the same on Windows, macOS and Linux. Titles and labels are TYPESET,
never drawn by the image model — a misspelled cover is the fastest way to look fake.

    covers(slug, o)   build/covers/volume-N.png                       (1600x2400, typeset + the host's photo)
    book(slug)        build/cards/NNN.png, product/*.pdf, build/pages/*.png, build/og.png
    site(slug)        site/  — a Vercel project: index, thanks, legal pages, api/, the PDFs in a secret folder
    guide(slug)       LAUNCH-GUIDE.pdf
    qr_files(url, p)  a QR code as PNG + SVG
"""

from __future__ import annotations

import html
import inspect
import json
import re
import secrets
import shutil
import sys
import time
from pathlib import Path

import offer as O

HERE = Path(__file__).resolve().parent
TPL = HERE / "offer"
FONTS = HERE / "assets" / "fonts"
if str(TPL) not in sys.path:
    sys.path.insert(0, str(TPL))

FACES = [  # css family, file, weight range, style
    ("Display", "AlfaSlabOne-Regular.ttf", "400", "normal"),
    ("Slab", "RobotoSlab-VF.ttf", "100 900", "normal"),
    ("Book", "Lora.ttf", "400 700", "normal"),
    ("Book", "Lora-Italic.ttf", "400 700", "italic"),
    ("Cond", "BarlowCondensed-SemiBold.ttf", "600", "normal"),
    ("Cond", "BarlowCondensed-Bold.ttf", "700", "normal"),
]
WORDS = ["Zero", "One", "Two", "Three", "Four", "Five", "Six", "Seven", "Eight", "Nine", "Ten", "Eleven", "Twelve"]
log = O.log


def esc(s) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


def font_css(base: str = "") -> str:
    """@font-face rules. base "" = file:// links (local renders), else a relative folder (the website)."""
    out = []
    for fam, f, w, st in FACES:
        src = (FONTS / f).as_uri() if not base else f"{base}{f}"
        out.append(f"@font-face{{font-family:'{fam}';src:url('{src}') format('truetype');"
                   f"font-weight:{w};font-style:{st};font-display:swap}}")
    return "\n".join(out)


def theme(o: dict) -> dict:
    t = o.get("theme") or {}

    def hx(v, d):
        return v if re.fullmatch(r"#[0-9a-fA-F]{6}", str(v or "")) else d
    return {"paper": hx(t.get("paper"), "#F3EADB"), "ink": hx(t.get("ink"), "#241C15"),
            "accent": hx(t.get("accent"), "#A3381F"), "accent2": hx(t.get("accent2"), "#2F5D3A")}


def tvars(o: dict) -> str:
    t = theme(o)
    return ":root{" + ";".join(f"--{k}:{v}" for k, v in t.items()) + "}"


GRAIN = ("url(\"data:image/svg+xml;utf8,<svg xmlns='http://www.w3.org/2000/svg' width='400' height='400'>"
         "<filter id='n'><feTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='3' stitchTiles='stitch'/>"
         "<feColorMatrix values='0 0 0 0 .35  0 0 0 0 .25  0 0 0 0 .15  0 0 0 .09 0'/></filter>"
         "<rect width='400' height='400' filter='url(%23n)'/></svg>\")")

FIT_JS = """<script>
// shrink every [data-fit] until its text fits: data-fit = the most height the text may take (px), data-one = one line
async function fitAll(){ await document.fonts.ready;
  for (const el of document.querySelectorAll('[data-fit]')) {
    const inner = el.querySelector('.fi') || el, cs = getComputedStyle(el);
    const maxW = el.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const maxH = parseFloat(el.dataset.fit), minS = parseFloat(el.dataset.min || 20), one = el.hasAttribute('data-one');
    let s = parseFloat(cs.fontSize), guard = 0;
    const lh = () => parseFloat(getComputedStyle(inner).lineHeight) || s * 1.2;
    while (guard++ < 200 && s > minS && (inner.offsetHeight > maxH + 1 || inner.scrollWidth > maxW + 1 ||
           (one && inner.offsetHeight > lh() * 1.5))) { s -= 2; el.style.fontSize = s + 'px'; }
  }
  window.__ready = true; }
window.addEventListener('load', fitAll);
</script>"""


def fi(text: str) -> str:
    """Text wrapped for FIT_JS to measure."""
    return f"<span class='fi' style='display:inline-block;max-width:100%'>{esc(text)}</span>"


def title_case(t: str) -> str:
    return O._title_case(t or "")


def num_word(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)


def slugify(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (s or "").lower()).strip("-")[:60] or "book"


# ── Chromium ─────────────────────────────────────────────────────────────────────
def _lock_held_by_ancestor(lock_py: str) -> bool:
    """True when the machine lock is held by this process's parent or grandparent (a render started under
    gpurun.py): taking it again would wait forever for ourselves."""
    import os
    import re as _re
    import subprocess
    try:
        holder = (Path(lock_py).parent / ".gpu.lock").read_text(encoding="utf-8")
        m = _re.search(r"pid (\d+)", holder)
        if not m:
            return False
        want, pid = int(m.group(1)), os.getpid()
        for _ in range(4):
            pid = int(subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True,
                                     text=True).stdout.strip() or 0)
            if pid <= 1:
                return False
            if pid == want:
                return True
    except (OSError, ValueError):
        pass
    return False


def _machine_lock():
    """One Chromium render at a time on a machine that runs several (Claude Code sessions, the app, a render):
    several headless browsers at once have frozen a 24 GB Mac. Uses gpulock.py when the machine has one
    (FRONTIER_GPU_LOCK=/path/to/gpulock.py, or ~/pharos3d/gpulock.py), else only waits out high memory pressure."""
    import contextlib
    import os
    import subprocess
    cand = [os.environ.get("FRONTIER_GPU_LOCK") or "", str(Path.home() / "pharos3d" / "gpulock.py")]
    if os.environ.get("FRONTIER_GPU_LOCK_HELD") == "1" or _lock_held_by_ancestor(cand[1]):
        cand = []                                           # a parent (gpurun.py) holds it for the whole render
    for c in cand:
        if c and Path(c).is_file():
            try:
                import importlib.util
                spec = importlib.util.spec_from_file_location("gpulock", c)
                mod = importlib.util.module_from_spec(spec)
                spec.loader.exec_module(mod)
                return mod.gpu_lock("offer render")
            except Exception:                               # noqa: BLE001 - a broken lock file is no reason to stop
                break

    @contextlib.contextmanager
    def pressure_gate():
        if sys.platform == "darwin":
            for _ in range(240):                            # up to 20 minutes
                try:
                    lv = int(subprocess.run(["sysctl", "-n", "kern.memorystatus_vm_pressure_level"],
                                            capture_output=True, text=True).stdout.strip() or 1)
                except (OSError, ValueError):
                    lv = 1
                if lv <= 2:
                    break
                log("  waiting for memory to free up before rendering...")
                time.sleep(5)
        yield
    return pressure_gate()


class Browser:
    """One headless Chromium for a whole step — a page per render, closed straight after. Software rendering
    (--disable-gpu): these are still pages, and the GPU is what several renders at once fight over."""

    def __enter__(self):
        from playwright.sync_api import sync_playwright
        self._lock = _machine_lock()
        self._lock.__enter__()
        try:
            # Frontier's machine-wide doorway for new browsers (motion._PW_START): on a Mac it waits until fewer
            # than two headless browsers run and memory is free — every render in every session goes through it
            try:
                import motion
                gate = getattr(motion, "_PW_START", None)
            except Exception:                               # noqa: BLE001
                gate = None
            if gate is not None:
                with gate:
                    self._launch(sync_playwright)
            else:
                self._launch(sync_playwright)
        except BaseException:
            self._lock.__exit__(None, None, None)
            raise
        return self

    def _launch(self, sync_playwright):
        self._p = sync_playwright().start()
        self.b = self._p.chromium.launch(args=["--allow-file-access-from-files", "--disable-web-security",
                                               "--disable-gpu", "--disable-dev-shm-usage"])

    def __exit__(self, *a):
        try:
            try:
                self.b.close()
            finally:
                self._p.stop()
        finally:
            self._lock.__exit__(None, None, None)

    def open(self, html_text: str, where: Path, w: int, h: int, scale: float = 1.0):
        where.parent.mkdir(parents=True, exist_ok=True)
        where.write_text(html_text, encoding="utf-8")
        pg = self.b.new_page(viewport={"width": w, "height": h}, device_scale_factor=scale)
        pg.goto(where.as_uri(), wait_until="load")
        try:
            pg.wait_for_function("window.__ready === true || !document.querySelector('[data-fit]')", timeout=15000)
        except Exception:                                   # noqa: BLE001 - a slow font is not a broken page
            pass
        pg.evaluate("document.fonts.ready")
        pg.wait_for_timeout(120)
        return pg

    def png(self, html_text: str, where: Path, out: Path, w: int, h: int, scale: float = 1.0,
            transparent: bool = False) -> Path:
        pg = self.open(html_text, where, w, h, scale)
        out.parent.mkdir(parents=True, exist_ok=True)
        pg.screenshot(path=str(out), omit_background=transparent, full_page=False)
        pg.close()
        return out

    def pdf(self, html_text: str, where: Path, out: Path) -> Path:
        pg = self.open(html_text, where, 1200, 1600)
        pg.emulate_media(media="print")
        out.parent.mkdir(parents=True, exist_ok=True)
        kw = {"path": str(out), "prefer_css_page_size": True, "print_background": True}
        params = inspect.signature(pg.pdf).parameters
        if "outline" in params:
            kw["outline"] = True                            # bookmarks: every lesson in the PDF reader's sidebar
        if "tagged" in params:
            kw["tagged"] = True
        pg.pdf(**kw)
        pg.close()
        return out


# ════════════════════════════════════════════════════════════════════════════════
# QR CODES
# ════════════════════════════════════════════════════════════════════════════════
def qr_matrix(url: str) -> list:
    import qrcodegen
    q = qrcodegen.QrCode.encode_text(url, qrcodegen.QrCode.Ecc.MEDIUM)
    n = q.get_size()
    return [[q.get_module(x, y) for x in range(n)] for y in range(n)]


def qr_svg(url: str, fg: str = "#1A140F", bg: str = "#FFFFFF", border: int = 4) -> str:
    m = qr_matrix(url)
    n = len(m) + 2 * border
    path = "".join(f"M{x + border},{y + border}h1v1h-1z" for y, row in enumerate(m) for x, on in enumerate(row) if on)
    return (f"<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 {n} {n}' shape-rendering='crispEdges'>"
            f"<rect width='{n}' height='{n}' fill='{bg}'/><path d='{path}' fill='{fg}'/></svg>")


def qr_files(url: str, png: Path, scale: int = 16, border: int = 4) -> Path:
    from PIL import Image, ImageDraw
    m = qr_matrix(url)
    n = len(m)
    size = (n + 2 * border) * scale
    im = Image.new("RGB", (size, size), (255, 255, 255))
    d = ImageDraw.Draw(im)
    for y, row in enumerate(m):
        for x, on in enumerate(row):
            if on:
                x0, y0 = (x + border) * scale, (y + border) * scale
                d.rectangle([x0, y0, x0 + scale - 1, y0 + scale - 1], fill=(26, 20, 15))
    png.parent.mkdir(parents=True, exist_ok=True)
    im.save(png)
    png.with_suffix(".svg").write_text(qr_svg(url), encoding="utf-8")
    return png


# ════════════════════════════════════════════════════════════════════════════════
# COVERS
# ════════════════════════════════════════════════════════════════════════════════
COVER_CSS = """
*{box-sizing:border-box}html,body{margin:0}
body{width:1600px;height:2400px;background:var(--paper)}
.cv{position:relative;width:1600px;height:2400px;overflow:hidden;color:var(--ink);
 background:radial-gradient(ellipse at 50% 42%,rgba(255,250,236,.55),rgba(255,250,236,0) 62%),
  radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 52%,rgba(92,52,18,.38) 100%),var(--paper)}
.cv:before{content:"";position:absolute;inset:0;background-image:GRAIN;mix-blend-mode:multiply;opacity:.9}
.frame{position:absolute;inset:58px;border:7px solid var(--ink)}
.frame:after{content:"";position:absolute;inset:16px;border:2px solid var(--ink)}
.orn{position:absolute;width:44px;height:44px;background:var(--ink);transform:rotate(45deg)}
.title{position:absolute;top:150px;left:130px;right:130px;height:560px;display:flex;align-items:center;
 justify-content:center;text-align:center;font-family:Display;font-size:238px;line-height:.9;letter-spacing:2px;
 text-transform:uppercase;text-shadow:0 2px 0 rgba(0,0,0,.08)}
.sub{position:absolute;top:735px;left:200px;right:200px;text-align:center;font-family:Slab;font-weight:800;
 font-size:46px;letter-spacing:3px;text-transform:uppercase;color:var(--accent);padding:16px 0;
 border-top:3px solid var(--ink);border-bottom:3px solid var(--ink);line-height:1.15}
.oval{position:absolute;left:50%;top:920px;transform:translateX(-50%);width:900px;height:1050px;border-radius:50%;
 overflow:hidden;border:16px solid var(--ink);box-shadow:0 0 0 12px var(--paper),0 0 0 19px var(--ink),
 0 18px 40px rgba(60,30,10,.35);background:#c9b28a}
.oval img{width:100%;height:100%;object-fit:cover;object-position:center 28%;
 filter:sepia(.62) saturate(.72) contrast(1.1) brightness(.97)}
.oval .ini{width:100%;height:100%;display:flex;align-items:center;justify-content:center;font-family:Display;
 font-size:420px;color:var(--paper)}
.badge{position:absolute;right:150px;top:900px;width:330px;height:330px;border-radius:50%;background:var(--accent);
 color:#fff;display:flex;align-items:center;justify-content:center;text-align:center;padding:40px;font-family:Cond;
 font-weight:700;font-size:64px;line-height:.98;text-transform:uppercase;transform:rotate(9deg);
 box-shadow:inset 0 0 0 9px rgba(255,255,255,.9),inset 0 0 0 17px var(--accent),0 10px 24px rgba(60,20,0,.3)}
.tag{position:absolute;left:140px;top:1690px;width:300px;padding:30px 26px;background:#D9C39B;color:var(--ink);
 transform:rotate(-11deg);font-family:Display;font-size:46px;line-height:1;text-align:center;text-transform:uppercase;
 border:3px dashed rgba(40,25,10,.4);box-shadow:0 10px 18px rgba(60,30,10,.3)}
.tag:before{content:"";position:absolute;left:50%;top:-16px;width:26px;height:26px;margin-left:-13px;border-radius:50%;
 background:var(--paper);border:4px solid rgba(40,25,10,.5)}
.ribbon{position:absolute;left:130px;right:130px;top:1905px;height:160px;background:var(--accent);color:#fff;
 font-family:Slab;font-weight:800;font-size:66px;letter-spacing:2px;text-transform:uppercase;display:flex;
 align-items:center;justify-content:center;text-align:center;padding:0 110px;
 clip-path:polygon(0 0,100% 0,95% 50%,100% 100%,0 100%,5% 50%);box-shadow:0 12px 22px rgba(60,20,0,.3)}
.author{position:absolute;bottom:160px;left:0;right:0;text-align:center;font-family:Slab;font-weight:700;
 font-size:66px;letter-spacing:16px;text-transform:uppercase}
.vol{position:absolute;bottom:84px;left:96px;background:var(--ink);color:var(--paper);font-family:Cond;
 font-weight:700;font-size:46px;padding:10px 28px;letter-spacing:5px;text-transform:uppercase}
.rule{position:absolute;bottom:262px;left:50%;width:520px;margin-left:-260px;border-top:3px solid var(--ink)}
"""


def portrait_path(o: dict) -> Path:
    """The calm portrait drawn for the covers (offer.py draw), else the presenter's own picture."""
    slug = o.get("slug") or ""
    if slug:
        p = O.folder(slug) / "art" / "portrait.png"
        if p.is_file():
            return p
    return Path((o.get("persona") or {}).get("photo") or "")


def cover_html(o: dict, v: dict) -> str:
    p = o.get("product") or {}
    per = o.get("persona") or {}
    photo = portrait_path(o)
    face = (f"<img src='{photo.as_uri()}'>" if photo.is_file() else
            f"<div class='ini'>{esc((per.get('name') or 'X')[:1])}</div>")
    badges = o.get("badges") or []
    tag = badges[2] if len(badges) > 2 else (badges[-1] if badges else "")
    vols = o.get("volumes") or []
    orn = "".join(f"<div class='orn' style='{s}'></div>" for s in (
        "left:36px;top:36px", "right:36px;top:36px", "left:36px;bottom:36px", "right:36px;bottom:36px"))
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{font_css()}{tvars(o)}"
            f"{COVER_CSS.replace('GRAIN', GRAIN)}</style></head><body><div class='cv'><div class='frame'></div>{orn}"
            f"<div class='title' data-fit='540' data-min='110'>{fi(p.get('title', ''))}</div>"
            f"<div class='sub' data-fit='120' data-min='26'>{fi(v.get('title') or p.get('subtitle', ''))}</div>"
            f"<div class='oval'>{face}</div>"
            + (f"<div class='badge' data-fit='215' data-min='30'>{fi(v.get('badge') or (badges[0] if badges else ''))}</div>"
               if (v.get('badge') or badges) else "")
            + (f"<div class='tag' data-fit='190' data-min='22'>{fi(tag)}</div>" if tag else "")
            + f"<div class='ribbon' data-fit='130' data-min='30' data-one>{fi(v.get('tagline') or '')}</div>"
            f"<div class='rule'></div><div class='author'>{esc(per.get('name', ''))}</div>"
            + (f"<div class='vol'>{esc(v.get('name', ''))}</div>" if len(vols) > 1 else "")
            + f"</div>{FIT_JS}</body></html>")


def covers(slug: str, o: dict = None, force: bool = False) -> list:
    o = o or O.load(slug)
    d = O.folder(slug) / "build" / "covers"
    out = []
    todo = [v for v in o.get("volumes") or [] if force or not (d / f"volume-{v['n']}.png").exists()]
    if todo:
        with Browser() as br:
            for v in todo:
                br.png(cover_html(o, v), d / f"volume-{v['n']}.html", d / f"volume-{v['n']}.png", 1600, 2400)
                log(f"cover: volume {v['n']} -> build/covers/volume-{v['n']}.png")
    for v in o.get("volumes") or []:
        out.append(d / f"volume-{v['n']}.png")
    return out


# ════════════════════════════════════════════════════════════════════════════════
# LESSON CARDS — the drawing, typeset
# ════════════════════════════════════════════════════════════════════════════════
CARD_CSS = """
*{box-sizing:border-box}html,body{margin:0}
body{width:1600px;height:1000px}
.card{position:relative;width:1600px;height:1000px;overflow:hidden;color:var(--ink);
 background:radial-gradient(ellipse at 50% 45%,rgba(255,252,240,.7),rgba(255,252,240,0) 70%),
  radial-gradient(ellipse at 50% 50%,rgba(0,0,0,0) 60%,rgba(110,70,30,.22) 100%),var(--paper)}
.card:before{content:"";position:absolute;inset:0;background-image:GRAIN;mix-blend-mode:multiply;opacity:.75}
.no{position:absolute;top:44px;left:60px;font-family:Cond;font-weight:700;font-size:34px;letter-spacing:5px;
 color:var(--accent);text-transform:uppercase}
.head{position:absolute;top:58px;left:220px;right:220px;height:130px;display:flex;align-items:center;
 justify-content:center;text-align:center;font-family:Display;font-size:86px;line-height:1;text-transform:uppercase}
.art{position:absolute;left:70px;right:70px;top:196px;height:560px;mix-blend-mode:multiply;
 background-repeat:no-repeat;background-position:center;background-size:contain}
.rbs{position:absolute;left:70px;right:70px;top:778px;display:grid;gap:30px}
.rb{text-align:center}
.rb b{display:inline-block;max-width:100%;background:var(--accent);color:#fff;font-family:Cond;font-weight:700;
 font-size:33px;line-height:1.1;letter-spacing:1.5px;text-transform:uppercase;padding:10px 40px;
 clip-path:polygon(0 0,100% 0,96% 50%,100% 100%,0 100%,4% 50%)}
.rb small{display:block;margin-top:10px;font-family:Cond;font-weight:600;font-size:27px;letter-spacing:2px;
 text-transform:uppercase;opacity:.85}
.cap{position:absolute;bottom:34px;left:80px;right:80px;text-align:center;font-family:Book;font-style:italic;
 font-size:30px;opacity:.82}
.rule{position:absolute;bottom:92px;left:50%;width:180px;margin-left:-90px;border-top:2px solid var(--accent)}
"""


def card_html(o: dict, les: dict, art: Path) -> str:
    c = les.get("card") or {}
    panels = [p for p in (c.get("panels") or []) if isinstance(p, dict)][:3] or [{"label": ""}]
    n = len(panels)
    rbs = "".join(f"<div class='rb'><b data-fit='84' data-min='20'>{fi(p.get('label', ''))}</b>"
                  + (f"<small>{esc(p.get('sub'))}</small>" if p.get("sub") else "") + "</div>"
                  for p in panels if p.get("label") or p.get("sub"))
    bg = f"background-image:url('{art.as_uri()}')" if art.is_file() else ""
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{font_css()}{tvars(o)}"
            f"{CARD_CSS.replace('GRAIN', GRAIN)}</style></head><body><div class='card'>"
            f"<div class='no'>{esc(str((o.get('product') or {}).get('unit') or O.kind_of(o)['unit']).title())} {int(les['n'])}</div>"
            f"<div class='head' data-fit='126' data-min='40'>{fi(c.get('head') or les.get('title', ''))}</div>"
            f"<div class='art' style=\"{bg}\"></div>"
            f"<div class='rbs' style='grid-template-columns:repeat({n},1fr)'>{rbs}</div>"
            f"<div class='rule'></div><div class='cap'>{esc(c.get('caption', ''))}</div>"
            f"</div>{FIT_JS}</body></html>")


def cards(slug: str, o: dict, ls: list, br: Browser, force: bool = False) -> int:
    f = O.folder(slug)
    d = f / "build" / "cards"
    n = 0
    todo = []
    for les in ls:
        art = f / "art" / f"{int(les['n']):03d}.png"
        out = d / f"{int(les['n']):03d}.png"
        stale = out.exists() and (
            (art.exists() and art.stat().st_mtime > out.stat().st_mtime) or
            (O.folder(slug) / "lessons" / f"{int(les['n']):03d}.json").stat().st_mtime > out.stat().st_mtime)
        if out.exists() and not force and not stale:
            continue
        todo.append((les, art, out))
    # a German book's cards say "Rezept 3", not the template's "Recipe 3" (10-23: the cards, and the PDF pages and the
    # sales video that show them, kept the English words) — every card's words asked in one go, then from the cache
    if todo:
        O.localize_html(slug, o, "".join(card_html(o, les, art) for les, art, _ in todo))
    for les, art, out in todo:
        br.png(O.localize_html(slug, o, card_html(o, les, art)), d / f"{int(les['n']):03d}.html", out, 1600, 1000)
        n += 1
    if n:
        log(f"cards: {n} lesson card(s) typeset -> build/cards/")
    return n


# ════════════════════════════════════════════════════════════════════════════════
# THE BOOK
# ════════════════════════════════════════════════════════════════════════════════
BOOK_CSS = """
@page{size:Letter;margin:.68in .78in .82in;
 @bottom-center{content:counter(page);font-family:'Slab';font-size:9pt;color:#8a7966}
 @bottom-left{content:"BOOKNAME";font-family:'Cond';font-size:8pt;letter-spacing:1.5pt;color:#a39380;
  text-transform:uppercase}}
@page full{margin:0;@bottom-center{content:none}@bottom-left{content:none}}
@page :first{margin:0;@bottom-center{content:none}@bottom-left{content:none}}
@page front{@bottom-left{content:none}}
*{box-sizing:border-box}
html{font-family:Book,Georgia,serif;font-size:10.7pt;line-height:1.52;color:var(--ink)}
body{margin:0}
a{color:inherit;text-decoration:none}
h1,h2,h3{font-family:Slab,Georgia,serif;line-height:1.12;margin:0}
.full{page:full;width:8.5in;height:11in;break-after:page;position:relative;overflow:hidden}
.full img.cover{width:100%;height:100%;object-fit:contain;display:block}
.full.cv{background:radial-gradient(ellipse at 50% 45%,#fff8ea,var(--paper) 70%)}
.front{page:front;break-after:page}
.paper{background:var(--paper)}
/* title page */
.tp{height:9.4in;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center}
.tp .k{font-family:Cond;font-weight:700;letter-spacing:3pt;text-transform:uppercase;color:var(--accent);font-size:11pt}
.tp h1{font-family:Display;font-size:44pt;line-height:.95;text-transform:uppercase;margin:16pt 0 12pt;max-width:6in}
.tp .s{font-family:Slab;font-weight:600;font-size:13pt;max-width:5in}
.tp .by{margin-top:34pt;font-family:Slab;font-weight:700;letter-spacing:4pt;text-transform:uppercase;font-size:12pt}
.tp .ai{margin-top:auto;font-size:8.5pt;color:#7d6d5b;max-width:4.6in}
.tp .orn{width:1.2in;border-top:1.5pt solid var(--ink);margin:18pt auto}
/* front matter */
.fm h2{font-size:24pt;margin:0 0 14pt}
.fm .k,.sec .k{font-family:Cond;font-weight:700;letter-spacing:2.5pt;text-transform:uppercase;color:var(--accent);
 font-size:10pt;margin-bottom:6pt}
.fm p{margin:0 0 10pt}
.parts{margin-top:18pt;border-top:1pt solid #d8cdbb}
.parts div{display:flex;gap:14pt;padding:9pt 0;border-bottom:1pt solid #d8cdbb}
.parts b{font-family:Slab;min-width:1.7in}
.toc{columns:2;column-gap:.35in;font-size:9.6pt}
.toc .ts{break-inside:avoid;margin:0 0 10pt}
.toc .ts h3{font-size:10.5pt;text-transform:uppercase;letter-spacing:1pt;color:var(--accent);margin:0 0 3pt}
.toc a{display:flex;gap:6pt}.toc a i{font-style:normal;min-width:20pt;color:#8a7966;font-family:Slab}
/* section opener */
.sec{page:full;break-before:page;break-after:page;width:8.5in;height:11in;padding:1.2in 1in;position:relative}
.sec .num{font-family:Display;font-size:140pt;line-height:1;color:var(--accent);opacity:.92}
.sec h2{font-family:Display;font-size:40pt;text-transform:uppercase;line-height:1;margin:10pt 0 14pt}
.sec .bl{font-size:13pt;max-width:5.6in;margin-bottom:26pt}
.sec ol{list-style:none;padding:0;margin:0;columns:2;column-gap:.4in;font-family:Slab;font-size:11pt}
.sec li{padding:4pt 0;border-bottom:1pt solid rgba(0,0,0,.12);break-inside:avoid}
.sec li i{font-style:normal;color:var(--accent);display:inline-block;min-width:24pt}
/* a lesson */
.lesson{break-before:page}
.lh{display:flex;align-items:flex-end;gap:12pt;border-bottom:2pt solid var(--ink);padding-bottom:6pt;margin-bottom:9pt}
.lh .n{font-family:Display;font-size:40pt;line-height:.85;color:var(--accent)}
.lh .sc{font-family:Cond;font-weight:700;letter-spacing:2pt;text-transform:uppercase;font-size:8.6pt;color:#8a7966}
.lh h2{font-size:20pt}
.lede{font-style:italic;font-size:11.4pt;margin:0 0 9pt}
img.card{width:100%;display:block;margin:2pt 0 10pt;border:1pt solid #d9ccb6}
h3.p{font-size:10.4pt;text-transform:uppercase;letter-spacing:1.2pt;margin:10pt 0 4pt;display:flex;gap:7pt;
 align-items:center;break-after:avoid}
h3.p i{font-style:normal;display:inline-flex;width:15pt;height:15pt;border-radius:50%;background:var(--ink);
 color:#fff;font-size:8pt;align-items:center;justify-content:center;letter-spacing:0}
.need{display:flex;flex-wrap:wrap;gap:4pt 6pt;margin:0;padding:0;list-style:none}
.need li{border:1pt solid #cdbfa8;border-radius:3pt;padding:1pt 6pt;font-size:9.6pt}
ol.steps{margin:0;padding:0;list-style:none;counter-reset:s}
ol.steps li{counter-increment:s;position:relative;padding:2pt 0 3pt 22pt;break-inside:avoid}
ol.steps li:before{content:counter(s);position:absolute;left:0;top:2pt;font-family:Slab;font-weight:800;
 color:var(--accent);font-size:11pt}
.why{margin:0}
.mk{display:grid;grid-template-columns:1fr 1fr;gap:3pt 14pt;margin:2pt 0}
.mk div{break-inside:avoid;padding:3pt 0;border-top:1pt solid #e1d6c4;font-size:10pt}
.mk .w b{color:var(--accent)}.mk .f b{color:var(--accent2)}
.limits{margin:0}
.voice{margin:12pt 0 6pt;padding:6pt 0 6pt 14pt;border-left:3pt solid var(--accent);font-style:italic;font-size:11.2pt;
 break-inside:avoid}
.voice span{display:block;font-style:normal;font-family:Cond;font-weight:700;letter-spacing:1.5pt;font-size:8.6pt;
 text-transform:uppercase;color:#8a7966;margin-top:3pt}
table.nums{width:100%;border-collapse:collapse;margin:8pt 0 4pt;font-size:9.6pt;break-inside:avoid}
table.nums td{padding:3pt 6pt;border-bottom:1pt solid #e1d6c4;vertical-align:top}
table.nums td:first-child{color:#6f604f}table.nums td:last-child{font-family:Slab;font-weight:600}
table.nums caption{text-align:left;font-family:Cond;font-weight:700;letter-spacing:1.5pt;text-transform:uppercase;
 font-size:8.6pt;color:var(--accent);padding-bottom:2pt}
.see{font-size:9.4pt;color:#6f604f;margin-top:6pt}
.facts{font-family:Cond;font-weight:700;letter-spacing:1.5pt;text-transform:uppercase;font-size:9pt;color:var(--accent);
 margin:-4pt 0 8pt}
ul.ingr{columns:2;column-gap:.3in;margin:0;padding-left:14pt;font-size:10pt}
ul.ingr li{break-inside:avoid;margin:0 0 2pt}
.keeps{font-size:9.8pt;margin:8pt 0 0}.keeps b{font-family:Slab}
.rcp{break-before:page;display:flex;flex-direction:column;gap:.25in;height:9.4in}
.rc{flex:1;border:1.5pt dashed #b9a98f;border-radius:6pt;padding:12pt 14pt;overflow:hidden}
.rch{display:flex;align-items:baseline;gap:10pt;border-bottom:1.5pt solid var(--ink);padding-bottom:4pt;margin-bottom:6pt}
.rch b{font-family:Display;color:var(--accent);font-size:20pt}.rch h4{font-family:Slab;font-size:14pt;margin:0;flex:1}
.rch span{font-family:Cond;font-size:8.5pt;letter-spacing:1pt;text-transform:uppercase;color:#7d6d5b}
.rcb{display:grid;grid-template-columns:38% 1fr;gap:12pt;font-size:8.8pt;line-height:1.38}
.rcb ul,.rcb ol{margin:0;padding-left:12pt}
.see a{border-bottom:1pt solid #cdbfa8}
/* back matter */
.bm{break-before:page}
.bm h2{font-size:24pt;margin-bottom:6pt}
.bm .intro{color:#6f604f;margin:0 0 12pt}
.idx{columns:2;column-gap:.35in;font-size:9.6pt}
.idx div{display:flex;gap:4pt;break-inside:avoid;padding:1.5pt 0;border-bottom:1pt dotted #d6cab6}
.idx span{flex:1}.idx a{font-family:Slab;font-weight:600;color:var(--accent)}
.ref{font-size:9.4pt}
.ref h3{font-size:10.5pt;text-transform:uppercase;letter-spacing:1pt;color:var(--accent);margin:12pt 0 3pt;break-after:avoid}
.ref table{width:100%;border-collapse:collapse}
.ref td{padding:2.5pt 5pt;border-bottom:1pt solid #e4dac9;vertical-align:top}
.ref td.l{width:24pt;font-family:Slab;color:#8a7966}.ref td.v{font-family:Slab;font-weight:600;width:42%}
.about{display:flex;gap:18pt;align-items:flex-start}
.about img{width:2.2in;height:2.7in;object-fit:cover;border-radius:4pt;filter:sepia(.45) saturate(.8)}
.box{border:1.5pt solid var(--ink);padding:10pt 12pt;margin:14pt 0;break-inside:avoid}
.box b{font-family:Cond;letter-spacing:2pt;text-transform:uppercase;color:var(--accent)}
.small{font-size:8.8pt;color:#6f604f}
"""


def _need(les):
    return "".join(f"<li>{esc(x)}</li>" for x in (les.get("need") or []))


def _steps(les):
    return "".join(f"<li>{esc(x)}</li>" for x in (les.get("steps") or []))


def _mistakes(les):
    out = []
    for m in les.get("mistakes") or []:
        if isinstance(m, dict):
            out.append(f"<div class='w'><b>✗</b> {esc(m.get('wrong'))}</div><div class='f'><b>✓</b> {esc(m.get('fix'))}</div>")
        elif str(m).strip():
            out.append(f"<div class='w' style='grid-column:1/3'><b>✗</b> {esc(m)}</div>")
    return "".join(out)


def print_jpg(src: Path, width: int = 1600, quality: int = 84) -> Path:
    """A JPEG twin of a picture for the PDF (build/print/): Chromium embeds a PNG losslessly, and 60 lesson cards as
    PNG made a 149 MB book. Remade only when the picture is newer."""
    if not src.is_file():
        return src
    from PIL import Image
    out = src.parent.parent / "print" / (src.parent.name + "-" + src.stem + ".jpg")
    if out.exists() and out.stat().st_mtime >= src.stat().st_mtime:
        return out
    out.parent.mkdir(parents=True, exist_ok=True)
    im = Image.open(src).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    im.save(out, "JPEG", quality=quality, optimize=True, progressive=True)
    return out


def lesson_html(o: dict, les: dict, card_png: Path, by_n: dict) -> str:
    """One numbered piece of the book — a lesson, or a recipe — laid out the way its kind reads."""
    per = o.get("persona") or {}
    first = (per.get("name") or "").split(" ")[0]
    kd = O.kind_of(o)
    h = kd["parts"]
    one = str((o.get("product") or {}).get("unit") or kd["unit"]).title()
    recipe = kd["unit"] == "recipe"
    nums = [x for x in les.get("numbers") or [] if isinstance(x, dict) and x.get("value")]
    see = [int(x) for x in les.get("see") or [] if str(x).isdigit() and int(x) in by_n and int(x) != int(les["n"])]
    facts = " · ".join(esc(les.get(k)) for k in ("yield", "time") if les.get(k))
    need = (f"<ul class='ingr'>{_need(les)}</ul>" if recipe else f"<ul class='need'>{_need(les)}</ul>")
    return (
        f"<article class='lesson{' recipe' if recipe else ''}' id='l{int(les['n'])}'>"
        f"<div class='lh'><div class='n'>{int(les['n'])}</div><div><div class='sc'>"
        f"{esc(les.get('section_title', ''))} · {one} {int(les['n'])}</div><h2>{esc(les.get('title'))}</h2></div></div>"
        f"<p class='lede'>{esc(les.get('lede'))}</p>"
        + (f"<p class='facts'>{facts}</p>" if facts else "")
        + (f"<img class='card' src='{print_jpg(card_png).as_uri()}'>" if card_png.is_file() else "")
        + f"<h3 class='p'><i>1</i>{esc(h[0])}</h3>{need}"
        f"<h3 class='p'><i>2</i>{esc(h[1])}</h3><ol class='steps'>{_steps(les)}</ol>"
        f"<h3 class='p'><i>3</i>{esc(h[2])}</h3><p class='why'>{esc(les.get('why'))}</p>"
        f"<h3 class='p'><i>4</i>{esc(h[3])}</h3><div class='mk'>{_mistakes(les)}</div>"
        f"<h3 class='p'><i>5</i>{esc(h[4])}</h3><p class='limits'>{esc(les.get('limits'))}</p>"
        + (f"<p class='keeps'><b>Keeping it:</b> {esc(les.get('keeps'))}</p>" if les.get("keeps") else "")
        + (f"<div class='voice'>“{esc(str(les.get('voice')).strip(chr(34) + '“”'))}”<span>— {esc(first)}</span></div>"
           if les.get("voice") else "")
        + (("<table class='nums'><caption>The numbers</caption>" + "".join(
            f"<tr><td>{esc(x.get('what'))}</td><td>{esc(x.get('value'))}</td></tr>" for x in nums) + "</table>")
           if nums else "")
        + (("<p class='see'>See also: " + " · ".join(
            f"<a href='#l{n}'>{n} {esc(by_n[n].get('title'))}</a>" for n in see[:4]) + "</p>") if see else "")
        + "</article>")


def recipe_cards_html(o: dict, ls: list) -> str:
    """Printable recipe cards at the back of a cookbook: two to a page, cut along the dashed line, ingredients and
    the steps only — the card that lives by the stove while the book stays clean."""
    cards = []
    for les in ls:
        steps = "".join(f"<li>{esc(x)}</li>" for x in (les.get("steps") or [])[:8])
        ingr = "".join(f"<li>{esc(x)}</li>" for x in (les.get("need") or [])[:14])
        facts = " · ".join(esc(les.get(k)) for k in ("yield", "time") if les.get(k))
        cards.append(f"<div class='rc'><div class='rch'><b>{int(les['n'])}</b><h4>{esc(les.get('title'))}</h4>"
                     f"<span>{facts}</span></div><div class='rcb'><ul>{ingr}</ul><ol>{steps}</ol></div></div>")
    pages = "".join(f"<div class='rcp'>{''.join(cards[i:i + 2])}</div>" for i in range(0, len(cards), 2))
    return ("<section class='bm' id='cards'><h2>Recipe cards</h2><p class='intro'>Print them, cut along the dashed "
            "line, and keep the one you are cooking by the stove.</p></section>" + pages)


def problem_index(ls: list) -> list:
    idx = {}
    for les in ls:
        for p in les.get("problems") or []:
            key = re.sub(r"\s+", " ", str(p).strip().rstrip(".")).strip()
            if not key:
                continue
            k = key.lower()
            idx.setdefault(k, {"text": key[:1].upper() + key[1:], "n": set()})["n"].add(int(les["n"]))
    return sorted(idx.values(), key=lambda r: r["text"].lower())


def book_html(slug: str, o: dict, v: dict, ls: list, cp: dict) -> str:
    f = O.folder(slug)
    p = o.get("product") or {}
    per = o.get("persona") or {}
    by_n = {int(x["n"]): x for x in ls}
    vls = [x for x in ls if int(x.get("volume", 1)) == int(v["n"])]
    vol_word = v.get("name", "") if len(o.get("volumes") or []) > 1 else ""
    cover = f / "build" / "covers" / f"volume-{v['n']}.png"
    # a CSS string, not HTML: an entity like &#x27; would be printed as it is in every footer
    css = BOOK_CSS.replace("BOOKNAME", title_case(p.get("title", "")).replace("\\", "").replace('"', "'"))
    parts = []
    parts.append(f"<section class='full cv'><img class='cover' src='{print_jpg(cover, 2550, 88).as_uri()}'></section>"
                 if cover.exists() else "")
    parts.append(
        "<section class='front'><div class='tp'>"
        f"<div class='k'>{esc(vol_word or ('A family cookbook' if O.kind_of(o)['unit'] == 'recipe' else 'A book of lessons'))}</div><h1>{esc(p.get('title'))}</h1>"
        f"<div class='s'>{esc(v.get('title') or p.get('subtitle'))}</div><div class='orn'></div>"
        f"<div class='s' style='font-weight:400;font-style:italic;font-family:Book'>“{esc(p.get('quote'))}”</div>"
        f"<div class='by'>{esc(per.get('name'))}</div>"
        f"<div class='ai'>{esc(per.get('name'))} is an AI-generated character, the host of a YouTube channel. The "
        f"methods in this book are real, and the numbers that bear on safety were checked against official guidance "
        f"{('(' + esc(', '.join(o['checked'].get('sources', [])[:3])) + ')') if (o.get('checked') or {}).get('sources') else ''}"
        f" — see the last pages.</div></div></section>")
    how = cp.get("how_to_use") or []
    parts.append(
        "<section class='front fm'><div class='k'>Before you start</div><h2>How to use this book</h2>"
        + "".join(f"<p>{esc(x)}</p>" for x in how)
        + "<div class='parts'>" + "".join(f"<div><b>{esc(x.get('name'))}</b><span>{esc(x.get('line'))}</span></div>"
                                          for x in cp.get("parts") or []) + "</div>"
        + "<p style='margin-top:14pt'>When a cook goes wrong, don't start at the front: turn to <b>Look up the failure</b> "
          "at the back, find what you're seeing, and go to the lesson it names.</p></section>")
    toc = "<section class='front fm'><div class='k'>Contents</div><h2>" + esc(v.get("title") or "What's inside") + "</h2><div class='toc'>"
    for s in v.get("sections") or []:
        toc += (f"<div class='ts'><h3>{esc(s['title'])}</h3>" + "".join(
            f"<a href='#l{les['n']}'><i>{les['n']}</i><span>{esc(les['title'])}</span></a>"
            for les in s.get("lessons") or []) + "</div>")
    toc += ("<div class='ts'><h3>At the back</h3><a href='#numbers'><i>·</i><span>The numbers</span></a>"
            "<a href='#index'><i>·</i><span>Look up the failure</span></a><a href='#about'><i>·</i><span>About "
            + esc(per.get("name")) + "</span></a></div></div></section>")
    parts.append(toc)
    for s in v.get("sections") or []:
        parts.append(
            f"<section class='sec paper'><div class='k'>Part {num_word(int(s['n']))}</div>"
            f"<div class='num'>{int(s['n'])}</div><h2>{esc(s['title'])}</h2><div class='bl'>{esc(s.get('blurb'))}</div>"
            "<ol>" + "".join(f"<li><i>{les['n']}</i>{esc(les['title'])}</li>" for les in s.get("lessons") or [])
            + "</ol></section>")
        for les in s.get("lessons") or []:
            full = by_n.get(int(les["n"]))
            if full:
                parts.append(lesson_html(o, full, f / "build" / "cards" / f"{int(les['n']):03d}.png", by_n))
    # the numbers, every one, by section
    ref = "<section class='bm' id='numbers'><h2>The numbers</h2><p class='intro'>Every number in this volume, by part. " \
          "The lesson number is on the left.</p><div class='ref'>"
    for s in v.get("sections") or []:
        rows = []
        for les in s.get("lessons") or []:
            full = by_n.get(int(les["n"])) or {}
            for x in full.get("numbers") or []:
                if isinstance(x, dict) and x.get("value"):
                    rows.append(f"<tr><td class='l'><a href='#l{les['n']}'>{les['n']}</a></td><td>{esc(x.get('what'))}"
                                f"</td><td class='v'>{esc(x.get('value'))}</td></tr>")
        if rows:
            ref += f"<h3>{esc(s['title'])}</h3><table>{''.join(rows)}</table>"
    parts.append(ref + "</div></section>")
    idx = problem_index(vls)
    parts.append("<section class='bm' id='index'><h2>Look up the failure</h2><p class='intro'>What you're seeing, and "
                 "the lesson that fixes it.</p><div class='idx'>" + "".join(
                     f"<div><span>{esc(r['text'])}</span>" + ", ".join(f"<a href='#l{n}'>{n}</a>" for n in sorted(r['n']))
                     + "</div>" for r in idx) + "</div></section>")
    if O.kind_of(o)["unit"] == "recipe":
        parts.append(recipe_cards_html(o, vls))
    photo = portrait_path(o)
    ab = cp.get("about") or {}
    srcs = (o.get("checked") or {}).get("sources") or []
    seller = (o.get("seller") or {}).get("name") or per.get("name") or ""
    parts.append(
        "<section class='bm' id='about'><h2>About " + esc(per.get("name")) + "</h2><div class='about'>"
        + (f"<img src='{print_jpg(photo, 1200).as_uri()}'>" if photo.is_file() else "")
        + "<div>" + "".join(f"<p>{esc(x)}</p>" for x in (ab.get("body") or per.get("bio") or [])) + "</div></div>"
        + "<div class='box'><b>Made with AI — so you know what you're holding</b><p style='margin:4pt 0 0'>"
        + esc(per.get("name")) + " is an AI-generated character, the host of a YouTube channel of the same name. The "
        "host, the videos and the illustrations in this book are made with AI. The methods are real, every lesson was "
        "reviewed by an editor pass, and the claims that bear on safety were checked against official guidance.</p></div>"
        + ("<h3 style='font-size:11pt;margin-top:10pt'>How this book was checked</h3><p class='small'>Safety-related "
           "statements were checked against: " + esc("; ".join(srcs)) + ". Guidance changes — check the current "
           "official guidance where you live.</p>" if srcs else "")
        + "<p class='small' style='margin-top:12pt'>Educational content. Working with fire, heat, knives and raw food "
          "carries risks of burns, fire, carbon monoxide and foodborne illness; you are responsible for your own "
          "safety. Nothing in this book replaces local regulations or a professional's advice.</p>"
        + f"<p class='small'>© {time.strftime('%Y')} {esc(seller)}. For your own use — please don't share or resell the file.</p>"
        + "</section>")
    return (f"<!doctype html><html lang='{O.lang_code(o)}'><head><meta charset='utf-8'><title>{esc(title_case(p.get('title', '')))}"
            f"{(' — ' + esc(vol_word)) if vol_word else ''}</title><style>{font_css()}{tvars(o)}{css}</style></head>"
            f"<body>{''.join(parts)}</body></html>")


# ── the cheat sheet ──────────────────────────────────────────────────────────────
CHEAT_PROMPT = """Below is every number from a how-to book, each with an id. Build the book's ONE-PAGE cheat sheet: the
36-46 numbers a reader would want taped inside a cabinet door, grouped under 4-6 short headings in a sensible order.
Pick by id only — the values are printed exactly as written.

[ROWS]

Return {"title": "THE ... CHEAT SHEET (a short name in capitals)", "line": "one short line under the title",
"groups": [{"head": "Heading", "ids": ["41.1", "12.2"]}]}"""

CHEAT_CSS = """
@page{size:Letter landscape;margin:.45in .5in}
*{box-sizing:border-box}html{font-family:Book,Georgia,serif;color:var(--ink);font-size:8.7pt;line-height:1.3}
body{margin:0}
.top{display:flex;align-items:flex-end;justify-content:space-between;border-bottom:2.5pt solid var(--ink);
 padding-bottom:5pt;margin-bottom:8pt}
h1{font-family:Display;font-size:26pt;line-height:.95;margin:0;text-transform:uppercase}
.line{font-style:italic;font-size:9.5pt}
.by{font-family:Cond;font-weight:700;letter-spacing:2pt;text-transform:uppercase;color:var(--accent);font-size:8.5pt;
 text-align:right}
.cols{columns:3;column-gap:.28in}
.g{break-inside:avoid;margin:0 0 7pt}
.g h2{font-family:Cond;font-weight:700;font-size:10pt;letter-spacing:1.5pt;text-transform:uppercase;color:#fff;
 background:var(--accent);padding:2pt 6pt;margin:0 0 2pt}
.g table{width:100%;border-collapse:collapse}
.g td{padding:1.8pt 3pt;border-bottom:.8pt solid #e1d6c4;vertical-align:top}
.g td.v{font-family:Slab;font-weight:600;width:46%}
.g td.n{color:#9a8a76;width:14pt;font-family:Slab;font-size:7.5pt}
.foot{margin-top:4pt;font-size:7.2pt;color:#7d6d5b}
"""


def cheat(slug: str, o: dict, ls: list, force: bool = False) -> dict:
    f = O.folder(slug) / "build" / "cheat.json"
    if f.exists() and not force:
        return json.loads(f.read_text(encoding="utf-8"))
    rows = {}
    for les in ls:
        for i, x in enumerate(les.get("numbers") or [], 1):
            if isinstance(x, dict) and x.get("value"):
                rows[f"{les['n']}.{i}"] = {"n": int(les["n"]), "what": x.get("what"), "value": x.get("value")}
    if not rows:
        return {}
    text = "\n".join(f"{k}: {r['what']} — {r['value']}" for k, r in rows.items())
    log("Claude: choosing the numbers for the one-page cheat sheet...")
    try:
        got = O.ask(CHEAT_PROMPT.replace("[ROWS]", text), max_tokens=4000)
    except Exception as e:                                  # noqa: BLE001 - fall back to the first numbers
        log(f"  cheat sheet: {str(e)[:80]} — using the first number of each lesson")
        got = {"title": "THE CHEAT SHEET", "line": "", "groups": []}
    groups = []
    for g in got.get("groups") or []:
        picked = [dict(rows[i], id=i) for i in g.get("ids") or [] if i in rows]
        if picked:
            groups.append({"head": g.get("head", ""), "rows": picked})
    if not groups:
        groups = [{"head": "The numbers", "rows": [dict(r, id=k) for k, r in list(rows.items())[:44]]}]
    out = {"title": got.get("title") or "THE CHEAT SHEET", "line": got.get("line") or "", "groups": groups}
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(json.dumps(out, indent=2, ensure_ascii=False), encoding="utf-8")
    return out


def cheat_html(o: dict, ch: dict) -> str:
    p = o.get("product") or {}
    per = o.get("persona") or {}
    gs = "".join(f"<div class='g'><h2>{esc(g['head'])}</h2><table>" + "".join(
        f"<tr><td class='n'>{r['n']}</td><td>{esc(r['what'])}</td><td class='v'>{esc(r['value'])}</td></tr>"
        for r in g["rows"]) + "</table></div>" for g in ch.get("groups") or [])
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{esc(ch.get('title'))}</title><style>{font_css()}"
            f"{tvars(o)}{CHEAT_CSS}</style></head><body><div class='top'><div><h1>{esc(ch.get('title'))}</h1>"
            f"<div class='line'>{esc(ch.get('line'))}</div></div><div class='by'>{esc(title_case(p.get('title', '')))}"
            f"<br>{esc(per.get('name'))}</div></div><div class='cols'>{gs}</div><div class='foot'>Small numbers are "
            f"lesson numbers — the lesson has the why and the ways it goes wrong. Food-safety numbers follow official "
            f"guidance at the time of writing; check the current guidance where you live.</div></body></html>")


# ── sample pages, the share image ─────────────────────────────────────────────────
PAGE_CSS = """
html,body{margin:0;background:transparent}
.pg{width:816px;height:1056px;background:#fff;padding:62px 70px;overflow:hidden;position:relative;
 box-shadow:0 1px 0 rgba(0,0,0,.05)}
.pg:after{content:"";position:absolute;left:0;right:0;bottom:0;height:120px;
 background:linear-gradient(rgba(255,255,255,0),#fff)}
"""


def sample_pages(slug: str, o: dict, ls: list, br: Browser, picks: list) -> list:
    f = O.folder(slug)
    by_n = {int(x["n"]): x for x in ls}
    out = []
    bodies = {n: lesson_html(o, by_n[n], f / "build" / "cards" / f"{n:03d}.png", by_n) for n in picks if n in by_n}
    if bodies:                                              # the book's own words, in its language (as book_html)
        O.localize_html(slug, o, "".join(bodies.values()))
    for n in picks:
        les = by_n.get(n)
        if not les:
            continue
        body = O.localize_html(slug, o, bodies[n])
        css = BOOK_CSS.split("*{box-sizing:border-box}", 1)[1]
        h = (f"<!doctype html><html><head><meta charset='utf-8'><style>{font_css()}{tvars(o)}"
             f"*{{box-sizing:border-box}}{css}{PAGE_CSS}</style></head><body><div class='pg'>{body}</div></body></html>")
        png = f / "build" / "pages" / f"{n:03d}.png"
        br.png(h, png.with_suffix(".html"), png, 816, 1056, scale=1.5)
        out.append(png)
    return out


def og_html(o: dict, cover_paths: list) -> str:
    p = o.get("product") or {}
    imgs = "".join(f"<img src='{c.as_uri()}' style='transform:rotate({-4 + 7 * i}deg) translateX({-30 * i}px)'>"
                   for i, c in enumerate(cover_paths[:2]))
    return (f"<!doctype html><html><head><meta charset='utf-8'><style>{font_css()}{tvars(o)}"
            "html,body{margin:0}body{width:1200px;height:630px;background:var(--paper);display:flex;align-items:center;"
            "gap:40px;padding:0 70px;box-sizing:border-box;color:var(--ink)}.c{display:flex;width:430px;justify-content:"
            "center}.c img{width:250px;box-shadow:0 18px 40px rgba(50,25,5,.35);border-radius:3px}"
            ".t{flex:1}.k{font-family:Cond;font-weight:700;letter-spacing:3px;text-transform:uppercase;color:var(--accent);"
            "font-size:24px}h1{font-family:Display;font-size:76px;line-height:.95;margin:12px 0;text-transform:uppercase}"
            ".s{font-family:Slab;font-weight:600;font-size:26px}</style></head><body>"
            f"<div class='c'>{imgs}</div><div class='t'><div class='k'>{esc(p.get('kicker'))}</div>"
            f"<h1 data-fit='300' data-min='40'>{fi(p.get('title'))}</h1><div class='s'>{esc(p.get('subtitle'))}</div>"
            f"</div>{FIT_JS}</body></html>")


def book(slug: str, force: bool = False) -> list:
    o = O.load(slug)
    ls = O.lessons(slug)
    if not ls:
        sys.exit("Write the lessons first:  python offer.py write " + slug)
    f = O.folder(slug)
    cp = O.copy_text(slug)
    cv = covers(slug, o, force=False)
    prod = f / "product"
    prod.mkdir(parents=True, exist_ok=True)
    made = []
    page_of = {}
    with Browser() as br:
        cards(slug, o, ls, br, force=force)
        name = title_case((o.get("product") or {}).get("title", "Book"))
        for v in o.get("volumes") or []:
            vol = f" - {v.get('name')}" if len(o.get("volumes") or []) > 1 else ""
            out = prod / f"{name}{vol}.pdf"
            log(f"PDF: {out.name} ...")
            br.pdf(O.localize_html(slug, o, book_html(slug, o, v, ls, cp)), f / "build" / f"book-{v['n']}.html", out)
            made.append(out)
            pm = page_map(out, [x for x in ls if int(x.get("volume", 1)) == int(v["n"])])
            if pm:
                page_of.update({str(n): {"page": pg, "volume": int(v["n"])} for n, pg in pm.items()})
            log(f"  {out.name}: {out.stat().st_size / 1e6:.1f} MB, {_pdf_pages(out)} pages")
        ch = cheat(slug, o, ls, force=force)
        if ch:
            out = prod / f"{name} - Cheat Sheet.pdf"
            br.pdf(O.localize_html(slug, o, cheat_html(o, ch)), f / "build" / "cheat.html", out)
            made.append(out)
            log(f"  {out.name}: one page, {sum(len(g['rows']) for g in ch['groups'])} numbers")
        # three lessons for the website: one from each third of the book
        picks = [int(ls[len(ls) // 6]["n"]), int(ls[len(ls) // 2]["n"]), int(ls[(5 * len(ls)) // 6]["n"])]
        sample_pages(slug, o, ls, br, picks)
        br.png(og_html(o, cv), f / "build" / "og.html", f / "build" / "og.png", 1200, 630)
    o = O.load(slug)
    o["pages"] = {p.name: _pdf_pages(p) for p in made}
    if page_of:
        o["page_of"] = page_of                              # lesson -> the page it starts on, for the videos
    o["samples"] = picks
    O.save(slug, o)
    return made


def page_map(pdf: Path, ls: list) -> dict:
    """{lesson number: the page it starts on} read back from the PDF's own bookmarks (Chromium writes one per
    heading), so a video can say "page 259 of my book" and be right. {} when pypdf is not installed."""
    try:
        import pypdf
    except ImportError:
        return {}
    try:
        r = pypdf.PdfReader(str(pdf))
        flat = []

        def walk(items):
            for it in items:
                if isinstance(it, list):
                    walk(it)
                else:
                    try:
                        flat.append((re.sub(r"\W+", "", str(it.title).lower()), r.get_destination_page_number(it) + 1))
                    except Exception:                       # noqa: BLE001
                        continue
        walk(r.outline)
    except Exception:                                       # noqa: BLE001
        return {}
    out, k = {}, 0
    for les in sorted(ls, key=lambda x: int(x["n"])):       # lessons come in book order, so search forward only
        key = re.sub(r"\W+", "", str(les.get("title", "")).lower())
        for j in range(k, len(flat)):
            if flat[j][0] == key:
                out[int(les["n"])] = flat[j][1]
                k = j + 1
                break
    return out


def _pdf_pages(p: Path) -> int:
    """Pages in a PDF Chromium wrote, without a PDF library: count the page objects."""
    try:
        data = p.read_bytes()
    except OSError:
        return 0
    return len(re.findall(rb"/Type\s*/Page[^s]", data))


def site(slug: str, new_token: bool = False) -> Path:
    """The website (offer_site.py) — imported here so offer.py needs one module."""
    import offer_site
    return offer_site.site(slug, new_token=new_token)


def guide(slug: str) -> Path:
    """The launch guide (offer_site.py)."""
    import offer_site
    return offer_site.guide(slug)
