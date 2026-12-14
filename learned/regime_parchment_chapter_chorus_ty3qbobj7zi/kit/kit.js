/* gen_armada_ktera_rozho_04dd — PARCHMENT CHAPTER CHORUS: "Armáda, která rozhodne, kdo bude vládnout po Kim Čong-unovi"
   
   LEARNED from a viral history documentary (the reference style): the edit treats history as a curated archive on paper.
   Real colourised photographs and monochrome newsreels presented as objects — centred inside parchment-texture mattes,
   or docked inside full-screen maps — with slow zooms and lateral pans doing all movement. Motion graphics arrive only
   at chapter boundaries as minimal statement cards in bold sans on black, then the film returns to the archive. Every
   20-40 seconds a designed device breaks the rhythm: three portraits slide in as vertical panels, a satellite globe
   rotates, a paper-framed still holds while narration names a year. Colour is disciplined: parchment, black, archival
   grain, and one gold reserved for chapter cards and maps. Sound is continuous strings-and-wind bed, no stings except
   on chapter turns.
   
   Types: parchment_mat · chapter_black · leader_triptyc · sat_dive · archive_gate · typed_docket · border_trace ·
          paper_stack · title
   Fonts: Hero Sans (Archivo Black 800), Label Condensed (Barlow Condensed 600), Docket Mono (Courier Prime 700/400),
          Document Serif (EB Garamond italic)
   Everything computed from t alone. */

const C = {
  void: P.ground || '#0B0B0B',
  parchment: P.muted || '#D9C8A9',
  ink: P.ink || '#F5F0E6',
  gold: P.accent || '#C8A24A',
  red: P.accent2 || '#8C2F2A',
  shadow: '#3A2E2B',
  navy: '#0B1420',
  water: '#1E3A8A',
  labelBg: '#E6D7C3',
};

const HERO = "'Hero Sans','Archivo Black',sans-serif";
const LABEL = "'Label Condensed','Barlow Condensed',sans-serif";
const MONO = "'Docket Mono','Courier Prime',monospace";
const SERIF = "'Document Serif','EB Garamond',serif";

const NOM = {
  parchment_mat: 6.0, chapter_black: 5.0, leader_triptyc: 5.0, sat_dive: 8.0, archive_gate: 11.0,
  typed_docket: 6.0, border_trace: 9.0, paper_stack: 6.6, title: 5.5
};

const K = Math.min(1, D / (NOM[S.type] || D));
const B = s => s * K;

function sm(p) {
  p = clamp(p);
  return p * p * (3 - 2 * p);
}

function ss(t, a, b) {
  return sm(seg(t, a, b));
}

function el(tag, css, parent, html) {
  const e = document.createElement(tag);
  if (css) e.style.cssText = css;
  if (html != null) e.innerHTML = html;
  (parent || scene).appendChild(e);
  return e;
}

function str(v) {
  return String(v == null ? '' : v).trim();
}

function arr(v) {
  return Array.isArray(v) ? v : (v == null || v === '' ? [] : [v]);
}

// parchment texture generator
function parchmentCanvas(w, h, seed) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const x = c.getContext('2d');
  
  x.fillStyle = C.parchment;
  x.fillRect(0, 0, w, h);
  
  // subtle texture noise
  const imgData = x.getImageData(0, 0, w, h);
  const data = imgData.data;
  let s = seed || 7;
  for (let i = 0; i < data.length; i += 4) {
    s = (s * 9301 + 49297) % 233280;
    const noise = (s / 233280 - 0.5) * 18;
    data[i] += noise;
    data[i + 1] += noise;
    data[i + 2] += noise;
  }
  x.putImageData(imgData, 0, 0);
  
  // vignette
  const grad = x.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, Math.max(w, h) * 0.7);
  grad.addColorStop(0, 'rgba(0,0,0,0)');
  grad.addColorStop(1, 'rgba(0,0,0,0.08)');
  x.fillStyle = grad;
  x.fillRect(0, 0, w, h);
  
  return c;
}

