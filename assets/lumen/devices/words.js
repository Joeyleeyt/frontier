/* LUMEN devices/words.js — text registers + map overlays [T]. Screen-space devices that follow a world point use
 * p.anchor (world px) through the camera, so tags stay crisp and legible at any zoom (floors: tags >= 30 px). */
(function () {
  const L = window.LUMEN, G = L.G, T = L.T, D = L.dev, F = 1 / 30;
  L.toScreen = (cam, x, y) => { const a = (cam.r || 0) * Math.PI / 180, dx = (x - cam.x) * cam.z, dy = (y - cam.y) * cam.z;
    return [960 + dx * Math.cos(a) - dy * Math.sin(a), 540 + dx * Math.sin(a) + dy * Math.cos(a)]; };
  const pos = (p, cam, t) => { const tv = (v) => (Array.isArray(v) ? L.track(v, t, 0) : v);
    if (!p.anchor) return [tv(p.x), tv(p.y)]; const [x, y] = L.toScreen(cam, tv(p.anchor[0]), tv(p.anchor[1])); return [x + (p.dx || 0), y + (p.dy || 0)]; };
  // SLIT TAG / ENTITY TAG / NAME BAND (one colour per entity for the whole video: p.cols from the genome registry)
  D.tag = (ctx, t, l, S, cam) => { const p = l.p, [x, y] = pos(p, cam, t);
    T.slit(ctx, p.s, x, y, { t, t0: l.t0, t1: l.t1, px: p.px || 44, h: p.h || 88, cols: p.cols || S.genome.tagCols, ink: p.ink, align: p.align }); };
  D.label = (ctx, t, l, S, cam) => { const p = l.p, [x, y] = pos(p, cam, t), a = L.life(t, l, 0.1, 0.2);
    T.label(ctx, p.s, x, y, { a, px: p.px || 30, col: p.col, glow: p.glow }); };
  D.decode = (ctx, t, l, S) => { (l.p.lines || []).forEach((ln, i) => T.decode(ctx, ln.s, ln.x || 960, ln.y, { t, t0: ln.t0, px: ln.px || 60,
    col: ln.col, glow: S.genome.port, line: i, align: ln.align })); };
  D.stamp = (ctx, t, l, S, cam) => { const p = l.p, [x, y] = pos(p, cam, t); T.stamp(ctx, p.s, x, y, { t, t0: l.t0, px: p.px || 62, col: p.col || S.genome.alarm || S.genome.trans, rot: p.rot }); };
  D.footnote = (ctx, t, l, S) => T.footnote(ctx, l.p.s, { t, t0: l.t0, t1: l.t1, mark: S.genome.sys, col: S.genome.cream });
  // DATE/TIME BAND: top-left gradient band FULLY inside the frame (y 60-150), segments roll in ON their words
  D.timer = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, open = L.E.out(L.inv(l.t0, l.t0 + 6 * F, t)); if (open <= 0) return;
    const x = 72, y = 70, h = 84, w = p.w || 760;
    const gr = ctx.createLinearGradient(x, 0, x + w, 0); gr.addColorStop(0, L.rgba(g.bandC || g.calm, 0.95)); gr.addColorStop(0.75, L.rgba(g.bandC || g.calm, 0.35));
    gr.addColorStop(1, L.rgba(g.bandC || g.calm, 0)); ctx.fillStyle = gr; ctx.fillRect(x, y + h / 2 * (1 - open), w, h * open);
    let cx = x + 34;
    for (const sg of p.segs) { const used = T.roll(ctx, sg.s, cx, y + 62, { t, t0: sg.t0, px: 54, col: g.ink2 || "#FFFAF0" });
      cx += (used || ctx.measureText(sg.s).width + 40) + 34; }
  };
  // PIN: glow core with its floor glow + a ring that pulses once on arrival
  D.pin = (ctx, t, l, S) => { const p = l.p, s = L.pop(t, l.t0); if (s <= 0) return; const col = p.col || S.genome.calm;
    G.glow(ctx, p.x, p.y, 60 * s, col, 0.8, true); G.glow(ctx, p.x, p.y, 16 * s, col, 1, true, 0.4);
    const k = L.inv(l.t0, l.t0 + 0.9, t); if (k < 1) { ctx.strokeStyle = L.rgba(col, 1 - k); ctx.lineWidth = 3; ctx.beginPath(); ctx.arc(p.x, p.y, 14 + 70 * k, 0, 7); ctx.stroke(); } };
  // D44 ROUTE TRAIL: drawn along p.pts (world px) from l.t0 to p.reach (paced to land on the clause's last word);
  // comet head = 6 px white core + glow + a fading arc tail; p.ghost = {k, col} a second, slower trail
  const along = (pts, k) => { const segs = []; let tot = 0; for (let i = 2; i < pts.length; i += 2) { const d = Math.hypot(pts[i] - pts[i - 2], pts[i + 1] - pts[i - 1]); segs.push(d); tot += d; }
    let want = tot * L.clamp(k), out = [pts[0], pts[1]]; for (let i = 0; i < segs.length; i++) { const a = i * 2;
      if (want >= segs[i]) { out.push(pts[a + 2], pts[a + 3]); want -= segs[i]; } else { const f = want / segs[i];
        out.push(pts[a] + (pts[a + 2] - pts[a]) * f, pts[a + 1] + (pts[a + 3] - pts[a + 1]) * f); break; } } return out; };
  const stroke = (ctx, pts, col, w, a, dash) => { ctx.save(); ctx.globalAlpha = a; ctx.strokeStyle = col; ctx.lineWidth = w; ctx.lineCap = "round";
    if (dash) ctx.setLineDash(dash); ctx.beginPath(); ctx.moveTo(pts[0], pts[1]); for (let i = 2; i < pts.length; i += 2) ctx.lineTo(pts[i], pts[i + 1]); ctx.stroke(); ctx.restore(); };
  D.trail = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, col = p.col || g.calm, k = L.E[p.e || "soft"](L.inv(l.t0, p.reach, t));
    if (p.ghost) { const gk = Math.min(p.ghost.k, L.inv(p.ghost.t0 || l.t0, p.ghost.t1 || p.reach, t) * p.ghost.k);
      const gp = along(p.pts, gk); stroke(ctx, gp, p.ghost.col || g.ghost, 4, 0.7, [2, 14]); }
    if (k <= 0) return; const sp = along(p.pts, k);
    ctx.save(); ctx.globalCompositeOperation = "lighter"; stroke(ctx, sp, col, 14, 0.18); stroke(ctx, sp, col, 5, 0.9); ctx.restore();
    const n = sp.length, hx = sp[n - 2], hy = sp[n - 1];
    if (k < 1 || t < p.reach + 0.5) { G.glow(ctx, hx, hy, 46, p.head || g.trans, 0.9, true); ctx.fillStyle = "#FFFFFF"; ctx.beginPath(); ctx.arc(hx, hy, 6, 0, 7); ctx.fill(); }
  };
})();
