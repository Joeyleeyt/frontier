// #43 depth_coin_stack — an upright stack of coins standing on the map whose height carries a value (ref 409.3-410.75
// the $15M stack grows 0 -> ~23 %H in 1.25 s ease-out; 26.1-28.8 columns; 0.7-2.6 record). Glossy procedural coins
// seen slightly from the front: elliptical top face (#FFE680 -> #F2C230, inner ring), milled side (#8A6A20 .. #F2C230 ..
// #6E5414 across the width, a dark seam per coin), soft contact shadow bottom-right; coins DROP in one by one while
// the stack grows (the falling coin enters 40 px above its slot). 'flat' style = the vector column of ref 27.5
// (flat gold, dark outline, a line per coin). Billboard: always upright, anchored at lon/lat, size in screen px.
// Publishes ctx.scene.userData.anchors[id] = {top:{x,y}, base:{x,y}, height} for a value badge / rider (C4, pawn).
// beat: {t, at:{lon,lat}, coins:24 | height_pct (sets coins from coin_px), from_coins:0, coin_px:56, metal:'gold'|'silver',
//        style:'glossy'|'flat', dur:1.25, ease:'outCubic', drop:true, grow_to:[{t, coins}] (later steps), until:null,
//        out:0.25 (sink: scaleY 1 -> 0 from the base), id:null, layer:50, sfx:'TICKS' | false, db:-14}
import { mapLayer, llAt, wToScreen, publish } from './_mapdepth.js';

