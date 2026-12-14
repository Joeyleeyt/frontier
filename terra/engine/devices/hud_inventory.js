// #79 hud_inventory (camtext) — the top-right state discs (ref 41.47, 49.92-50.18, 196.1, 260.28, 564.03, 575.0-575.47).
// Two discs Ø 88 px at (1722, 80) / (1832, 80): slate #1C2528 face, bevel ring #2F3A3D at 75 % r, rim #5A5E5F 2.5 px, soft
// shadow. LEFT = subject token (pearl/silver ball #E9EFF6 -> #9AA3AD, Ø 60 % of the disc, or a library icon `subject`),
// RIGHT = yellow "?" #F6C62C (Montserrat Black ~50 px, dark drop). Screen-locked, never rotates, dims with post.p.hud_dim.
// Events: q (ghost 1.3x -> 1.3 -> 1.1 -> 1.0 in 3 f), subject (drops from above, squash sx 1.3 / sy .8 for 4 f), pulses
// (1 -> 1.35 -> 1 -> 1.3 -> 1 + hop 25 px out of the socket, 0.5 s), slash (red #E0302A 8 px round caps, bottom-left ->
// top-right in 5 f overshooting the rim 6 px, token greys), exit (both up through the top edge 0.25 s, staggered 0.07 s).
// beat: {t (= q appears unless q given), device:'hud_inventory', q:t|null, subject_t:t|null, subject:'silver'|'<icon slug>',
//        pulses:[t...], slash_subject:t, slash_q:t, exit:t, x0:1722, x1:1832, y:80, d:88, sfx:true}
import { canvas, cached, glyphSprite, blitCentered, capRatio, seg, drawBoxed } from '../lib/textkit.js';

