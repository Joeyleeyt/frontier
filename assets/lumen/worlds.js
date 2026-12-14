/* LUMEN worlds.js — grounds a director chooses from (§3.4) + the frame loop. A hard cut = a world change; inside a
 * world objects arrive/morph (L7). Layers: {d, t0, t1, z, space: world|screen, par, p}. */
(function () {
  const L = window.LUMEN, G = L.G, D = L.dev;
  // VOID + LAMP: base already filled by the frame; one radial pool (world space) + soft floor haze
  D.lamp = (ctx, t, l) => { const p = l.p, a = L.life(t, l, p.in || 0.01, p.out || 0.01) * (p.a === undefined ? 1 : p.a);
    G.pool(ctx, p.x, p.y, p.r, p.col, a * (1 + 0.04 * Math.sin(t * 1.7))); };
  // REGISTER WALL: full-frame texture in the register colour + black vignette corners (screen space)
  D.wall = (ctx, t, l) => { ctx.drawImage(G.texture(l.p.kind || "hatch", l.p.a, l.p.b), 0, 0); G.vignette(ctx, 0.9); };
  // FLAT GEO MAP (D47): two-tone, sea = base, neutral land = dark base-hue grey, classes recoloured by story;
  // NO coastline stroke, no relief, no texture. p.shapes = [{cls, rings:[[x,y,x,y...]]}] already projected (Python)
  D.map = (ctx, t, l) => {
    const p = l.p, cols = p.cols || {};
    for (const sh of p.shapes) {
      ctx.fillStyle = cols[sh.cls] || cols.land || "#13252A"; ctx.beginPath();
      for (const r of sh.rings) { ctx.moveTo(r[0], r[1]); for (let i = 2; i < r.length; i += 2) ctx.lineTo(r[i], r[i + 1]); ctx.closePath(); }
      ctx.fill("evenodd");
    }
  };
  // ISO GROUND (A6): tiles at +-35 deg, pale cables, white node dots; sway +-6 px
  D.iso = (ctx, t, l) => {
    const p = l.p, n = p.n || 7, s = p.tile || 150, c = Math.cos(35 * Math.PI / 180), sn = Math.sin(35 * Math.PI / 180);
    const at = (i, j) => [p.x + (i - j) * s * c, p.y + (i + j) * s * sn];
    for (let i = 0; i < n; i++) for (let j = 0; j < n; j++) { const [x, y] = at(i, j), d = L.rng(i * 31 + j)() * 30;
      ctx.fillStyle = p.side || "#0E4A5C"; ctx.beginPath(); ctx.moveTo(x, y + s * sn); ctx.lineTo(x + s * c, y + 2 * s * sn);
      ctx.lineTo(x + s * c, y + 2 * s * sn + 22 + d); ctx.lineTo(x, y + s * sn + 22 + d); ctx.fill();
      ctx.fillStyle = p.top || "#1D7A8C"; ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + s * c, y + s * sn);
      ctx.lineTo(x, y + 2 * s * sn); ctx.lineTo(x - s * c, y + s * sn); ctx.closePath(); ctx.fill(); }
  };
  // FRAME LOOP
  L.boot = async (SC) => {
    L.S = SC; const cv = document.createElement("canvas"); cv.width = 1920; cv.height = 1080; document.body.appendChild(cv);
    L.ctx = cv.getContext("2d", { alpha: false });
    const faces = ['600 40px "Kode Mono"', '400 40px "Kode Mono"', '700 40px "Kode Mono"', '800 40px "Montserrat"', '400 40px "Montserrat"'];
    await Promise.all(faces.map((f) => document.fonts.load(f, "Aa1ěšłżß"))); await document.fonts.ready;
    (SC.layers || []).forEach((l) => { if (!D[l.d]) throw new Error("LUMEN: unknown device " + l.d); });
  };
  L.frame = (t) => {
    const SC = L.S, ctx = L.ctx, g = SC.genome || {};
    ctx.setTransform(1, 0, 0, 1, 0, 0); ctx.globalAlpha = 1; ctx.globalCompositeOperation = "source-over";
    ctx.fillStyle = g.base || "#04141A"; ctx.fillRect(0, 0, 1920, 1080);
    const cam = L.camAt(SC.cam, t), ls = (SC.layers || []).slice().sort((a, b) => (a.z || 0) - (b.z || 0));
    for (const l of ls) {
      if ((l.t0 !== undefined && t < l.t0 - (l.pre || 0)) || (l.t1 !== undefined && t > l.t1 + (l.post || 0))) continue;
      ctx.save();
      if (l.space !== "screen") L.applyCam(ctx, cam, l.par === undefined ? 1 : l.par);
      if (l.at) ctx.translate(l.at[0], l.at[1]);
      D[l.d](ctx, t, l, SC, cam); ctx.restore();
    }
    if (SC.vignette !== false) G.vignette(ctx, SC.vignette || 0.8, g.base ? L.shade(g.base, -0.6) : "#000000");
    if (SC.fx) for (const f of SC.fx) if (D[f.d] && t >= f.t0 && t <= f.t1) D[f.d](ctx, t, f, SC);
  };
  window.renderFrame = (t) => L.frame(t);
  window.__shutter = (t) => { for (const s of (L.S && L.S.shutter) || []) if (t >= s[0] && t <= s[1]) return s[2]; return 1; };
})();
