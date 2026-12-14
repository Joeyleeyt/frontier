#!/usr/bin/env python3
"""xedit/fastshutter.py — the motion-aware shutter of XCOMP renders (2026-10-15, FRONTIER_XCOMP_FAST_SHUTTER).

kits.render draws a kit frame as SHUTTER (3) sub-frames at k/30 + j/180, screenshots each one and averages them in
Python: motion blur on everything that moves. For an XCOMP page (kit "xedit" / "xedit_<packs>") kits.render hands its
frame loop to render() here, which outputs the same picture with fewer draws and one capture per frame:

  1. the middle sub-frame of every frame is drawn first (the probe) and kept in the page;
  2. each SIDE of the shutter (the sub-frames before / after the middle one) is drawn only when something moves there:
       • the core says so — XC.shutterNeed (js/core.js): a core layer travels ≥ 0.75 px between two sub-frames there,
         or something pops in / out (a cut, a typed glyph, a counting number); or
       • the core cannot see the whole picture (pack frame passes and dynamic canvases, video, tracking dots) and the
         pixel check of that side's interval — the probes of this frame and of the neighbouring one, 1/30 s apart —
         does not show a still picture: optical flow ≥ 4.5 px per frame (1.5 px while the shutter is open) or any
         change a small smooth motion does not explain (a counter rolling, a swipe edge, a typed glyph, a dissolve);
     a side that is not drawn counts as the middle sub-frame (its weight goes to it). A whip, a fast move, a pop or
     a cut therefore always gets its full shutter;
  3. the drawn sub-frames are averaged INSIDE the page (a running mean on a canvas, 1/i) and the frame leaves as ONE
     JPEG (q 0.94, encoded on a worker thread of the page while its main thread draws the next frame): no screenshot
     per sub-frame, no Python decode / average / re-encode;
  4. a frame whose sub-frames all show the same instant of the core's clock (S.step_fps / HOOK.time: a held pose) is
     drawn once, and a frame that repeats the previous one exactly (the same clock times) is not drawn at all — its
     JPEG is the previous one, byte for byte. Shutter-1 scenes (the stepped GAMBIT / INTEL looks): one draw and one
     capture per frame, the same exact repeats.
The pixel check (xedit.fastshutter.check: DIS optical flow on 960×540 luma) runs in a Python thread three frames ahead,
while Chromium draws. FRONTIER_XCOMP_FAST_SHUTTER=0 → kits.render's own loop (three screenshots per frame) as before.
Measurements, decisions and the quality gate: ~/frontier_refs/xedit/speed/LOG.md.
"""
from __future__ import annotations

import base64
import io
import os
import time
from concurrent.futures import ThreadPoolExecutor

SEG_PX = 0.75             # core layers: travel between two sub-frames that still needs that side drawn
FLOW_PX = 4.5             # pixel check: optical flow per output frame (= 1.5 px over the 1/90 s shutter span)
UNEXPLAINED = 6.0         # pixel check: change no small motion explains (levels, mean over 8×8 full-res px)
LOOK = 3                  # frames drawn ahead of the one being finished (encode + pixel check overlap the draws)
KEEP = LOOK + 1           # kept middle sub-frames in the page
QUALITY = 0.94            # JPEG quality of the frames (kits.render's screenshots are q 94: the same bytes)
DEFAULT = "1"             # FRONTIER_XCOMP_FAST_SHUTTER when unset: ON (quality gate passed 2026-10-15, speed/LOG.md)

