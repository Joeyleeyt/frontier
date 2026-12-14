// device 'pin': a white-outlined dot anchored at lon/lat (on the 3D surface when exag > 0); pops in with overshoot.
// beat: {t, device:'pin', at:{lon,lat}, color:'#f3290a', size:26 (logical px), pop:0.32, until:null, out:0.25,
//        label:null (text chip drawn on the 2D overlay above the pin — proves the overlay2d path)}
const TEX = new Map();
function dotTexture(THREE, color) {
  if (TEX.has(color)) return TEX.get(color);
  const S = 128, c = document.createElement('canvas'); c.width = c.height = S;
  const g = c.getContext('2d');
  g.shadowColor = 'rgba(0,0,0,0.35)'; g.shadowBlur = 10; g.shadowOffsetY = 4;
  g.fillStyle = '#ffffff'; g.beginPath(); g.arc(S / 2, S / 2, S * 0.36, 0, Math.PI * 2); g.fill();
  g.shadowColor = 'transparent';
  g.fillStyle = color; g.beginPath(); g.arc(S / 2, S / 2, S * 0.255, 0, Math.PI * 2); g.fill();
  const t = new THREE.CanvasTexture(c); t.colorSpace = THREE.NoColorSpace; t.anisotropy = 4;
  TEX.set(color, t); return t;
}
export function create(beat, ctx) {
  const { THREE } = ctx;
  const at = beat.at || {}, color = beat.color || '#f3290a', size = beat.size || 26;
  const pop = beat.pop || 0.32, out = beat.out ?? 0.25;
  const mat = new THREE.SpriteMaterial({ map: dotTexture(THREE, color), transparent: true, depthTest: false, depthWrite: false, sizeAttenuation: false });
  const sp = new THREE.Sprite(mat); sp.renderOrder = 100; sp.visible = false; sp.frustumCulled = false;
  ctx.scene.add(sp);
  ctx.sfx(beat.sfx || 'pop', beat.t, beat.db ?? -8);
  return {
    update(t) {
      const u = (t - beat.t) / pop;
      let k = u <= 0 ? 0 : ctx.util.eback(Math.min(1, u));
      let a = Math.min(1, Math.max(0, u * 3));
      if (beat.until != null) { const v = ctx.util.seg(t, beat.until, beat.until + out); k *= 1 - ctx.util.ei3(v) * 0.6; a *= 1 - v; }
      sp.visible = k > 0.001 && a > 0.001;
      if (!sp.visible) return;
      sp.position.copy(ctx.surface(at.lon, at.lat, 0));
      const s = ctx.pxToSprite(size * 128 / (128 * 0.72)) * k;      // texture disc spans 72 % of the sprite
      sp.scale.set(s, s, 1);
      mat.opacity = a;
      if (beat.label) {
        const g = ctx.overlay2d, p = ctx.toScreen(sp.position);
        if (!p.visible) return;
        g.save();
        g.globalAlpha = a; g.font = '800 30px Montserrat, "Arial Black", Arial, sans-serif';
        const tw = g.measureText(beat.label).width, w = tw + 36, h = 50, x = p.x - w / 2, y = p.y - size * k - h - 14;
        g.translate(p.x, y + h); g.scale(k, k); g.translate(-p.x, -(y + h));
        g.shadowColor = 'rgba(0,0,0,.35)'; g.shadowBlur = 10; g.shadowOffsetY = 4;
        g.fillStyle = '#1b1d22'; g.beginPath(); g.roundRect(x, y, w, h, 9); g.fill();
        g.shadowColor = 'transparent'; g.lineWidth = 3; g.strokeStyle = '#e9b83a'; g.stroke();
        g.fillStyle = '#ffffff'; g.textAlign = 'center'; g.textBaseline = 'middle'; g.fillText(beat.label, p.x, y + h / 2 + 1);
        g.restore();
      }
    },
    dispose() { ctx.scene.remove(sp); mat.dispose(); },
  };
}
