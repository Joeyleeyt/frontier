/* LUMEN draw.js — the lighting kit (L2-L5, §3.1): cached glow sprites, lamp pool, floor ellipse, shadow streak,
 * D-RIM (two offset silhouettes behind the fill, no blur), tone planes, beams, particles, register textures. */
(function () {
  const L = window.LUMEN, G = (L.G = {});
  const cache = new Map();
  // radial sprite: white core -> colour ring -> transparent halo (one canvas per colour, drawn once)
  G.sprite = (col, core = 0) => {
    const key = col + "|" + core;
    if (cache.has(key)) return cache.get(key);
    const c = document.createElement("canvas"); c.width = c.height = 256;
    const x = c.getContext("2d"), g = x.createRadialGradient(128, 128, 0, 128, 128, 128);
    if (core) { g.addColorStop(0, "rgba(255,255,255,1)"); g.addColorStop(core, L.rgba(col, 0.95)); }
    else g.addColorStop(0, L.rgba(col, 1));
    g.addColorStop(Math.max(core, 0.0) + (1 - core) * 0.35, L.rgba(col, 0.45));
    g.addColorStop(0.7, L.rgba(col, 0.12)); g.addColorStop(1, L.rgba(col, 0));
    x.fillStyle = g; x.fillRect(0, 0, 256, 256); cache.set(key, c); return c;
  };
  G.glow = (ctx, x, y, r, col, a = 1, add = true, core = 0) => {
    if (a <= 0 || r <= 0) return;
    ctx.save(); ctx.globalAlpha = L.clamp(a); if (add) ctx.globalCompositeOperation = "lighter";
    ctx.drawImage(G.sprite(col, core), x - r, y - r, 2 * r, 2 * r); ctx.restore();
  };
  // ellipse glow (floor ellipse / lamp pool): the sprite squashed
  G.oval = (ctx, x, y, rx, ry, col, a = 0.6, add = false) => {
    if (a <= 0) return;
    ctx.save(); ctx.globalAlpha = L.clamp(a); if (add) ctx.globalCompositeOperation = "lighter";
    ctx.drawImage(G.sprite(col), x - rx, y - ry, 2 * rx, 2 * ry); ctx.restore();
  };
  G.floor = (ctx, x, y, w, col, a = 0.6) => G.oval(ctx, x, y, w * 0.62, w * 0.13, col, a, true);
  G.pool = (ctx, x, y, r, col, a = 1) => { G.oval(ctx, x, y, r, r * 0.62, col, a * 0.85); G.oval(ctx, x, y, r * 0.5, r * 0.3, col, a * 0.5, true); };
  // shadow streak: the silhouette stretched along the light vector, 25 % alpha (no blur: a soft gradient instead)
  G.streak = (ctx, x, y, w, len, ang, a = 0.25) => {
    ctx.save(); ctx.translate(x, y); ctx.rotate(ang);
    const g = ctx.createLinearGradient(0, 0, len, 0); g.addColorStop(0, `rgba(0,0,0,${a})`); g.addColorStop(1, "rgba(0,0,0,0)");
    ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(0, -w / 2); ctx.lineTo(len, -w * 0.8); ctx.lineTo(len, w * 0.8); ctx.lineTo(0, w / 2);
    ctx.closePath(); ctx.fill(); ctx.restore();
  };
  // D-RIM: path(ctx) draws the silhouette at the origin; copy A toward the key light (warm), copy B away (cool)
  G.rim = (ctx, path, w, key, cool, k = 0.045, dir = [-0.9, -1]) => {
    const o = w * k;
    ctx.save(); ctx.translate(dir[0] * o, dir[1] * o); ctx.fillStyle = key; ctx.beginPath(); path(ctx); ctx.fill(); ctx.restore();
    ctx.save(); ctx.translate(-dir[0] * o * 0.85, -dir[1] * o * 0.7); ctx.fillStyle = cool; ctx.beginPath(); path(ctx); ctx.fill(); ctx.restore();
  };
  // 2-stop gradient fill (top-left light -> bottom-right dark, <= 25 % luminance apart)
  G.grad = (ctx, x0, y0, x1, y1, a, b) => { const g = ctx.createLinearGradient(x0, y0, x1, y1); g.addColorStop(0, a); g.addColorStop(1, b); return g; };
  G.rr = (ctx, x, y, w, h, r) => { r = Math.min(r, w / 2, h / 2); ctx.moveTo(x + r, y); ctx.arcTo(x + w, y, x + w, y + h, r);
    ctx.arcTo(x + w, y + h, x, y + h, r); ctx.arcTo(x, y + h, x, y, r); ctx.arcTo(x, y, x + w, y, r); ctx.closePath(); };
  // beam cone: additive triangle 35-70 % alpha + lighter speed streaks running along
  G.beam = (ctx, x0, y0, x1, y1, w, col, a, t) => {
    if (a <= 0) return;
    const ang = Math.atan2(y1 - y0, x1 - x0), len = Math.hypot(x1 - x0, y1 - y0);
    ctx.save(); ctx.translate(x0, y0); ctx.rotate(ang); ctx.globalCompositeOperation = "lighter";
    const g = ctx.createLinearGradient(0, 0, len, 0); g.addColorStop(0, L.rgba(col, 0.7 * a)); g.addColorStop(1, L.rgba(col, 0.35 * a));
    ctx.fillStyle = g; ctx.beginPath(); ctx.moveTo(0, -w * 0.08); ctx.lineTo(len, -w / 2); ctx.lineTo(len, w / 2); ctx.lineTo(0, w * 0.08); ctx.fill();
    ctx.fillStyle = L.rgba("#ffffff", 0.35 * a);
    for (let i = 0; i < 7; i++) { const u = ((t * 1.6 + i / 7) % 1), yy = (i / 6 - 0.5) * w * 0.7 * u; ctx.fillRect(u * len, yy - 1.5, 60 + 40 * u, 3); }
    ctx.restore();
  };
  // particles (seeded): kind steam (rect rising), rain (falling outlined rects), ember (dots rising), dash (glitch)
  G.particles = (ctx, kind, box, n, cols, t, seed, a = 1) => {
    const R = L.rng(seed); ctx.save(); ctx.globalAlpha = a;
    for (let i = 0; i < n; i++) {
      const x0 = box[0] + R() * box[2], y0 = box[1] + R() * box[3], sp = 20 + R() * 25, s = 6 + R() * 14, ph = R();
      const col = cols[i % cols.length];
      if (kind === "steam" || kind === "ember") {
        const life = ((t * sp) / box[3] + ph) % 1, y = box[1] + box[3] * (1 - life), x = x0 + Math.sin(t * 1.3 + i) * 8;
        ctx.globalAlpha = a * Math.sin(Math.PI * life);
        ctx.fillStyle = col;
        if (kind === "steam") ctx.fillRect(x, y, s * (1 - life * 0.5), s * (1 - life * 0.5));
        else { ctx.beginPath(); ctx.arc(x, y, 3 + s * 0.15, 0, 7); ctx.fill(); }
      } else if (kind === "rain") {
        const y = box[1] + ((y0 - box[1] + t * sp * 3) % box[3]);
        ctx.globalAlpha = a * 0.6; ctx.strokeStyle = col; ctx.lineWidth = 2; ctx.strokeRect(x0, y, s * 0.6, s * 1.2);
      } else if (kind === "dash") {
        if (Math.floor(t * 12 + ph * 12) % 3) continue;
        ctx.globalAlpha = a; ctx.fillStyle = col; ctx.fillRect(x0, y0, 40 + R() * 260, 2 + R() * 4);
      }
    }
    ctx.restore();
  };
  // textures for full-frame register walls ONLY (never on objects): drawn once per colour pair
  G.texture = (kind, a, b) => {
    const key = "tx|" + kind + a + b; if (cache.has(key)) return cache.get(key);
    const c = document.createElement("canvas"); c.width = 1920; c.height = 1080; const x = c.getContext("2d");
    x.fillStyle = a; x.fillRect(0, 0, 1920, 1080); x.strokeStyle = b; x.fillStyle = b;
    if (kind === "hatch") { x.lineWidth = 3; for (let i = -1080; i < 1920; i += 14) { x.beginPath(); x.moveTo(i, 0); x.lineTo(i + 1080, 1080); x.stroke(); } }
    else if (kind === "dots") { for (let yy = 12; yy < 1080; yy += 24) for (let xx = 12; xx < 1920; xx += 24) { x.beginPath(); x.arc(xx, yy, 2.2, 0, 7); x.fill(); } }
    else if (kind === "rivets") { x.lineWidth = 2; for (let yy = 0; yy < 1080; yy += 135) { x.beginPath(); x.moveTo(0, yy); x.lineTo(1920, yy); x.stroke();
      for (let xx = 20; xx < 1920; xx += 40) { x.beginPath(); x.arc(xx, yy + 14, 3, 0, 7); x.fill(); } } }
    else { for (let yy = 0; yy < 1080; yy += 6) x.fillRect(0, yy, 1920, 2); }
    cache.set(key, c); return c;
  };
  // vignette: corners fall to near-black (L2)
  G.vignette = (ctx, a = 0.85, base = "#000000") => {
    const key = "vig|" + base; let c = cache.get(key);
    if (!c) { c = document.createElement("canvas"); c.width = 1920; c.height = 1080; const x = c.getContext("2d");
      const g = x.createRadialGradient(960, 560, 380, 960, 560, 1150); g.addColorStop(0, L.rgba(base, 0)); g.addColorStop(1, L.rgba(base, 1));
      x.fillStyle = g; x.fillRect(0, 0, 1920, 1080); cache.set(key, c); }
    ctx.save(); ctx.globalAlpha = a; ctx.drawImage(c, 0, 0); ctx.restore();
  };
})();