// 3D satellite terrain pseudo-render
function terrainCanvas(w, h, lat, lon, zoom, seed) {
  const c = document.createElement('canvas');
  c.width = w;
  c.height = h;
  const x = c.getContext('2d');
  
  // simplified terrain colors based on lat/lon
  const s = seed || 7;
  const baseH = ((lat + 90) / 180 * 360) % 360;
  
  // water base
  x.fillStyle = C.water;
  x.fillRect(0, 0, w, h);
  
  // land masses (simplified Korea peninsula shape for this film)
  x.fillStyle = '#2B3A2E';
  x.beginPath();
  const cx = w / 2, cy = h / 2;
  for (let i = 0; i < 60; i++) {
    const angle = (i / 60) * Math.PI * 2;
    const r = 280 + Math.sin(angle * 3 + lat) * 60 + Math.cos(angle * 5 + lon) * 40;
    const px = cx + Math.cos(angle) * r;
    const py = cy + Math.sin(angle) * r * 0.8;
    if (i === 0) x.moveTo(px, py);
    else x.lineTo(px, py);
  }
  x.closePath();
  x.fill();
  
  // terrain shading
  const grad = x.createRadialGradient(cx, cy - 100, 0, cx, cy, 400);
  grad.addColorStop(0, 'rgba(255,255,255,0.12)');
  grad.addColorStop(1, 'rgba(0,0,0,0.3)');
  x.fillStyle = grad;
  x.fillRect(0, 0, w, h);
  
  // grid lines
  x.strokeStyle = 'rgba(200,162,74,0.2)';
  x.lineWidth = 1;
  for (let i = 0; i < 8; i++) {
    x.beginPath();
    x.moveTo(0, i * h / 8);
    x.lineTo(w, i * h / 8);
    x.stroke();
    x.beginPath();
    x.moveTo(i * w / 8, 0);
    x.lineTo(i * w / 8, h);
    x.stroke();
  }
  
  return c;
}

