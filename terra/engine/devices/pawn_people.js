// device 'pawn_people' (DEVICE_LIBRARY 115): people as flat 2D PERSON PAWNS (not stickers: no die-cut rim) — peach
// head disc #F2D2A8 + bell body in a team colour, 2 px dark-brown outline, a glossy highlight arc, soft drop shadow.
// Behaviours: 'pop' (sparse busts, ghost-pop 3 f), 'rain' (drop from -10 px with a small bounce, 0.03-0.05 s stagger),
// 'crowd' (spawn ordered by distance from `from`, 2-4 every 2 frames). Exit = shrink 0.15 s. README_chars.md.
import { Quad, canvas, texture, anchor, sizeAt, exitTime, exitAt, orderAt, regionPolys, scatter, sweepSort, seg, kf } from '../lib/sticker.js';

export const PAWN = { red: '#c84629', green: '#316d36', blue: '#2759a2', ochre: '#be8410', brown: '#83511f', purple: '#5d3d7f',
  teal: '#19768a', grey: '#757683', yellow: '#e2b21c' };
const TEX = new Map();
function shade(hex, k) { const n = parseInt(hex.slice(1), 16), c = [n >> 16, n >> 8 & 255, n & 255].map(v => Math.round(Math.min(255, k > 1 ? v + (255 - v) * (k - 1) : v * k))); return `rgb(${c})`; }
// pawn canvas: logical 100 x 200 units (body 100 wide), drawn at `px` height, padded for the shadow
function pawnTex(color, px) {
  const key = color + px; if (TEX.has(key)) return TEX.get(key);
  const s = px / 200, P = Math.ceil(24 * s), c = canvas(100 * s + 2 * P, 200 * s + 2 * P), g = c.getContext('2d');
  const ol = Math.max(1.5, 7 * s), dark = '#3a2618';
  const body = gg => { gg.beginPath(); gg.moveTo(P + 6 * s, P + 196 * s); gg.lineTo(P + 13 * s, P + 128 * s); gg.bezierCurveTo(P + 15 * s, P + 98 * s, P + 85 * s, P + 98 * s, P + 87 * s, P + 128 * s);
    gg.lineTo(P + 94 * s, P + 196 * s); gg.quadraticCurveTo(P + 94 * s, P + 200 * s, P + 89 * s, P + 200 * s); gg.lineTo(P + 11 * s, P + 200 * s); gg.quadraticCurveTo(P + 6 * s, P + 200 * s, P + 6 * s, P + 196 * s); gg.closePath(); };
  const head = gg => { gg.beginPath(); gg.arc(P + 50 * s, P + 50 * s, 36 * s, 0, Math.PI * 2); };
  // soft shadow (+3, +5 px @ a 55 px pawn)
  g.save(); g.filter = `blur(${(4 * px / 55).toFixed(2)}px)`; g.translate(3 * px / 55, 5 * px / 55); g.fillStyle = 'rgba(0,0,0,.42)'; body(g); g.fill(); head(g); g.fill(); g.restore();
  for (const [shape, fill] of [[body, color], [head, '#f2d2a8']]) {
    shape(g); const gr = g.createLinearGradient(0, P, 0, P + 200 * s);
    gr.addColorStop(0, shade(fill, 1.12)); gr.addColorStop(1, shade(fill, .9)); g.fillStyle = shape === head ? '#f2d2a8' : gr; g.fill();
    g.lineWidth = ol; g.strokeStyle = dark; g.stroke();
  }
  g.save(); body(g); g.clip(); g.beginPath(); g.moveTo(P + 26 * s, P + 122 * s); g.quadraticCurveTo(P + 50 * s, P + 106 * s, P + 74 * s, P + 122 * s);
  g.lineWidth = 7 * s; g.lineCap = 'round'; g.strokeStyle = 'rgba(255,255,255,.38)'; g.stroke(); g.restore();          // glossy arc
  const o = { tex: texture(c), w: c.width / px, h: c.height / px, py: (P + 200 * s) / c.height }; TEX.set(key, o); return o;
}

export async function create(beat, ctx) {
  const mode = beat.mode || 'pop', size = beat.size ?? (mode === 'crowd' || mode === 'rain' ? 33 : 55), n = beat.count ?? 3;
  let pts = (beat.points || []).map(p => Array.isArray(p) ? { lon: p[0], lat: p[1] } : p);
  if (!pts.length && beat.region) {
    const polys = await regionPolys(ctx, beat.region); if (!polys) throw new Error(`pawn_people: region ${beat.region} missing`);
    pts = scatter(polys, n, ctx.rnd, { spacing: beat.spacing ?? 0.75 }).map(p => ctx.w2ll(p.x, p.y));
  }
  if (!pts.length && beat.at) { if (n === 1) pts = [beat.at]; else { const R = (beat.radius_km ?? 40) / 111;
    for (let i = 0; i < n; i++) { const a = ctx.rnd() * Math.PI * 2, r = R * Math.sqrt(ctx.rnd()); pts.push({ lon: beat.at.lon + Math.cos(a) * r / Math.cos(beat.at.lat * Math.PI / 180), lat: beat.at.lat + Math.sin(a) * r }); } } }
  pts = sweepSort(pts, mode === 'crowd' ? 'dist' : beat.sweep || 'W-E', beat.from);
  const colors = [].concat(beat.color || 'blue').map(c => PAWN[c] || c);
  const order = beat.order ?? orderAt(beat.t, beat._i);
  const qs = pts.map((p, i) => new Quad(ctx, pawnTex(beat.faded ? PAWN.grey : colors[i % colors.length], Math.round(size * 2)).tex, order + i * 0.001));
  const tx = exitTime(ctx, beat);
  const start = i => mode === 'crowd' ? beat.t + Math.floor(i / (beat.per_step ?? 3)) * 2 / 30 : beat.t + i * (beat.stagger ?? (mode === 'rain' ? 0.04 : 0.1));
  if (beat.sfx !== false) ctx.sfx(beat.sfx || (n > 3 ? 'TICKS' : 'POP'), beat.t + 0.05, beat.db ?? -16);
  return {
    update(t, f) {
      const k = sizeAt(ctx, beat, size, f, beat.law ?? 1, 8, 200) / size;
      const shrink = 1 - seg(t, tx, tx + 0.15);
      pts.forEach((p, i) => {
        const u = t - start(i), Q = qs[i]; if (u < 0 || shrink <= 0) { Q.hide(); return; }
        const a = anchor(ctx, p, t, f); if (!a.ok) { Q.hide(); return; }
        const T = pawnTex(beat.faded ? PAWN.grey : colors[i % colors.length], Math.round(size * 2)), fr = u * 30 + 1e-4;
        let s = 1, al = beat.faded ? 0.6 : 1, dy = 0;
        if (mode === 'rain') { [dy, s] = kf([[0, -10, 1], [2, 0, 1], [3, 0, 1.06], [4, -2, .99], [6, 0, 1]], fr); dy *= size / 33; al *= Math.min(1, .5 + fr * .25); }
        else { const [sc, aa] = kf([[0, .58, .4], [1, .88, 1], [2, 1.07, 1], [3, 1, 1]], fr); s = sc; al *= aa; }
        const h = size * k * s * shrink;
        Q.place({ x: a.x, y: a.y + dy * k, w: T.w * h, h: T.h * h, pivot: [0.5, T.py], alpha: al });
      });
    },
    dispose() { qs.forEach(q => q.dispose()); },
  };
}
