// #25 fill_focus_desat — focus mode: every NON-subject land loses colour (sat x0.4, value x0.9: Africa #747769, Europe
// #616A5E) in 0.6 s ease-out while the subject blocs keep full colour + fills (ref 36.8-37.4, 42.4, 531.6). Ocean untouched.
// beat: {t, focus: key | [keys] (exempt; regions / groups / country a3), sat:0.4, bright:0.9, dur:0.6, ease:'outCubic',
//        until:null, out:0.6}
import { keysOf } from './_mapdepth.js';

export function create(beat, ctx) {
  const keys = keysOf(beat.focus || beat.target || []);
  const sat = beat.sat ?? 0.4, br = beat.bright ?? 0.9, dur = beat.dur ?? 0.6;
  return {
    update(t) {
      if (t < beat.t) return;
      let p = ctx.ease(beat.ease || 'outCubic', (t - beat.t) / dur);
      if (beat.until != null) p *= 1 - ctx.ease('inOutSine', (t - beat.until) / (beat.out ?? 0.6));
      if (p <= 0) return;
      ctx.map.setLook({ uLandSat: 1 + (sat - 1) * p, uLandBright: 1 + (br - 1) * p });
      for (const k of keys) ctx.map.setFocus(k, 1);
    },
    dispose() {},
  };
}
