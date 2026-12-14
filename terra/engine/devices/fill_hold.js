// device 'fill_hold' (builder: final) — keep a region's fill ON TOP of every other fill writer for a window, so a fill
// hand-over has no gap. Written in late() (core calls it after every device's update), so it wins over the update()
// writers: e.g. an existing yellow fill stays while a new fill_flash_tint on the same region is still in its f0-f2
// 'glass' ramp (white a .3 -> .92), then lets go when the new flash is opaque (sample 1.48: no dull-green flicker).
// beat: {t, device:'fill_hold', target:'KOR' | [keys], role|color, alpha:.85, until (required), out:0 (s, linear fade),
//        glow:0 (0 = also clear the region's glow/bloom inside the window; null = leave it), outline:null ('#hex' = keep a
//        white outline: alpha .95, outline_px 2.5)}. Silent.
import { keysOf, roleColour } from './_mapdepth.js';

export function create(beat, ctx) {
  const keys = keysOf(beat.target), alpha = beat.alpha ?? 0.85, out = beat.out ?? 0, until = beat.until ?? beat.t;
  return {
    update() {},
    late(t) {
      if (t < beat.t || t >= until + out) return;
      const a = out > 0 && t > until ? alpha * (1 - (t - until) / out) : alpha;
      const col = roleColour(beat, ctx.map.uniforms.uSkin.value);
      for (const k of keys) {
        ctx.map.setFill(k, col, a);
        if (beat.glow !== null) ctx.map.raw.setGlow(k, '#ffffff', beat.glow ?? 0);
        if (beat.outline) ctx.map.setOutline(k, beat.outline, 0.95, beat.outline_px ?? 2.5);
      }
    },
    dispose() {},
  };
}
