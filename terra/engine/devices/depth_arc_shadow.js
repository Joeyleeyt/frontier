// #41 depth_arc_shadow — something flies between two places on a 3D arc with a separate ground shadow (ref 21.3-22.2
// grad cap, 230.2-235.6 Seville -> Flanders/Genoa/England, 405.9-406.7 money bag lob; sample 13.36 the pencil hand
// from the Pacific, 15.64 the wax seal from the north). 2.5D, like the extrusions: the arc is lifted straight UP on
// screen (apex 25 % of the chord, capped at 12 %H); the shadow is the chord on the map as a blurred dark line
// (#000 30 %, 8-12 px, blur 4-6) shifted toward the lower right by (+0.3h, +0.5h) - drawn up to the head; a white glowing
// tube 4-6 px (or a cream 3-4 px line) trails the head; the head carries a dot / bead / STICKER (with its own shadow
// riding on the shadow line); landing = glow ring + optional hand-over (the sticker hides so the next device takes it);
// the tail then chases the head (retract 0.2-0.6 s).
// beat: {t, from:{lon,lat} | {screen:[x,y]} | 'edge:east'|'edge:north'|... (off-frame start), to:{lon,lat},
//        dur:0.7, ease:'inOutSine', apex:0.25, max_lift_pct:12, line:'tube' | 'cream' | false, tube_px:5,
//        head:'dot' | {icon:'wax_seal', px:110, anchor:[.5,.6], spin:0 (deg over the flight)} | null,
//        shadow_alpha:0.25, shadow_px:6, shadow_blur:3, shadow_lift:0.35 (the shadow leaves the chord by this share of the
//        arc's lift toward the lower right - it meets the arc at BOTH ends, like ref 21.8, and never runs as a parallel
//        line), shadow_out:0.12 (s: the shadow dies with the landing), ring:'#ffffff' | '#ffd34a' | false (landing ring),
//        hand_over:true (hide the sticker at landing), hold:null (s the sticker stays at the landing spot if !hand_over),
//        tail:0.35 (retract s, starts at landing + tail_delay; hand_over: 0.2), tail_delay:0.15 (hand_over: 0), trail_out:
//        null (s: the trail also fades over this after landing; hand_over default 0.2), layer:70, sfx:'WHOOSH' | false,
//        land_sfx:'DING' | false}
import { mapLayer, llAt, wToScreen, iconImage, drawSticker, strokePts, rgba } from './_mapdepth.js';

