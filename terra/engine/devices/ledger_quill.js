// #84 ledger_quill (+ #78 handwriting) (camtext) — open book top-left with quill-written years (ref 23.37-25.4,
// 77.53-79.26, 321.6-328.6, 508.4-520.3; stills seg1_ledger_book_date, icons_book_quill_1700, notebook_1700_1800_1900).
// Book 330 x 210 px at (80, 70) (17 % W x 20 % H): leather frame #744222 -> #7A4A22 10 px, cream pages #F6EED6 / #F3E5C9
// with a shade toward the spine, brown spine bar, white lip + soft shadow. Entry: ghost 1.1x at -5 deg alpha .4 settling in
// 0.25 s. The previous date is pre-printed (grey #8A8578) on the left page; the quill writes the new one on the right page
// in Caveat Bold dark brown #2A1F18, ~66 px, 0.17 s / digit (quill 0.17 s before, gone 0.13 s after). Optional comparison
// underlines (yellow #F4DE6B team A / red #F94727 team B), red strike when revised. The static PARCHMENT overlay
// (STYLE_BIBLE 5d) is switched on with the book (2 frames) and off at `until` (map: setPaper / uPaper, mapdepth).
// beat: {t, device:'ledger_quill', write:'1945', write_t (default t + 0.35), left:'1700' | null, x:80, y:70, w:330, h:210,
//        lines:[{text, t, page:'left'|'right', underline:{t, color}, strike:t}], paper:true, until, out:0.2, sfx:'pencil'}
import { canvas, cached, rrect, seg } from '../lib/textkit.js';
import { drawHand } from '../lib/handwriting.js';

function bookSprite(w, h) {
  return cached(`BOOK|${w}|${h}`, () => {
    const m = 24, c = canvas(w + 2 * m, h + 2 * m), g = c.getContext('2d'), x = m, y = m, f = 10, r = 12;
    g.save(); g.shadowColor = 'rgba(0,0,0,0.45)'; g.shadowBlur = 14; g.shadowOffsetX = 3; g.shadowOffsetY = 7;
    g.fillStyle = '#e9e6df'; rrect(g, x + 1, y + 4, w, h, r); g.fill(); g.restore();                 // white lip under the cover
    const lg = g.createLinearGradient(0, y, 0, y + h); lg.addColorStop(0, '#7A4A22'); lg.addColorStop(1, '#6E3E1E');
    g.fillStyle = lg; rrect(g, x, y, w, h, r); g.fill();                                               // leather frame
    const pw = (w - 2 * f) / 2 - 3, py = y + f, ph = h - 2 * f;
    const L = g.createLinearGradient(x + f, 0, x + f + pw, 0); L.addColorStop(0, '#F6EED6'); L.addColorStop(0.8, '#F3E7CD'); L.addColorStop(1, '#E7D7B6');
    g.fillStyle = L; rrect(g, x + f, py, pw, ph, 5); g.fill();
    const R = g.createLinearGradient(x + w - f - pw, 0, x + w - f, 0); R.addColorStop(0, '#E9DBBC'); R.addColorStop(0.18, '#F3E5C9'); R.addColorStop(1, '#F6EED6');
    g.fillStyle = R; rrect(g, x + w - f - pw, py, pw, ph, 5); g.fill();
    g.fillStyle = '#6B3D1D'; g.fillRect(x + w / 2 - 3, py - 2, 6, ph + 4);                              // spine bar
    g.strokeStyle = 'rgba(255,255,255,0.18)'; g.lineWidth = 1; rrect(g, x + 1.5, y + 1.5, w - 3, h - 3, r); g.stroke();
    return { c, m, pw };
  });
}
export function create(beat, ctx) {
  const bw = beat.w ?? 330, bh = beat.h ?? 210, bx = beat.x ?? 80, by = beat.y ?? 70, until = beat.until ?? null, out = beat.out ?? 0.2;
  const px = beat.px ?? Math.round(bh * 0.315), lines = [];
  if (beat.left != null) lines.push({ text: String(beat.left), page: 'left', t: -1e9, grey: 1 });
  if (beat.write != null) lines.push({ text: String(beat.write), page: 'right', t: beat.write_t ?? beat.t + 0.35, quill: true, underline: beat.underline, strike: beat.strike });
  for (const l of beat.lines || []) lines.push(Object.assign({ quill: true }, l));
  if (beat.sfx !== false) for (const l of lines) if (l.t > 0) ctx.sfx(beat.sfx || 'pencil', l.t - 0.05, beat.db ?? -14);
  const setPaper = a => { if (beat.paper === false || a <= 0) return; const m = ctx.map.raw; if (m && typeof m.setPaper === 'function') m.setPaper(a, ctx.seed); else ctx.map.setLook({ uPaper: a }); };   // mapdepth fx_paper look
  return {
    update(t) {
      const tau = t - beat.t; if (tau < -0.07) return;
      let A = until != null ? 1 - seg(t, until, until + out) : 1;
      setPaper(Math.min(seg(tau, 0, 2 / 30), until != null ? 1 - seg(t, until, until + 2 / 30) : 1));
      if (A <= 0 || tau < 0) return;
      const g = ctx.overlay2d, u = seg(tau, 0, 0.25), e = 1 - Math.pow(1 - u, 3);
      const s = 1.1 - 0.1 * e, rot = -5 * (1 - e), a = A * (0.4 + 0.6 * Math.min(1, u * 2.5));
      const B = bookSprite(bw, bh), cx = bx + bw / 2, cy = by + bh / 2;
      g.save(); g.translate(cx, cy); g.rotate(rot * Math.PI / 180); g.scale(s, s); g.translate(-cx, -cy); g.globalAlpha *= a;
      g.drawImage(B.c, bx - B.m, by - B.m);
      const pageX = { left: bx + bw * 0.265, right: bx + bw * 0.735 };
      let row = {};
      for (const l of lines) {
        const r = row[l.page] = (row[l.page] ?? -1) + 1, n = lines.filter(q => q.page === l.page).length;
        const ly = by + bh * (n === 1 ? 0.52 : 0.27 + r * 0.25), lpx = n === 1 ? px : Math.round(px * 0.62);
        drawHand(g, { text: l.text, px: lpx, x: pageX[l.page] + (l.dx || 0), y: ly, color: '#2A1F18', t0: l.t, per: l.per ?? 0.17, quill: l.quill,
          grey: l.grey ?? (l.grey_t != null ? seg(t, l.grey_t, l.grey_t + 0.2) : 0), strike: l.strike, underline: l.underline }, t);
      }
      g.restore();
    },
    dispose() {},
  };
}
