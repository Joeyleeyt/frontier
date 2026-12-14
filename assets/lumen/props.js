/* LUMEN props.js — place objects (A4), the core glyph (A3) and set props, all flat vector: tone planes, no outlines,
 * hero rim (D-RIM), glow cores. Coordinates: origin at the object's anchor, size in world px. Designs are our own. */
(function () {
  const L = window.LUMEN, G = L.G, P = (L.P = {});
  // A4 LINER (side view, bow to the right). o: {w, hull:[c1,c2], deck:[c1,c2], funnel, band, port, rim:[key,cool], t, seed, ports:{i:r}}
  P.linerPaths = (u) => ({
    hull: (c) => { c.moveTo(-700 * u, -62 * u); c.lineTo(705 * u, -98 * u); c.lineTo(690 * u, -70 * u); c.quadraticCurveTo(650 * u, 10 * u, 600 * u, 34 * u);
      c.lineTo(-630 * u, 34 * u); c.quadraticCurveTo(-700 * u, 20 * u, -712 * u, -40 * u); c.closePath(); },
    tiers: [[-470, -150, 900, 92, 10], [-390, -205, 700, 60, 10], [150, -248, 150, 48, 8]],
    funnels: [[-150, -205], [90, -205]],
  });
  P.liner = (ctx, o) => {
    const u = (o.w || 1400) / 1400, t = o.t || 0, Pp = P.linerPaths(u);
    const sil = (c) => { Pp.hull(c); Pp.tiers.forEach(([x, y, w, h, r]) => G.rr(c, x * u, y * u, w * u, h * u + 8 * u, r * u));
      Pp.funnels.forEach(([x, y]) => P.funnelPath(c, x * u, y * u, u)); };
    if (o.rim) G.rim(ctx, sil, 1400 * u, o.rim[0], o.rim[1], 0.012, [-0.9, -1]);
    // superstructure: base fill + lit top stripe + darker side plane on the right end
    Pp.tiers.forEach(([x, y, w, h, r], i) => {
      ctx.fillStyle = G.grad(ctx, x * u, y * u, (x + w) * u, (y + h) * u, o.deck[0], o.deck[1]);
      ctx.beginPath(); G.rr(ctx, x * u, y * u, w * u, h * u + 8 * u, r * u); ctx.fill();
      ctx.fillStyle = L.rgba("#ffffff", 0.22); ctx.fillRect((x + 6) * u, (y + 4) * u, (w - 12) * u, 7 * u);
      ctx.fillStyle = L.shade(o.deck[1], -0.35);                        // window rows (bars, never readable detail)
      for (let k = 0; k < Math.floor((w - 40) / 26); k++) ctx.fillRect((x + 22 + k * 26) * u, (y + h * 0.45) * u, 14 * u, 12 * u);
    });
    Pp.funnels.forEach(([x, y]) => {
      ctx.fillStyle = G.grad(ctx, x * u, (y - 130) * u, (x + 90) * u, y * u, o.deck[0], o.deck[1]);
      ctx.beginPath(); P.funnelPath(ctx, x * u, y * u, u); ctx.fill();
      ctx.save(); ctx.beginPath(); P.funnelPath(ctx, x * u, y * u, u); ctx.clip();
      ctx.fillStyle = o.funnel; ctx.fillRect((x - 40) * u, (y - 150) * u, 200 * u, 52 * u);
      ctx.fillStyle = o.band; ctx.fillRect((x - 40) * u, (y - 104) * u, 200 * u, 12 * u); ctx.restore();
    });
    ctx.fillStyle = G.grad(ctx, -700 * u, -100 * u, 700 * u, 40 * u, o.hull[0], o.hull[1]);
    ctx.beginPath(); Pp.hull(ctx); ctx.fill();
    ctx.save(); ctx.beginPath(); Pp.hull(ctx); ctx.clip();                  // lower side plane + lit deck edge
    ctx.fillStyle = L.shade(o.hull[1], -0.3); ctx.fillRect(-720 * u, 6 * u, 1460 * u, 40 * u);
    ctx.fillStyle = L.rgba("#ffffff", 0.16); ctx.beginPath(); ctx.moveTo(-700 * u, -62 * u); ctx.lineTo(705 * u, -98 * u);
    ctx.lineTo(705 * u, -88 * u); ctx.lineTo(-700 * u, -53 * u); ctx.fill(); ctx.restore();
    const R = L.rng(o.seed || 7);                                           // portholes: glow cores
    for (let i = 0; i < 44; i++) { const x = (-600 + i * 28) * u, y = (-38 - i * 0.55) * u, rr = R(), lit = (o.ports && o.ports[i]) ? true : rr > 0.18;
      const r = ((o.ports && o.ports[i]) || 5) * u;
      ctx.fillStyle = lit ? o.port : L.shade(o.hull[1], -0.4); ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
      if (lit) G.glow(ctx, x, y, r * 4 + 6 * u, o.port, 0.5 + 0.15 * Math.sin(t * 2 + i), true); }
  };
  P.funnelPath = (c, x, y, u) => { c.moveTo(x, y); c.lineTo(x + 26 * u, y - 132 * u); c.lineTo(x + 112 * u, y - 132 * u);
    c.quadraticCurveTo(x + 118 * u, y - 60 * u, x + 98 * u, y); c.closePath(); };
  // A3 CORE GLYPH "gauge" with verbs: rise (needle to v 0..1), redact (plate slits shut 0..1), red (recolour 0..1)
  P.gauge = (ctx, o) => {
    const r = o.r || 150, col = L.mix(o.col, o.hot || "#D8452B", o.red || 0), a0 = Math.PI * 0.8, a1 = Math.PI * 2.2;
    G.floor(ctx, 0, r * 1.45, r * 1.6, col, o.floorA === undefined ? 0.5 : o.floorA);
    if (o.rim) G.rim(ctx, (c) => c.arc(0, 0, r, 0, 7), 2 * r, o.rim[0], o.rim[1], 0.05);
    ctx.fillStyle = G.grad(ctx, -r, -r, r, r, o.face[0], o.face[1]); ctx.beginPath(); ctx.arc(0, 0, r, 0, 7); ctx.fill();
    ctx.fillStyle = L.shade(o.face[1], -0.4); ctx.beginPath(); ctx.arc(0, 0, r * 0.84, 0, 7); ctx.fill();
    for (let i = 0; i <= 10; i++) { const a = a0 + (a1 - a0) * (i / 10), big = i % 5 === 0;
      ctx.strokeStyle = i >= 8 ? L.mix(col, "#D8452B", 0.7) : col; ctx.lineWidth = big ? 8 : 4; ctx.beginPath();
      ctx.moveTo(Math.cos(a) * r * (big ? 0.6 : 0.68), Math.sin(a) * r * (big ? 0.6 : 0.68));
      ctx.lineTo(Math.cos(a) * r * 0.78, Math.sin(a) * r * 0.78); ctx.stroke(); }
    const na = a0 + (a1 - a0) * L.clamp(o.v || 0);
    ctx.save(); ctx.rotate(na); ctx.fillStyle = "#FFFAF0"; ctx.beginPath(); ctx.moveTo(-r * 0.12, -6); ctx.lineTo(r * 0.7, -2);
    ctx.lineTo(r * 0.7, 2); ctx.lineTo(-r * 0.12, 6); ctx.fill(); ctx.restore();
    G.glow(ctx, 0, 0, 34, col, 0.9, true, 0.25);
    const k = L.clamp(o.redact || 0);                                         // the redaction plate: slit shut from the centre line
    if (k > 0) { ctx.save(); ctx.beginPath(); ctx.arc(0, 0, r * 0.86, 0, 7); ctx.clip();
      ctx.fillStyle = o.plate || "#050A0C"; ctx.fillRect(-r, -r * k, 2 * r, 2 * r * k);
      ctx.fillStyle = L.rgba(col, 0.9); ctx.fillRect(-r, -r * k - 3, 2 * r, 3); ctx.fillRect(-r, r * k, 2 * r, 3); ctx.restore(); }
  };
  // PIER with the scene's one light (a lamp post): returns the lamp position for the pool
  P.pier = (ctx, o) => {
    const w = o.w || 900, c = o.col;
    ctx.fillStyle = G.grad(ctx, 0, -40, 0, 60, c[0], c[1]); ctx.fillRect(-w, -40, w, 90);
    ctx.fillStyle = L.shade(c[1], -0.35); ctx.fillRect(-w, 30, w, 20);
    for (let i = 0; i < 6; i++) { ctx.fillStyle = L.shade(c[1], -0.2); ctx.fillRect(-w + 60 + i * 150, 50, 22, 110); }
    ctx.fillStyle = c[0]; ctx.fillRect(-150, -330, 14, 290); ctx.fillRect(-150, -330, 70, 12);
    return [-86, -312];
  };
  // WATER: dark plane under the horizon + pill wave dashes drifting (speed px/s)
  P.water = (ctx, o) => {
    ctx.fillStyle = G.grad(ctx, 0, o.y, 0, o.y + 700, o.c[0], o.c[1]); ctx.fillRect(o.x0 || -3000, o.y, (o.w || 8000), 2000);
    const R = L.rng(o.seed || 3); ctx.fillStyle = L.rgba(o.dash, 0.55);
    for (let i = 0; i < (o.n || 60); i++) { const yy = o.y + 30 + Math.pow(R(), 1.6) * 520, ww = 30 + R() * 110 * (1 + (yy - o.y) / 400);
      const xx = ((R() * 6000 - (o.t || 0) * (o.speed || 30) * (0.6 + (yy - o.y) / 500)) % 6000 + 6000) % 6000 - 3000 + (o.cx || 0);
      ctx.beginPath(); G.rr(ctx, xx, yy, ww, 6 + (yy - o.y) / 90, 6); ctx.fill(); }
  };
})();