export async function create(beat, ctx) {
  const L = mapLayer(ctx, beat.layer ?? 70);
  const head = beat.head === undefined ? 'dot' : beat.head;
  const img = head && typeof head === 'object' ? await iconImage(ctx, head.icon) : null;
  const hand = head && typeof head === 'object' && beat.hand_over !== false;      // the next device takes the sticker
  const dur = beat.dur ?? 0.7, tail = beat.tail ?? (hand ? 0.2 : 0.35), tailDelay = beat.tail_delay ?? (hand ? 0 : 0.15);
  const shOut = beat.shadow_out ?? 0.12, trOut = beat.trail_out ?? (hand ? 0.2 : null);
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'WHOOSH', beat.t - 0.15, beat.db ?? -10);
  if (beat.land_sfx !== false) ctx.sfx(beat.land_sfx || 'DING', beat.t + dur + 0.05, beat.db ?? -10);
  const end = (spec) => {                                     // screen point of an endpoint at this frame
    if (typeof spec === 'string' && spec.startsWith('edge:')) return null;
    if (spec && spec.screen) return { x: spec.screen[0], y: spec.screen[1] };
    const ll = llAt(ctx, spec); if (!ll) return null;
    const p = ctx.ll2w(ll.lon, ll.lat); return wToScreen(ctx, p.x, p.y);
  };
  return {
    pre() { L.begin(); },
    update(t) {
      const tau = t - beat.t;
      if (tau < 0) return;
      const B = end(beat.to);
      if (!B) return;
      let A = end(beat.from);
      if (!A) {                                               // off-frame start on one side, aligned with the target
        const side = String(beat.from || 'edge:east').slice(5), m = 160;
        A = side === 'west' ? { x: -m, y: B.y + 60 } : side === 'north' ? { x: B.x + 420, y: -m } : side === 'south' ? { x: B.x - 420, y: 1080 + m } : { x: 1920 + m, y: B.y + 60 };
      }
      const dx = B.x - A.x, dy = B.y - A.y, c = Math.hypot(dx, dy);
      const h = Math.min((beat.apex ?? 0.25) * c, (beat.max_lift_pct ?? 12) / 100 * 1080);
      // lift = screen UP for E-W chords; N-S chords bow sideways (an up-lift would fold the arc onto its chord)
      let nx = dy / Math.max(c, 1e-6), ny = -dx / Math.max(c, 1e-6); if (ny > 0) { nx = -nx; ny = -ny; }
      const lx0 = nx, ly0 = ny - 0.6, ll = Math.hypot(lx0, ly0) || 1, lx = lx0 / ll, ly = ly0 / ll;
      const P = u => [A.x + dx * u + lx * 4 * h * u * (1 - u), A.y + dy * u + ly * 4 * h * u * (1 - u)];
      const kS = beat.shadow_lift ?? 0.35;                                 // shadow offset grows with the lift: meets both ends
      const S = u => { const l = 4 * h * u * (1 - u) * kS; return [A.x + dx * u + 0.6 * l, A.y + dy * u + l]; };
      const uh = ctx.ease(beat.ease || 'inOutSine', Math.min(1, tau / dur));
      const ut = Math.max(0, Math.min(1, (tau - dur - tailDelay) / tail));
      const u0 = ctx.ease('inOutSine', ut) * uh;
      const g = L.use();
      const N = 48, seg = (f, a, b) => { const out = []; for (let i = 0; i <= N; i++) out.push(f(a + (b - a) * i / N)); return out; };
      const after = Math.max(0, tau - dur);
      const shA = (beat.shadow_alpha ?? 0.25) * (shOut > 0 ? Math.max(0, 1 - after / shOut) : (after > 0 ? 0 : 1));
      const trA = trOut ? Math.max(0, 1 - after / trOut) : 1;
      if (uh > u0 + 1e-4) {
        // ground shadow: soft, thin, bowing off the chord with the lift (ref 21.8: starts under the origin sticker)
        if (shA > 0.002) {
          g.save(); g.lineCap = 'round'; g.filter = `blur(${beat.shadow_blur ?? 3}px)`;
          g.strokeStyle = `rgba(0,0,0,${shA.toFixed(3)})`; g.lineWidth = beat.shadow_px ?? 6;
          strokePts(g, seg(S, u0, uh)); g.stroke(); g.restore();
        }
        // the trail
        if (beat.line !== false) {
          const cream = beat.line === 'cream', w = cream ? 3.5 : (beat.tube_px ?? 5);
          g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
          if (!cream) { g.shadowColor = 'rgba(255,255,255,0.85)'; g.shadowBlur = 10; }
          g.globalAlpha = trA; g.strokeStyle = cream ? 'rgba(255,240,200,0.95)' : 'rgba(255,255,255,0.95)'; g.lineWidth = w;
          strokePts(g, seg(P, u0, uh)); g.stroke(); g.restore();
        }
      }
      // head
      const landed = tau >= dur, hp = P(uh), lift = 4 * h * uh * (1 - uh);
      if (head === 'dot' && !landed) {
        g.save(); g.shadowColor = 'rgba(255,255,255,0.9)'; g.shadowBlur = 12; g.fillStyle = '#ffffff';
        g.beginPath(); g.arc(hp[0], hp[1], (beat.tube_px ?? 5) * 1.3, 0, Math.PI * 2); g.fill(); g.restore();
      } else if (img) {
        const hold = beat.hand_over === false ? (beat.hold ?? 1e9) : 0;
        if (!landed || tau < dur + hold) {
          const px = head.px ?? 110, rot = (head.spin || 0) * Math.PI / 180 * (1 - uh);
          const sq = landed ? 1 : 1;                           // landing squash belongs to the receiving device
          drawSticker(g, img, hp[0], hp[1], px, { anchor: head.anchor || [0.5, 0.6], rot, lift: lift * 0.5 + 6, sx: sq, sy: sq });
        }
      }
      // landing ring
      if (beat.ring !== false && landed && tau < dur + 0.5) {
        const p = (tau - dur) / 0.5, r = 12 + ctx.util.eo3(p) * 70;
        g.save(); g.strokeStyle = rgba(beat.ring || '#ffffff', 0.9 * (1 - p)); g.lineWidth = 5 * (1 - p) + 1;
        g.shadowColor = rgba(beat.ring || '#ffffff', 0.8 * (1 - p)); g.shadowBlur = 12;
        g.beginPath(); g.ellipse(B.x, B.y, r, r * 0.62, 0, 0, Math.PI * 2); g.stroke(); g.restore();
      }
    },
    dispose() {},
  };
}
