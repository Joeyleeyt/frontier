/* LUMEN devices/objects.js — world-space device templates [T]: hero objects that arrive, morph and act on their
 * words. Times in l.p are scene seconds (Python resolved the word anchors, §10). Keys = [{t, v, e}]. */
(function () {
  const L = window.LUMEN, G = L.G, P = L.P, A = L.A, D = L.dev, F = 1 / 30;
  const val = (x, t, d) => (Array.isArray(x) ? L.track(x, t, d) : x === undefined ? d : x);
  // SCALE POP 0.10 -> 1.04 -> 1.00 in 5 + 4 f about its own centre (no fade, no blur)
  L.pop = (t, t0) => (t < t0 ? 0 : t < t0 + 5 * F ? L.lerp(0.1, 1.04, L.E.out((t - t0) / (5 * F))) : L.lerp(1.04, 1, L.E.out((t - t0 - 5 * F) / (4 * F))));
  D.liner = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, x = val(p.x, t, 0), y = val(p.y, t, 0), w = p.w || 1400, u = w / 1400;
    G.oval(ctx, x, y + 40 * u, 760 * u, 60 * u, g.calm, 0.35, true);                 // floor glow / reflection
    ctx.save(); ctx.translate(x, y);
    P.liner(ctx, { w, t, seed: 7, hull: g.hull, deck: g.deck, funnel: g.funnel || g.trans, band: g.ink, port: g.port,
      rim: p.rim === false ? null : g.rim, ports: p.ports });
    ctx.restore();
    if (p.smoke !== false) for (const fx of [-150, 90]) G.particles(ctx, "steam", [x + (fx + 30) * u, y - 520 * u, 60 * u, 190 * u], 5,
      [L.shade(g.deck[1], -0.2), g.deck[1]], t, 11 + fx, 0.55);
  };
  // D01 object: a porthole whose glass carries the date + place decode; on the reveal it shrinks into the hull's
  // own porthole while the text dissolves into its glow core (X3 morph + the pull-out of D12)
  D.porthole = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, r = val(p.r, t, 40), z0 = p.z0 || 8, k = L.inv(p.morph[0], p.morph[1], t);
    ctx.save(); ctx.translate(val(p.x, t, 0), val(p.y, t, 0));
    G.glow(ctx, 0, 0, r * 2.4, g.port, 0.35 + 0.65 * k, true);
    ctx.fillStyle = L.mix(g.ring[0], g.port, k); ctx.beginPath(); ctx.arc(0, 0, r, 0, 7); ctx.fill();
    ctx.fillStyle = L.mix(L.shade(g.base, -0.3), g.port, L.E.in(k)); ctx.beginPath(); ctx.arc(0, 0, r * 0.84, 0, 7); ctx.fill();
    ctx.fillStyle = L.rgba("#ffffff", 0.10 * (1 - k)); ctx.beginPath(); ctx.ellipse(-r * 0.3, -r * 0.35, r * 0.35, r * 0.18, -0.6, 0, 7); ctx.fill();
    const ta = 1 - L.E.io(L.inv(p.morph[0], p.morph[0] + 0.5, t));
    if (ta > 0) { ctx.globalAlpha = ta; (p.lines || []).forEach((ln, i) => L.T.decode(ctx, ln.s, 0, (ln.dy || 0) / z0,
      { t, t0: ln.t0, px: (ln.px || 60) / z0, track: 0.35, col: "#FFFAF0", glow: g.port, line: i })); }
    ctx.restore();
  };
  D.gauge = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, s = L.pop(t, p.pop); if (s <= 0) return;
    ctx.save(); ctx.translate(val(p.x, t, 0), val(p.y, t, 0)); ctx.scale(s, s);
    P.gauge(ctx, { r: p.r || 150, col: g.calm, hot: g.trans, face: g.ring, rim: g.rim, v: val(p.v, t, 0),
      redact: val(p.redact, t, 0), red: val(p.red, t, 0), plate: L.shade(g.base, -0.5), floorA: p.floorA === undefined ? 0.22 : p.floorA });
    ctx.restore();
  };
  D.pier = (ctx, t, l, S) => { const g = S.genome; ctx.save(); ctx.translate(l.p.x, l.p.y);
    const lamp = P.pier(ctx, { w: l.p.w, col: g.pier }); G.glow(ctx, lamp[0], lamp[1], 70, g.lampC, 0.9, true, 0.18); ctx.restore(); };
  D.water = (ctx, t, l, S) => { const g = S.genome; P.water(ctx, { y: l.p.y, t, speed: l.p.speed, c: g.sea, dash: g.calm, n: l.p.n, cx: l.p.cx || 0 }); };
  D.actor = (ctx, t, l, S) => { const p = l.p, s = L.pop(t, p.pop === undefined ? -1 : p.pop); if (s <= 0) return;
    ctx.save(); ctx.translate(val(p.x, t, 0), val(p.y, t, 0)); ctx.scale(s, s); A.actor(ctx, Object.assign({}, p, { t })); ctx.restore(); };
  D.system = (ctx, t, l) => { const p = l.p; ctx.save(); ctx.translate(val(p.x, t, 0), val(p.y, t, 0));
    A.system(ctx, Object.assign({}, p, { t, open: val(p.open, t, 0), beamA: val(p.beamA, t, 0) })); ctx.restore(); };
  // D52 VERDICT SET: one disk under one overhead light, the subject centred; static — no pops after the onset
  D.verdict = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, cx = p.x || 960, cy = p.y || 700;
    G.beam(ctx, cx, -200, cx, cy - 60, 900, g.lampC, 0.22, 0);
    ctx.fillStyle = G.grad(ctx, 0, cy - 40, 0, cy + 80, L.shade(g.sea[0], 0.12), g.sea[1]);
    ctx.beginPath(); ctx.ellipse(cx, cy + 10, 760, 120, 0, 0, 7); ctx.fill();
    G.pool(ctx, cx, cy + 6, 620, g.calm, 0.55);
  };
  D.ghost = (ctx, t, l, S) => { const p = l.p, g = S.genome, a = L.life(t, l, 0.35, 0.2) * (p.a || 0.5);
    if (a <= 0) return; ctx.save(); ctx.globalAlpha = a; ctx.translate(val(p.x, t, 0), val(p.y, t, 0));
    P.liner(ctx, { w: p.w || 300, t, seed: p.seed || 3, hull: [g.ghost, L.shade(g.ghost, -0.4)], deck: [L.shade(g.ghost, 0.3), g.ghost],
      funnel: g.ghost, band: g.ghost, port: L.shade(g.ghost, 0.4), rim: null }); ctx.restore(); };
  // COUNT BY DENSITY (D03): icons pop 0 -> 1 in 2 f (no overshoot) at seeded positions, accelerating ~10 -> 60 -> 90
  // in 3 s from l.t0; p.doubles = [t...] each count word doubles the crowd (capped at p.n)
  D.crowd = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, n = p.n || 90, R = L.rng(p.seed || 9), box = p.box || [160, 220, 1600, 640];
    let shown = Math.floor(n * Math.pow(L.clamp((t - l.t0) / (p.dur || 3)), 1.6));
    for (const d of p.doubles || []) if (t >= d) shown = Math.min(n, Math.max(shown, 2 * shown));
    for (let i = 0; i < n; i++) {
      const x = box[0] + R() * box[2], y = box[1] + R() * box[3], born = l.t0 + (p.dur || 3) * Math.pow(i / n, 1 / 1.6);
      if (i >= shown) continue; const k = L.clamp((t - born) / (2 / 30)); if (k <= 0) continue;
      ctx.save(); ctx.translate(x, y); ctx.scale(k, k);
      L.A.actor(ctx, { s: p.s || 44, shape: (g.species || {}).shape || "pill", c: i % 7 === 0 ? [g.sys, L.shade(g.sys, -0.4)] : [g.calm, L.shade(g.calm, -0.45)],
        seed: i + 1, t, steam: "none", rim: null });
      ctx.restore();
    }
  };
})();
