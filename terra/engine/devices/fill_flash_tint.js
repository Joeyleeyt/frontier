// #22 fill_flash_tint — flash-then-tint region select (DEVICE_LIBRARY 22, STYLE_BIBLE 4c.1; ref 365.00-365.33 Mexico,
// 423.53-423.7 Peru, 339.6-339.8 Brazil). On the country's name word +0.0-0.15 s.
//   f0-f2 the polygon fills WHITE a 0 -> 1 + a white bloom (r 1.5-2.5 %W, a .8) spilling past the coast; hold 2 f;
//   f5 pastel (50 % white); f5-f9 ease-out to the role colour at a .75-.9 (hillshade multiplied on top); white outline stays.
// beat: {t, target: key | [keys], role:'a'|'b'|'gold'|... | color:'#hex', alpha:.85, stagger:0 (s between targets, list order),
//        outline:true | '#hex', outline_px:2.5, bloom_px:40, flat:false, second:{dt:0.4, color|role} (deeper second step),
//        hide_borders:false, until:null, out:0.5 (linear fade while the camera moves), sfx:'SHIMMER' | false, db:-10}
import { keysOf, roleColour, mixHex } from './_mapdepth.js';

const F = 1 / 30;
export function create(beat, ctx) {
  const keys = keysOf(beat.target), stagger = beat.stagger || 0;
  const alpha = beat.alpha ?? 0.85, bloomPx = beat.bloom_px ?? 40, olPx = beat.outline_px ?? 2.5;
  const olCol = beat.outline === false ? null : (typeof beat.outline === 'string' ? beat.outline : '#ffffff');
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'SHIMMER', beat.t + 0.03, beat.db ?? -10);
  const eo = ctx.util.eo3;
  return {
    update(t) {
      const skin = ctx.map.uniforms.uSkin.value;
      keys.forEach((k, i) => {
        const t0 = beat.t + i * stagger, tau = t - t0;
        if (tau < 0) return;
        let col = roleColour(beat, skin);
        if (beat.second && t >= t0 + (beat.second.dt ?? 0.4)) {
          const p = eo(Math.min(1, (t - t0 - (beat.second.dt ?? 0.4)) / 0.25));
          col = mixHex(col, roleColour(beat.second, skin), p);
        }
        // white phase: f0-f2 alpha ramp, f2-f4 hold, f5 pastel, f5-f9 ease-out to the colour
        let white, a;
        if (tau < 2 * F) { white = 1; a = 0.3 + 0.62 * (tau / (2 * F)); }          // f0 'glass' .3 -> f2 .92
        else if (tau < 4.5 * F) { white = 1; a = 0.92; }
        else { const p = eo(Math.min(1, (tau - 4.5 * F) / (4.5 * F))); white = 0.5 * (1 - p); a = 0.92 + (alpha - 0.92) * p; }
        let fade = 1;
        if (beat.until != null) fade = 1 - Math.max(0, Math.min(1, (t - beat.until) / (beat.out ?? 0.5)));
        if (fade <= 0) return;
        const c = mixHex(col, '#ffffff', tau < 4.5 * F ? 1 : white);
        ctx.map.setFill(k, c, a * fade);
        if (beat.flat) ctx.map.raw.setFlat(k, 1);
        if (beat.hide_borders) ctx.map.raw.setBorderHide(k, fade);
        // bloom: strongest while white, gone by f8
        const bl = tau < 2 * F ? tau / (2 * F) : 1 - Math.max(0, Math.min(1, (tau - 4 * F) / (4 * F)));
        if (bl > 0.01) ctx.map.raw.setGlow(k, '#ffffff', 0.8 * bl * fade, bloomPx);
        if (olCol) ctx.map.setOutline(k, olCol, 0.95 * fade * Math.min(1, tau / (2 * F)), olPx);
      });
    },
    dispose() {},
  };
}
