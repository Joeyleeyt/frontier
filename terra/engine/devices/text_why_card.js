// #73 text_why_card (camtext) — the title question card (ref 40.1-41.27, 560.8-564.0; stills seg0_WHY_card).
// Black #0C0C0C card, r 10, 6 px white border + 2 px grey lip bottom-right (sticker thickness), soft shadow, -3 deg
// (flight -7 deg); "WHY" white Montserrat Black cap ~9.6 % H (104 px, measured at 41.0: inner card 563 x 167 px) + "?" red-orange #F2401C; card ~585 x 207 px,
// centred x 50 %, y 150. ENTRY = slam-drop from above the frame (blurred streak, overshoot below, settle; rotation
// -7 -> -3 deg). EXIT (ref 41.10-41.27, measured frame by frame): ONE clean card slides right, shrinks and fades - centre
// +40 / +115 / +210 / +320 px, scale 1 -> 0.73, alpha 1 -> 0.55 over 4 frames, gone on the 5th; no ghost copies, no blur
// (screen space: core renders it once at the frame time, never accumulated across shutter sub-frames - fix-camtext)
// -> the HUD "?" disc is filed (put hud_inventory q at exit + 0.15). Verdict reuse: entry:'stamp' slams 1.5 -> 1.0 in 0.15 s.
// beat: {t, device:'text_why_card', text:'WHY', mark:'?', x:962, y:150, cap:104, rot:-3, entry:'drop'|'stamp',
//        until (exit start), exit:'slide'|'fade', sfx:'thud', db:-4}
import { canvas, cached, rrect, capRatio, font, blurY, blitPill, seg } from '../lib/textkit.js';

const DROP = [[-260, 36, 0.7, -7], [-110, 18, 0.9, -7], [-20, 6, 1, -6], [22, 0, 1, -5], [30, 0, 1, -4], [18, 0, 1, -3.4], [6, 0, 1, -3.1], [0, 0, 1, -3]];
function cardSprite(text, mark, cap) {
  return cached(`WHY|${text}|${mark}|${cap}`, () => {
    const px = cap / capRatio(900), g0 = canvas(8, 8).getContext('2d'); g0.font = font(900, px); g0.letterSpacing = `${-0.02 * px}px`;
    const tw = g0.measureText(text).width, mw = g0.measureText(mark).width * 0.95;
    const w = Math.round(tw + mw + cap * 0.95), h = Math.round(cap * 1.74), b = 6, m = 30;
    const c = canvas(w + 2 * m, h + 2 * m), g = c.getContext('2d'), x = m, y = m;
    g.save(); g.shadowColor = 'rgba(0,0,0,0.45)'; g.shadowBlur = 16; g.shadowOffsetY = 7; g.shadowOffsetX = 2;
    g.fillStyle = '#b9bcc2'; rrect(g, x + 2, y + 2.5, w, h, 11); g.fill(); g.restore();           // lip / thickness
    g.fillStyle = '#ffffff'; rrect(g, x, y, w, h, 11); g.fill();
    g.fillStyle = '#0C0C0C'; rrect(g, x + b, y + b, w - 2 * b, h - 2 * b, 6); g.fill();
    g.font = font(900, px); g.letterSpacing = `${-0.02 * px}px`; g.textBaseline = 'alphabetic';
    const bx = x + (w - tw - mw) / 2, by = y + h / 2 + cap / 2;
    g.fillStyle = '#ffffff'; g.fillText(text, bx, by);
    g.font = font(900, px * 0.95); g.fillStyle = '#F2401C'; g.fillText(mark, bx + tw + cap * 0.02, by - cap * 0.03);
    return { c, cx: m + w / 2, cy: m + h / 2, w, h };
  });
}
export function create(beat, ctx) {
  const cap = beat.cap ?? 104, x = beat.x ?? 962, y = beat.y ?? 150, rot0 = beat.rot ?? -3, until = beat.until ?? null;
  const spr = cardSprite(String(beat.text ?? 'WHY').toUpperCase(), beat.mark ?? '?', cap);
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'thud', beat.t + 0.08, beat.db ?? -4);
  if (until != null && beat.sfx !== false) ctx.sfx('whoosh', until - 0.05, -14);
  return {
    update(t) {
      const tau = t - beat.t; if (tau < 0) return;
      const f = tau * 30, g = ctx.overlay2d;
      let dy = 0, bl = 0, a = 1, rot = rot0, s = 1, dx = 0;
      if ((beat.entry || 'drop') === 'drop') {
        if (f < DROP.length - 1) { const i = Math.floor(f), u = f - i, A = DROP[i], B = DROP[i + 1]; dy = A[0] + (B[0] - A[0]) * u; bl = A[1] + (B[1] - A[1]) * u; a = A[2] + (B[2] - A[2]) * u; rot = rot0 + (A[3] + 3) + (B[3] - A[3]) * u; }
      } else { const u = seg(tau, 0, 0.15); s = 1.5 - 0.5 * u * u; a = Math.min(1, 0.4 + u); bl = 6 * (1 - u); }
      if (until != null && t >= until) {
        const ff = (t - until) * 30; if (ff >= 5) return;
        if ((beat.exit || 'slide') === 'slide') {
          const k = ff / 4; dx = 320 * Math.pow(k, 1.5); s *= 1 - 0.27 * Math.pow(k, 1.2); a *= 1 - 0.45 * Math.pow(k, 1.5); dy += 6 * k;
          if (ff > 4) a *= 5 - ff;                                              // the 5th frame is empty (ref 41.27)
        } else a *= 1 - ff / 5;
      }
      let sp = spr; if (bl > 1) sp = Object.assign({}, blurY({ c: spr.c, ox: spr.cx, oy: spr.cy }, bl), { cx: spr.cx, cy: spr.cy + bl / 2 });
      blitPill(g, sp, x + dx, y + dy, s, rot, a);
    },
    dispose() {},
  };
}
