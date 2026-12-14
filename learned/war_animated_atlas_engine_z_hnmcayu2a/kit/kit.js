/* gen_the_war_that_cost_51b7 — ANIMATED ATLAS ENGINE
   "The War That Cost Spain Its Empire" (1700-1714)
   
   LEARNED STYLE: A slow, sustained animated-map grammar where borders bleed color, portrait plaques
   rise over territories, speech bubbles voice pivotal lines, and tiny glyphs mark battles—all while
   the camera drifts continuously over a single stylised political map held for 40-80 seconds. */

const C = {
  ground: P.ground || '#05080C',
  ink: P.ink || '#C1BEB1',
  accent: P.accent || '#BB8634',
  accent2: P.accent2 || '#1A568C',
  muted: P.muted || '#505049',
  castile: P.castile || '#BB8634',
  austria: P.austria || '#6F1F2B',
  sea: P.sea || '#1A568C',
  parchment: '#C1BEB1',
  walnut: '#242728'
};

const F_HERO = "'Atlas Hero','Cinzel',Georgia,serif";
const F_LABEL = "'Atlas Label','Oswald','Helvetica Neue',sans-serif";
const F_MONO = "'Atlas Mono','Courier Prime','Courier New',monospace";

const NOM = {
  title: 5.5, living_map: 12.0, ruler_plaque: 6.0, war_glyph: 3.0,
  decree_bubble: 3.5, cold_open_wide: 12.0, dynastic_claim: 10.0, thumbnail_wall: 8.0
};

const K = Math.min(1, D / (NOM[S.type] || D));
const B = s => s * K;
const SM = p => { p = clamp(p); return p * p * (3 - 2 * p); };
const SS = (t, a, b) => SM(seg(t, a, b));

const str = s => String(s == null ? '' : s).trim();
const arr = v => Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
const low = s => str(s).toLowerCase();
const upper = s => str(s).toUpperCase();
const title = s => str(s).split(' ').map(w => w.charAt(0).toUpperCase() + w.slice(1).toLowerCase()).join(' ');

function el(tag, css, parent, html) {
  const e = document.createElement(tag);
  if (css) e.style.cssText = css;
  if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e);
  return e;
}

function txt(parent, text, o = {}) {
  const e = el('div', `position:absolute;white-space:${o.wrap ? 'normal' : 'nowrap'};
    font-family:${o.font || F_HERO};font-weight:${o.weight || 700};font-size:${o.size || 48}px;
    line-height:${o.lh || 1.15};letter-spacing:${o.ls || '0.02em'};
    color:${o.color || C.ink};text-align:${o.align || 'center'};
    text-shadow:${o.shadow || '0 2px 12px rgba(0,0,0,0.6)'};${o.css || ''}`, parent);
  e.textContent = o.case === 'upper' ? upper(text) : o.case === 'title' ? title(text) : str(text);
  return e;
}

function place(e, x, y, ax = 0.5, ay = 0.5) {
  e._x = x; e._y = y; e._ax = ax; e._ay = ay;
  e.style.left = x + 'px'; e.style.top = y + 'px';
  e.style.transform = `translate(${-ax * 100}%, ${-ay * 100}%)`;
}

function moveBy(e, dx, dy, extra = '') {
  e.style.transform = `translate(${-e._ax * 100}%, ${-e._ay * 100}%) translate(${dx}px, ${dy}px)${extra}`;
}

function mapCanvas(w, h) {
  const cv = document.createElement('canvas');
  cv.width = w; cv.height = h;
  const x = cv.getContext('2d');
  
  // Draw stylised terrain base
  const grad = x.createLinearGradient(0, 0, 0, h);
  grad.addColorStop(0, '#1A2633');
  grad.addColorStop(0.5, '#2A3845');
  grad.addColorStop(1, '#1A2633');
  x.fillStyle = grad;
  x.fillRect(0, 0, w, h);
  
  // Add subtle texture
  for (let i = 0; i < 800; i++) {
    const px = rnd() * w, py = rnd() * h;
    x.fillStyle = `rgba(${rnd() > 0.5 ? 255 : 0}, ${rnd() > 0.5 ? 255 : 0}, ${rnd() > 0.5 ? 255 : 0}, ${0.03 + rnd() * 0.05})`;
    x.fillRect(px, py, 1, 1);
  }
  
  return cv;
}