# the page side: kept middle sub-frames, the running mean, JPEGs encoded on a worker thread (installed once per page)
SETUP_JS = r"""(keep) => {
  if (window.__xs) return window.__xs.info;
  const C = document.querySelector('#scene canvas.full') || document.querySelector('canvas.full');
  const core = typeof XC !== 'undefined' && XC && typeof XC.shutterNeed === 'function';
  if (!C || !core || typeof OffscreenCanvas === 'undefined' || typeof Worker === 'undefined' || typeof createImageBitmap !== 'function') {
    window.__xs = { info: { ok: false } }; return window.__xs.info; }
  const mk = () => { const c = document.createElement('canvas'); c.width = C.width; c.height = C.height; return c; };
  const K = []; for (let i = 0; i < keep; i++) K.push(mk());
  const A = mk(), KX = K.map(c => c.getContext('2d')), AX = A.getContext('2d');
  const put = (x, src, a) => { x.setTransform(1, 0, 0, 1, 0, 0); x.filter = 'none';
    x.globalCompositeOperation = a >= 1 ? 'copy' : 'source-over'; x.globalAlpha = a >= 1 ? 1 : a;
    x.drawImage(src, 0, 0); x.globalAlpha = 1; x.globalCompositeOperation = 'source-over'; };
  const WSRC = `let oc = null, ox = null;
    onmessage = async (e) => { const { id, bmp, q } = e.data;
      if (!oc || oc.width !== bmp.width || oc.height !== bmp.height) { oc = new OffscreenCanvas(bmp.width, bmp.height); ox = oc.getContext('2d'); }
      ox.globalCompositeOperation = 'copy'; ox.drawImage(bmp, 0, 0); bmp.close();
      const b = await oc.convertToBlob({ type: 'image/jpeg', quality: q });
      postMessage({ id, url: new FileReaderSync().readAsDataURL(b) }); };`;
  const wk = new Worker(URL.createObjectURL(new Blob([WSRC], { type: 'text/javascript' })));
  const JOBS = new Map(); let JID = 0;
  wk.onmessage = e => { const j = JOBS.get(e.data.id); if (j) j.res(e.data.url); };
  wk.onerror = e => { for (const j of JOBS.values()) j.res(null); };
  const enc = async (cv, q) => { const id = ++JID; let res; const p = new Promise(r => { res = r; }); JOBS.set(id, { p, res });
    const bmp = await createImageBitmap(cv); wk.postMessage({ id, bmp, q }, [bmp]); return id; };
  const wrapped = (() => { try { return typeof XC.frameKey === 'function' && XC.frameKey(0) === null; } catch (e) { return true; } })();
  const keyed = !wrapped && typeof XC.frameKey === 'function' && ((S && S.step_fps > 0) || (XC.HOOK && XC.HOOK.time && XC.HOOK.time.length > 0) || XC.frameKey.stepped === true);
  window.__xs = {
    info: { ok: true, keyed, w: C.width, h: C.height },
    keys: ts => ts.map(t => XC.frameKey(t)),
    async mid(t, slot, ts, q) { await window.renderFrame(t); put(KX[slot], C, 1); return [await enc(K[slot], q), XC.shutterNeed(ts)]; },
    async one(t, q) { await window.renderFrame(t); return await enc(C, q); },
    plan: frames => frames.map(ts => { const n = XC.shutterNeed(ts); return [n.seg, n.cutseg, (n.opaque || []).length, ts.map(t => XC.frameKey(t))]; }),
    async direct(t, sides, nmid, q, prev) { await window.renderFrame(t);       // the middle sub-frame, then the sides it
      let id;                                                                   // needs; back with the JPEG of the
      if (!sides.length) id = await enc(C, q);                                  // frame before (encoded meanwhile)
      else { put(AX, C, 1); let c = nmid;
        for (const s of sides) { await window.renderFrame(s); c += 1; put(AX, C, 1 / c); }
        id = await enc(A, q); }
      return [id, prev ? await window.__xs.take(prev) : null]; },
    async avg(slot, sides, nmid, q) { put(AX, K[slot], 1); let c = nmid;
      for (const t of sides) { await window.renderFrame(t); c += 1; put(AX, C, 1 / c); }
      return await enc(A, q); },
    async take(id) { const j = JOBS.get(id); if (!j) return null; const u = await j.p; JOBS.delete(id); return u; },
  };
  return window.__xs.info;
}"""


def enabled(kit: str, sc: dict, shutter: int) -> bool:
    """Is this kits.render scene an XCOMP page the fast shutter may draw (switch on, an odd shutter, no alpha)?"""
    if os.environ.get("FRONTIER_XCOMP_FAST_SHUTTER", DEFAULT).strip() == "0":
        return False
    k = str(kit or "")
    return (k == "xedit" or k.startswith("xedit_")) and shutter >= 1 and shutter % 2 == 1 and not sc.get("alpha")


