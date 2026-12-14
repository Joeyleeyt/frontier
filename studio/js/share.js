// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · share.js (P4)
// The render-receipt share card: a 1200×675 PNG drawn with the native Canvas 2D API (never html2canvas — its
// text sits ~10 px low and fonts need inlining). Only real numbers: the length comes from the video file's
// metadata, the cost is Frontier's own estimate and says ≈, the render time is measured on this computer.
//
//   drawShareCard(job) → Promise<HTMLCanvasElement>
//   openShareCard(job) → the modal (preview, Copy image, Download PNG)
//   job = a /api/studio/library row: {slug, title, style, style_label, seconds, est_usd, render_s, auto_look, poster}
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { h, esc, ui, icon, fmt, platform, sleep } from './core.js';
import { jobPoster, posterUrl } from './data.js';

export const CARD_W = 1200, CARD_H = 675;
const UI = '"Geist","Inter",system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
const MONO = '"Geist Mono",ui-monospace,"SF Mono",Consolas,monospace';

function loadImage(src) {
  return new Promise(resolve => {
    if (!src) return resolve(null);
    const img = new Image();
    img.decoding = 'async';
    img.onload = () => resolve(img.naturalWidth ? img : null);
    img.onerror = () => resolve(null);
    img.src = src;
  });
}

/** one full-size frame of the video (same origin → the canvas stays exportable); null when it can't */
function videoFrame(src, at = 5, timeout = 7000) {
  return new Promise(resolve => {
    const v = document.createElement('video');
    v.muted = true; v.preload = 'auto'; v.playsInline = true;
    let done = false, t = 0;
    const end = val => {
      if (done) return;
      done = true;
      clearTimeout(t);
      v.removeAttribute('src');
      try { v.load(); } catch { /* ignore */ }
      resolve(val);
    };
    t = setTimeout(() => end(null), timeout);
    v.addEventListener('loadedmetadata', () => {
      try { v.currentTime = Math.min(at, Math.max(0, (isFinite(v.duration) ? v.duration : at) * 0.1)); } catch { end(null); }
    }, { once: true });
    v.addEventListener('seeked', () => {
      try {
        const c = document.createElement('canvas');
        c.width = v.videoWidth; c.height = v.videoHeight;
        if (!c.width || !c.height) return end(null);
        c.getContext('2d').drawImage(v, 0, 0);
        end(c);
      } catch { end(null); }
    }, { once: true });
    v.addEventListener('error', () => end(null), { once: true });
    v.src = src;
  });
}

/** the sharpest real picture of this video: its thumbnail (1280 px), else a frame of the video, else the poster */
async function bestPicture(job) {
  const thumbs = Array.isArray(job.thumbs) ? job.thumbs : [];
  if (job.slug && thumbs.length) {
    const img = await loadImage(`/f/thumb/${encodeURIComponent(job.slug)}/${encodeURIComponent(thumbs[0])}`);
    if (img) return img;
  }
  if (job.slug) {
    const frame = await videoFrame(`/f/video/${encodeURIComponent(job.slug)}`);
    if (frame) return frame;
  }
  return (await loadImage(job.poster || (job.slug ? jobPoster(job.slug) : ''))) || loadImage(job.style ? posterUrl(job.style) : '');
}

async function fontsReady() {
  if (!document.fonts || !document.fonts.load) return;
  try {
    await Promise.race([
      Promise.all([
        document.fonts.load(`700 160px ${UI}`, '0123456789:'),
        document.fonts.load(`600 52px ${UI}`, 'AaŽžŁłÄäÖöÜüĚěŠš'),
        document.fonts.load(`500 22px ${MONO}`, '0123456789$≈·'),
        document.fonts.load(`500 20px ${UI}`, 'Made with Frontier'),
      ]),
      sleep(2500),
    ]);
  } catch { /* offline: the system font draws it */ }
}

