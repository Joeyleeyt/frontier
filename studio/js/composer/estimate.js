// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · composer/estimate.js (P1)
// The one estimate line under the composer (and at the foot of Options):
//   ≈ $1.24 · ≈ 35 min render · 10 min video   — the cost breakdown in its tooltip.
// Every number is draft.estimate(), i.e. the classic updateEstimate formula; all of it is labelled ≈. The render time
// is scaled by the Quality dial's rough multiplier (the server's, from what its tier really changes; High 1×).
// Links and photos in the extra instructions add minutes (Frontier watches each one first): beside the line under the
// composer as "+3 min for references"; Options' compact line counts them in its render time and says so in the tooltip.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { esc, fmt, icon } from '../core.js';
import { mmss } from './util.js';
import { draft } from '../draft.js';
import * as V6 from '../v6/estimates.js';

function videoText(e) {
  if (e.source === 'voiceover' && draft.byo) return `${mmss(draft.byo.seconds)} video`;
  if (e.source === 'script') return `≈ ${fmt.mins(e.minutes)} video`;
  return `${fmt.mins(e.minutes)} video`;
}

/** "2 videos and 1 photo" — what Frontier watches before it starts (estimate().refs) */
function refsWhat(r) {
  const bits = [];
  if (r.videos) bits.push(fmt.plural(r.videos, 'video'));
  if (r.photos) bits.push(fmt.plural(r.photos, 'photo'));
  return bits.join(' and ') || 'the linked videos and photos';
}

/** the tooltip: per minute, every line item, and what the number is */
export function breakdownText(e) {
  const lines = [`≈ $${e.perMin.toFixed(2)} per minute of video with the services in your .env`];
  if (e.parts.length) {
    lines.push('');
    for (const p of e.parts) lines.push(`${p.label}  ${p.usd < 0.01 ? '<$0.01' : '$' + p.usd.toFixed(2)}`);
  } else lines.push('Nothing here costs money per minute.');
  if (e.source === 'script') lines.push('', `Length from your script: ${fmt.num(e.words)} words at ${e.wpm} wpm.`);
  if (e.source === 'voiceover') lines.push('', 'Length from your own voiceover.');
  const rl = V6.breakdown(e.style, e.minutes, e.threed);
  if (rl.length) lines.push('', ...rl);
  const q = e.quality;
  if (q && q.mult !== 1) {
    lines.push('', `Quality ${q.level}/10 · ${q.label}: about ${q.mult}× ${rl.length ? 'that' : 'the usual'} render time — a rough estimate, the render shown includes it.`);
  }
  if (e.refs && e.refs.min > 0) lines.push('', `References: + ≈ ${fmt.mins(e.refs.min)} — Frontier watches ${refsWhat(e.refs)} before it starts.`);
  lines.push('', 'An estimate — your Algrow / WaveSpeed / kie dashboards have the real numbers.');
  return lines.join('\n');
}

/** html of the estimate line (+ the Gemini tip when watching footage costs money) */
export function estimateHtml(e, { compact = false } = {}) {
  const tip = breakdownText(e);
  const top = !compact && e.top.length ? `<span class="est-top">(${e.top.map(p => `${esc(p.label.toLowerCase())} $${p.usd.toFixed(2)}`).join(' · ')})</span>` : '';
  const gem = e.gemini != null && !compact
    ? `<a class="est-gem" href="#/models">${icon('zap', 13)}<span>A free GEMINI_API_KEY makes it ≈ $${e.gemini.toFixed(2)}</span></a>` : '';
  // the references' minutes go beside the line (it wraps there on a phone); the line keeps the render without them
  const rm = !compact && e.refs && e.refs.min > 0 ? e.refs.min : 0;
  const render = e.renderMin - rm;
  const refs = rm ? `<span class="est-refs mono" tabindex="0" role="note" data-tip="${esc(`Frontier watches ${refsWhat(e.refs)} before it starts.`)}" data-tip-side="bottom">`
    + `${icon('timer', 13)}<span>+${esc(fmt.mins(rm))} for references</span></span>` : '';
  return `<span class="est-line mono" tabindex="0" role="note" aria-label="Estimate: ${esc(e.money)}, about ${esc(fmt.mins(render))} to render, ${esc(videoText(e))}" data-tip="${esc(tip)}" data-tip-side="bottom">`
    + `<span class="est-usd">${esc(e.money)}</span><span class="est-sep">·</span><span>≈ ${esc(fmt.mins(render))} render</span><span class="est-sep">·</span><span>${esc(videoText(e))}</span>`
    + `${icon('info', 13)}</span>${refs}${top}${gem}${compact ? '' : V6.threedChip(e.style, e.minutes, e.threed)}`;
}