# ── the pixel check ─────────────────────────────────────────────────────────────────────────────────────────────────
import threading as _threading
_TLS = _threading.local()                     # one DIS object per thread (chunks run render() in several threads)


def small(jpeg: bytes):
    """a 960×540 float32 luma of a frame (the JPEG decoded at 1/2 scale in the DCT: ~2 ms)"""
    import numpy as np
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg))
    im.draft("L", (im.size[0] // 2, im.size[1] // 2))
    return np.asarray(im.convert("L"), dtype=np.float32)


def check(a, b) -> tuple:
    """(motion, unexplained) between two frames' half-res lumas: motion = the 99.9th percentile of the DIS optical
    flow over textured pixels (full-res px per frame); unexplained = the largest 8×8-px (full-res) mean of what is
    left after warping a onto b with that flow and a per-block gain / offset (a fade is not motion), less 0.6 px of
    misregistration (the flow's sub-pixel error on fine text)."""
    import cv2
    import numpy as np
    if a is b or np.array_equal(a, b):
        return 0.0, 0.0
    dis = getattr(_TLS, "dis", None)
    if dis is None:
        dis = _TLS.dis = cv2.DISOpticalFlow_create(cv2.DISOPTICAL_FLOW_PRESET_FAST)
    h, w = a.shape
    f = dis.calc(np.clip(b, 0, 255).astype(np.uint8), np.clip(a, 0, 255).astype(np.uint8), None)   # a(x + f) ≈ b(x)
    X, Y = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
    As, Bs = cv2.GaussianBlur(a, (0, 0), 1.0), cv2.GaussianBlur(b, (0, 0), 1.0)
    Aw = cv2.remap(As, X + f[..., 0], Y + f[..., 1], cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
    sob = lambda im: cv2.magnitude(cv2.Sobel(im, cv2.CV_32F, 1, 0, ksize=3) / 8.0, cv2.Sobel(im, cv2.CV_32F, 0, 1, ksize=3) / 8.0)
    gb, ga = sob(Bs), sob(Aw)
    tex = gb > 4.0
    mag = np.sqrt(f[..., 0] ** 2 + f[..., 1] ** 2)
    mag[:2, :] = mag[-2:, :] = 0
    mag[:, :2] = mag[:, -2:] = 0
    motion = float(np.percentile(mag[tex], 99.9)) * 2.0 if tex.sum() > 50 else float(mag.max()) * 2.0
    gw, gh = w // 16, h // 16
    bm = lambda x: cv2.resize(x, (gw, gh), interpolation=cv2.INTER_AREA)
    ma, mb, maa, mab = bm(Aw), bm(Bs), bm(Aw * Aw), bm(Aw * Bs)
    var = maa - ma * ma
    g = np.clip(np.where(var > 4.0, (mab - ma * mb) / np.maximum(var, 1e-3), 1.0), 0.5, 2.0)
    o = mb - g * ma
    G = cv2.resize(g.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    O = cv2.resize(o.astype(np.float32), (w, h), interpolation=cv2.INTER_LINEAR)
    r = np.maximum(np.abs(Bs - (G * Aw + O)) - 0.6 * (gb + ga), 0.0)
    r8 = cv2.resize(r, (w // 4, h // 4), interpolation=cv2.INTER_AREA)
    return motion, float(r8[2:-2, 2:-2].max())


def still(res: tuple, step: int = 1) -> bool:
    return res[0] < FLOW_PX * step and res[1] < UNEXPLAINED


def _jpeg(url) -> bytes:
    if not url:
        raise RuntimeError("fast shutter: the page's JPEG encoder returned nothing")
    return base64.b64decode(url.split(",", 1)[1])


def _stats(st: dict, t0: float, n: int) -> dict:
    st["s"] = round(time.time() - t0, 1)
    st["ms_per_frame"] = round(st["s"] * 1000 / max(1, n), 1)
    st["draws_per_frame"] = round(st["draws"] / max(1, n), 3)
    return st


def _new_stats(n: int) -> dict:
    return {"frames": n, "draws": 0, "single": 0, "one_side": 0, "full": 0, "held": 0, "dup": 0, "pixel_checks": 0,
            "core_only": 0}


def _render_one(page, ks: list, fps: int, keyed: bool, write, ctx_before=None) -> dict:
    """shutter 1 (the stepped GAMBIT / INTEL looks): one draw per frame; its JPEG is taken one frame later (encoded
    while the next frame draws); a frame whose clock time repeats the previous one (a pose held on twos, core clock)
    is that frame's JPEG again, byte for byte. ctx_before = the frame just before ks (a chunk border): a first frame
    that repeats it is written as None (the joiner puts the previous frame's JPEG there)."""
    st, t0 = _new_stats(len(ks)), time.time()
    queue, prev_keys = [], None                       # [job id | ("ref",)] in frame order
    if keyed and ctx_before is not None:
        prev_keys = page.evaluate("(ts) => window.__xs.keys(ts)", [ctx_before / fps])
    take = lambda j: _jpeg(page.evaluate("(id) => window.__xs.take(id)", j))
    last = None

    def flush(keep_last: bool):
        nonlocal last
        while queue and (not keep_last or len(queue) > 1):
            q = queue.pop(0)
            if q != "ref":
                last = take(q)
            write(last)
    for k in ks:
        t = k / fps
        if keyed:
            keys = page.evaluate("(ts) => window.__xs.keys(ts)", [t])
            if prev_keys is not None and keys and None not in keys and keys == prev_keys:
                queue.append("ref")
                st["dup"] += 1
                flush(True)
                continue
            prev_keys = keys
        queue.append(page.evaluate("([t, q]) => window.__xs.one(t, q)", [t, QUALITY]))
        st["draws"] += 1
        st["single"] += 1
        flush(True)
    flush(False)
    return _stats(st, t0, len(ks))


def _sides(seg, cut, S, jm):
    """(need0, need2) from the core's per-segment travel and cuts: the side before / after the middle sub-frame"""
    a0 = any((cut[j] if j < len(cut) else False) or (seg[j] if j < len(seg) else 0) >= SEG_PX for j in range(0, jm))
    a2 = any((cut[j] if j < len(cut) else False) or (seg[j] if j < len(seg) else 0) >= SEG_PX for j in range(jm, S - 1))
    return a0, a2


def _render_planned(page, ks: list, fps: int, S: int, keyed: bool, write, ctx_before=None, ctx_after=None):
    """A scene the core sees whole (no frame opaque: core layers only, or packs that report their own motion through
    XC.MOTION, like PAGES) is decided before anything is drawn: one plan call gives every frame's per-segment travel,
    cuts and clock keys; then each frame draws exactly its sub-frames in one call (middle first, then the sides it
    needs: the same running mean, the same JPEG bytes as the probe path) and the next frame draws while the page's
    worker encodes this one. None when some frame is opaque (the probe path with its pixel check decides then)."""
    jm = S // 2
    kall = ([ctx_before] if ctx_before is not None else []) + list(ks)
    tss = [[k / fps + j * 0.5 / fps / S for j in range(S)] for k in kall]
    plan = page.evaluate("(frames) => window.__xs.plan(frames)", tss)
    if not plan or any(p[2] for p in plan):
        return None
    lo = 1 if ctx_before is not None else 0
    st, t0 = _new_stats(len(ks)), time.time()
    queue, last, prev = [], [None], [None]          # frames in order: ["bytes", b] | ["ref"] | ["job", id]; the open job

    def flush():                                    # write the head of the queue as far as it is known
        while queue and queue[0][0] != "job":
            q = queue.pop(0)
            if q[0] == "bytes":
                last[0] = q[1]
            write(last[0])

    def resolve(url):
        for q in queue:
            if q[0] == "job" and q[1] == prev[0]:
                q[0], q[1] = "bytes", _jpeg(url)
                break
    for i in range(lo, len(kall)):
        seg, cut, _op, keys = plan[i]
        ok_keys = keyed and keys and None not in keys
        if ok_keys and i > 0:
            pk = plan[i - 1][3]
            if pk and None not in pk and pk == keys:          # the same clock times as the frame before: its JPEG
                queue.append(["ref"])
                st["dup"] += 1
                flush()
                continue
        if ok_keys and all(v == keys[0] for v in keys):
            need0 = need2 = False                            # one instant under the whole shutter: exact
            st["held"] += 1
        else:
            need0, need2 = _sides(seg, cut, S, jm)
            st["core_only"] += 1
        ts = tss[i]
        sides = [t for j, t in enumerate(ts) if (j < jm and need0) or (j > jm and need2)]
        jid, url = page.evaluate("([t, sides, nmid, q, prev]) => window.__xs.direct(t, sides, nmid, q, prev)",
                                 [ts[jm], sides, S - len(sides), QUALITY, prev[0]])
        if prev[0] is not None:
            resolve(url)
        queue.append(["job", jid])
        prev[0] = jid
        st["draws"] += 1 + len(sides)
        st["single" if not sides else ("full" if len(sides) == S - 1 else "one_side")] += 1
        flush()
    if prev[0] is not None:
        resolve(page.evaluate("(id) => window.__xs.take(id)", prev[0]))
    flush()
    return _stats(st, t0, len(ks))


# ── the frame loop ──────────────────────────────────────────────────────────────────────────────────────────────────
def render(page, ks: list, fps: int, shutter: int, write, log=print, ctx_before=None, ctx_after=None) -> dict:
    """Draw the frames ks (frame numbers at `fps`) of a built XCOMP page and hand each one's JPEG to write(bytes), in
    order. Returns the counts, or None when the page cannot be drawn this way (the caller uses its own loop then).
    ctx_before / ctx_after = the frames just outside ks (a chunk of a longer range): probed for the decisions at the
    border, never written, so a chunk decides exactly like the whole range; a first frame that repeats ctx_before is
    written as None (the joiner puts the previous frame's JPEG there)."""
    info = page.evaluate(SETUP_JS, KEEP)
    if not info or not info.get("ok"):
        return None
    S, jm = int(shutter), int(shutter) // 2
    step = max(1, (ks[1] - ks[0]) if len(ks) > 1 else 1)
    keyed = bool(info.get("keyed"))
    if S == 1:
        return _render_one(page, ks, fps, keyed, write, ctx_before)
    st = _render_planned(page, ks, fps, S, keyed, write, ctx_before, ctx_after)
    if st is not None:
        return st
    n_out = len(ks)
    lo = 1 if ctx_before is not None else 0
    ks = ([ctx_before] if ctx_before is not None else []) + list(ks) + ([ctx_after] if ctx_after is not None else [])
    hi = lo + n_out                             # ks[lo:hi] are written
    N = len(ks)
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="xshutter")
    F, checks, queue = {}, {}, []               # frames by index, pixel checks by interval, outputs not yet written
    st, t_start = _new_stats(n_out), time.time()
    take = lambda j: _jpeg(page.evaluate("(id) => window.__xs.take(id)", j))

    def times(k):
        return [k / fps + j * 0.5 / fps / S for j in range(S)]

    def probe(i):                               # draw frame i's middle sub-frame (or recognise an exact repeat)
        k = ks[i]
        ts = times(k)
        f = {"k": k, "ts": ts, "keys": None, "jpeg": None}
        if keyed:
            keys = page.evaluate("(ts) => window.__xs.keys(ts)", ts)
            f["keys"] = keys
            p = F.get(i - 1)
            if p is not None and keys and None not in keys and p.get("keys") == keys:
                f.update(dup=True, need=p.get("need"))
                F[i] = f
                return
        job, need = page.evaluate("([t, slot, ts, q]) => window.__xs.mid(t, slot, ts, q)", [ts[jm], i % KEEP, ts, QUALITY])
        st["draws"] += 1
        f.update(job=job, need=need or {}, slot=i % KEEP)
        F[i] = f

    def fetch(i):                               # frame i's probe JPEG (encoded while the next frame drew) + its luma
        f = F[i]
        if f.get("dup"):
            f["jpeg"], f["small"] = F[i - 1]["jpeg"], F[i - 1]["small"]
        else:
            f["jpeg"], f["small"] = take(f["job"]), None          # the luma is made when a pixel check needs it

    def opaque(f) -> bool:                      # does the pixel check have a say in this frame?
        need = f.get("need")
        if not need:
            return True
        op = need.get("opaque")
        return True if op is None else bool(op)

    def submit(i):                              # the pixel check of interval i → i+1, when either frame needs it
        if i in checks or not (opaque(F[i]) or opaque(F[i + 1])):
            return
        a, b = F[i], F[i + 1]
        if a["jpeg"] == b["jpeg"]:
            checks[i] = (0.0, 0.0)
            return
        sa, sb = a["small"], b["small"]
        if sa is None:
            sa = a["small"] = pool.submit(small, a["jpeg"])
        if sb is None:
            sb = b["small"] = pool.submit(small, b["jpeg"])
        st["pixel_checks"] += 1
        checks[i] = pool.submit(lambda: check(sa.result(), sb.result()))

    def interval(i):
        if i not in checks:
            submit(i)
        c = checks.get(i, (0.0, 0.0))
        return c if isinstance(c, tuple) else c.result()

    def finalize(i):
        f = F[i]
        if f.get("dup"):
            queue.append(("ref", None))
            st["dup"] += 1
            return
        keys = f.get("keys")
        if keys and None not in keys and all(v == keys[0] for v in keys):
            need0 = need2 = False                    # one instant under the whole shutter: exact
            st["held"] += 1
        else:
            need = f.get("need") or {}
            op = need.get("opaque")
            op = ["?"] if op is None else op
            seg, cut = need.get("seg") or [], need.get("cutseg") or []
            a0 = any((cut[j] if j < len(cut) else False) or (seg[j] if j < len(seg) else 0) >= SEG_PX for j in range(0, jm))
            a2 = any((cut[j] if j < len(cut) else False) or (seg[j] if j < len(seg) else 0) >= SEG_PX for j in range(jm, S - 1))
            if "pack:frame" in op:                   # a pack's clock: the core's own numbers are only hints
                a0 = a2 = False
            if not op:
                need0, need2 = a0, a2
                st["core_only"] += 1
            else:
                p0 = (not still(interval(i - 1), step)) if i > 0 else None
                p2 = (not still(interval(i), step)) if i + 1 < N else None
                if p0 is None:
                    p0 = bool(p2)
                if p2 is None:
                    p2 = bool(p0)
                need0, need2 = a0 or p0, a2 or p2
        if not need0 and not need2:
            queue.append(("bytes", f["jpeg"]))
            st["single"] += 1
            return
        sides = [t for j, t in enumerate(f["ts"]) if (j < jm and need0) or (j > jm and need2)]
        job = page.evaluate("([slot, sides, nmid, q]) => window.__xs.avg(slot, sides, nmid, q)",
                            [f["slot"], sides, S - len(sides), QUALITY])
        st["draws"] += len(sides)
        st["full" if len(sides) == S - 1 else "one_side"] += 1
        queue.append(("job", job))

    last = [None]

    def flush(keep_last: bool):                 # write the finished frames in order (a fresh job gets a frame to encode)
        while queue and (not keep_last or len(queue) > 1 or queue[0][0] != "job"):
            kind, v = queue.pop(0)
            if kind == "job":
                last[0] = take(v)
            elif kind == "bytes":
                last[0] = v
            write(last[0])

    probed = fetched = 0
    try:
        for i in range(N):
            while probed < min(N, i + LOOK + 1):
                probe(probed)
                probed += 1
                while fetched < probed - 1:          # every probe but the newest: its JPEG had a draw's time to encode
                    fetch(fetched)
                    fetched += 1
                    if fetched >= 2:
                        submit(fetched - 2)
            if probed == N:
                while fetched < N:
                    fetch(fetched)
                    fetched += 1
                    if fetched >= 2:
                        submit(fetched - 2)
            if lo <= i < hi:
                finalize(i)
            flush(True)
            for j in [j for j in F if j < i - 1]:    # keep two finished frames (repeats, intervals)
                F.pop(j, None)
                checks.pop(j, None)
        flush(False)
    finally:
        pool.shutdown(wait=True)
    return _stats(st, t_start, n_out)


# ── chunked rendering (FRONTIER_XCOMP_CHUNKS) ───────────────────────────────────────────────────────────────────────
# One composition's frame range split across N Chromium processes: chunk 0 in the page kits.render already built, the
# others each in a browser of its own, launched from a thread of this process inside motion's machine-wide browser gate
# (memory, swap, browser count; every browser stays under this render's process, so the gate and guard's registry
# count one render). Every chunk probes the frame before and after its range, so its decisions are the whole range's;
# the joiner writes the chunks' JPEGs in order — the video is the N=1 video frame for frame (speed/LOG.md: framemd5).
# Default N=1: Robin's MacBook keeps the one-render rule.
#   FRONTIER_XCOMP_CHUNKS = 1 (default) | N | auto (= min(cores // 2, free RAM GB // 3, 4): the Mac mini, pods)
MIN_CHUNK_FRAMES = 90     # a chunk shorter than 3 s does not pay for its browser start + page build
CHROME_ARGS = ["--force-color-profile=srgb", "--disable-gpu", "--font-render-hinting=none"]   # = kits.render's


def _free_ram_gb():
    """free memory in GB (macOS: memory_pressure's free percentage of hw.memsize; Linux: MemAvailable), or None"""
    import subprocess
    import sys
    try:
        if sys.platform == "darwin":
            total = int(subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=10).stdout.strip())
            out = subprocess.run(["memory_pressure"], capture_output=True, text=True, timeout=20).stdout
            pct = next(int(ln.rsplit(":", 1)[1].strip().rstrip("%")) for ln in out.splitlines() if "free percentage" in ln)
            return total * pct / 100 / 1e9
        for ln in open("/proc/meminfo"):
            if ln.startswith("MemAvailable:"):
                return int(ln.split()[1]) * 1024 / 1e9
    except Exception:                                       # noqa: BLE001
        return None
    return None


def auto_chunks() -> int:
    free = _free_ram_gb()
    if free is None:
        return 1
    return max(1, min((os.cpu_count() or 2) // 2, int(free // 3), 4))


def chunk_count(n_frames: int) -> int:
    v = os.environ.get("FRONTIER_XCOMP_CHUNKS", "1").strip().lower()
    if v in ("", "0", "1", "off", "no", "false"):
        return 1
    if v == "auto":
        n = auto_chunks()
    else:
        try:
            n = int(v)
        except ValueError:
            return 1
    return max(1, min(n, 8, n_frames // MIN_CHUNK_FRAMES))


def render_frames(page, html: str, ks: list, fps: int, shutter: int, write, workdir, log=print) -> dict:
    """kits.render's entry: the frames ks of one scene, in FRONTIER_XCOMP_CHUNKS chunks (1 = render() in this page)."""
    n = chunk_count(len(ks)) if html else 1
    if n <= 1:
        return render(page, ks, fps, shutter, write, log)
    return render_chunked(page, html, ks, fps, shutter, write, n, workdir, log)


def _chunk(html: str, ks: list, fps: int, shutter: int, before, after, out, res: dict) -> None:
    """one chunk in a browser of its own (a thread of this process): JPEGs to out/f_<i>.jpg (.ref = a repeat). A chunk
    the joiner has taken over while this thread still waited in the gate (res["cancelled"]) starts no browser."""
    try:
        import motion
        from playwright.sync_api import sync_playwright
        with motion._PW_START:                      # the machine-wide browser gate: memory, swap, browser count
            with res["lock"]:
                if res.get("cancelled"):
                    return
                res["started"] = True
            pw = sync_playwright().start()
            try:
                browser = pw.chromium.launch(args=CHROME_ARGS)
            except BaseException:
                pw.stop()
                raise
        try:
            page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
            page.set_content(html, wait_until="load")
            page.wait_for_function("window.__ready===true", timeout=240000)
            err = page.evaluate("window.__err||''")
            if err:
                raise RuntimeError(f"chunk page error: {err[:300]}")
            i = [0]

            def write(b):
                f = out / f"f_{i[0]:05d}"
                if b is None:
                    f.with_suffix(".ref").write_bytes(b"")
                else:
                    f.with_suffix(".jpg").write_bytes(b)
                i[0] += 1
            res["stats"] = render(page, ks, fps, shutter, write, print, ctx_before=before, ctx_after=after)
        finally:
            for f in (lambda: browser.close(), lambda: pw.stop()):
                try:
                    f()
                except Exception:                       # noqa: BLE001
                    pass
    except BaseException as e:                          # noqa: BLE001 - the joiner draws this chunk itself then
        res["error"] = f"{type(e).__name__}: {str(e)[:300]}"


def render_chunked(page, html: str, ks: list, fps: int, shutter: int, write, n: int, workdir, log=print) -> dict:
    from pathlib import Path
    t0 = time.time()
    size = -(-len(ks) // n)
    parts = [ks[i:i + size] for i in range(0, len(ks), size)]
    wd = Path(workdir)
    threads = []
    for j in range(1, len(parts)):                  # the other chunks start first: they draw while this page draws chunk 0
        out = wd / f"chunk_{j}"
        out.mkdir(parents=True, exist_ok=True)
        res = {"lock": _threading.Lock()}
        th = _threading.Thread(target=_chunk, name=f"xchunk{j}", daemon=True,
                               args=(html, parts[j], fps, shutter, parts[j - 1][-1],
                                     (parts[j + 1][0] if j + 1 < len(parts) else None), out, res))
        th.start()
        threads.append((j, out, th, res))
    last = [None]

    def put(b):                                     # a None is the previous frame's JPEG (an exact repeat)
        if b is None:
            b = last[0]
        if b is None:
            raise RuntimeError("fast shutter: a chunk starts with a repeat of a frame nobody wrote")
        write(b)
        last[0] = b
    def claim(res) -> bool:                         # True: the chunk's thread never got a browser (it still waits in
        with res["lock"]:                           # the machine's gate): this page draws the chunk, the thread stops
            if not res.get("started"):
                res["cancelled"] = True
            return bool(res.get("cancelled"))

    def settle():                                   # the chunk browsers that started finish and close before the
        for _j, _o, th, r in threads:               # caller moves on; the ones still in the gate never start
            if not claim(r):
                th.join()
    try:
        st = render(page, parts[0], fps, shutter, put, log, ctx_after=(parts[1][0] if len(parts) > 1 else None))
    except BaseException:
        settle()
        raise
    if st is None:
        settle()
        return None
    tot = dict(st)
    for j, out, th, res in threads:
        if claim(res):
            log(f"  fast shutter: chunk {j + 1}/{len(parts)} got no browser yet (the machine's browser gate), drawn here")
            cs = None
        else:
            th.join()
            cs = res.get("stats")
        files = [out / f"f_{i:05d}" for i in range(len(parts[j]))]
        if res.get("cancelled") or not cs or not all(f.with_suffix(".jpg").exists() or f.with_suffix(".ref").exists() for f in files):
            if not res.get("cancelled"):
                log(f"  fast shutter: chunk {j + 1}/{len(parts)} failed ({res.get('error') or 'incomplete'}), drawn here")
            cs = render(page, parts[j], fps, shutter, put, log, ctx_before=parts[j - 1][-1],
                        ctx_after=(parts[j + 1][0] if j + 1 < len(parts) else None))
        else:
            for f in files:
                jp = f.with_suffix(".jpg")
                put(jp.read_bytes() if jp.exists() else None)
        for k in ("draws", "single", "one_side", "full", "held", "dup", "pixel_checks", "core_only"):
            tot[k] = tot.get(k, 0) + (cs or {}).get(k, 0)
    tot["frames"] = len(ks)
    tot["chunks"] = len(parts)
    return _stats(tot, t0, len(ks))
