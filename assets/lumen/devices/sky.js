/* LUMEN devices/sky.js — a per-title prop set [T+] for space / signal / timekeeping explainers (sample s3_lumen,
 * engine v6, 2026-10-14). Same laws as objects.js: flat shapes, no outlines, light from glows, the two-colour offset
 * rim on hero objects, seeded idle life. Loaded only when lumen_render.RUNTIME lists "devices/sky.js".
 * Devices: stars, planet, wells, satellite, clock, pulse, phone, ring. Keys = [{t, v, e}] (scene seconds). */
(function () {
  const L = window.LUMEN, G = L.G, D = L.dev;
  const val = (x, t, d) => (Array.isArray(x) ? L.track(x, t, d) : x === undefined ? d : x);
  // sizes: a value < 8 is read as a SCALE of the default size (directors write s: 1.0 / 0.45), else px
  const size = (v, d) => (v === undefined ? d : v < 8 ? v * d : v);
  // two closed sub-paths with exact 2*PI ends: arc(…, 0, 7) overshoots and the joining line drew a wedge sliver
  const TAU = 2 * Math.PI;
  const annulus = (ctx, x, y, r0, r1) => { ctx.beginPath(); ctx.moveTo(x + r1, y); ctx.arc(x, y, r1, 0, TAU); ctx.closePath();
    ctx.moveTo(x + r0, y); ctx.arc(x, y, r0, TAU, 0, true); ctx.closePath(); };
  // STARS: seeded pixel stars, each twinkles on its own clock (ambient life L5); put it in world space with par 0.25
  D.stars = (ctx, t, l, S) => {
    const p = l.p, R = L.rng(p.seed || 3), n = p.n || 90, A = p.a === undefined ? 1 : p.a;
    for (let i = 0; i < n; i++) {
      const x = R() * 2600 - 340, y = R() * 1500 - 210, s = R(), sp = 0.6 + R() * 1.8, ph = R() * 6.3;
      const a = A * (0.18 + 0.62 * s) * (0.55 + 0.45 * Math.sin(t * sp + ph));
      if (a <= 0.02) continue;
      const z = 2 + 3 * s; ctx.fillStyle = L.rgba(i % 9 === 0 ? (S.genome.port || "#FFE08A") : "#DDE7FF", a);
      ctx.fillRect(x - z / 2, y - z / 2, z, z);
      if (s > 0.93) G.glow(ctx, x, y, 22, S.genome.calm, a * 0.6, true);
    }
  };
  // PLANET LIMB: a huge disc (centre usually below the frame), flat ocean + land masses that drift with p.rot,
  // a night-side shade, one lit crescent on the light side (no stroke) and an atmosphere glow
  D.planet = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, x = val(p.x, t, 960), y = val(p.y, t, 2000), r = val(p.r, t, 1500);
    const rot = val(p.rot, t, 0) + t * 0.006 * (p.spin === undefined ? 1 : p.spin), m = g.map || {};   // spin = x the default drift
    G.glow(ctx, x, y, r * 1.16, g.calm, 0.32, true);
    ctx.save(); ctx.beginPath(); ctx.arc(x, y, r, 0, 7);
    ctx.fillStyle = G.grad(ctx, x - r, y - r, x + r * 0.4, y + r * 0.4, (g.sea || [])[0] || "#0F2A4A", (g.sea || [])[1] || "#060E1C");
    ctx.fill(); ctx.clip();
    const R = L.rng(p.seed || 5), span = 2.6 * r;
    for (let i = 0; i < 9; i++) {
      const bx = x - 1.3 * r + ((((R() + rot) * span) % span) + span) % span, by = y - r * (0.62 + R() * 0.38);
      const w = r * (0.10 + R() * 0.16), h = w * (0.35 + R() * 0.3), k = R() * 0.6 - 0.3;
      ctx.fillStyle = i % 3 ? (m.ours || "#1F3A66") : L.shade(m.ours || "#1F3A66", 0.12);
      ctx.beginPath(); ctx.ellipse(bx, by, w, h, k, 0, 7); ctx.ellipse(bx + w * 0.55, by + h * 0.5, w * 0.55, h * 0.8, k, 0, 7); ctx.fill();
    }
    const sh = ctx.createRadialGradient(x - r * 0.5, y - r * 0.75, r * 0.1, x - r * 0.3, y - r * 0.45, r * 1.45);
    sh.addColorStop(0, "rgba(0,0,0,0)"); sh.addColorStop(1, L.rgba(L.shade(g.base, -0.5), 0.8));
    ctx.fillStyle = sh; ctx.fillRect(x - r, y - r, 2 * r, 2 * r); ctx.restore();
    ctx.save(); ctx.globalCompositeOperation = "lighter"; ctx.fillStyle = L.rgba(g.calm, 0.5);
    ctx.beginPath(); ctx.moveTo(x + r + 7, y); ctx.arc(x, y, r + 7, 0, TAU); ctx.closePath();
    ctx.moveTo(x + 4 + r, y + 10); ctx.arc(x + 4, y + 10, r, TAU, 0, true); ctx.closePath(); ctx.fill("evenodd"); ctx.restore();
  };
  // GRAVITY WELLS: field bands around a body, thick and bright near it, thin and faint with height ("weaker up
  // there"); p.k (keys 0..1) reveals them band by band from the surface out; a light pulse runs outward
  D.wells = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, n = p.n || 6, step = p.step || 130, r0 = p.r0 || 1500, k = val(p.k, t, 1);
    const x = val(p.x, t, 960), y = val(p.y, t, 2000), col = p.col || g.calm;
    ctx.save(); ctx.globalCompositeOperation = "lighter";
    for (let i = 0; i < n; i++) {
      const on = L.clamp((k * n - i) / 0.8); if (on <= 0) continue;
      const f = 1 - i / n, rin = r0 + 40 + i * step, w = 4 + 22 * f * f;
      const run = 0.5 + 0.5 * Math.sin(t * 2.2 - i * 0.9);
      ctx.fillStyle = L.rgba(col, on * (0.07 + 0.30 * f * f) * (0.75 + 0.25 * run)); annulus(ctx, x, y, rin, rin + w); ctx.fill("evenodd");
    }
    ctx.restore();
  };
  // SATELLITE (hero object): gold-foil box with the offset rim, two solar wings that unfold (p.wing keys 0..1),
  // a glowing core window that IS a tiny clock (its hand turns p.spin times per second), a dish to the planet,
  // a blinking nav light; p.ang (deg) tilts it; p.core recolours the core (story state)
  D.satellite = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, s = size(p.s, 200), pk = L.pop(t, p.pop === undefined ? -1 : p.pop); if (pk <= 0) return;
    const x = val(p.x, t, 960), y = val(p.y, t, 540) + Math.sin(t * 0.9 + (p.seed || 0)) * (p.bob === undefined ? 6 : p.bob);
    const wing = val(p.wing, t, 1), core = typeof p.core === "string" ? p.core : g.port, deck = g.deck || ["#F6D58A", "#C9973F"];
    ctx.save(); ctx.translate(x, y); ctx.rotate(val(p.ang, t, 0) * Math.PI / 180); ctx.scale(pk, pk);
    G.glow(ctx, 0, 0, s * 1.9, g.calm, 0.16, true);
    const bw = s * 0.72, bh = s * 0.86, h = s * 0.46;
    for (const side of [-1, 1]) {
      ctx.fillStyle = L.shade((g.ring || ["#C8D4E8", "#4A5670"])[1], -0.1);
      ctx.fillRect(side > 0 ? bw / 2 : -bw / 2 - s * 0.16, -s * 0.035, s * 0.16, s * 0.07);
      const len = s * 1.3 * wing; if (len < 6) continue;
      const x0 = side > 0 ? bw / 2 + s * 0.16 : -bw / 2 - s * 0.16 - len;
      ctx.fillStyle = G.grad(ctx, x0, -h / 2, x0 + len, h / 2, L.mix(g.calm, g.base, 0.35), L.mix(g.calm, g.base, 0.72));
      ctx.fillRect(x0, -h / 2, len, h);
      ctx.fillStyle = L.rgba(g.base, 0.6); const n = Math.max(1, Math.round(5 * wing));
      for (let i = 1; i < n; i++) ctx.fillRect(x0 + (len * i) / n - 2, -h / 2, 4, h);
      ctx.fillRect(x0, -2, len, 4);
      ctx.fillStyle = L.rgba("#FFFFFF", 0.12); ctx.fillRect(x0, -h / 2, len, h * 0.16);
    }
    const body = (c) => c.rect(-bw / 2, -bh / 2, bw, bh);
    if (g.rim) G.rim(ctx, body, bw, g.rim[0], g.rim[1], 0.06);
    ctx.fillStyle = G.grad(ctx, -bw / 2, -bh / 2, bw / 2, bh / 2, deck[0], deck[1]); ctx.beginPath(); body(ctx); ctx.fill();
    const R = L.rng(p.seed || 4); ctx.fillStyle = L.rgba(L.shade(deck[1], -0.35), 0.28);
    for (let i = 0; i < 4; i++) { const a = -bw / 2 + R() * bw, b = -bh / 2 + R() * bh;
      ctx.beginPath(); ctx.moveTo(a, -bh / 2); ctx.lineTo(Math.min(bw / 2, a + bw * 0.3), b); ctx.lineTo(a, b + bh * 0.2); ctx.closePath(); ctx.fill(); }
    const cy = -bh * 0.06, cr = s * 0.2;
    ctx.fillStyle = L.shade(g.base, -0.4); ctx.beginPath(); ctx.arc(0, cy, cr * 1.16, 0, 7); ctx.fill();
    G.glow(ctx, 0, cy, cr * 2.8, core, 0.55 + 0.08 * Math.sin(t * 3.1), true, 0.3);
    ctx.fillStyle = L.mix(core, "#FFFFFF", 0.55); ctx.beginPath(); ctx.arc(0, cy, cr * 0.82, 0, 7); ctx.fill();
    const ha = -Math.PI / 2 + t * (p.spin === undefined ? 1 : p.spin) * 2 * Math.PI;
    ctx.save(); ctx.translate(0, cy); ctx.rotate(ha); ctx.fillStyle = L.shade(g.base, -0.2); ctx.fillRect(-3, -cr * 0.72, 6, cr * 0.82); ctx.restore();
    ctx.fillStyle = (g.ring || ["#C8D4E8"])[0]; ctx.fillRect(-s * 0.03, bh / 2, s * 0.06, s * 0.12);
    ctx.beginPath(); ctx.ellipse(0, bh / 2 + s * 0.14, s * 0.24, s * 0.07, 0, 0, 7); ctx.fill();
    if (Math.floor(t * 1.25 + (p.seed || 0)) % 2 === 0) G.glow(ctx, bw / 2 - s * 0.07, -bh / 2 + s * 0.07, s * 0.12, g.alarm || "#FF4D3D", 0.95, true, 0.35);
    ctx.restore();
  };
  // CLOCK (core glyph): face + 12 ticks; the GROUND second hand ticks once a second (ghost colour), the bright
  // hand runs p.drift (keys, turns) AHEAD of it and the wedge between them fills with the transgression colour —
  // the gain made visible; drift back to 0 = the fix (the wedge closes). p.red (keys 0..1) heats the rim colour.
  D.clock = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, sc = L.pop(t, p.pop === undefined ? -1 : p.pop); if (sc <= 0) return;
    const r = size(p.r, 160), drift = val(p.drift, t, 0), col = L.mix(g.sys, g.trans, val(p.red, t, 0));
    const ring = g.ring || ["#C8D4E8", "#4A5670"];
    ctx.save(); ctx.translate(val(p.x, t, 960), val(p.y, t, 540)); ctx.scale(sc, sc);
    if (p.floor !== false) G.floor(ctx, 0, r * 1.38, r * 1.7, col, 0.28);
    G.glow(ctx, 0, 0, r * 1.9, col, 0.22, true);
    if (g.rim) G.rim(ctx, (c) => c.arc(0, 0, r, 0, 7), 2 * r, g.rim[0], g.rim[1], 0.05);
    ctx.fillStyle = G.grad(ctx, -r, -r, r, r, ring[0], ring[1]); ctx.beginPath(); ctx.arc(0, 0, r, 0, 7); ctx.fill();
    ctx.fillStyle = L.shade(g.base, -0.35); ctx.beginPath(); ctx.arc(0, 0, r * 0.86, 0, 7); ctx.fill();
    for (let i = 0; i < 12; i++) { const a = (i / 12) * 2 * Math.PI, big = i % 3 === 0;
      ctx.save(); ctx.rotate(a); ctx.fillStyle = big ? col : L.rgba(col, 0.55); ctx.fillRect(-(big ? 5 : 3), -r * 0.8, big ? 10 : 6, r * (big ? 0.17 : 0.1)); ctx.restore(); }
    const tk = Math.floor(t) + L.E.out(L.clamp((t % 1) / 0.12)), a0 = -Math.PI / 2 + (tk * 2 * Math.PI) / 60 + (p.at || 0) * 2 * Math.PI;
    const a1 = a0 + drift * 2 * Math.PI;
    const hand = (a, len, c, w) => { ctx.save(); ctx.rotate(a); ctx.fillStyle = c; ctx.beginPath(); ctx.moveTo(-r * 0.14, -w);
      ctx.lineTo(len, -w * 0.4); ctx.lineTo(len, w * 0.4); ctx.lineTo(-r * 0.14, w); ctx.fill(); ctx.restore(); };
    hand(-Math.PI / 2 + 0.5, r * 0.42, L.rgba("#FFFAF0", 0.5), 6); hand(-Math.PI / 2 - 1.05, r * 0.58, L.rgba("#FFFAF0", 0.5), 5);
    if (drift > 0.003) { ctx.fillStyle = L.rgba(g.trans, 0.5); ctx.beginPath(); ctx.moveTo(0, 0); ctx.arc(0, 0, r * 0.78, a0, a1); ctx.closePath(); ctx.fill(); }
    if (p.ghost !== false) hand(a0, r * 0.74, g.ghost || "#6F7C99", 5);
    hand(a1, r * 0.78, "#FFFAF0", 5);
    G.glow(ctx, 0, 0, 30, col, 0.95, true, 0.3);
    ctx.restore();
  };
  // PULSE: radio wave packets travelling from p.a to p.b (world px): one packet every 1/p.rate s from the layer's
  // t0, each crossing in p.travel s as three nested arcs facing forward + a faint guide; p.col (default calm)
  D.pulse = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, a = p.a, b = p.b, col = p.col || g.calm, rate = p.rate || 1.4, tr = p.travel || 1.1;
    const al = L.life(t, l, 0.25, 0.3) * (p.al === undefined ? 1 : p.al); if (al <= 0) return;
    const ang = Math.atan2(b[1] - a[1], b[0] - a[0]), len = Math.hypot(b[0] - a[0], b[1] - a[1]), t0 = l.t0 || 0;
    ctx.save(); ctx.translate(a[0], a[1]); ctx.rotate(ang); ctx.globalCompositeOperation = "lighter";
    ctx.fillStyle = L.rgba(col, 0.14 * al); ctx.fillRect(0, -2, len, 4);
    for (let k = 0; k < 400; k++) {
      const te = t0 + k / rate; if (te > t) break; const u = (t - te) / tr; if (u > 1) continue;
      const x = u * len, fade = al * Math.sin(Math.PI * Math.min(1, u * 1.15));
      for (let j = 0; j < 3; j++) { const rr = 26 + j * 22; ctx.strokeStyle = L.rgba(col, fade * (0.95 - j * 0.25)); ctx.lineWidth = 7 - j * 1.5;
        ctx.beginPath(); ctx.arc(x - rr, 0, rr, -0.55, 0.55); ctx.stroke(); }
      G.glow(ctx, x, 0, 34, col, fade * 0.8, true, 0.3);
    }
    ctx.restore();
  };
  // PHONE (the receiver): dark slab with square-ish corners (a machine), a lit map screen, a pin at its centre;
  // pops on p.pop; p.drift (keys, px) slides the screen's pin away from the true spot (left behind as a ghost dot)
  D.phone = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, sc = L.pop(t, p.pop === undefined ? -1 : p.pop); if (sc <= 0) return;
    const w = size(p.s, 170), h = w * 1.95, dr = val(p.drift, t, 0);
    ctx.save(); ctx.translate(val(p.x, t, 960), val(p.y, t, 540) + Math.sin(t * 1.1) * 4); ctx.scale(sc, sc);
    G.floor(ctx, 0, h * 0.62, w * 2.2, g.calm, 0.3);
    const slab = (c) => G.rr(c, -w / 2, -h / 2, w, h, w * 0.12);
    if (g.rim) G.rim(ctx, slab, w, g.rim[0], g.rim[1], 0.06);
    ctx.fillStyle = G.grad(ctx, -w / 2, -h / 2, w / 2, h / 2, L.shade(g.base, 0.16), L.shade(g.base, 0.04)); ctx.beginPath(); slab(ctx); ctx.fill();
    const sw = w * 0.84, sh = h * 0.82;
    ctx.save(); ctx.beginPath(); G.rr(ctx, -sw / 2, -sh / 2, sw, sh, w * 0.06); ctx.clip();
    ctx.fillStyle = G.grad(ctx, 0, -sh / 2, 0, sh / 2, L.mix(g.calm, g.base, 0.62), L.mix(g.calm, g.base, 0.84)); ctx.fillRect(-sw / 2, -sh / 2, sw, sh);
    ctx.fillStyle = L.rgba(g.calm, 0.22);
    for (let i = -3; i <= 3; i++) { ctx.fillRect(-sw / 2, i * sh / 7 - 1.5, sw, 3); ctx.fillRect(i * sw / 4 - 1.5, -sh / 2, 3, sh); }
    if (dr > 1) { ctx.fillStyle = L.rgba("#FFFFFF", 0.5); ctx.beginPath(); ctx.arc(0, 0, 7, 0, 7); ctx.fill(); }
    const dd = Math.min(dr, sw * 0.36);                     // the pin stays on the screen however far it drifts
    G.glow(ctx, dd, -dd * 0.35, 40, dr > 1 ? g.trans : g.sys, 0.9, true, 0.4);
    ctx.restore(); ctx.restore();
  };
  // RING: an error radius — translucent disc + a hard bright band (no stroke outline), grows with p.r (keys)
  D.ring = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, r = val(p.r, t, 0), col = p.col || g.trans, a = L.life(t, l, 0.2, 0.2) * (p.a === undefined ? 1 : p.a);
    if (r <= 1 || a <= 0) return; const x = val(p.x, t, 960), y = val(p.y, t, 540);
    ctx.fillStyle = L.rgba(col, 0.14 * a); ctx.beginPath(); ctx.arc(x, y, r, 0, 7); ctx.fill();
    ctx.fillStyle = L.rgba(col, 0.85 * a); annulus(ctx, x, y, Math.max(0, r - 5), r); ctx.fill("evenodd");
  };
})();
