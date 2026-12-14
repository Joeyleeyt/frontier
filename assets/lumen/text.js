/* LUMEN text.js — every on-screen word is a designed object (L11-L13, §5.2, §7.1): slit tag, entity tag,
 * scramble decode, type-on, stamp, footnote, count-up, chapter card. Two voices: KICK/MACHINE = Kode Mono (square,
 * techno), HUMAN = Montserrat (geometric). Both bundled; CZ/PL/DE glyphs verified (fontTools, LOG step 01). */
(function () {
  const L = window.LUMEN, T = (L.T = {}), F = 1 / 30;
  T.KICK = (px, w = 600) => `${w} ${px}px "Kode Mono"`;
  T.HUM = (px, w = 800) => `${w} ${px}px "Montserrat"`;
  T.font = (ctx, f, track = 0) => { ctx.font = f; ctx.letterSpacing = track ? `${track}em` : "0px"; };
  // glyph x positions with tracking (each char measured; works for proportional and mono faces)
  T.layout = (ctx, s, track, px) => { const xs = []; let x = 0;
    for (const ch of s) { xs.push(x); x += ctx.measureText(ch).width + track * px; } return { xs, w: x - track * px }; };
  const GLYPHS = "ABCDEFGHJKLMNPRSTUVWXYZ0123456789#%&@<>/=+";
  // SCRAMBLE DECODE: bar 'I' 5 f -> random glyphs every frame -> lock left->right 1.1 f apart; a locking glyph
  // drops 35 px -> 0 + fades in over 3 f (easeOutCubic); afterwards perfectly still (y02 00:00.0-00:00.6)
  T.decode = (ctx, s, x, y, o) => {
    const t = o.t - o.t0; if (t < 0) return;
    const px = o.px || 60, track = o.track === undefined ? 0.35 : o.track;
    T.font(ctx, o.font || T.KICK(px), 0); ctx.textBaseline = "alphabetic";
    const { xs, w } = T.layout(ctx, s, track, px), x0 = o.align === "left" ? x : x - w / 2;
    const R = L.rng(L.hash(s) + Math.floor(o.t * 30)), lead = (o.line || 0) * 6;
    [...s].forEach((ch, i) => {
      if (ch === " ") return;
      const lock = (4 + lead + i * 1.1) * F, gx = x0 + xs[i];
      ctx.save(); ctx.fillStyle = o.col || "#FFFAF0";
      if (o.glow) { ctx.shadowColor = o.glow; ctx.shadowBlur = 8; }
      if (t < 5 * F && t < lock) { ctx.globalAlpha = 0.85; ctx.fillRect(gx + px * 0.22, y - px * 0.72, px * 0.12, px * 0.74); }
      else if (t < lock) { ctx.globalAlpha = 0.7; ctx.fillText(GLYPHS[Math.floor(R() * GLYPHS.length)], gx, y); }
      else { const k = L.E.out((t - lock) / (3 * F)); ctx.globalAlpha = k; ctx.fillText(ch, gx, y + 35 * (1 - k)); }
      ctx.restore();
    });
    return w;
  };
  // TYPE-ON at cps chars/s; cursor = block (human) or dot (title); returns the typed string
  T.typed = (s, t, t0, cps) => s.slice(0, Math.max(0, Math.min(s.length, Math.floor((t - t0) * cps))));
  // SLIT OPEN tag: 2 px hairline 1 f -> bar opens from its centre line 4 f -> text rises 8 px into the mask (9 f);
  // out = reverse in 6 f + hairline 1 f. Square corners (machine/tag rule). cols = 2-3 gradient stops.
  T.slit = (ctx, s, x, y, o) => {
    const ti = o.t - o.t0, to = o.t1 === undefined ? 1e9 : o.t1 - o.t; if (ti < 0 || to < -7 * F) return;
    const px = o.px || 46, h = o.h || 92, pad = o.pad || 46, track = o.track || 0.04;
    T.font(ctx, o.font || T.HUM(px), track); const tw = ctx.measureText(s).width, w = o.w || tw + 2 * pad;
    const bx = o.align === "left" ? x : o.align === "right" ? x - w : x - w / 2;
    let open = L.E.out((ti - F) / (4 * F)); if (to < 6 * F) open = Math.min(open, L.E.out((to - F) / (5 * F)));
    ctx.save();
    if (open <= 0) { ctx.fillStyle = (o.cols || ["#fff"])[0]; ctx.fillRect(bx, y - 1, w, 2); ctx.restore(); return; }
    const g = ctx.createLinearGradient(bx, 0, bx + w, 0); (o.cols || ["#2EC4B6", "#1B7F9C"]).forEach((c, i, a) => g.addColorStop(i / Math.max(1, a.length - 1), c));
    ctx.fillStyle = g; ctx.fillRect(bx, y - (h / 2) * open, w, h * open);
    ctx.beginPath(); ctx.rect(bx, y - (h / 2) * open, w, h * open); ctx.clip();
    const rise = 8 * (1 - L.E.out((ti - 2 * F) / (7 * F)));
    ctx.fillStyle = o.ink || "#FFFFFF"; ctx.textBaseline = "middle"; ctx.textAlign = "left";
    ctx.fillText(s, bx + (w - tw) / 2, y + rise + px * 0.04); ctx.restore();
    return w;
  };
  // STAMP: red bracketed caps, pop 4 f (0.3 -> 1.08 -> 1)
  T.stamp = (ctx, s, x, y, o) => {
    const t = o.t - o.t0; if (t < 0) return;
    const k = t < 4 * F ? L.lerp(0.3, 1.08, L.E.out(t / (4 * F))) : L.lerp(1.08, 1, L.E.out((t - 4 * F) / (3 * F)));
    ctx.save(); ctx.translate(x, y); ctx.scale(k, k); ctx.rotate((o.rot || -4) * Math.PI / 180);
    T.font(ctx, T.KICK(o.px || 64, 700), 0.18); ctx.textAlign = "center"; ctx.textBaseline = "middle";
    ctx.fillStyle = o.col || "#E8402A"; ctx.shadowColor = o.col || "#E8402A"; ctx.shadowBlur = 10;
    ctx.fillText(`[${s}]`, 0, 0); ctx.restore();
  };
  // FOOTNOTE (silent): one line, bottom-right, 2 px curved hairline to a small corner marker, typed in 0.3 s
  T.footnote = (ctx, s, o) => {
    const t = o.t - o.t0; if (t < 0) return; const a = L.life(o.t, { t0: o.t0, t1: o.t1 }, 0.1, 0.3);
    const shown = T.typed(s, t, 0, s.length / 0.3), px = o.px || 30, x1 = 1920 - 72, y = o.y || 1004;
    ctx.save(); ctx.globalAlpha = a; T.font(ctx, T.HUM(px, 400), 0.01); ctx.textAlign = "right"; ctx.fillStyle = o.col || "#FCF4DF";
    ctx.fillText(shown, x1 - 40, y); ctx.strokeStyle = o.col || "#FCF4DF"; ctx.lineWidth = 2; ctx.beginPath();
    ctx.moveTo(x1 - 26, y - 8); ctx.quadraticCurveTo(x1 - 6, y - 10, x1 - 4, y - 34); ctx.stroke();
    ctx.fillStyle = o.mark || "#D9A441"; ctx.beginPath(); ctx.arc(x1 - 4, y - 42, 7, 0, 7); ctx.fill(); ctx.restore();
  };
  // COUNT-UP: from ~95 % of the final value to the final in 1.45 s ease-out (last digits settle last)
  T.count = (v, t, t0, dur = 1.45) => (t < t0 ? null : Math.round(v * (0.95 + 0.05 * L.E.out((t - t0) / dur))));
  // ROLL: digits scroll down into place (slot style), the last digit settles last; for small numbers on their word
  T.roll = (ctx, s, x, y, o) => {
    const t = o.t - o.t0; if (t < 0) return 0; const px = o.px || 60;
    T.font(ctx, o.font || T.KICK(px, 600), 0); const { xs, w } = T.layout(ctx, s, o.track || 0.08, px);
    ctx.save(); ctx.beginPath(); ctx.rect(x - 4, y - px * 1.05, w + 8, px * 1.35); ctx.clip(); ctx.fillStyle = o.col || "#FFFAF0";
    if (o.glow) { ctx.shadowColor = o.glow; ctx.shadowBlur = 8; }
    [...s].forEach((ch, i) => { const k = L.E.out((t - i * 0.06) / 0.42), n = /[0-9]/.test(ch) ? 4 : 1;
      for (let j = 0; j <= n; j++) { const off = (n * k - j) * px * 1.1, c = j === n ? ch : String((+ch + 7 * (n - j)) % 10 || 0);
        if (Math.abs(off) < px * 1.2) { ctx.globalAlpha = Math.min(1, k * 2) * (1 - Math.abs(off) / (px * 1.3)); ctx.fillText(c, x + xs[i], y + off); } } });
    ctx.restore(); return w; };
  // LABEL: white wide-tracked caps under an object, no box
  T.label = (ctx, s, x, y, o) => { const a = o.a === undefined ? 1 : o.a; if (a <= 0) return;
    ctx.save(); ctx.globalAlpha = a; T.font(ctx, T.KICK(o.px || 30, 600), o.track || 0.35); ctx.textAlign = "center";
    ctx.fillStyle = o.col || "#FFFAF0"; if (o.glow) { ctx.shadowColor = o.glow; ctx.shadowBlur = 8; } ctx.fillText(s, x, y); ctx.restore(); };
})();
