"""xedit/prestill.py — every composition LOOKED AT BEFORE its full render (R7, Robin 10-16 "make it as short as
possible"; the coordinator's ask: "validate each comp with dry + 3 stills before full render, so no full render fails a
gate afterwards").

Chernobyl v7 drew all 10 compositions in full (502 s), then the coherence look failed 8 of them: ~390 s of drawing
thrown away, the re-plans drawn in full again (106 s) and failed again. Here each composition's 3 gate frames (25 / 55
/ 85 %) are drawn as single sub-frames in ONE Chromium for the whole batch (the machine's browser gate is passed once:
xcomp.stills opens one browser per spec), the coherence look judges them, a failed one is re-planned and looked at
again — only compositions that passed go to the full render. The "dry" half is the template expansion + slot check
dlc._spec_for already does before this (a composition that cannot expand is never drawn).

    shots([(key, spec_path, times, out_dir)], log) -> {key: [jpg, ...]}

10-22 (Robin, the Concorde film: titles melting into a bright photo, a dateline running off both frame edges): each
composition's legibility report (window.__xc.legible, xedit/js/core.js) is written next to its stills as legible.json;
xedit/framegate.check_files fails a composition whose text is still illegible or off the title-safe area.
"""
from __future__ import annotations

import json
import time
from pathlib import Path


def gate_times(dur: float) -> list:
    """The coherence look's three moments (gates.coherence grabs the same ones from a rendered file)."""
    d = max(0.3, float(dur or 0))
    return [round(d * 0.25, 3), round(d * 0.55, 3), round(d * 0.85, 3)]


LEGIBLE = "legible.json"


def _legible(page, od: Path, sp, log) -> list:
    """The renderer's legibility report (xedit/js/core.js "legibility", 10-22: every free text fitted into the title-safe
    area and given contrast on its picture) written next to the stills as legible.json — xedit/framegate.check_files
    fails the composition when a text still does not pass. [] when the page has none (an older bundle: no check)."""
    try:
        rows = page.evaluate("(window.__xc && window.__xc.legible) || []") or []
    except Exception:                                            # noqa: BLE001
        rows = []
    try:
        (od / LEGIBLE).write_text(json.dumps(rows, indent=1), encoding="utf-8")
    except OSError:
        pass
    bad = [r for r in rows if isinstance(r, dict) and r.get("pass") is False]
    if bad:
        log(f"    xedit stills: {Path(str(sp)).name} — text not legible: "
            + "; ".join(f"'{str(r.get('text') or '')[:30]}' {r.get('why') or ''}" for r in bad)[:240])
    return rows


def shots(items: list, log=print, quality: int = 88) -> dict:
    """items = [(key, spec path, [times], out dir)] -> {key: [jpg paths]} — one Chromium for all of them: each scene
    is loaded on a fresh document (about:blank first, so nothing of the scene before survives), each time drawn with
    XC.measure (the renderer's own frame function, one sub-frame: no motion blur) and screenshotted as a JPEG."""
    out = {}
    if not items:
        return out
    from playwright.sync_api import sync_playwright
    from xedit import xcomp
    try:                                     # Frontier's machine-wide browser gate (< 2 browsers, memory room)
        import motion
        gate = motion._PW_START
    except Exception:                        # noqa: BLE001
        import contextlib
        gate = contextlib.nullcontext()
    t0 = time.time()
    with gate:
        pw = sync_playwright().start()
        try:
            browser = pw.chromium.launch(args=xcomp.CHROME_ARGS)
        except BaseException:
            pw.stop()
            raise
    try:
        page = browser.new_page(viewport={"width": xcomp.W, "height": xcomp.H}, device_scale_factor=1)
        page.set_default_timeout(240000)
        for key, sp, times, od in items:
            try:
                html, _sc = xcomp.page_html(sp)
                page.goto("about:blank")
                page.set_content(html, wait_until="load", timeout=240000)
                page.wait_for_function("window.__ready===true", timeout=240000)
                err = page.evaluate("window.__err||''")
                if err:
                    raise RuntimeError(f"page error: {err[:300]}")
                od = Path(od)
                od.mkdir(parents=True, exist_ok=True)
                _legible(page, od, sp, log)
                page.evaluate("(t)=>XC.measure(t)", float(times[0]))          # warm-up (fonts, JIT)
                files = []
                for t in times:
                    page.evaluate("(t)=>XC.measure(t)", float(t))
                    raw = page.screenshot(type="jpeg", quality=quality,
                                          clip={"x": 0, "y": 0, "width": xcomp.W, "height": xcomp.H})
                    f = od / f"still_{float(t):07.3f}.jpg"
                    f.write_bytes(raw)
                    files.append(f)
                out[key] = files
            except Exception as e:                               # noqa: BLE001 - that composition is then
                log(f"    xedit stills: {Path(str(sp)).name} not looked at — {type(e).__name__}: {str(e)[:140]}")
    finally:
        for f in (lambda: browser.close(), lambda: pw.stop()):
            try:
                f()
            except Exception:                                    # noqa: BLE001
                pass
    log(f"  xedit stills: {len(out)}/{len(items)} composition(s) looked at before the full render "
        f"({time.time() - t0:.0f} s, one browser)")
    return out