const easeOutBack = (x, c = 1.7) => 1 + (c + 1) * Math.pow(x - 1, 3) + c * Math.pow(x - 1, 2);
function discSprite(d) {
  return cached('HUDdisc' + d, () => {
    const m = 16, c = canvas(d + 2 * m, d + 2 * m), g = c.getContext('2d'), r = d / 2, cx = m + r, cy = m + r;
    g.save(); g.shadowColor = 'rgba(0,0,0,0.5)'; g.shadowBlur = 10; g.shadowOffsetY = 4; g.fillStyle = '#5A5E5F'; g.beginPath(); g.arc(cx, cy, r, 0, 7); g.fill(); g.restore();
    g.fillStyle = '#1C2528'; g.beginPath(); g.arc(cx, cy, r - 2.5, 0, 7); g.fill();
    g.strokeStyle = '#2F3A3D'; g.lineWidth = 3; g.beginPath(); g.arc(cx, cy, r * 0.75, 0, 7); g.stroke();
    const sh = g.createRadialGradient(cx, cy - r * 0.2, r * 0.5, cx, cy, r); sh.addColorStop(0, 'rgba(0,0,0,0)'); sh.addColorStop(1, 'rgba(0,0,0,0.35)');
    g.fillStyle = sh; g.beginPath(); g.arc(cx, cy, r - 2.5, 0, 7); g.fill();
    return { c, cx, cy };
  });
}
function ballSprite(D) {
  return cached('HUDball' + D, () => {
    const m = 6, c = canvas(D + 2 * m, D + 2 * m), g = c.getContext('2d'), r = D / 2, cx = m + r, cy = m + r;
    const gr = g.createRadialGradient(cx - r * 0.35, cy - r * 0.4, r * 0.1, cx, cy, r); gr.addColorStop(0, '#FFFFFF'); gr.addColorStop(0.45, '#E9EFF6'); gr.addColorStop(0.85, '#B9C1CB'); gr.addColorStop(1, '#9AA3AD');
    g.fillStyle = gr; g.beginPath(); g.arc(cx, cy, r, 0, 7); g.fill();
    g.strokeStyle = 'rgba(40,50,60,0.45)'; g.lineWidth = 1.2; g.stroke();
    return { c, cx, cy };
  });
}
export async function create(beat, ctx) {
  const d = beat.d ?? 88, y = beat.y ?? 80, X = [beat.x0 ?? 1722, beat.x1 ?? 1832];
  const qT = beat.q !== undefined ? beat.q : beat.t, sT = beat.subject_t ?? null, exitT = beat.exit ?? null;
  const pulses = beat.pulses || [];
  const icon = beat.subject && beat.subject !== 'silver' ? await ctx.assets.image(`~/Desktop/Frontier/terra/assets/icons/${beat.subject}_outline.png`).catch(() => null) : null;
  const qSpr = glyphSprite({ text: '?', px: 50 / capRatio(900), weight: 900, face: '#F6C62C', depth: 3, depthColors: ['#B8901A', '#7A5E0E'], shadow: { color: 'rgba(0,0,0,0.6)', blur: 4, dx: 2, dy: 3 } });
  if (beat.sfx !== false) {
    if (qT != null) ctx.sfx('pop', qT + 0.03, -12); if (sT != null) ctx.sfx('pop', sT + 0.08, -10);
    for (const s of [beat.slash_subject, beat.slash_q]) if (s != null) ctx.sfx('chime', s + 0.05, -10);
    if (exitT != null) ctx.sfx('whoosh', exitT - 0.1, -16);
  }
  function slash(g, cx, cy, t0, t) {
    const u = seg(t, t0, t0 + 5 / 30); if (u <= 0) return;
    const L = d / 2 + 6, a = -45 * Math.PI / 180, x0 = cx - Math.cos(a) * L, y0 = cy - Math.sin(a) * L;
    const x1 = x0 + Math.cos(a) * 2 * L * u, y1 = y0 + Math.sin(a) * 2 * L * u;
    g.save(); g.lineCap = 'round'; g.strokeStyle = '#3a0a08'; g.lineWidth = 10; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke();
    g.strokeStyle = '#E0302A'; g.lineWidth = 8; g.beginPath(); g.moveTo(x0, y0); g.lineTo(x1, y1); g.stroke(); g.restore();
  }
  return {
    update(t) {
      const g = ctx.overlay2d, dim = ctx.post.p.hud_dim ?? 1;
      for (let k = 0; k < 2; k++) {
        const appear = k === 0 ? (sT ?? qT) : qT; if (appear == null || t < appear - (k === 0 && sT != null ? 0.1 : 0)) continue;
        let dy = 0, a = dim;
        if (exitT != null && t > exitT + (1 - k) * 0.07) { const u = seg(t, exitT + (1 - k) * 0.07, exitT + (1 - k) * 0.07 + 0.25); dy = -(y + d) * u * u; if (u >= 1) continue; }
        const dsc = discSprite(d), cx = X[k], cy = y + dy;
        // the empty socket is there as soon as the question is filed; the subject drops into its own socket
        const sockA = k === 0 ? (qT != null && t >= qT ? 1 : seg(t, appear, appear + 0.1)) : 1;
        let s = 1;
        if (k === 1 && t < qT + 0.1) { const f = (t - qT) * 30; s = f < 1 ? 1.3 : f < 2 ? 1.3 - 0.2 * (f - 1) : f < 3 ? 1.1 - 0.1 * (f - 2) : 1; a *= f < 1 ? 0.45 : 1; }
        g.save(); g.globalAlpha = a * sockA; g.translate(cx, cy); g.scale(k === 1 ? s : 1, k === 1 ? s : 1); g.drawImage(dsc.c, -dsc.cx, -dsc.cy); g.restore();
        if (k === 1) { blitCentered(g, qSpr, cx + 1, cy + 1, s, 0, a, 36); if (beat.slash_q != null) slash(g, cx, cy, beat.slash_q, t); continue; }
        if (sT == null || t < sT - 0.1) continue;
        // subject token: drop from above (ghost), squash on landing, pulses + hop
        const f = (t - sT) * 30; let ty = 0, sx = 1, sy = 1, ta = a;
        if (f < 0) { ty = -60 * (-f / 3); sx = sy = 1.25; ta *= 0.35; }
        else if (f < 4) { sx = 1.3; sy = 0.8; } else if (f < 6) { const u = (f - 4) / 2; sx = 1.3 - 0.3 * u; sy = 0.8 + 0.2 * u; }
        for (const p of pulses) { const u = (t - p) / 0.5; if (u > 0 && u < 1) { const k2 = u < .25 ? 1 + .35 * u / .25 : u < .5 ? 1.35 - .35 * (u - .25) / .25 : u < .75 ? 1 + .3 * (u - .5) / .25 : 1.3 - .3 * (u - .75) / .25; sx *= k2; sy *= k2; ty -= 25 * Math.sin(Math.PI * u); } }
        const D = d * 0.6, grey = beat.slash_subject != null ? 0.25 * seg(t, beat.slash_subject, beat.slash_subject + 0.15) : 0;
        g.save(); g.globalAlpha = ta; g.translate(cx, cy + ty); g.scale(sx, sy); if (grey) g.filter = `saturate(${1 - grey * 2}) brightness(${1 - grey * 0.5})`;
        if (icon) drawBoxed(g, icon, null, D * 1.05);
        else { const b = ballSprite(D); g.drawImage(b.c, -b.cx, -b.cy); }
        g.restore();
        if (beat.slash_subject != null) slash(g, cx, cy, beat.slash_subject, t);
      }
    },
    dispose() {},
  };
}
