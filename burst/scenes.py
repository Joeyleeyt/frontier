"""burst/scenes.py — graphics pages drawn on Modal, many at once (stage 3 of a video that asked for the cloud).

Every page kits.render draws in Chromium — the XEDIT compositions, the kit graphics, chapter cards — is built HERE by
kits.build_html, byte for byte the page the local loop would draw (pictures and fonts are inside it as data URIs),
sent to the bucket, and drawn on a Modal machine by kits.render's own loop (the same frame loop, fast shutter, alpha
and encoder settings). A machine therefore needs no kit, no font file and no picture of the job: only the page.

    render_kit_jobs(kit, jobs, look=None, fps=30)     # in kits.render: draws on Modal what it can; the rest is drawn
    render_pages("docgfx", jobs, look=look)           # here as before (an out file that exists is skipped there);
    render_pages("photofx", jobs, fps=fps)            # docgfx.render and photofx.render the same way, each with its own loop

Only for a video that asked for the cloud (run_spec.json "burst_cloud" in the job folder the outputs go to) and only
when Modal is set up; anything that goes wrong leaves the pages to the local loop. A page is sent as three parts —
the kit's half (fonts + kit code, the same for every page of that kit), the scene, the tail — each named by its
content, so a batch of 40 compositions sends the kit's 2-3 MB once.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Optional

import burst
from burst import r2

HERE = Path(__file__).resolve().parent.parent
# each renderer: the module whose loop draws its pages, how its page is built, the mark its scene JSON follows in the
# page, and the scene fields its loop reads (the page holds everything else)
RENDERERS = {
    "kits": {"mod": "kits", "page": "build_html", "mark": "const S = ",
             "meta": ("type", "duration", "shutter", "alpha", "seed")},
    "docgfx": {"mod": "docgfx", "page": "build_html", "mark": "const S = ", "meta": ("type", "duration")},
    # photofx's loop loads _page_html: on a machine without the Inter faces installed (every cloud worker) it embeds the
    # bundled files — so the page for the cloud is built with them embedded, the type a worker can draw
    "photofx": {"mod": "photofx", "page": "_page_html", "mark": "window.SCENE=", "meta": ("type", "duration", "hold", "v")},
}
MARK = RENDERERS["kits"]["mark"]
META_KEYS = RENDERERS["kits"]["meta"]


def build_page(renderer: str, kit: str, sc: dict, look=None) -> str:
    """The page the renderer's own loop would draw for this scene (built exactly as that loop builds it)."""
    import importlib
    m = importlib.import_module(RENDERERS[renderer]["mod"])
    if renderer == "kits":
        return m.build_html(kit, sc, look)
    if renderer == "docgfx":
        return m.build_html(sc, look)
    real = getattr(m, "_installed", None)
    if real is not None:
        m._installed = lambda _name: False
    try:
        return m._page_html(sc)
    finally:
        if real is not None:
            m._installed = real


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def job_of(out) -> Optional[Path]:
    """The job folder an output lies in: the nearest parent holding run_spec.json (at most 4 levels up)."""
    p = Path(out).resolve().parent
    for _ in range(5):
        if (p / "run_spec.json").exists():
            return p
        if p.parent == p:
            break
        p = p.parent
    return None


def wanted_for(jobs: list) -> Optional[Path]:
    """The job these pages belong to when it asked for the cloud and Modal is set up; None = draw them here."""
    if not jobs or not burst.enabled() or burst.env_str("FRONTIER_BURST_SCENES", "1") == "0" \
            or os.environ.get("FRONTIER_BURST_WORKER") == "1":    # a worker draws its page itself
        return None
    dirs = {job_of(out) for _sc, out in jobs}
    if len(dirs) != 1 or None in dirs:
        return None
    job = dirs.pop()
    from burst import hook
    if not hook.wanted(job):
        return None
    from burst import cli
    if cli.modal_problems():
        return None
    return job


def split_page(html: str, sc: dict = None, mark: str = MARK) -> Optional[tuple]:
    """(head, scene text, tail) of a kits.build_html page — head + scene + tail == html exactly — or None. The scene
    is the JSON after `const S = ` (build_html embeds its own copy of the scene, with the kit's props), found by
    parsing it, so the head (fonts + kit code) is the same text for every page of one kit."""
    i = html.find(mark)
    if i < 0:
        return None
    a = i + len(mark)
    try:
        _obj, end = json.JSONDecoder().raw_decode(html, a)
    except ValueError:
        return None
    parts = (html[:a], html[a:end], html[end:])
    return parts if "".join(parts) == html else None


