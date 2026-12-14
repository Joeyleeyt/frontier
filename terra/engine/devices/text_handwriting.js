// #78 text_handwriting (camtext) — quill / pen handwriting anywhere on screen (card notes, corrections, the answer).
// Caveat Bold, dark brown #2A1F18 (60-70 px years, ~33 px notes; big yellow #F6CD2E for a scrawled answer), clip reveal
// L -> R at 0.17 s / character with a white quill riding the tip (0.17 s before, 0.13 s after); red strike-through in
// 4 frames; old value greys #8A8578; underline swoosh. Inside the ledger use ledger_quill (same renderer).
// beat: {t, device:'text_handwriting', text, x, y (centre px) | at:{lon,lat}, px:66, color:'#2A1F18', per:0.17,
//        quill:true, strike:t, grey_t:t, underline:{t, color}, rot:0, until, out:0.2, sfx:'pencil'}
import { seg } from '../lib/textkit.js';
import { drawHand } from '../lib/handwriting.js';

export function create(beat, ctx) {
  const until = beat.until ?? null, out = beat.out ?? 0.2;
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'pencil', beat.t - 0.05, beat.db ?? -14);
  if (beat.strike != null && beat.sfx !== false) ctx.sfx('pencil', beat.strike, -12);
  return {
    update(t) {
      if (t < beat.t - 0.2) return;
      const A = until != null ? 1 - seg(t, until, until + out) : 1; if (A <= 0) return;
      let x = beat.x ?? 960, y = beat.y ?? 540;
      if (beat.at) { const p = ctx.project(beat.at.lon, beat.at.lat, 0); x = p.x + (beat.dx || 0); y = p.y + (beat.dy || 0); }
      const g = ctx.overlay2d; g.save(); g.globalAlpha *= A;
      if (beat.rot) { g.translate(x, y); g.rotate(beat.rot * Math.PI / 180); g.translate(-x, -y); }
      drawHand(g, { text: String(beat.text), px: beat.px ?? 66, x, y, color: beat.color || '#2A1F18', t0: beat.t, per: beat.per ?? 0.17,
        quill: beat.quill !== false, strike: beat.strike, underline: beat.underline, grey: beat.grey_t != null ? seg(t, beat.grey_t, beat.grey_t + 0.2) : 0 }, t);
      g.restore();
    },
    dispose() {},
  };
}