/** the real length: the library's ffprobe value, else the video's own metadata in the browser */
export async function realSeconds(job) {
  if (job && +job.seconds > 0) return +job.seconds;
  if (!job || !job.slug) return null;
  const { videoDuration } = await import('./projects/media.js');
  return videoDuration(`/f/video/${encodeURIComponent(job.slug)}`);
}

function setSpacing(ctx, px) { try { if ('letterSpacing' in ctx) ctx.letterSpacing = `${px}px`; } catch { /* old canvas */ } }

function wrap(ctx, text, maxW, maxLines) {
  const words = String(text || '').split(/\s+/).filter(Boolean);
  const lines = [];
  let cur = '', rest = false;
  for (let i = 0; i < words.length; i++) {
    const next = cur ? `${cur} ${words[i]}` : words[i];
    if (!cur || ctx.measureText(next).width <= maxW) { cur = next; continue; }
    lines.push(cur);
    cur = words[i];
    if (lines.length === maxLines) { rest = true; break; }
  }
  if (!rest && cur) lines.push(cur);
  let fits = !rest && lines.every(l => ctx.measureText(l).width <= maxW);
  if (!fits && lines.length) {                      // the last line ends with … when the title did not fit
    let last = lines[lines.length - 1];
    while (last && ctx.measureText(`${last}…`).width > maxW) last = last.slice(0, -1).trimEnd();
    lines[lines.length - 1] = `${last}…`;
  }
  return { lines, fits };
}

function ellipsize(ctx, text, maxW) {
  let t = String(text || '');
  if (ctx.measureText(t).width <= maxW) return t;
  while (t && ctx.measureText(t + '…').width > maxW) t = t.slice(0, -1);
  return t.trimEnd() + '…';
}

function cover(ctx, img, x, y, w, h0) {
  const nw = img.naturalWidth || img.videoWidth || img.width, nh = img.naturalHeight || img.videoHeight || img.height;
  const r = Math.max(w / nw, h0 / nh);
  const iw = nw * r, ih = nh * r;
  ctx.drawImage(img, x + (w - iw) / 2, y + (h0 - ih) / 2, iw, ih);
}

function chevron(ctx, x, y, size) {
  // Frontier's chevron (the favicon path M4 5 L23.5 16 L4 27 on a 32 grid)
  const k = size / 32;
  const g = ctx.createLinearGradient(x, y, x + size, y + size);
  g.addColorStop(0, '#FFC94D'); g.addColorStop(0.55, '#FF8A1F'); g.addColorStop(1, '#FF5E3A');
  ctx.save();
  ctx.strokeStyle = g; ctx.lineWidth = 6.5 * k; ctx.lineJoin = 'miter'; ctx.lineCap = 'butt';
  ctx.beginPath(); ctx.moveTo(x + 4 * k, y + 5 * k); ctx.lineTo(x + 23.5 * k, y + 16 * k); ctx.lineTo(x + 4 * k, y + 27 * k);
  ctx.stroke();
  ctx.restore();
}

function receiptLine(job) {
  const parts = [];
  const full = String(job.style_label || job.style || '');
  const style = full.includes(' — ') ? full.slice(0, full.indexOf(' — ')) : full;
  if (style) parts.push(String(style));
  if (job.auto_look) parts.push(`✨ ${job.auto_look}`);
  if (+job.render_s > 0) {
    const where = platform.isMac ? 'on my Mac' : platform.isWindows ? 'on my PC' : 'on my computer';
    parts.push(`rendered in ${fmt.mins(job.render_s / 60)} ${where}`);
  }
  if (job.est_usd != null && isFinite(+job.est_usd) && +job.est_usd > 0) parts.push(fmt.usd(+job.est_usd, { approx: true }));
  return parts.join('  ·  ');
}