def scene_key(page_sha: str, kit: str, fps: int, meta: dict) -> str:
    """A drawn page is named by the page itself, how it is drawn and the code that draws it."""
    code = hashlib.sha256()
    for name in ("kits.py", "docgfx.py", "photofx.py", "xedit/fastshutter.py", "motion.py", "burst/scenes.py"):
        f = HERE / name
        if f.is_file():
            code.update(name.encode() + f.read_bytes())
    blob = json.dumps([page_sha, kit, int(fps), meta, code.hexdigest()[:16]], sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()[:32]


def render_kit_jobs(kit: str, jobs: list, look: dict = None, fps: int = 30, sink=None) -> list:
    """kits.render's door: render_pages("kits", ...)."""
    return render_pages("kits", jobs, kit=kit, look=look, fps=fps, sink=sink)


def render_pages(renderer: str, jobs: list, kit: str = "", look: dict = None, fps: int = 30, sink=None) -> list:
    """Draw these jobs [(scene, out)] of a renderer (kits / docgfx / photofx) on Modal when their video asked for it.
    Returns the outputs that came back (each written to its `out`); every other job is left to the local loop.
    Never raises."""
    sink = sink or (lambda m: print(m, flush=True))
    try:
        job = wanted_for(jobs)
    except Exception:                                   # noqa: BLE001 - here, as always
        return []
    if job is None or renderer not in RENDERERS:
        return []
    t0 = time.time()
    try:
        return _render(renderer, kit, jobs, look, fps, job, sink, t0)
    except Exception as e:                              # noqa: BLE001
        sink(f"  scenes (Modal): not used — {type(e).__name__}: {str(e)[:200]} — drawn here")
        return []


def _render(renderer: str, kit: str, jobs: list, look, fps: int, job: Path, sink, t0: float) -> list:
    from burst import units as U
    spec = RENDERERS[renderer]
    store = r2.from_env(state_dir=job / "_burst" / "uploads")
    slug = U.job_slug(job)
    blobs, units, outs = {}, [], {}                     # outs: page key -> every out it fills
    for sc, out in jobs:
        out = Path(out)
        if out.exists() and out.stat().st_size > 10_000:
            continue                                    # kits.render's own rule: drawn already
        html = build_page(renderer, kit, sc, look)      # what the local loop would draw (it may set the seed)
        parts = split_page(html, sc, spec["mark"]) or (html, "", "")
        shas = []
        for part in parts:
            raw = part.encode("utf-8")
            sh = _sha(raw)
            blobs.setdefault(sh, raw)
            shas.append(sh)
        meta = {k: sc[k] for k in spec["meta"] if k in sc}
        key = scene_key(_sha(html.encode("utf-8")), f"{renderer}:{kit}", fps, meta)
        if key not in outs:
            units.append({"kind": "page", "renderer": renderer, "key": key, "kit": kit, "fps": int(fps),
                          "parts": shas, "meta": meta, "name": out.name, "suffix": out.suffix or ".mp4"})
        outs.setdefault(key, []).append(out)
    if not units:
        return []
    from concurrent.futures import ThreadPoolExecutor
    have = {o["key"].rsplit("/", 1)[-1] for o in store.list(r2.job_key(slug, "pages", "in") + "/")}
    todo = [(sh, raw) for sh, raw in blobs.items() if sh + ".gz" not in have]

    def send(item):
        sh, raw = item
        store.put_bytes(r2.job_key(slug, "pages", "in", sh + ".gz"), gzip.compress(raw, 6), "application/gzip")
    with ThreadPoolExecutor(max_workers=6) as ex:
        list(ex.map(send, todo))
    sent = sum(len(raw) for _sh, raw in todo)
    batch = {"slug": slug, "units": units, "t": round(time.time(), 3)}
    bkey = r2.job_key(slug, "pages", "batch", hashlib.sha256(json.dumps(units, sort_keys=True).encode()).hexdigest()[:16]
                      + ".json")
    store.put_json(bkey, batch)
    what = kit or renderer
    sink(f"  scenes (Modal): {len(units)} page(s) of {what} sent ({sent / 1024 ** 2:.1f} MB new) in "
         f"{time.time() - t0:.0f} s — drawn on Modal at once")
    rc = start_batch(bkey, sink)

    def fetch(u) -> list:
        k = r2.job_key(slug, "pages", "out", u["key"] + u["suffix"])
        first = outs[u["key"]][0]
        try:
            if not store.exists(k):
                return []
            tmp = first.with_name(first.stem + ".cloud" + first.suffix)
            store.get_file(k, tmp)
            if tmp.stat().st_size <= 10_000:
                tmp.unlink(missing_ok=True)
                return []
            for other in outs[u["key"]][1:]:
                shutil.copyfile(tmp, other)
            tmp.replace(first)
            return list(outs[u["key"]])
        except Exception as e:                          # noqa: BLE001 - this one is drawn here
            sink(f"  scenes (Modal): {first.name} not brought back ({type(e).__name__}) — drawn here")
            return []
    with ThreadPoolExecutor(max_workers=6) as ex:
        got = [o for res in ex.map(fetch, units) for o in res]
    n_out = sum(len(v) for v in outs.values())
    sink(f"  scenes (Modal): {len(got)}/{n_out} page(s) of {what} back in {time.time() - t0:.0f} s"
         + (f" (modal run ended {rc})" if rc else "")
         + ("" if len(got) == n_out else " — the rest is drawn here"))
    return got


def start_batch(batch_key: str, sink=print) -> int:
    """`modal run burst/modal_app.py::pages --batch <key>`: every page of the batch drawn at once, waited for."""
    from burst import cli
    cmd = cli._modal_cmd()
    if not cmd:
        return 2
    run = cmd + ["run", str(HERE / "burst" / "modal_app.py") + "::pages", "--batch", batch_key]
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    limit = burst.env_float("FRONTIER_BURST_PAGES_TIMEOUT_S", 1200.0)
    try:
        p = subprocess.run(run, cwd=str(HERE), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           env=env, timeout=limit)
    except subprocess.TimeoutExpired:
        sink(f"  scenes (Modal): no answer in {limit / 60:.0f} min — drawn here")
        return 124
    for line in (p.stdout or "").splitlines()[-6:]:
        if line.strip():
            sink(f"  modal: {line.strip()[:300]}")
    if p.returncode:
        for line in (p.stderr or "").splitlines()[-4:]:
            if line.strip():
                sink(f"  modal: {line.strip()[:300]}")
    return p.returncode


# ── on a worker ────────────────────────────────────────────────────────────────────────────────────────────────────
def draw(unit: dict, store, work: Path) -> dict:
    """One page on this machine: its parts from the bucket, kits.render's own loop (the page handed in, not rebuilt),
    the file to out/. Returns {"ok", "key", "s", "bytes", "frames"}."""
    from burst import units as U
    t0 = time.time()
    slug = unit.get("slug") or ""
    okey = r2.job_key(slug, "pages", "out", unit["key"] + unit.get("suffix", ".mp4"))
    if store.exists(okey):
        return {"ok": True, "key": unit["key"], "skipped": True}
    work.mkdir(parents=True, exist_ok=True)
    texts = []
    for sh in unit["parts"]:
        cache = work / f"{sh}.part"
        if not cache.exists():
            raw = gzip.decompress(store.get_bytes(r2.job_key(slug, "pages", "in", sh + ".gz")))
            if _sha(raw) != sh:
                raise RuntimeError(f"page part {sh[:8]} arrived damaged")
            cache.write_bytes(raw)
        texts.append(cache.read_text(encoding="utf-8"))
    html = "".join(texts)
    sc = dict(unit.get("meta") or {})
    out = work / f"{unit['key']}{unit.get('suffix', '.mp4')}"
    out.unlink(missing_ok=True)
    renderer = unit.get("renderer") or "kits"
    import importlib
    m = importlib.import_module(RENDERERS[renderer]["mod"])
    attr = RENDERERS[renderer]["page"]
    real = getattr(m, attr)
    setattr(m, attr, lambda *_a, **_k: html)                       # the page built on the creator's computer
    try:
        if renderer == "kits":
            m.render(unit["kit"], [(sc, out)], workers=1, fps=int(unit.get("fps") or 30))
        elif renderer == "docgfx":
            m.render([(sc, out)], workers=1)
        else:
            m.render([(sc, out)], workers=1, fps=int(unit.get("fps") or 30))
    finally:
        setattr(m, attr, real)
    if not out.exists() or out.stat().st_size <= 10_000:
        raise RuntimeError(f"{unit.get('name')}: the page was not drawn")
    store.put_file(okey, out, "video/mp4" if out.suffix == ".mp4" else "video/quicktime")
    res = {"ok": True, "key": unit["key"], "s": round(time.time() - t0, 2), "bytes": out.stat().st_size,
           "frames": U.count_frames(out)}
    out.unlink(missing_ok=True)
    return res
