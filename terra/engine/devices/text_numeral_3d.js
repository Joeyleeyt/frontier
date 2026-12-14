// #76 text_numeral_3d (camtext) — the 3D punchline quantity ("×8", "×30", "50 ACRES", "1.6 MILLION").
// Measured on ref 34.07-34.6 (x8): Montserrat Black, FLAT face #FDD040, stacked-copy extrusion down-right 6 px
// #DEA829 -> #C28C0D -> #A07812 -> #8B6400, soft shadow black 40 % blur 12 +4 px, NO outline; digit cap ~100 px (9.3 % H),
// the "×" is a smaller glyph. Entry SLAM: f0 2.0x alpha .4 heavy blur, f1 1.3x .85, f2 1.08x, f3 1.0 (4 frames).
// Count-ups swap the glyphs every 2 frames with no scale bump. Variants: yellow (default) | red | white | ice.
// beat: {t, device:'text_numeral_3d', text:'×30' | count:{from, to, prefix:'×', suffix:'', dur:0.6, delay:0, decimals:0},
//        at:{lon,lat} (follows the map) | x,y (screen px, default right third 1450,300), cap:96, variant:'yellow',
//        unit:'ACRES' (white ExtraBold caps under it, 3 % H), kicker:'MORE THAN' (yellow above), entry:'slam'|'slide'|'spin',
//        until, out:0.2, rot:0, sfx:'ding', db:-6}
import { glyphSprite, blurred, blurY, blitCentered, capRatio, seg } from '../lib/textkit.js';

const VARIANTS = {
  yellow: { face: '#FDD040', depth: ['#DEA829', '#C28C0D', '#A07812', '#8B6400'] },
  red: { face: '#FF5637', depth: ['#E0442A', '#B8321E', '#8E2414', '#6A180C'] },
  white: { face: '#FFFFFF', depth: ['#DDE1E9', '#B7BDC9', '#9397A2'] },
  ice: { face: '#E6F2FC', depth: ['#A9C6E4', '#7AA4D0', '#5C86B4'], glow: 'rgba(160,210,255,0.7)' },
};
const SLAM = [[2.0, 0.4, 10], [1.3, 0.85, 4], [1.08, 1, 1], [1.0, 1, 0]];

export function create(beat, ctx) {
  const V = VARIANTS[beat.variant || 'yellow'] || VARIANTS.yellow, cap = beat.cap ?? 96;
  const px = cap / capRatio(900, 'Montserrat', '8');
  const style = (text, p = px) => ({ text, px: p, weight: 900, spacing: -0.02, face: V.face, depth: Math.max(3, Math.round(6 * p / px)), depthColors: V.depth,
    shadow: { color: 'rgba(0,0,0,0.40)', blur: 12, dx: 0, dy: 4 }, halo: V.glow ? { color: V.glow, blur: 26 } : null });
  const cnt = beat.count, until = beat.until ?? null, out = beat.out ?? 0.2;
  const textAt = t => {
    if (!cnt) return String(beat.text ?? '×8');
    const d = cnt.dur ?? 0.6, t0 = beat.t + (cnt.delay ?? 0), fq = Math.floor(Math.max(0, t - t0) * 15) / 15;   // swap per 2 frames
    const v = cnt.from + (cnt.to - cnt.from) * Math.min(1, fq / d), dec = cnt.decimals ?? 0;
    return `${cnt.prefix ?? '×'}${(t >= t0 + d ? cnt.to : v).toFixed(dec)}${cnt.suffix ?? ''}`;
  };
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'ding', beat.t + 0.05, beat.db ?? -6);
  return {
    update(t) {
      const tau = t - beat.t; if (tau < 0) return;
      let a = 1; if (until != null) a = 1 - seg(t, until, until + out); if (a <= 0) return;
      const g = ctx.overlay2d;
      let x = beat.x ?? 1450, y = beat.y ?? 300;
      if (beat.at) { const p = ctx.project(beat.at.lon, beat.at.lat, 0); x = p.x + (beat.dx || 0); y = p.y + (beat.dy || 0); }
      let s = 1, bl = 0, dy = 0, sx = 1, f = tau * 30;
      const entry = beat.entry || 'slam';
      if (entry === 'slam' && f < SLAM.length - 1) { const i = Math.floor(f), u = f - i, A = SLAM[i], B = SLAM[i + 1]; s = A[0] + (B[0] - A[0]) * u; a *= A[1] + (B[1] - A[1]) * u; bl = A[2] + (B[2] - A[2]) * u; }
      if (entry === 'slide') { const u = seg(tau, 0, 0.1); dy = 60 * (1 - u); a *= u; bl = 6 * (1 - u); }
      if (entry === 'spin') { const u = seg(tau, 0, 0.1); sx = Math.max(0.04, Math.sin(u * Math.PI / 2)); }
      let spr = glyphSprite(style(textAt(t)));
      if (bl > 0.5) spr = entry === 'slide' ? blurY(spr, bl * 2) : blurred(spr, bl);
      g.save(); g.translate(x, y + dy); g.scale(sx, 1);
      blitCentered(g, spr, 0, 0, s, beat.rot || 0, a, cap);
      if (beat.unit) { const u = glyphSprite({ text: String(beat.unit).toUpperCase(), px: cap * 0.34 / capRatio(800), weight: 800, spacing: 0.02, face: '#ffffff', depth: 0, shadow: { color: 'rgba(0,0,0,0.5)', blur: 6, dx: 0, dy: 3 } });
        blitCentered(g, u, 0, cap * 0.5 + cap * 0.42, s, beat.rot || 0, a, u.asc); }
      if (beat.kicker) { const k = glyphSprite({ text: String(beat.kicker).toUpperCase(), px: cap * 0.3 / capRatio(900), weight: 900, spacing: 0.02, face: '#F2C230', depth: 2, depthColors: ['#A07812'], shadow: { color: 'rgba(0,0,0,0.5)', blur: 6, dx: 0, dy: 3 } });
        blitCentered(g, k, 0, -cap * 0.5 - cap * 0.38, s, beat.rot || 0, a, k.asc); }
      g.restore();
    },
    dispose() {},
  };
}
