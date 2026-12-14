// #77 text_pill (camtext) — data pill / verdict pill (STYLE_BIBLE 13a; ref "YEARS AGO" 14.13-14.6, "≈ ALMOST AS RICH").
// Rounded navy body (#233341 -> #101922), 4 px team rim (gold #FFD958 good/team A/neutral, red #F0523A team B/bad, grey),
// 1.5 px black outline, 1 px light bevel inside the top, hard shadow (+5 px, blur 6, black 62 %); white Montserrat ExtraBold
// caps (cap 29 px default; 22 px for small tags), keyword in [brackets] yellow #F2C230 at 1.35x. Height 2.3x cap.
// Entry 'ghost' (measured 14.13: 1.15x alpha .35 -> 1.0 in 2 frames) | 'pop' (0.6 -> 1.08 -> 1.0 in 0.25 s) | 'slide'
// (20 px from the side); text swap = 0.2 s cross-fade; exit 0.2 s fade (or dies with the next move: until).
// beat: {t, device:'text_pill', text:'ALMOST [×5]', rim:'gold'|'red'|'grey'|'#hex', cap:29, slot:'verdict' (x 50 %, y 90 %) |
//        at:{lon,lat} (+dx,dy px) | x,y, rot:-2, entry:'ghost', swap:[{t, text}], until, out:0.2, sfx:'ding', db:-6}
import { pillSprite, blitPill, seg, spring } from '../lib/textkit.js';

export function create(beat, ctx) {
  const until = beat.until ?? null, out = beat.out ?? 0.2, entry = beat.entry || 'ghost';
  const sprite = text => pillSprite({ text, cap: beat.cap ?? 29, rim: beat.rim || 'gold', key_scale: beat.key_scale ?? 1.35 });
  const swaps = (beat.swap || []).slice().sort((a, b) => a.t - b.t);
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'ding', beat.t + 0.05, beat.db ?? -6);
  for (const s of swaps) if (beat.sfx !== false) ctx.sfx(beat.sfx || 'ding', s.t + 0.05, (beat.db ?? -6) - 3);
  return {
    update(t) {
      const tau = t - beat.t; if (tau < 0) return;
      let a = until != null ? 1 - seg(t, until, until + out) : 1; if (a <= 0) return;
      let x = beat.x ?? 960, y = beat.y ?? (beat.slot === 'verdict' || (!beat.at && beat.y == null) ? 972 : 540);
      if (beat.at) { const p = ctx.project(beat.at.lon, beat.at.lat, 0); x = p.x + (beat.dx || 0); y = p.y + (beat.dy ?? -40); }
      let s = 1, dx = 0;
      if (entry === 'ghost') { const f = tau * 30; s = f < 2 ? 1.15 - 0.15 * (f / 2) : 1; a *= f < 2 ? 0.35 + 0.65 * (f / 2) : 1; }
      else if (entry === 'pop') { const u = seg(tau, 0, 0.25); s = u < 0.5 ? 0.6 + 0.48 * Math.sin(u / 0.5 * Math.PI / 2) : 1.08 - 0.08 * ((u - 0.5) / 0.5); a *= Math.min(1, u * 4); }
      else if (entry === 'slide') { const u = spring(tau, 0.8, 22); dx = (beat.from_side === 'right' ? 20 : -20) * (1 - u); a *= Math.min(1, tau * 8); }
      const g = ctx.overlay2d, rot = beat.rot ?? 0;
      let cur = beat.text ?? '', prev = null, k = 1;
      for (const sw of swaps) if (t >= sw.t) { prev = cur; cur = sw.text; k = seg(t, sw.t, sw.t + 0.2); }
      if (prev != null && k < 1) blitPill(g, sprite(prev), x + dx, y, s, rot, a * (1 - k));
      blitPill(g, sprite(cur), x + dx, y, s, rot, a * (prev != null ? k : 1));
    },
    dispose() {},
  };
}
