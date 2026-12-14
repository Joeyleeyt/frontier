// #80 counter_jitter_year (camtext) — big white 3D year / time counter (C1 jitter-blur), ref 13.45-14.52 (0 -> 300).
// White Montserrat Black, cap 80 px (7.4 % H), grey bevel #DDE1E9 -> #B7BDC9 -> #9397A2 (5 px) + soft shadow; centre
// (960, 285). Value per VIDEO frame: v = 1-(1-x)^2.5 over `dur` (measured 1.0 s: 13.6 71, 13.8 186, 14.0 254, 14.2 288,
// 14.47 300); while counting every frame sits at a seeded vertical offset (+-0.55 cap) with a vertical motion blur
// (~22 px) and alpha .75, a ghost of the previous value trails at alpha .35; the final value snaps sharp (2-frame
// settle 6 -> 0 px blur). Optional ORANGE TIME STREAK (comet, #F07A2A -> #F3934A, tapered, flickering) left of the number
// and a pill under the final value (text_pill look, e.g. "YEARS AGO", pops 0.33 s before the landing like the ref).
// beat: {t, device:'counter_jitter_year', from:0, to:80, dur:1.0, x:960, y:285, cap:80, prefix:'', suffix:'',
//        pill:'YEARS AGO' | null, pill_rim:'gold', pill_t (default landing - 0.33), streak:true|false, until, out:0.2, sfx:'ticks'}
import { glyphSprite, blurY, blitCentered, capRatio, pillSprite, blitPill, seg, hex } from '../lib/textkit.js';

export function hashF(n, s = 0) { let v = Math.sin((n + s * 91.7) * 127.13) * 43758.5453; return v - Math.floor(v); }
export function create(beat, ctx) {
  const from = beat.from ?? 0, to = beat.to ?? 80, dur = beat.dur ?? 1.0, cap = beat.cap ?? 80;
  const x = beat.x ?? 960, y = beat.y ?? 285, until = beat.until ?? null, out = beat.out ?? 0.2;
  const land = beat.t + dur, pillT = beat.pill_t ?? land - 0.33, seed = (ctx.rnd() * 1000) | 0;
  const style = text => ({ text, px: cap / capRatio(900, 'Montserrat', '0'), weight: 900, spacing: -0.02, face: '#ffffff', depth: 5,
    depthColors: ['#DDE1E9', '#B7BDC9', '#9397A2'], shadow: { color: 'rgba(0,0,0,0.45)', blur: 12, dx: 0, dy: 5 } });
  const valAt = tf => { const u = seg(tf, beat.t + 1 / 15, land); return Math.round(from + (to - from) * (1 - Math.pow(1 - u, 2.5))); };
  const fmt = v => `${beat.prefix ?? ''}${v}${beat.suffix ?? ''}`;
  if (beat.sfx !== false) { ctx.sfx(beat.sfx || 'ticks', beat.t, beat.db ?? -14); }
  if (beat.pill && beat.sfx !== false) ctx.sfx('ding', pillT + 0.05, -6);
  return {
    update(t) {
      const tau = t - beat.t; if (tau < 0) return;
      let A = until != null ? 1 - seg(t, until, until + out) : 1; if (A <= 0) return;
      const g = ctx.overlay2d, fi = Math.floor(t * 30 + 1e-6), tf = fi / 30;      // one value + jitter per video frame
      // orange time streak (comet) flying in from the left toward the number
      if (beat.streak !== false && tau < (beat.streak_life ?? 1.8)) {
        const u = seg(tau, 0.1, 0.7), L = 140 + 340 * u, hx = x - 215 - 40 * (1 - u) + 30 * seg(tau, 0.7, 1.8), hy = y - 5;
        const fl = 0.75 + 0.25 * hashF(fi, 3), fa = seg(tau, 0.1, 0.2) * (1 - seg(tau, (beat.streak_life ?? 1.8) - 0.25, beat.streak_life ?? 1.8)) * fl * A;
        if (fa > 0.01) {
          const ang = -5 * Math.PI / 180, tx = hx - L * Math.cos(ang), ty = hy - L * Math.sin(ang);
          g.save(); g.globalAlpha = fa; g.translate(tx, ty); g.rotate(ang);
          const gr = g.createLinearGradient(0, 0, L, 0); gr.addColorStop(0, hex('#F07A2A', 0)); gr.addColorStop(0.6, hex('#F07A2A', 0.75)); gr.addColorStop(1, hex('#F3934A', 1));
          g.fillStyle = gr; g.shadowColor = 'rgba(255,140,40,0.9)'; g.shadowBlur = 14 * ctx.pxScale;
          g.beginPath(); g.moveTo(0, 0); g.lineTo(L, -5.5); g.quadraticCurveTo(L + 6, 0, L, 5.5); g.closePath(); g.fill(); g.fill();
          g.shadowColor = 'transparent'; g.fillStyle = 'rgba(255,236,200,0.85)'; g.beginPath(); g.moveTo(L * 0.55, 0); g.lineTo(L, -1.5); g.lineTo(L, 1.5); g.closePath(); g.fill();
          g.restore();
        }
      }
      const counting = tf < land - 1e-6 && tau >= 1 / 15;
      if (!counting) {
        const v = tau < 1 / 15 ? from : to, settle = tau < 1 / 15 ? 0 : seg(t, land, land + 2 / 30);
        let spr = glyphSprite(style(fmt(v)));
        if (tau >= 1 / 15 && settle < 1) spr = blurY(spr, 8 * (1 - settle));
        blitCentered(g, spr, x, y, 1, 0, A, cap);
      } else {
        const v = valAt(tf), vp = valAt(tf - 1 / 30), off = (hashF(fi, seed) * 2 - 1) * 0.55 * cap, offp = (hashF(fi - 1, seed) * 2 - 1) * 0.55 * cap;
        blitCentered(g, blurY(glyphSprite(style(fmt(vp))), 14), x, y + offp + cap * 0.35, 1, 0, A * 0.3, cap);
        blitCentered(g, blurY(glyphSprite(style(fmt(v))), 14), x, y + off, 1, 0, A * 0.88, cap);
      }
      if (beat.pill && t >= pillT) {
        const f = (t - pillT) * 30, s = f < 2 ? 1.15 - 0.15 * f / 2 : 1, a = (f < 2 ? 0.35 + 0.65 * f / 2 : 1) * A;
        blitPill(g, pillSprite({ text: beat.pill, cap: beat.pill_cap ?? 22, rim: beat.pill_rim || 'gold' }), beat.pill_x ?? x, beat.pill_y ?? y + 140, s, beat.pill_rot ?? -2, a);
      }
    },
    dispose() {},
  };
}
