/* LUMEN devices/cards.js — full-frame text registers [T]: D53 chapter card, D31 post card (public quote), and the
 * D57 dim (last-line stop). Quotes are typed +0.2..0.4 s behind each spoken word (Python passes per-word times). */
(function () {
  const L = window.LUMEN, G = L.G, T = L.T, D = L.dev, F = 1 / 30;
  // D53 CHAPTER CARD: black top / code-carpet bottom (outlined rects falling, glow at bottom centre); kicker types
  // with the words, title types ~25 ch/s ahead of the voice with a cursor dot; card colour = chapter mood
  D.chapter = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, mood = p.mood || g.calm;
    ctx.fillStyle = L.shade(mood, -0.78); ctx.fillRect(0, 540, 1920, 540);
    const R = L.rng(5);
    for (let i = 0; i < 70; i++) { const x = R() * 1920, sp = 40 + R() * 70, h = 18 + R() * 40, y = 540 + ((R() * 540 + t * sp) % 560) - 20;
      ctx.strokeStyle = L.rgba(mood, 0.25 + 0.5 * ((y - 540) / 540)); ctx.lineWidth = 3; ctx.strokeRect(x, y, 26 + R() * 30, h); }
    G.oval(ctx, 960, 1080, 900, 260, mood, 0.5, true);
    const kick = T.typed(p.kicker || "", t, p.k0 || 0, 25), title = T.typed(p.title || "", t, p.t0 || 0, 25);
    const nl = (p.title || "").split("\n").length, top = 470 - (nl - 1) * 75;
    ctx.textAlign = "center"; T.font(ctx, T.KICK(54, 600), 0.4); ctx.fillStyle = mood; ctx.shadowColor = mood; ctx.shadowBlur = 8;
    ctx.fillText(kick, 960, top - 150); ctx.shadowBlur = 0;
    T.font(ctx, T.KICK(124, 600), 0.02); ctx.lineJoin = "round"; ctx.lineWidth = 12; ctx.strokeStyle = mood;
    const lines = title.split("\n"); lines.forEach((ln, i) => { const y = top + i * 150;
      ctx.strokeText(ln, 960, y); ctx.fillStyle = "#FFFAF0"; ctx.fillText(ln, 960, y); });
    if (title.length < (p.title || "").length || Math.floor(t * 2) % 2) { ctx.fillStyle = mood; ctx.beginPath(); ctx.arc(960 + ctx.measureText(lines[lines.length - 1]).width / 2 + 30, top + (lines.length - 1) * 150 - 30, 10, 0, 7); ctx.fill(); }
  };
  // D31 POST CARD: avatar diamond + black box with a notch, name tab, words typed behind the voice; source strip
  // top-left (cap 16 px, never read); bass thins under it (sound plan)
  D.post = (ctx, t, l, S) => {
    const p = l.p, g = S.genome, s = L.pop(t, l.t0); if (s <= 0) return;
    ctx.drawImage(G.texture("hatch", g.wall || L.shade(g.calm, -0.82), g.wall2 || L.shade(g.calm, -0.74)), 0, 0); G.vignette(ctx, 0.9);
    ctx.save(); ctx.translate(369, 537); ctx.scale(s, s); ctx.rotate(Math.PI / 4); ctx.fillStyle = p.avatar || g.sys;
    ctx.fillRect(-96, -96, 192, 192); ctx.restore();
    ctx.save(); ctx.translate(673, 355); ctx.fillStyle = "#050607"; ctx.fillRect(0, 0, 1160, 365);
    ctx.beginPath(); ctx.moveTo(0, 150); ctx.lineTo(-30, 182); ctx.lineTo(0, 214); ctx.fill();
    ctx.fillStyle = p.tab || g.calm; ctx.fillRect(0, -70, 250, 70); T.font(ctx, T.HUM(30), 0.02); ctx.fillStyle = "#04141A";
    ctx.fillText(p.name || "", 22, -24);
    T.font(ctx, T.KICK(40, 500), 0); ctx.fillStyle = "#FFFAF0";
    const shown = (p.words || []).filter((w) => t >= w.t).map((w) => w.s).join(" ");
    let line = "", y = 80; for (const w of shown.split(" ")) { if (ctx.measureText(line + w).width > 1080) { ctx.fillText(line, 40, y); y += 72; line = ""; } line += w + " "; }
    ctx.fillText(line, 40, y); ctx.restore();
    if (p.source) { T.font(ctx, T.KICK(22, 400), 0.1); ctx.fillStyle = L.rgba(g.calm, 0.9); ctx.textAlign = "left"; ctx.fillText(p.source, 45, 52); }
  };
  // DIM: screen-space black with an alpha track (D57 lights-off, X10 dip)
  D.dim = (ctx, t, l) => { const a = Array.isArray(l.p.a) ? L.track(l.p.a, t, 0) : (l.p.a || 0); if (a <= 0) return;
    ctx.fillStyle = `rgba(0,0,0,${L.clamp(a)})`; ctx.fillRect(0, 0, 1920, 1080); };
})();
