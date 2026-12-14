// #74 text_label_typeon (camtext) — map-anchored place label with optional flag chip (STYLE_BIBLE 3d; ref 8.70-9.27
// "Bolivia", measured at 9.4: cap 38 px, chip 75 x 49 px incl. border, chip bottom 17 px above the cap top).
// Montserrat ExtraBold 800, Title Case (caps:true -> caps +0.05 em), white #FDFCFB (yellow #F4C430 hot spot, cream
// #EFE2C2 peoples), 2 px grey bottom bevel, soft shadow (0, +3, blur 5, black 48 %). TYPE-ON one letter per 2 frames
// (15/s hero; rate 25 for route/port labels), each letter enters blurred 6 px at alpha .3 and is sharp 3 frames later.
// Flag chip (70 x 44 hero / 52 x 34 small, white 4-5 px border, grey lip, shadow) pops 0 -> 1.15 -> 1 in 0.2 s, `chip_lead`
// (0.15 s) BEFORE the name starts. Upright billboard: position follows the map, never rolls. Exit: 0.2 s fade at `until`.
// beat: {t, device:'text_label_typeon', text:'South Korea', at:{lon,lat}, caps:false, cap:38, color:'white'|'yellow'|
//        'cream'|'#hex', rate:15, flag:'kr' | null, chip:'hero'|'small', chip_lead:0.15, dx:0, dy:0, until, out:0.2}
import { glyphSprite, blurred, blitCentered, capRatio, flagChipSprite, flagImage, blitPill, seg } from '../lib/textkit.js';

const COLS = { white: '#FDFCFB', yellow: '#F4C430', hot: '#F4C430', cream: '#EFE2C2', people: '#EFE2C2' };
export async function create(beat, ctx) {
  const caps = !!beat.caps, text = caps ? String(beat.text).toUpperCase() : String(beat.text);
  const cap = beat.cap ?? 38, px = cap / capRatio(800), sp = beat.spacing ?? (caps ? 0.05 : 0.01), col = COLS[beat.color] || beat.color || COLS.white;
  const rate = beat.rate ?? 15, until = beat.until ?? null, out = beat.out ?? 0.2;
  const img = beat.flag ? await flagImage(ctx, beat.flag).catch(() => null) : null;
  const [cw, ch] = beat.chip === 'small' ? [52, 34] : [70, 44];
  const chipT = beat.t - (beat.chip_lead ?? 0.15);
  const style = s => ({ text: s, px, weight: 800, spacing: sp, face: col, depth: 2, dir: [0, 1], depthColors: ['#9a9a9a', '#7d7d7d'],
    shadow: { color: 'rgba(0,0,0,0.48)', blur: 5, dx: 0, dy: 3 } });
  const full = glyphSprite(style(text));
  // x offset of each letter inside the full string (letter-spaced prefix widths)
  const xs = []; for (let i = 0; i <= text.length; i++) xs.push(i ? glyphSprite(style(text.slice(0, i))).w : 0);
  if (beat.sfx) ctx.sfx(beat.sfx, beat.t, beat.db ?? -12);
  return {
    update(t) {
      if (t < Math.min(beat.t, img ? chipT : beat.t)) return;
      let A = until != null ? 1 - seg(t, until, until + out) : 1; if (A <= 0) return;
      const p = ctx.project(beat.at.lon, beat.at.lat, 0); if (!p.visible) return;
      const g = ctx.overlay2d, cx = p.x + (beat.dx || 0), cy = p.y + (beat.dy || 0);
      if (img && t >= chipT) {
        const u = seg(t, chipT, chipT + 0.2), s = u < 0.5 ? 1.15 * Math.sin(u / 0.5 * Math.PI / 2) : 1.15 - 0.15 * (u - 0.5) / 0.5;
        blitPill(g, flagChipSprite(img, cw, ch, beat.flag), cx, cy - cap / 2 - 17 - ch / 2, Math.max(0.01, s), 0, A * Math.min(1, u * 4));
      }
      const n = text.length, k = (t - beat.t) * rate;               // letters started so far (fractional)
      if (k <= 0) return;
      const x0 = cx - full.w / 2;
      for (let i = 0; i < n && i < k; i++) {
        const ch2 = text[i]; if (ch2 === ' ') continue;
        const age = (k - i) / rate * 30;                             // frames since this letter started
        const u = Math.min(1, age / 3), spr = glyphSprite(style(ch2));
        const b = 6 * (1 - u), sb = b > 0.4 ? blurred(spr, Math.round(b)) : spr;
        blitCentered(g, sb, x0 + xs[i] + spr.w / 2, cy, 1, 0, A * (0.3 + 0.7 * u), cap);
      }
    },
    dispose() {},
  };
}