const BUILD = {
  parchment_mat() {
    ground.style.display = 'none';
    document.body.style.background = C.void;
    
    const parch = parchmentCanvas(W, H, S.seed);
    parts.parchBg = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;`);
    parts.parchBg.style.backgroundImage = `url(${parch.toDataURL()})`;
    
    // photo frame: 1450x900 centred, top at y=90
    const fw = 1450, fh = 900;
    parts.frame = el('div', `position:absolute;left:${(W - fw) / 2}px;top:90px;width:${fw}px;height:${fh}px;
      border:3px solid ${C.gold};box-shadow:0 8px 24px ${C.shadow};overflow:hidden;background:#000`);
    
    if (S.photo) {
      parts.photo = el('div', `position:absolute;left:0;top:0;width:${fw}px;height:${fh}px;
        background:url(${S.photo}) center/cover no-repeat`);
      parts.frame.appendChild(parts.photo);
    }
    
    // label bottom-left at x=240 y=860 (safe distance from y=940)
    if (S.label) {
      parts.label = el('div', `position:absolute;left:240px;top:860px;font-family:${LABEL};font-weight:600;
        font-size:52px;text-transform:uppercase;letter-spacing:0.08em;color:${C.ink};text-shadow:0 3px 12px rgba(0,0,0,0.7)`);
      parts.label.textContent = str(S.label);
    }
  },
  
  chapter_black() {
    ground.style.display = 'none';
    document.body.style.background = C.void;
    vig.style.display = 'none';
    
    // statement line at y=450-580
    if (S.statement) {
      parts.statement = el('div', `position:absolute;left:0;top:450px;width:${W}px;text-align:center;
        font-family:${HERO};font-size:180px;font-weight:800;text-transform:uppercase;color:${C.ink};
        line-height:1;letter-spacing:-0.02em;opacity:0`);
      parts.statement.textContent = str(S.statement);
    }
    
    // rule above (80px wide, gold)
    if (S.statement) {
      parts.rule = el('div', `position:absolute;left:${(W - 80) / 2}px;top:420px;width:80px;height:5px;
        background:${C.gold};opacity:0`);
    }
    
    // year at y=650
    if (S.year) {
      parts.year = el('div', `position:absolute;left:0;top:650px;width:${W}px;text-align:center;
        font-family:${LABEL};font-size:72px;font-weight:600;text-transform:uppercase;color:${C.gold};
        letter-spacing:0.12em;opacity:0`);
      parts.year.textContent = str(S.year);
    }
  },
  
  leader_triptyc() {
    ground.style.display = 'none';
    document.body.style.background = C.void;
    
    const pw = 640; // panel width
    const subjects = arr(S.subjects).slice(0, 3);
    const names = arr(S.names).slice(0, 3);
    const queries = arr(S.queries).slice(0, 3);
    
    parts.panels = [];
    for (let i = 0; i < 3; i++) {
      const x = i * pw;
      const panel = el('div', `position:absolute;left:${x}px;top:0;width:${pw}px;height:${H}px;
        background:#000;overflow:hidden`);
      
      const photoSrc = i === 0 ? (S.photo || queries[i]) : queries[i];
      if (photoSrc) {
        const photo = el('div', `position:absolute;left:0;top:0;width:${pw}px;height:${H}px;
          background:url(${photoSrc}) center 30%/cover no-repeat;filter:brightness(0.85) contrast(1.1)`);
        panel.appendChild(photo);
      }
      
      // name plate at bottom
      if (names[i]) {
        const plate = el('div', `position:absolute;left:20px;bottom:160px;right:20px;height:64px;
          background:rgba(11,11,11,0.9);border-top:3px solid ${C.gold};display:flex;align-items:center;justify-content:center`);
        const nameText = el('div', `font-family:${LABEL};font-size:46px;font-weight:700;
          text-transform:uppercase;color:${C.gold};letter-spacing:0.08em;text-shadow:0 2px 8px rgba(0,0,0,0.8)`);
        nameText.textContent = str(names[i]);
        plate.appendChild(nameText);
        panel.appendChild(plate);
      }
      
      panel._index = i;
      parts.panels.push(panel);
    }
  },
  
  sat_dive() {
    ground.style.display = 'none';
    document.body.style.background = C.navy;
    
    const lat = Number(S.lat) || 39.0392;
    const lon = Number(S.lon) || 125.7625;
    
    parts.terrain = terrainCanvas(W, H, lat, lon, 1, S.seed);
    parts.terrainDiv = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px`);
    parts.terrainDiv.style.backgroundImage = `url(${parts.terrain.toDataURL()})`;
    parts.terrainDiv.style.backgroundSize = 'cover';
    parts.terrainDiv.style.backgroundPosition = 'center';
    
    // crosshair at center
    parts.crosshair = el('div', `position:absolute;left:${W / 2 - 16}px;top:${H / 2 - 16}px;width:32px;height:32px;
      border:3px solid ${C.gold};border-radius:50%;opacity:0;
      box-shadow:0 0 16px ${C.gold},inset 0 0 8px rgba(200,162,74,0.4)`);
    
    // place label 520x72 at x=200 y=800
    if (S.place) {
      parts.placeLabel = el('div', `position:absolute;left:200px;top:800px;width:520px;height:72px;
        background:rgba(11,20,32,0.92);border:3px solid ${C.gold};display:flex;align-items:center;
        padding:0 24px;opacity:0;box-shadow:0 4px 16px rgba(200,162,74,0.3)`);
      const labelText = el('div', `font-family:${LABEL};font-size:48px;font-weight:600;
        text-transform:uppercase;color:${C.gold};letter-spacing:0.1em`);
      labelText.textContent = str(S.place);
      parts.placeLabel.appendChild(labelText);
    }
    
    // scale bar bottom-right (above y=940)
    parts.scaleBar = el('div', `position:absolute;right:40px;bottom:150px;width:160px;height:3px;
      background:${C.gold};opacity:0.7`);
    const scaleText = el('div', `position:absolute;right:0;top:-28px;font-family:${LABEL};
      font-size:20px;color:${C.gold};letter-spacing:0.08em`);
    scaleText.textContent = '100 KM';
    parts.scaleBar.appendChild(scaleText);
  },
  
  archive_gate() {
    vig.style.opacity = '0.4';
    
    // 4:3 gate: 1440x1080 centred at x=240
    const gw = 1440, gh = 1080;
    parts.gate = el('div', `position:absolute;left:240px;top:0;width:${gw}px;height:${gh}px;overflow:hidden`);
    
    if (S.frame) {
      parts.footage = el('div', `position:absolute;left:0;top:0;width:${gw}px;height:${gh}px;
        background:url(${S.frame}) center/cover no-repeat;filter:grayscale(0.3) contrast(1.15)`);
      parts.gate.appendChild(parts.footage);
    }
    
    // blurred pillars left and right
    if (S.frame) {
      parts.pillarL = el('div', `position:absolute;left:0;top:0;width:240px;height:${H}px;
        background:url(${S.frame}) center/cover no-repeat;filter:blur(18px) brightness(0.15)`);
      parts.pillarR = el('div', `position:absolute;left:${240 + gw}px;top:0;width:240px;height:${H}px;
        background:url(${S.frame}) center/cover no-repeat;filter:blur(18px) brightness(0.15)`);
    }
    
    // date label at x=250 y=910 (above y=940 safe zone)
    if (S.date) {
      parts.dateLabel = el('div', `position:absolute;left:250px;top:910px;font-family:${MONO};
        font-size:36px;font-weight:400;text-transform:uppercase;color:${C.parchment};
        text-shadow:0 2px 6px rgba(0,0,0,0.8);letter-spacing:0.05em`);
      parts.dateLabel.textContent = str(S.date);
    }
  },
  
  typed_docket() {
    ground.style.display = 'none';
    document.body.style.background = C.void;
    
    const parch = parchmentCanvas(900, 520, S.seed);
    parts.card = el('div', `position:absolute;left:510px;top:280px;width:900px;height:520px;
      box-shadow:0 12px 36px rgba(0,0,0,0.6);opacity:0`);
    parts.card.style.backgroundImage = `url(${parch.toDataURL()})`;
    
    // typed lines starting x=580
    const lines = [
      { text: str(S.number), size: 56, y: 120 },
      { text: str(S.context), size: 36, y: 200 },
      { text: '', size: 36, y: 260 }
    ];
    
    parts.lines = [];
    lines.forEach((line, i) => {
      if (!line.text) return;
      const l = el('div', `position:absolute;left:70px;top:${line.y}px;font-family:${MONO};
        font-size:${line.size}px;font-weight:${i === 0 ? 700 : 400};text-transform:uppercase;
        color:${C.shadow};opacity:0;letter-spacing:0.02em`, parts.card);
      l.textContent = line.text;
      l._index = i;
      parts.lines.push(l);
    });
    
    // stamp box 150x60 at x=730 y=410 (relative to card)
    if (S.stamp) {
      parts.stamp = el('div', `position:absolute;right:20px;bottom:20px;width:150px;height:60px;
        border:3px solid ${C.red};display:flex;align-items:center;justify-content:center;
        transform:rotate(-8deg);opacity:0`);
      const stampText = el('div', `font-family:${MONO};font-size:18px;font-weight:700;
        text-transform:uppercase;color:${C.red};letter-spacing:0.06em`);
      stampText.textContent = str(S.stamp);
      parts.stamp.appendChild(stampText);
      parts.card.appendChild(parts.stamp);
    }
  },
  
  border_trace() {
    ground.style.display = 'none';
    document.body.style.background = C.navy;
    
    // dark map base
    parts.mapBg = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;
      background:${C.navy}`);
    
    // simplified map with water and land
    const mapCanvas = document.createElement('canvas');
    mapCanvas.width = W;
    mapCanvas.height = H;
    const ctx = mapCanvas.getContext('2d');
    
    ctx.fillStyle = C.water;
    ctx.fillRect(0, 0, W, H);
    
    ctx.fillStyle = '#1A2A1E';
    // simplified Korea peninsula
    ctx.beginPath();
    ctx.moveTo(400, 200);
    ctx.quadraticCurveTo(600, 150, 800, 200);
    ctx.quadraticCurveTo(900, 400, 850, 700);
    ctx.quadraticCurveTo(700, 900, 500, 880);
    ctx.quadraticCurveTo(300, 850, 350, 600);
    ctx.quadraticCurveTo(320, 400, 400, 200);
    ctx.closePath();
    ctx.fill();
    
    parts.mapBg.style.backgroundImage = `url(${mapCanvas.toDataURL()})`;
    
    // border line SVG (will be drawn)
    parts.borderSvg = el('div', `position:absolute;left:0;top:0;width:${W}px;height:${H}px;pointer-events:none`);
    parts.borderSvg.innerHTML = `<svg width="${W}" height="${H}" style="position:absolute;left:0;top:0">
      <path id="borderPath" d="M 350 540 L 1520 540" fill="none" stroke="${C.gold}" stroke-width="6" 
        stroke-dasharray="2520" stroke-dashoffset="2520"/>
    </svg>`;
    
    // endpoint labels
    const labels = [str(S.start || 'Start'), str(S.end || 'End')];
    parts.labels = [];
    
    if (labels[0]) {
      parts.labelStart = el('div', `position:absolute;left:180px;top:500px;padding:14px 28px;
        background:rgba(11,20,32,0.95);border-left:4px solid ${C.gold};opacity:0;box-shadow:0 4px 16px rgba(0,0,0,0.6)`);
      const t = el('div', `font-family:${LABEL};font-size:48px;font-weight:600;text-transform:uppercase;
        color:${C.gold};letter-spacing:0.08em`);
      t.textContent = labels[0];
      parts.labelStart.appendChild(t);
      parts.labels.push(parts.labelStart);
    }
    
    if (labels[1]) {
      parts.labelEnd = el('div', `position:absolute;right:180px;top:500px;padding:14px 28px;
        background:rgba(11,20,32,0.95);border-right:4px solid ${C.gold};opacity:0;box-shadow:0 4px 16px rgba(0,0,0,0.6)`);
      const t = el('div', `font-family:${LABEL};font-size:48px;font-weight:600;text-transform:uppercase;
        color:${C.gold};letter-spacing:0.08em`);
      t.textContent = labels[1];
      parts.labelEnd.appendChild(t);
      parts.labels.push(parts.labelEnd);
    }
  },
  
  paper_stack() {
    ground.style.display = 'none';
    document.body.style.background = C.void;
    
    // three parchment sheets fanned
    const sw = 1100, sh = 760;
    parts.sheets = [];
    
    for (let i = 0; i < 3; i++) {
      const offset = (2 - i) * 40;
      const parch = parchmentCanvas(sw, sh, S.seed + i);
      const sheet = el('div', `position:absolute;left:${410 + offset}px;top:${160 + offset}px;
        width:${sw}px;height:${sh}px;box-shadow:0 8px 24px rgba(0,0,0,0.4);opacity:0`);
      sheet.style.backgroundImage = `url(${parch.toDataURL()})`;
      sheet._index = i;
      parts.sheets.push(sheet);
    }
    
    // document photo inset 700x460 on front sheet
    if (S.photo) {
      parts.docPhoto = el('div', `position:absolute;left:610px;top:320px;width:700px;height:460px;
        background:url(${S.photo}) center/contain no-repeat;filter:sepia(0.2) contrast(1.1);opacity:0`);
    }
    
    // red seal 90px on front sheet
    parts.seal = el('div', `position:absolute;left:1200px;top:780px;width:90px;height:90px;
      border-radius:50%;background:${C.red};box-shadow:0 4px 12px rgba(140,47,42,0.6);opacity:0`);
    
    // document heading
    if (S.heading) {
      parts.heading = el('div', `position:absolute;left:610px;top:260px;font-family:${SERIF};
        font-size:40px;font-style:italic;color:${C.shadow};opacity:0`);
      parts.heading.textContent = str(S.heading);
    }
  },
  
  title() {
    ground.style.display = 'none';
    document.body.style.background = C.void;
    
    const lines = [str(S.line1), str(S.line2), str(S.line3)].filter(l => l);
    parts.titleLines = [];
    
    lines.forEach((line, i) => {
      const t = el('div', `position:absolute;left:0;width:${W}px;text-align:center;
        top:${360 + i * 120}px;font-family:${HERO};font-size:110px;font-weight:800;
        text-transform:uppercase;color:${C.ink};line-height:1;letter-spacing:-0.02em;opacity:0`);
      t.textContent = line;
      t._index = i;
      parts.titleLines.push(t);
    });
    
    // small rule above
    parts.rule = el('div', `position:absolute;left:${(W - 80) / 2}px;top:320px;width:80px;height:4px;
      background:${C.gold};opacity:0`);
  }
};