function territoryShape(x, cx, cy, w, h, col, alpha = 1.0) {
  x.fillStyle = col;
  x.globalAlpha = alpha;
  x.beginPath();
  // Organic irregular shape
  const pts = 12;
  for (let i = 0; i <= pts; i++) {
    const a = (i / pts) * Math.PI * 2;
    const r = (0.7 + rnd() * 0.3);
    const px = cx + Math.cos(a) * w * r;
    const py = cy + Math.sin(a) * h * r;
    i === 0 ? x.moveTo(px, py) : x.lineTo(px, py);
  }
  x.closePath();
  x.fill();
  x.globalAlpha = 1.0;
}

function drawGlyph(ctx, kind, x, y, size) {
  ctx.save();
  ctx.strokeStyle = C.accent;
  ctx.lineWidth = 3;
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  
  const s = size / 40;
  ctx.translate(x, y);
  ctx.scale(s, s);
  
  if (kind === 'battle' || kind === 'swords') {
    // Crossed swords
    ctx.beginPath();
    ctx.moveTo(-15, -15); ctx.lineTo(15, 15);
    ctx.moveTo(15, -15); ctx.lineTo(-15, 15);
    ctx.stroke();
    ctx.beginPath();
    ctx.arc(-15, -15, 4, 0, Math.PI * 2);
    ctx.arc(15, -15, 4, 0, Math.PI * 2);
    ctx.stroke();
  } else if (kind === 'coin' || kind === 'money' || kind === 'treasury') {
    // Coin pouch
    ctx.beginPath();
    ctx.arc(0, 5, 12, 0, Math.PI * 2);
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(-8, -5); ctx.lineTo(-10, -10);
    ctx.moveTo(8, -5); ctx.lineTo(10, -10);
    ctx.stroke();
  } else if (kind === 'crown') {
    // Crown
    ctx.beginPath();
    ctx.moveTo(-15, 5); ctx.lineTo(-10, -10); ctx.lineTo(-5, 5);
    ctx.lineTo(0, -10); ctx.lineTo(5, 5); ctx.lineTo(10, -10); ctx.lineTo(15, 5);
    ctx.stroke();
  }
  
  ctx.restore();
}

