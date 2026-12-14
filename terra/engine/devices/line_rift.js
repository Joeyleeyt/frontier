// #35 line_rift — the divide torn into the ground (ref 37.4-38.4, 559.2-559.8; sample 16.55-17.15 on the drawn 38th
// parallel). Phase 1 (optional): a thin glowing red line draws W->E along the path (and on across the sea). Phase 2: the
// line TEARS into a jagged black band (core #1F1209, 18-24 px ~1.5 %H) with a red-orange rim + soft outer glow
// (#FF4A1A, 6-12 px); the tear front runs along the line, each point opens in 0.12 s.
// beat: {t, path, draw:true (phase 1) | false (the line is already there, e.g. drawn by line_drawn_border),
//        draw_dur:0.8, tear_dur:0.15 (front W->E), width_px:24, jag_px:4, core:'#1f1209', rim:'#ff4a1a', glow_px:10,
//        thin_px:3, until:null, out:0.3, layer:44, sfx:'RUMBLE' | false, db:-10}
import { mapLayer, resolvePath, resample, projectLine, measure, slice, strokePts, unitsPerPx, rgba } from './_mapdepth.js';

export async function create(beat, ctx) {
  const L = mapLayer(ctx, beat.layer ?? 44);
  let pts = await resolvePath(ctx, beat.path || 'parallel:38', beat);
  if (pts.length < 2) { console.warn('line_rift: empty path'); return null; }
  const upp = unitsPerPx(ctx, beat.t);
  pts = resample(pts, 5 * upp);
  const n = pts.length;
  // per-sample half widths (smooth) and jag offsets (zigzag) for both edges, seeded -> map-anchored
  const W = beat.width_px ?? 24, J = beat.jag_px ?? 4;
  const ph = [ctx.rnd() * 50, ctx.rnd() * 50, ctx.rnd() * 50];
  const hw = [], jg = [];
  for (let i = 0; i < n; i++) {
    hw.push(0.5 * W * (0.82 + 0.2 * Math.sin(i * 0.16 + ph[0]) + 0.14 * Math.sin(i * 0.45 + ph[1]) + 0.08 * Math.sin(i * 1.1 + ph[2])));
    jg.push([(ctx.rnd() - 0.5) * 2 * J * (i % 2 ? 1 : 0.4), (ctx.rnd() - 0.5) * 2 * J * (i % 2 ? 0.4 : 1)]);
  }
  const drawD = beat.draw === false ? 0 : (beat.draw_dur ?? 0.8), tearD = beat.tear_dur ?? 0.15;
  const rim = beat.rim || '#ff4a1a', core = beat.core || '#1f1209';
  if (beat.sfx !== false) ctx.sfx(beat.sfx || 'RUMBLE', beat.t + drawD, beat.db ?? -10);
  return {
    pre() { L.begin(); },
    update(t) {
      const tau = t - beat.t;
      if (tau < 0) return;
      let fade = 1;
      if (beat.until != null) fade = 1 - Math.max(0, Math.min(1, (t - beat.until) / (beat.out ?? 0.3)));
      if (fade <= 0) return;
      const sp = projectLine(ctx, pts, 0);                       // keep every sample (indices match the noise tables)
      const m = measure(sp), g = L.use();
      g.save(); g.lineCap = 'round'; g.lineJoin = 'round';
      // phase 1: thin glowing red line
      const p1 = drawD > 0 ? Math.min(1, tau / drawD) : 1;
      const tearT = tau - drawD;
      if (tearT < 0.12 + tearD) {
        const line = slice(m, 0, m.len * p1);
        const a = fade * (tearT > 0 ? 1 - Math.min(1, tearT / (0.12 + tearD)) : 1) * (drawD > 0 ? 1 : 0);
        if (a > 0 && line.length > 1) {
          g.shadowColor = rgba(rim, 0.9 * a); g.shadowBlur = 8;
          g.strokeStyle = rgba(rim, 0.85 * a); g.lineWidth = beat.thin_px ?? 3; strokePts(g, line); g.stroke();
          g.shadowBlur = 0;
        }
      }
      // phase 2: the tear (front runs W->E over tearD, each sample opens in 0.12 s with a slight overshoot)
      if (tearT > 0) {
        const open = new Float32Array(n);
        let any = false;
        for (let i = 0; i < n; i++) {
          const ts = (m.cum[i] / Math.max(m.len, 1)) * tearD, u = Math.max(0, Math.min(1, (tearT - ts) / 0.12));
          open[i] = u <= 0 ? 0 : ctx.util.eoback(u, 1.4); if (u > 0) any = true;
        }
        if (any) {
          const up = [], dn = [];
          for (let i = 0; i < n; i++) {
            if (open[i] <= 0) continue;
            const a = sp[Math.max(0, i - 1)], b = sp[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
            const nx = -dy / l, ny = dx / l, h = hw[i] * open[i];
            up.push([sp[i][0] + nx * (h + jg[i][0] * open[i]), sp[i][1] + ny * (h + jg[i][0] * open[i])]);
            dn.push([sp[i][0] - nx * (h + jg[i][1] * open[i]), sp[i][1] - ny * (h + jg[i][1] * open[i])]);
          }
          const poly = up.concat(dn.reverse());
          // outer glow, rim, core
          g.shadowColor = rgba(rim, fade); g.shadowBlur = (beat.glow_px ?? 10) * 1.6;
          g.fillStyle = rgba(rim, fade); strokePts(g, poly); g.closePath(); g.fill();
          g.shadowBlur = beat.glow_px ?? 10; g.fill();
          g.shadowBlur = 0;
          g.strokeStyle = rgba(rim, fade); g.lineWidth = 4; g.stroke();
          g.save(); g.clip();
          g.strokeStyle = rgba('#ffb070', 0.5 * fade); g.lineWidth = 7; strokePts(g, poly); g.closePath(); g.stroke();   // hot inner edge
          g.restore();
          // core, inset ~2.5 px
          const upI = [], dnI = [];
          for (let i = 0, k = 0; i < n; i++) {
            if (open[i] <= 0) continue;
            const a = sp[Math.max(0, i - 1)], b = sp[Math.min(n - 1, i + 1)], dx = b[0] - a[0], dy = b[1] - a[1], l = Math.hypot(dx, dy) || 1;
            const nx = -dy / l, ny = dx / l, h = Math.max(0, hw[i] * open[i] - 3.5);
            upI.push([sp[i][0] + nx * (h + jg[i][0] * open[i] * 0.8), sp[i][1] + ny * (h + jg[i][0] * open[i] * 0.8)]);
            dnI.push([sp[i][0] - nx * (h + jg[i][1] * open[i] * 0.8), sp[i][1] - ny * (h + jg[i][1] * open[i] * 0.8)]); k++;
          }
          g.fillStyle = rgba(core, fade); strokePts(g, upI.concat(dnI.reverse())); g.closePath(); g.fill();
        }
      }
      g.restore();
    },
    dispose() {},
  };
}