const FRAME = {
  parchment_mat(t) {
    // 0.0-6.0s: photo pushes from scale 1.00 to 1.07
    if (parts.photo) {
      const scale = lerp(1.0, 1.07, ss(t, 0, B(6.0)));
      parts.photo.style.transform = `scale(${scale})`;
    }
  },
  
  chapter_black(t) {
    // 0.4s type cuts in, 3.6-4.2s fades out
    const showP = t >= B(0.4) ? 1 : 0;
    const fadeP = ss(t, B(3.6), B(4.2));
    const opacity = showP * (1 - fadeP);
    
    if (parts.statement) parts.statement.style.opacity = opacity;
    if (parts.rule) parts.rule.style.opacity = opacity;
    if (parts.year) parts.year.style.opacity = opacity;
  },
  
  leader_triptyc(t) {
    // centre panel already present, left slides in 0.0-0.8s, right 0.8-1.6s
    parts.panels.forEach((panel, i) => {
      if (i === 1) {
        panel.style.opacity = '1';
        return;
      }
      
      if (i === 0) {
        const p = ss(t, 0, B(0.8));
        const x = lerp(-640, 0, p);
        panel.style.transform = `translateX(${x}px)`;
        panel.style.opacity = '1';
      }
      
      if (i === 2) {
        const p = ss(t, B(0.8), B(1.6));
        const x = lerp(640, 0, p);
        panel.style.transform = `translateX(${x}px)`;
        panel.style.opacity = '1';
      }
    });
  },
  
  sat_dive(t) {
    // 0.0-8.0s pull-out with rotation, label fades 1.5-2.5s
    const pullP = ss(t, 0, B(8.0));
    const scale = lerp(1.8, 1.0, pullP);
    const rotate = lerp(0, 4, pullP);
    parts.terrainDiv.style.transform = `scale(${scale}) rotate(${rotate}deg)`;
    
    parts.crosshair.style.opacity = clamp(ss(t, B(1.2), B(2.2)));
    
    if (parts.placeLabel) {
      parts.placeLabel.style.opacity = clamp(ss(t, B(1.5), B(2.5)));
    }
  },
  
  archive_gate(t) {
    // 0.0-11.0s lateral drift 0.5%
    if (parts.footage) {
      const drift = Math.sin(t * 0.3) * 0.5;
      parts.footage.style.transform = `translateX(${drift}%)`;
    }
  },
  
  typed_docket(t) {
    // card cuts in at 0.0
    parts.card.style.opacity = clamp(ss(t, 0, B(0.2)));
    
    // lines appear: 0.4s, 1.0s, 1.6s
    const timings = [B(0.4), B(1.0), B(1.6)];
    parts.lines.forEach((line, i) => {
      line.style.opacity = t >= timings[i] ? clamp(ss(t, timings[i], timings[i] + B(0.35))) : 0;
    });
    
    // stamp at 2.0s
    if (parts.stamp) {
      parts.stamp.style.opacity = t >= B(2.0) ? clamp(ss(t, B(2.0), B(2.3))) : 0;
    }
    
    // card pushes slowly 0.0-6.0s
    const scale = lerp(1.0, 1.03, ss(t, 0, B(6.0)));
    parts.card.style.transform = `scale(${scale})`;
    
    // hold card through full duration
    scene.style.opacity = 1;
  },
  
  border_trace(t) {
    // map zoom 0.0-2.5s
    const zoomP = ss(t, 0, B(2.5));
    const scale = lerp(1.04, 1.0, zoomP);
    parts.mapBg.style.transform = `scale(${scale})`;
    
    // line draws 2.5-5.5s
    const drawP = clamp(seg(t, B(2.5), B(5.5)));
    const path = parts.borderSvg.querySelector('#borderPath');
    if (path) {
      const totalLen = 2520;
      path.style.strokeDashoffset = totalLen * (1 - drawP);
    }
    
    // labels fade in 5.5s onwards, 0.4s apart
    parts.labels.forEach((label, i) => {
      const t0 = B(5.5 + i * 0.4);
      label.style.opacity = clamp(ss(t, t0, t0 + B(0.4)));
    });
  },
  
  paper_stack(t) {
    // sheets slide in: rear at 0.0, middle 0.0-0.6s, front 0.3-0.9s
    parts.sheets.forEach((sheet, i) => {
      if (i === 2) {
        sheet.style.opacity = '1';
      } else if (i === 1) {
        const p = ss(t, 0, B(0.6));
        sheet.style.opacity = clamp(p * 2);
      } else if (i === 0) {
        const p = ss(t, B(0.3), B(0.9));
        sheet.style.opacity = clamp(p * 2);
      }
    });
    
    // doc photo push 1.5-5.5s
    if (parts.docPhoto) {
      const showP = ss(t, B(0.9), B(1.5));
      parts.docPhoto.style.opacity = showP;
      
      const scale = lerp(1.0, 1.06, ss(t, B(1.5), B(5.5)));
      parts.docPhoto.style.transform = `scale(${scale})`;
    }
    
    if (parts.seal) {
      parts.seal.style.opacity = clamp(ss(t, B(1.2), B(1.8)));
    }
    
    if (parts.heading) {
      parts.heading.style.opacity = clamp(ss(t, B(1.0), B(1.6)));
    }
    
    // fade out 6.0-6.6s
    const fadeP = ss(t, B(6.0), B(6.6));
    scene.style.opacity = 1 - fadeP;
  },
  
  title(t) {
    // rule fades in
    parts.rule.style.opacity = clamp(ss(t, B(0.2), B(0.8)));
    
    // lines cascade in
    parts.titleLines.forEach((line, i) => {
      const t0 = B(0.6 + i * 0.3);
      line.style.opacity = clamp(ss(t, t0, t0 + B(0.5)));
    });
  }
};

function build() {
  const type = S.type || 'parchment_mat';
  if (BUILD[type]) BUILD[type]();
}

function frame(t) {
  const type = S.type || 'parchment_mat';
  if (FRAME[type]) FRAME[type](t);
}