const BUILDS = {
  title() {
    ground.style.background = `radial-gradient(ellipse 80% 60% at 50% 45%, ${C.ground} 0%, #000000 100%)`;
    
    const l1 = str(S.line1 || S.title || '').split('|')[0] || 'The War';
    const l2 = str(S.line2 || S.title || '').split('|')[1] || 'That Cost Spain Its Empire';
    const era = str(S.era || S.date || '1700-1714');
    
    parts.line1 = txt(scene, l1, { size: 110, weight: 700, case: 'title', css: 'opacity:0' });
    place(parts.line1, 960, 420);
    
    parts.line2 = txt(scene, l2, { size: 110, weight: 700, case: 'title', css: 'opacity:0' });
    place(parts.line2, 960, 560);
    
    parts.era = txt(scene, era, { font: F_MONO, size: 32, weight: 400, color: C.accent, css: 'opacity:0;letter-spacing:0.15em' });
    place(parts.era, 960, 720);
    
    vig.style.background = 'radial-gradient(ellipse 70% 60% at 50% 50%, rgba(0,0,0,0) 40%, rgba(0,0,0,0.8) 100%)';
  },
  
  living_map() {
    const mapW = 2400, mapH = 1600;
    parts.mapCv = mapCanvas(mapW, mapH);
    parts.mapCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;';
    scene.appendChild(parts.mapCv);
    
    const ctx = parts.mapCv.getContext('2d');
    
    // Draw base territories
    parts.territories = arr(S.territories).slice(0, 4);
    parts.colors = arr(S.colors).slice(0, 4);
    
    if (parts.territories.length === 0) {
      parts.territories = ['Castile', 'Aragon', 'Austria'];
      parts.colors = [C.castile, C.austria, C.accent2];
    }
    
    // Territory centers (relative positions)
    parts.terrData = parts.territories.map((name, i) => ({
      name,
      cx: 400 + (i % 2) * 800 + (rnd() - 0.5) * 200,
      cy: 400 + Math.floor(i / 2) * 600 + (rnd() - 0.5) * 200,
      w: 300 + rnd() * 100,
      h: 250 + rnd() * 100,
      col: parts.colors[i] || C.muted
    }));
    
    // Draw initial state
    parts.terrData.forEach(t => {
      territoryShape(ctx, t.cx, t.cy, t.w, t.h, t.col, 0.7);
    });
    
    // Draw borders
    ctx.strokeStyle = C.ink;
    ctx.lineWidth = 2;
    ctx.globalAlpha = 0.3;
    parts.terrData.forEach(t => {
      ctx.beginPath();
      const pts = 12;
      for (let i = 0; i <= pts; i++) {
        const a = (i / pts) * Math.PI * 2;
        const r = (0.7 + (i % 3) * 0.1);
        const px = t.cx + Math.cos(a) * t.w * r;
        const py = t.cy + Math.sin(a) * t.h * r;
        i === 0 ? ctx.moveTo(px, py) : ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.stroke();
    });
    ctx.globalAlpha = 1.0;
    
    // Labels
    parts.labels = parts.terrData.map(t => {
      const lbl = txt(parts.mapCv, t.name, {
        font: F_LABEL, size: 34, weight: 600, case: 'upper',
        color: C.ink, shadow: '0 1px 8px rgba(0,0,0,0.8)'
      });
      place(lbl, t.cx, t.cy);
      return lbl;
    });
    
    vig.style.background = 'radial-gradient(ellipse 75% 70% at 50% 50%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.6) 100%)';
  },
  
  ruler_plaque() {
    const mapW = 2400, mapH = 1600;
    parts.mapCv = mapCanvas(mapW, mapH);
    parts.mapCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;';
    scene.appendChild(parts.mapCv);
    
    const name = str(S.name || S.subject || 'Philip of Anjou');
    const titleStr = str(S.title || S.role || 'King of Spain');
    const loc = str(S.location || 'Madrid');
    
    // Plaque container
    parts.plaque = el('div', 'position:absolute;width:180px;height:280px;opacity:0;', parts.mapCv);
    place(parts.plaque, 1200, 800);
    
    // Portrait
    if (S.photo) {
      parts.portrait = el('div', `width:180px;height:240px;background:url(${S.photo}) center 20%/cover;
        border:6px solid ${C.walnut};box-sizing:border-box;
        filter:sepia(0.3) contrast(1.1);`, parts.plaque);
    } else {
      parts.portrait = el('div', `width:180px;height:240px;background:${C.muted};
        border:6px solid ${C.walnut};box-sizing:border-box;
        display:flex;align-items:center;justify-content:center;
        font-family:${F_HERO};font-size:64px;color:${C.ink};`, parts.plaque);
      parts.portrait.textContent = name.charAt(0);
    }
    
    // Name tag
    parts.nameTag = txt(parts.plaque, name, {
      font: F_HERO, size: 20, weight: 700, case: 'title',
      color: C.ground, shadow: 'none',
      css: `position:absolute;top:244px;left:50%;transform:translateX(-50%);
        background:${C.parchment};padding:4px 12px;width:180px;box-sizing:border-box;`
    });
    
    // Title beneath
    if (titleStr) {
      parts.titleTag = txt(parts.plaque, titleStr, {
        font: F_LABEL, size: 14, weight: 600, case: 'upper',
        color: C.ground, shadow: 'none',
        css: `position:absolute;top:268px;left:50%;transform:translateX(-50%);
          background:${C.muted};padding:2px 8px;`
      });
    }
    
    vig.style.background = 'radial-gradient(ellipse 75% 70% at 50% 50%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.6) 100%)';
  },
  
  war_glyph() {
    const mapW = 2400, mapH = 1600;
    parts.mapCv = mapCanvas(mapW, mapH);
    parts.mapCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;';
    scene.appendChild(parts.mapCv);
    
    const kind = str(S.kind || S.type || 'battle');
    const loc = str(S.location || 'Gibraltar');
    
    // Glyph canvas
    parts.glyphCv = document.createElement('canvas');
    parts.glyphCv.width = mapW;
    parts.glyphCv.height = mapH;
    parts.glyphCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;opacity:0';
    scene.appendChild(parts.glyphCv);
    
    parts.glyphX = 800 + rnd() * 800;
    parts.glyphY = 500 + rnd() * 600;
    parts.glyphKind = kind;
    
    // Location label
    if (loc) {
      parts.locLabel = txt(parts.mapCv, loc, {
        font: F_LABEL, size: 28, weight: 600, case: 'upper',
        color: C.ink, shadow: '0 1px 8px rgba(0,0,0,0.9)'
      });
      place(parts.locLabel, parts.glyphX, parts.glyphY + 60);
    }
    
    vig.style.background = 'radial-gradient(ellipse 75% 70% at 50% 50%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.6) 100%)';
  },
  
  decree_bubble() {
    const mapW = 2400, mapH = 1600;
    parts.mapCv = mapCanvas(mapW, mapH);
    parts.mapCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;';
    scene.appendChild(parts.mapCv);
    
    const line = str(S.line || S.text || 'The throne is mine');
    const speaker = str(S.speaker || '');
    
    // Bubble
    parts.bubble = el('div', 'position:absolute;width:320px;min-height:80px;opacity:0;', parts.mapCv);
    place(parts.bubble, 1400, 600);
    
    // Bubble background with tail
    const bubbleBg = el('div', `position:relative;width:100%;min-height:80px;
      background:${C.parchment};border:3px solid ${C.ground};border-radius:12px;
      padding:16px 20px;box-sizing:border-box;
      box-shadow:0 4px 16px rgba(0,0,0,0.5);`, parts.bubble);
    
    // Tail (simple triangle)
    el('div', `position:absolute;left:-12px;top:50%;transform:translateY(-50%);
      width:0;height:0;border-top:12px solid transparent;border-bottom:12px solid transparent;
      border-right:12px solid ${C.parchment};`, bubbleBg);
    el('div', `position:absolute;left:-16px;top:50%;transform:translateY(-50%);
      width:0;height:0;border-top:14px solid transparent;border-bottom:14px solid transparent;
      border-right:14px solid ${C.ground};`, bubbleBg);
    
    // Text
    parts.bubbleText = txt(bubbleBg, line, {
      font: "'Caveat',cursive", size: 28, weight: 400,
      color: C.ground, shadow: 'none', wrap: true,
      css: 'position:relative;font-style:italic;line-height:1.3;'
    });
    
    vig.style.background = 'radial-gradient(ellipse 75% 70% at 50% 50%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.6) 100%)';
  },
  
  cold_open_wide() {
    if (S.frame) {
      ground.style.backgroundImage = `url(${S.frame})`;
      ground.style.backgroundSize = 'cover';
      ground.style.backgroundPosition = 'center';
    }
    
    const place_str = str(S.place || S.location || '');
    const date_str = str(S.date || S.year || '');
    
    if (place_str || date_str) {
      const stamp = (place_str + (place_str && date_str ? ', ' : '') + date_str).toUpperCase();
      parts.stamp = txt(scene, stamp, {
        font: F_MONO, size: 22, weight: 700, case: 'upper',
        color: C.ink, shadow: '0 2px 10px rgba(0,0,0,0.8)',
        css: 'opacity:0'
      });
      place(parts.stamp, 120, 980, 0, 0.5);
    }
    
    vig.style.background = 'radial-gradient(ellipse 85% 75% at 50% 50%, rgba(0,0,0,0) 40%, rgba(0,0,0,0.7) 100%)';
  },
  
  dynastic_claim() {
    const mapW = 2400, mapH = 1600;
    parts.mapCv = mapCanvas(mapW, mapH);
    parts.mapCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;';
    scene.appendChild(parts.mapCv);
    
    const claimants = arr(S.claimants).slice(0, 2);
    const deceased = str(S.deceased || 'Charles II');
    
    // Dead king at top center
    parts.deadPlaque = el('div', 'position:absolute;width:140px;height:200px;opacity:0;', parts.mapCv);
    place(parts.deadPlaque, 1200, 300);
    
    if (S.deceased_photo) {
      el('div', `width:140px;height:160px;background:url(${S.deceased_photo}) center 20%/cover;
        border:4px solid ${C.walnut};box-sizing:border-box;filter:grayscale(1);opacity:0.6;`, parts.deadPlaque);
    } else {
      el('div', `width:140px;height:160px;background:${C.muted};border:4px solid ${C.walnut};
        box-sizing:border-box;display:flex;align-items:center;justify-content:center;
        font-family:${F_HERO};font-size:48px;color:${C.ink};opacity:0.6;`, parts.deadPlaque).textContent = deceased.charAt(0);
    }
    
    txt(parts.deadPlaque, deceased, {
      font: F_HERO, size: 16, weight: 700, case: 'title',
      color: C.ground, shadow: 'none',
      css: `position:absolute;top:164px;left:50%;transform:translateX(-50%);
        background:${C.parchment};padding:3px 8px;width:140px;box-sizing:border-box;opacity:0.7;`
    });
    
    // Claimants
    parts.claimantPlaques = claimants.map((cl, i) => {
      const x = i === 0 ? 600 : 1800;
      const plaque = el('div', 'position:absolute;width:160px;height:240px;opacity:0;', parts.mapCv);
      place(plaque, x, 900);
      
      const name = str(cl.name || cl.subject || `Claimant ${i + 1}`);
      const rel = str(cl.relation || 'heir');
      
      if (cl.photo || S.photo) {
        el('div', `width:160px;height:200px;background:url(${cl.photo || S.photo}) center 20%/cover;
          border:5px solid ${C.walnut};box-sizing:border-box;filter:sepia(0.3) contrast(1.1);`, plaque);
      } else {
        el('div', `width:160px;height:200px;background:${C.muted};border:5px solid ${C.walnut};
          box-sizing:border-box;display:flex;align-items:center;justify-content:center;
          font-family:${F_HERO};font-size:56px;color:${C.ink};`, plaque).textContent = name.charAt(0);
      }
      
      txt(plaque, name, {
        font: F_HERO, size: 18, weight: 700, case: 'title',
        color: C.ground, shadow: 'none',
        css: `position:absolute;top:204px;left:50%;transform:translateX(-50%);
          background:${C.parchment};padding:3px 10px;width:160px;box-sizing:border-box;`
      });
      
      // Relation label
      const relTag = txt(parts.mapCv, rel, {
        font: F_LABEL, size: 18, weight: 600, case: 'upper',
        color: C.ink, shadow: '0 1px 6px rgba(0,0,0,0.9)'
      });
      place(relTag, x, i === 0 ? 650 : 650);
      plaque._relTag = relTag;
      
      return plaque;
    });
    
    // Connecting lines canvas
    parts.linesCv = document.createElement('canvas');
    parts.linesCv.width = mapW;
    parts.linesCv.height = mapH;
    parts.linesCv.style.cssText = 'position:absolute;left:50%;top:50%;transform-origin:50% 50%;opacity:0';
    scene.appendChild(parts.linesCv);
    
    vig.style.background = 'radial-gradient(ellipse 75% 70% at 50% 50%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.6) 100%)';
  },
  
  thumbnail_wall() {
    if (S.frame) {
      ground.style.backgroundImage = `url(${S.frame})`;
      ground.style.backgroundSize = 'cover';
      ground.style.backgroundPosition = 'center';
    }
    
    // This type is mainly for rapid cuts handled by the engine
    // We just ensure the frame is visible
    vig.style.background = 'radial-gradient(ellipse 80% 70% at 50% 50%, rgba(0,0,0,0) 50%, rgba(0,0,0,0.4) 100%)';
  }
};

const FRAMES = {
  title(t) {
    const p1 = SS(t, B(0.2), B(0.8));
    const p2 = SS(t, B(0.5), B(1.1));
    const p3 = SS(t, B(0.8), B(1.4));
    
    parts.line1.style.opacity = clamp(p1 * 2);
    parts.line1.style.transform = `translate(-50%, -50%) translateY(${(1 - p1) * 40}px)`;
    
    parts.line2.style.opacity = clamp(p2 * 2);
    parts.line2.style.transform = `translate(-50%, -50%) translateY(${(1 - p2) * 40}px)`;
    
    parts.era.style.opacity = clamp(p3 * 2);
    parts.era.style.transform = `translate(-50%, -50%) translateY(${(1 - p3) * 30}px)`;
    
    // Exit
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      scene.style.opacity = 1 - pOut;
    }
  },
  
  living_map(t) {
    // Slow continuous camera drift
    const drift = t * 18;
    const zoom = 1 + t * 0.012;
    const offsetX = -240 + Math.sin(t * 0.15) * 60;
    const offsetY = -300 + Math.cos(t * 0.12) * 40;
    
    parts.mapCv.style.transform = `translate(-50%, -50%) translate(${offsetX + drift}px, ${offsetY}px) scale(${zoom})`;
    
    // Animate territory color shifts (morphing borders)
    if (t > B(2) && parts.terrData) {
      const morphP = seg(t, B(2), D);
      const ctx = parts.mapCv.getContext('2d');
      
      // Redraw with shifting alphas
      const shimmer = Math.sin(t * 1.2) * 0.15 + 0.85;
      parts.terrData.forEach((terr, i) => {
        const phase = (t * 0.8 + i * 0.5) % 3;
        const alpha = 0.5 + Math.sin(phase * Math.PI * 2) * 0.2;
        territoryShape(ctx, terr.cx, terr.cy, terr.w, terr.h, terr.col, alpha * shimmer);
      });
    }
    
    // Fade in
    const pIn = SS(t, 0, B(0.6));
    parts.mapCv.style.opacity = pIn;
    
    // Exit
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      scene.style.opacity = 1 - pOut;
    }
  },
  
  ruler_plaque(t) {
    // Map drift
    const drift = t * 12;
    const zoom = 1 + t * 0.016;
    parts.mapCv.style.transform = `translate(-50%, -50%) translate(${drift}px, 0) scale(${zoom})`;
    parts.mapCv.style.opacity = SM(seg(t, 0, B(0.5)));
    
    // Plaque rises
    const pRise = SS(t, B(0.6), B(1.2));
    parts.plaque.style.opacity = clamp(pRise * 2);
    const rise = (1 - pRise) * 300;
    parts.plaque.style.transform = `translate(-50%, -50%) translateY(${rise}px)`;
    
    // Exit sink
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      parts.plaque.style.transform = `translate(-50%, -50%) translateY(${rise + pOut * 200}px)`;
      parts.plaque.style.opacity = clamp((1 - pOut) * 2);
    }
  },
  
  war_glyph(t) {
    // Map drift
    const drift = t * 15;
    const zoom = 1 + t * 0.014;
    parts.mapCv.style.transform = `translate(-50%, -50%) translate(${drift}px, 0) scale(${zoom})`;
    parts.mapCv.style.opacity = SM(seg(t, 0, B(0.4)));
    
    // Glyph snap-punch appearance
    const pGlyph = SS(t, B(0.15), B(0.3));
    const ctx = parts.glyphCv.getContext('2d');
    ctx.clearRect(0, 0, parts.glyphCv.width, parts.glyphCv.height);
    
    if (pGlyph > 0) {
      const bloom = pGlyph < 0.5 ? (1 - pGlyph * 2) * 20 : 0;
      ctx.shadowBlur = bloom;
      ctx.shadowColor = C.accent;
      drawGlyph(ctx, parts.glyphKind, parts.glyphX, parts.glyphY, 40);
      
      // Pulse
      const pulse = 1 + Math.sin(t * 4) * 0.08;
      parts.glyphCv.style.transform = `translate(-50%, -50%) translate(${drift}px, 0) scale(${zoom * pulse})`;
    }
    
    parts.glyphCv.style.opacity = clamp(pGlyph * 3);
    
    // Exit fade
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      scene.style.opacity = 1 - pOut;
    }
  },
  
  decree_bubble(t) {
    // Map drift
    const drift = t * 10;
    const zoom = 1 + t * 0.013;
    parts.mapCv.style.transform = `translate(-50%, -50%) translate(${drift}px, 0) scale(${zoom})`;
    parts.mapCv.style.opacity = SM(seg(t, 0, B(0.4)));
    
    // Bubble pop in
    const pPop = SS(t, B(0.3), B(0.6));
    parts.bubble.style.opacity = clamp(pPop * 2.5);
    const scale = 0.8 + pPop * 0.2;
    parts.bubble.style.transform = `translate(-50%, -50%) scale(${scale})`;
    
    // Hold
    // Exit fade
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      parts.bubble.style.opacity = clamp((1 - pOut) * 2.5);
    }
  },
  
  cold_open_wide(t) {
    // Very slow push
    const zoom = 1 + t * 0.008;
    ground.style.transform = `scale(${zoom})`;
    ground.style.transformOrigin = '50% 45%';
    
    // Fade in
    const pIn = SS(t, 0, B(1.2));
    ground.style.opacity = pIn;
    
    // Stamp appears late
    if (parts.stamp) {
      const pStamp = SS(t, B(2.0), B(3.0));
      parts.stamp.style.opacity = clamp(pStamp * 1.5);
    }
    
    // Exit
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      scene.style.opacity = 1 - pOut;
    }
  },
  
  dynastic_claim(t) {
    // Map drift
    const drift = t * 8;
    const zoom = 1 + t * 0.015;
    parts.mapCv.style.transform = `translate(-50%, -50%) translate(${drift}px, 0) scale(${zoom})`;
    parts.mapCv.style.opacity = SM(seg(t, 0, B(0.5)));
    
    // Dead king appears first
    const pDead = SS(t, B(0.3), B(0.7));
    parts.deadPlaque.style.opacity = clamp(pDead * 2);
    parts.deadPlaque.style.transform = `translate(-50%, -50%) translateY(${(1 - pDead) * 120}px)`;
    
    // Claimants rise in sequence
    parts.claimantPlaques.forEach((plaq, i) => {
      const pClaim = SS(t, B(0.9 + i * 0.4), B(1.3 + i * 0.4));
      plaq.style.opacity = clamp(pClaim * 2);
      plaq.style.transform = `translate(-50%, -50%) translateY(${(1 - pClaim) * 250}px)`;
      if (plaq._relTag) {
        plaq._relTag.style.opacity = clamp(pClaim * 2);
      }
    });
    
    // Draw connecting lines
    const pLines = SS(t, B(1.5), B(2.0));
    if (pLines > 0 && parts.claimantPlaques.length > 0) {
      const ctx = parts.linesCv.getContext('2d');
      ctx.clearRect(0, 0, parts.linesCv.width, parts.linesCv.height);
      ctx.strokeStyle = C.accent;
      ctx.lineWidth = 4;
      ctx.setLineDash([10, 8]);
      
      const centerX = 1200, centerY = 380;
      
      parts.claimantPlaques.forEach((_, i) => {
        const x = i === 0 ? 600 : 1800;
        const y = 780;
        
        const drawLen = pLines;
        ctx.beginPath();
        ctx.moveTo(x, y);
        const dx = centerX - x, dy = centerY - y;
        ctx.lineTo(x + dx * drawLen, y + dy * drawLen);
        ctx.stroke();
      });
      
      parts.linesCv.style.opacity = pLines;
    }
    
    parts.linesCv.style.transform = `translate(-50%, -50%) translate(${drift}px, 0) scale(${zoom})`;
    
    // Exit
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      scene.style.opacity = 1 - pOut;
    }
  },
  
  thumbnail_wall(t) {
    // Rapid cut effect is handled by engine, we just show the frame
    const pIn = SS(t, 0, B(0.3));
    ground.style.opacity = pIn;
    
    if (t > OUT) {
      const pOut = SS(t, OUT, D);
      scene.style.opacity = 1 - pOut;
    }
  }
};

function build() {
  const builder = BUILDS[S.type];
  if (builder) builder();
  else {
    ground.style.background = C.ground;
    txt(scene, `[${S.type}]`, { size: 48, color: C.ink });
  }
}

function frame(t) {
  const framer = FRAMES[S.type];
  if (framer) framer(t);
}