const METAL = {
  gold: { face0: '#fff0a0', face1: '#f2c230', ring: '#c9921a', side: ['#6e5414', '#b8901f', '#f2c230', '#ffe58a', '#d8ab2c', '#8a6a20'], seam: 'rgba(90,60,10,0.55)', line: '#5a3e10' },
  silver: { face0: '#ffffff', face1: '#d9dde3', ring: '#9aa3ad', side: ['#5c636b', '#9aa3ad', '#d9dde3', '#f4f6f8', '#c2c8cf', '#7c848d'], seam: 'rgba(60,66,74,0.55)', line: '#40464d' },
};
export function create(beat, ctx) {
  const L = mapLayer(ctx, beat.layer ?? 50);
  const at = llAt(ctx, beat.at); if (!at) { console.warn('depth_coin_stack: no at'); return null; }
  const W = beat.coin_px ?? 56, th = Math.max(3, W * 0.13), ry = W * 0.28;
  const N = beat.coins ?? Math.max(1, Math.round((beat.height_pct ?? 20) / 100 * 1080 / th));
  const M = METAL[beat.metal] || METAL.gold, flat = beat.style === 'flat';
  const steps = [{ t: beat.t, from: beat.from_coins ?? 0, to: N, dur: beat.dur ?? 1.25 }];
  for (const g of (beat.grow_to || [])) steps.push({ t: g.t, from: steps[steps.length - 1].to, to: g.coins, dur: g.dur ?? 0.6 });
  const id = beat.id || `coins:${at.lon.toFixed(2)},${at.lat.toFixed(2)}`;
  if (beat.sfx !== false) for (const s of steps) ctx.sfx(beat.sfx || 'TICKS', s.t, beat.db ?? -14);
  const P = ctx.ll2w(at.lon, at.lat);
  function coin(g, x, y, a = 1, top = false) {           // one coin whose BOTTOM edge centre is (x, y)
    g.globalAlpha = a;
    const x0 = x - W / 2, yt = y - th;
    if (flat) {
      g.fillStyle = M.side[2]; g.beginPath(); g.ellipse(x, y, W / 2, ry, 0, 0, Math.PI); g.lineTo(x0, yt); g.ellipse(x, yt, W / 2, ry, 0, Math.PI, 0, true); g.closePath(); g.fill();
      g.strokeStyle = M.line; g.lineWidth = 1.2; g.beginPath(); g.ellipse(x, y, W / 2, ry, 0, 0, Math.PI); g.stroke();
      g.lineWidth = 2.2; g.beginPath(); g.moveTo(x0, y); g.lineTo(x0, yt); g.moveTo(x0 + W, y); g.lineTo(x0 + W, yt); g.stroke();
    } else {
      const gr = g.createLinearGradient(x0, 0, x0 + W, 0);
      M.side.forEach((c, i) => gr.addColorStop(i / (M.side.length - 1), c));
      g.fillStyle = gr; g.beginPath(); g.ellipse(x, y, W / 2, ry, 0, 0, Math.PI); g.lineTo(x0, yt); g.ellipse(x, yt, W / 2, ry, 0, Math.PI, 0, true); g.closePath(); g.fill();
      g.strokeStyle = M.seam; g.lineWidth = 1; g.beginPath(); g.ellipse(x, y - 0.5, W / 2 - 0.5, ry, 0, 0.15, Math.PI - 0.15); g.stroke();
    }
    if (top) {                                             // the visible top face of the stack
      if (flat) { g.fillStyle = '#ffd95a'; g.beginPath(); g.ellipse(x, yt, W / 2, ry, 0, 0, Math.PI * 2); g.fill(); g.strokeStyle = M.line; g.lineWidth = 2.2; g.stroke(); }
      else {
        const rg = g.createRadialGradient(x - W * 0.15, yt - ry * 0.3, 1, x, yt, W / 2);
        rg.addColorStop(0, M.face0); rg.addColorStop(1, M.face1);
        g.fillStyle = rg; g.beginPath(); g.ellipse(x, yt, W / 2, ry, 0, 0, Math.PI * 2); g.fill();
        g.strokeStyle = M.ring; g.lineWidth = 1.6; g.beginPath(); g.ellipse(x, yt, W * 0.36, ry * 0.72, 0, 0, Math.PI * 2); g.stroke();
        g.strokeStyle = 'rgba(255,255,255,0.55)'; g.lineWidth = 1.2; g.beginPath(); g.ellipse(x, yt, W / 2 - 1, ry - 1, 0, Math.PI * 1.05, Math.PI * 1.6); g.stroke();
      }
    }
    g.globalAlpha = 1;
  }
  return {
    pre() { L.begin(); },
    late() { L.flush(); },
    update(t) {
      if (t < beat.t) return;
      let n = steps[0].from;
      for (const s of steps) if (t >= s.t) n = s.from + (s.to - s.from) * ctx.ease(beat.ease || 'outCubic', (t - s.t) / s.dur);
      let sy = 1;
      if (beat.until != null && t > beat.until) sy = 1 - ctx.util.ei3(Math.min(1, (t - beat.until) / (beat.out ?? 0.25)));
      if (sy <= 0 || n <= 0) return;
      const b = wToScreen(ctx, P.x, P.y), full = Math.floor(n + 1e-6), frac = n - full;
      const Hs = (full + (frac > 0 ? 1 : 0)) * th * sy;
      publish(ctx, id, { top: { x: b.x, y: b.y - full * th * sy - th }, base: { x: b.x, y: b.y }, height: Hs, t });
      L.queue(b.y, g => {
        // contact shadow, bottom-right (sticker rule: separate, soft)
        g.save(); g.filter = 'blur(6px)'; g.fillStyle = 'rgba(0,0,0,0.38)';
        g.beginPath(); g.ellipse(b.x + 6, b.y + 4, W * 0.55, ry * 0.9, 0, 0, Math.PI * 2); g.fill(); g.restore();
        g.save(); g.translate(b.x, b.y); g.scale(1, sy); g.translate(-b.x, -b.y);
        for (let i = 0; i < full; i++) coin(g, b.x, b.y - i * th, 1, i === full - 1);
        if (frac > 0.02) {
          const drop = beat.drop === false ? 0 : (1 - frac) * 40;
          coin(g, b.x, b.y - full * th - drop, Math.min(1, frac * 2.5), true);
        }
        g.restore();
      });
    },
    dispose() {},
  };
}