/** draw the card → canvas (1200×675) */
export async function drawShareCard(job) {
  const [seconds, poster, logo] = await Promise.all([
    realSeconds(job).catch(() => null),
    bestPicture(job).catch(() => null),
    loadImage('/brand/frontier.png'),
    fontsReady(),
  ]);
  const c = document.createElement('canvas');
  c.width = CARD_W; c.height = CARD_H;
  const ctx = c.getContext('2d');
  const W = CARD_W, H = CARD_H, M = 64;

  // ground + the real poster frame, full bleed
  ctx.fillStyle = '#0B0B0D';
  ctx.fillRect(0, 0, W, H);
  if (poster) {
    cover(ctx, poster, 0, 0, W, H);
  } else {
    const g = ctx.createLinearGradient(0, 0, W, H);
    g.addColorStop(0, '#2a1a0c'); g.addColorStop(1, '#0d1426');
    ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  }
  // legibility: a dark wash from the left and from the bottom (the frame stays visible on the right)
  let g = ctx.createLinearGradient(0, 0, W, 0);
  g.addColorStop(0, 'rgba(11,11,13,.94)'); g.addColorStop(0.42, 'rgba(11,11,13,.80)'); g.addColorStop(1, 'rgba(11,11,13,.18)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  g = ctx.createLinearGradient(0, H * 0.42, 0, H);
  g.addColorStop(0, 'rgba(11,11,13,0)'); g.addColorStop(1, 'rgba(11,11,13,.92)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);
  // Frontier's warm ember, bottom-left
  g = ctx.createRadialGradient(0, H, 0, 0, H, 760);
  g.addColorStop(0, 'rgba(255,128,32,.26)'); g.addColorStop(0.5, 'rgba(255,128,32,.07)'); g.addColorStop(1, 'rgba(255,128,32,0)');
  ctx.fillStyle = g; ctx.fillRect(0, 0, W, H);

  // logo, top-left
  if (logo) {
    const lh = 34, lw = logo.naturalWidth * (lh / logo.naturalHeight);
    ctx.drawImage(logo, M - 6, M - 10, lw, lh);
  } else {
    chevron(ctx, M, M - 10, 30);
    ctx.font = `600 24px ${UI}`; ctx.fillStyle = '#EDEDF0'; ctx.textBaseline = 'middle';
    ctx.fillText('Frontier', M + 36, M + 5);
  }

  // the title
  ctx.textBaseline = 'alphabetic';
  ctx.fillStyle = '#EDEDF0';
  const hasLen = seconds != null && seconds > 0;
  const titleMax = hasLen ? 3 : 4;
  let size = hasLen ? 52 : 64, wrapped;
  for (;;) {
    ctx.font = `600 ${size}px ${UI}`;
    setSpacing(ctx, -size * 0.02);
    wrapped = wrap(ctx, job.title || job.slug, 780, titleMax);
    if (wrapped.fits || size <= 34) break;
    size -= 4;
  }
  const lineH = Math.round(size * 1.14);
  let y = M + 64 + size * 0.86;
  for (const line of wrapped.lines) { ctx.fillText(line, M, y); y += lineH; }
  setSpacing(ctx, 0);

  // one large real number: the video's length
  if (hasLen) {
    const big = fmt.dur(seconds);
    ctx.font = `700 172px ${UI}`;
    setSpacing(ctx, -7);
    ctx.fillStyle = '#FFFFFF';
    ctx.fillText(big, M - 6, H - 128);
    const bw = ctx.measureText(big).width;
    setSpacing(ctx, 0);
    ctx.font = `500 22px ${UI}`;
    ctx.fillStyle = 'rgba(237,237,240,.66)';
    ctx.fillText(seconds < 60 ? 'seconds of video' : seconds >= 3600 ? 'hours of video' : 'minutes of video', M + bw + 14, H - 140);
  }

  // the amber rule + the mono receipt line
  g = ctx.createLinearGradient(M, 0, M + 72, 0);
  g.addColorStop(0, '#FFC94D'); g.addColorStop(0.55, '#FF8A1F'); g.addColorStop(1, '#FF5E3A');
  ctx.fillStyle = g;
  ctx.fillRect(M, H - 100, 72, 4);
  ctx.font = `500 22px ${MONO}`;
  ctx.fillStyle = '#C9C9D1';
  const line = receiptLine(job);
  if (line) ctx.fillText(ellipsize(ctx, line, W - 2 * M - 300), M, H - 58);

  // "Made with Frontier", bottom-right
  ctx.font = `500 20px ${UI}`;
  const mark = 'Made with Frontier';
  const mw = ctx.measureText(mark).width;
  ctx.fillStyle = '#EDEDF0';
  ctx.textAlign = 'right';
  ctx.fillText(mark, W - M, H - 58);
  ctx.textAlign = 'left';
  chevron(ctx, W - M - mw - 32, H - 79, 26);
  return c;
}

const toBlob = canvas => new Promise(resolve => canvas.toBlob(b => resolve(b), 'image/png'));

/** the modal: preview, Copy image, Download PNG */
export function openShareCard(job) {
  if (!job) return null;
  const body = h(`<div class="sc">
    <div class="sc-frame"><div class="skeleton sc-sk"></div></div>
    <p class="sc-note">Only real numbers: the length comes from the video file itself${job.est_usd != null ? ', the cost is Frontier’s estimate (≈)' : ''}${+job.render_s > 0 ? ' and the render time was measured on this computer' : ''}.</p>
  </div>`);
  const foot = h(`<div style="display:contents">
    <span class="left subtle mono sc-size">1200 × 675 PNG</span>
    <button type="button" class="btn" data-a="copy" disabled>${icon('copy', 16)}<span>Copy image</span></button>
    <a class="btn primary" data-a="dl" aria-disabled="true" tabindex="-1">${icon('download', 16)}<span>Download PNG</span></a>
  </div>`);
  let url = '', blob = null;
  const m = ui.modal({
    title: 'Share card', subtitle: job.title || '', body, footer: foot, size: 'lg', className: 'sc-modal',
    onClose() { if (url) setTimeout(() => URL.revokeObjectURL(url), 1000); },
  });
  const copyBtn = foot.querySelector('[data-a=copy]'), dl = foot.querySelector('[data-a=dl]');
  drawShareCard(job).then(async canvas => {
    blob = await toBlob(canvas);
    if (!blob) throw new Error('The browser could not make the picture.');
    url = URL.createObjectURL(blob);
    const img = h(`<img alt="${esc(`Share card for ${job.title || job.slug}`)}" width="${CARD_W}" height="${CARD_H}">`);
    img.src = url;
    body.querySelector('.sc-frame').replaceChildren(img);
    dl.href = url;
    dl.download = `${String(job.slug || 'frontier').slice(0, 80)}-share.png`;
    dl.removeAttribute('aria-disabled');
    dl.removeAttribute('tabindex');
    copyBtn.disabled = !(navigator.clipboard && window.ClipboardItem);
    if (copyBtn.disabled) copyBtn.dataset.tip = 'This browser can’t copy pictures — download it instead';
  }).catch(e => {
    body.querySelector('.sc-frame').replaceChildren(ui.empty({ icon: 'alert', title: 'Couldn’t draw the card', text: e.message || String(e) }));
  });
  dl.addEventListener('click', e => {
    if (dl.getAttribute('aria-disabled') === 'true') { e.preventDefault(); return; }
    ui.toast('Share card saved', { kind: 'ok', timeout: 1800, description: dl.download });
  });
  copyBtn.addEventListener('click', async () => {
    if (!blob) return;
    try {
      await navigator.clipboard.write([new window.ClipboardItem({ 'image/png': Promise.resolve(blob) })]);
      ui.toast('Card copied', { kind: 'ok', timeout: 1800, description: 'Paste it into a post.' });
    } catch {
      ui.toast('Couldn’t copy the picture', { kind: 'warn', description: 'Download it instead — some browsers only copy text.' });
    }
  });
  return m;
}
