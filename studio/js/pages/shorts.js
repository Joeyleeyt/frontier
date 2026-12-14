// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · pages/shorts.js — Short-form  #/shorts  ·  #/shorts/<batch>  ·  #/shorts/new
//
// AI-avatar videos in 9:16 for any niche, with or without a product. One calm vertical stepper — Character → Niche &
// topic → Scripts → Video (Robin 2026-10-22: "nejprve ten první krok je vybrat avatar, charakter, pak dál") — where
// only the current step is open and every finished step folds to one line with Edit. Step 2 is value videos about a
// niche's topic (no product) or "Promote a product" (the photos, the brief). Then the batch view: a 9:16 player per
// video (master · ad cut · teaser), its state, Download, Copy caption and what it cost. Below everything: "Your
// short-form batches". A batch made before keeps its product and opens on the same four steps.
//
// Every server call goes through SA (one place, so the JSON shapes are easy to adapt). Long steps (analyse,
// personas, cast, plan, regenerate) run in a background thread on the server; the page polls the batch and shows a
// quiet progress line. The batch on disk is the truth: a reload resumes where it was, a running step included.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { $, $$, h, esc, ls, api, ApiError, bus, router, ui, fmt, icon, clamp, debounce, copyText } from '../core.js';
import { getChannels, poll, jobPoster } from '../data.js';

const enc = encodeURIComponent;
const CUR_KEY = 'fs.shorts.cur';            // the batch being set up (not yet sent to the queue)
const LAST_KEY = 'fs.shorts.last';          // the last settings used — a new batch starts from them
const farKey = id => `fs.shorts.far.${id}`;
const staleKey = id => `fs.shorts.stale.${id}`;
const removedKey = id => `fs.shorts.removed.${id}`;

const MAX_IMAGES = 6;
const MAX_BYTES = 20 * 1024 * 1024;
const IMG_ACCEPT = 'image/png,image/jpeg,image/webp';
const IMG_RE = /^image\/(png|jpeg|webp)$/;
const IMG_EXT = /\.(png|jpe?g|webp)$/i;

const ORDER = ['character', 'topic', 'scripts', 'video'];
const TITLES = { character: 'Character', topic: 'Niche & topic', scripts: 'Scripts', video: 'Video' };
const LENGTHS = [20, 30, 45, 60];
const LANGUAGES = ['English', 'German', 'Spanish', 'French', 'Italian', 'Portuguese', 'Dutch', 'Polish', 'Czech', 'Slovak',
  'Swedish', 'Danish', 'Norwegian', 'Finnish', 'Romanian', 'Hungarian', 'Greek', 'Turkish', 'Ukrainian', 'Russian',
  'Japanese', 'Korean', 'Chinese', 'Hindi', 'Arabic', 'Indonesian', 'Vietnamese'];
const CTAS = [
  { kind: 'follow', label: 'Follow for more' },
  { kind: 'bio', label: 'Link in bio' },
  { kind: 'shop', label: 'Shop cart', product: true },
  { kind: 'comment', label: 'Comment keyword', field: 'Keyword', ph: 'RECIPE' },
  { kind: 'custom', label: 'Custom', field: 'What to say', ph: 'Get yours at mysite.com' },
];
// the calls to action a batch can use: no cart when there is no product
const ctasFor = b => CTAS.filter(c => !c.product || !isTopic(b));
const CAPTIONS = [
  { id: 'editorial', label: 'Editorial' },
  { id: 'punch', label: 'Punch' },
  { id: 'clean', label: 'Clean' },
  { id: 'none', label: 'None' },
];
// classic: full-frame shots | fire: split blocks — the shot on top, white paper with real objects and motion graphics
// below, a wine line between (shorts_fire.py)
const LOOKS = [
  { id: 'classic', label: 'Classic', line: 'Full-frame shots, captions mid-frame' },
  { id: 'fire', label: 'FIRE', line: 'Split screen: the shot on top, white paper with real objects and motion graphics below' },
];
// standard: the studio voice (Eleven v4) lip-synced by the tier's engines | flow: Veo 3.1 speaks every presenter line
// itself and the voice changer makes it the character's one voice (shorts_flow.py — the Google Flow way)
const TALKS = [
  { id: 'standard', label: 'Studio voice', line: 'Eleven v4 voice, lip-synced by the tier\'s engines (HeyGen)' },
  { id: 'flow', label: 'Flow (Veo)', line: 'Veo 3.1 speaks every line itself: natural faces and hands, one voice through the voice changer' },
];
// the voice as if recorded on a phone in a small real room (shorts_room, the final mix only)
const ROOMS = [
  { id: 'off', label: 'Off' },
  { id: 'light', label: 'A little' },
  { id: 'more', label: 'More' },
];
const TIERS = [
  { id: 'lean', label: 'Lean', gets: 'Talking presenter, animated product photos' },
  { id: 'standard', label: 'Standard', gets: 'Adds real AI action shots' },
  { id: 'smart', label: 'Smart', gets: 'Best engines only where they show' },
  { id: 'pro', label: 'Pro', gets: 'Sharper action, lip-synced movement' },
  { id: 'premium', label: 'Premium', gets: 'Best models, two takes each' },
];
// a new batch starts on Smart (the hook and liquids on pro's engines, the rest cheaper); an old batch keeps its own
const DEFAULT_TIER = 'smart';
/** what a new batch takes over from the last one: everything but the budget's tier, so it starts on DEFAULT_TIER —
 *  the user's own cap per video (usd_per_video) carries over, a money limit is never dropped silently */
const carryOver = last => (isObj(last)
  ? { ...last, budget: { ...(isObj(last.budget) ? last.budget : {}), tier: DEFAULT_TIER } } : null);
const EXPORTS = [
  { id: 'master', label: 'Master', file: 'video.mp4' },
  { id: 'ad_cut', label: 'Ad cut', file: 'ad_cut.mp4' },
  { id: 'teaser', label: 'Teaser', file: 'teaser.mp4' },
];
const DEFAULTS = {
  count: 5, seconds: 45, language: 'English', formats: ['auto'],
  cta: { kind: 'bio', text: '' }, caption_style: 'editorial', music: true, ai_label: false,
  budget: { tier: DEFAULT_TIER, usd_per_video: null }, exports: ['master', 'ad_cut', 'teaser'], mix: 'auto',
  voice_room: 'light', look: 'classic', talk_engine: 'standard', reference: {},
};
// reach = pure value, no pitch (comment keyword + follow); sell = the product video; auto = 2 reach : 1 sell from 3
const MIXES = [
  { id: 'auto', label: 'Reach + sell' },
  { id: 'sell', label: 'Sell only' },
  { id: 'reach', label: 'Reach only' },
];
// the settings that shape the scripts: changing one after they were written offers a rewrite (split: lean and
// standard write a talking action as talk + a hands insert, the other tiers as one moving shot)
const SCRIPT_KEYS = ['count', 'seconds', 'language', 'formats', 'cta', 'mix', 'reference', 'split'];
const SPLIT_TIERS = ['lean', 'standard'];
// what a new batch takes over from the last one's settings (its call to action, mix and reference are its own)
const CARRY_KEYS = ['count', 'seconds', 'language', 'formats', 'caption_style', 'music', 'ai_label', 'voice_room', 'look', 'talk_engine', 'budget'];
const mixParam = m => isObj(m) ? `${m.reach}:${m.sell}` : String(m || 'auto');
const trackBadge = c => c && (c.track === 'reach' || c.track === 'sell')
  ? `<span class="badge outline" data-tip="${c.track === 'reach' ? 'Pure value, no pitch' : 'The product video'}">${c.track === 'reach' ? 'Reach' : 'Sell'}</span>` : '';

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// SA — the server, in one place (BUILD_SPEC §8)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const B = id => `/api/shorts/${enc(id)}`;
export const SA = {
  list: signal => api('/api/shorts/batches', { signal }),
  niches: signal => api('/api/shorts/niches', { signal }),
  create: form => api('/api/shorts/batch', { method: 'POST', body: form }),
  character: (id, body) => api(`${B(id)}/character`, { method: 'POST', body }),
  topic: (id, body) => api(`${B(id)}/topic`, { method: 'POST', body }),
  product: (id, form) => api(`${B(id)}/product`, { method: 'POST', body: form }),
  get: (id, signal) => api(B(id), { signal }),
  save: (id, patch) => api(B(id), { method: 'PATCH', body: patch }),
  analyse: (id, force = false) => api(`${B(id)}/analyse`, { method: 'POST', body: force ? { force: true } : {} }),
  personas: id => api(`${B(id)}/personas`, { method: 'POST', body: {} }),
  cast: (id, body) => api(`${B(id)}/cast`, { method: 'POST', body }),
  plan: (id, settings) => api(`${B(id)}/plan`, { method: 'POST', body: { settings } }),
  script: (id, n, body) => api(`${B(id)}/script/${enc(n)}`, { method: 'POST', body }),
  estimate: (q, signal) => api('/api/shorts/estimate?' + new URLSearchParams(q), { signal }),
  run: (id, indexes) => api(`${B(id)}/run`, { method: 'POST', body: { indexes } }),
  reference: (id, form) => api(`${B(id)}/reference`, { method: 'POST', body: form }),
  media: (id, path) => `${B(id)}/media/${String(path || '').replace(/^\/+/, '').split('/').map(enc).join('/')}`,
};
const HEYGEN_STATUS = '/api/studio/heygen';
const HEYGEN_CONNECT = '/api/studio/heygen/connect';

// ── tolerant readers (the server's exact shapes may differ a little; the page never breaks on it) ─────────
const isObj = x => !!x && typeof x === 'object' && !Array.isArray(x);
const num = (...vals) => { for (const v of vals) if (v !== null && v !== undefined && v !== '' && isFinite(+v)) return +v; return null; };
const str = v => (v == null || v === false ? '' : typeof v === 'string' ? v : isObj(v) ? String(v.text || v.line || v.name || v.url || '') : Array.isArray(v) ? v.map(x => str(x)).filter(Boolean).join(', ') : String(v));
const strs = v => (Array.isArray(v) ? v.map(str).filter(Boolean) : typeof v === 'string' ? v.split(/\n+/).map(s => s.trim()).filter(Boolean) : []);
/** {batch:{…}} or the batch itself → the batch (null when the answer carries none) */
function batchFrom(r) {
  if (!isObj(r)) return null;
  if (isObj(r.batch)) return r.batch;
  if (r.id && (r.product || r.settings || r.concepts || r.persona || r.created)) return r;
  return null;
}
const RUN_ST = new Set(['running', 'working', 'busy', 'started', 'queued', 'pending', 'thinking', 'active']);
const DONE_ST = new Set(['done', 'ok', 'ready', 'finished', 'complete', 'completed', 'success']);
const ERR_ST = new Set(['error', 'failed', 'fail', 'errored']);
function normStatus(s) {
  s = String(s || '').toLowerCase();
  return RUN_ST.has(s) ? 'running' : DONE_ST.has(s) ? 'done' : ERR_ST.has(s) ? 'error' : 'idle';
}
/** a long step's state, wherever the batch keeps it: tasks / state / jobs → {status, error, line, progress} */
export function taskOf(b, name) {
  if (!isObj(b)) return null;
  for (const pool of [b.tasks, b.state, b.jobs]) {
    if (!isObj(pool) || pool[name] == null) continue;
    const t = pool[name];
    if (typeof t === 'string') return { status: normStatus(t), error: '', line: '', progress: 0 };
    if (!isObj(t)) continue;
    return { status: normStatus(t.status || t.state), error: str(t.error), line: str(t.line || t.message || t.step),
      progress: clamp(num(t.progress) || 0, 0, 1) };
  }
  return null;
}
const concepts = b => (isObj(b) && Array.isArray(b.concepts) ? b.concepts.filter(isObj) : []);
const cIndex = (c, i) => num(c.index) ?? i + 1;
const prod = b => (isObj(b) && isObj(b.product) ? b.product : {});
const hasProduct = b => { const p = prod(b); return !!(str(p.name || p.title) || str(p.what || p.what_it_is || p.description)); };
const persona = b => (isObj(b) && isObj(b.persona) ? b.persona : null);
const hasPersona = b => { const p = persona(b); return !!(p && (p.image || p.master)); };
/** value videos with no product (a topic card, or a batch that started with its character and has no product yet) */
const isTopic = b => (!isObj(b) ? false : hasProduct(b) ? prod(b).kind === 'topic' : b.mode === 'topic');
/** the Character step's kept choice (or, for a batch from before, its drawn character) */
const charOf = b => (isObj(b) && isObj(b.character) && b.character.source ? b.character : null);
const hasChar = b => !!(charOf(b) || hasPersona(b));
/** the step 2 subject: a topic card or an analysed product */
const hasSubject = b => hasProduct(b);
const cState = c => {
  const s = String((c && (c.state || c.status)) || 'draft').toLowerCase();
  return s === 'rendering' || s === 'running' ? 'running' : DONE_ST.has(s) ? 'done' : ERR_ST.has(s) ? 'error' : s === 'queued' ? 'queued'
    : s === 'removed' ? 'removed' : s === 'writing' ? 'writing' : 'draft';
};
/** in the queue, being made, made or failed (a card stopped by a restart is a draft again) → the batch view */
export const launched = b => concepts(b).some(c => c.slug && ['queued', 'running', 'done', 'error'].includes(cState(c)));
/** a picture of the batch: the server's URL when it gives one, else the media route */
const mediaUrl = (x, fallback = '') => {
  if (isObj(x)) return str(x.url) || (x.path || x.file || x.name ? SA.media(V.id, str(x.path || x.file || `product/${x.name}`)) : fallback);
  const v = str(x);
  return !v ? fallback : /^(\/|https?:|blob:|data:)/.test(v) ? v : SA.media(V.id, v);
};

// product.json fields → the keys they may live under (the first one present wins; edits keep that key)
const PF = {
  name: ['name', 'title', 'product_name'],
  what: ['what', 'what_it_is', 'description', 'summary'],
  who: ['who', 'audience', 'for', 'target'],
  benefits: ['benefits', 'key_benefits'],
  avoid: ['avoid', 'claims_to_avoid', 'avoid_claims', 'risky_claims'],
  // the shop in words first (where = shorts_brief's alias of where_to_buy), then the link: a normalised card always
  // has a cta object, so putting `cta` first showed an empty line whenever the shop had no link ("on Amazon")
  where: ['where', 'where_to_buy', 'cta_url', 'cta', 'url', 'link'],
  price: ['price'],
};
export function pget(p, f) {
  for (const k of PF[f]) if (isObj(p) && p[k] != null && p[k] !== '' && !(Array.isArray(p[k]) && !p[k].length)) return { key: k, val: p[k] };
  return { key: PF[f][0], val: '' };
}
// the Brief's price always shows its currency: the server writes "€24.90" / "19,90 €"; a card analysed before that
// kept "24.90" + currency "EUR" apart, so the sign is put back here for display
const CUR_SIGN = { EUR: '€', USD: '$', GBP: '£', CZK: 'Kč', PLN: 'zł', HUF: 'Ft' };
const HAS_CUR = /[€$£]|kč|zł|\b(eur|euros?|usd|dollars?|gbp|pounds?|czk|pln|chf|sek|dkk|nok|huf|ft|kr)\b/i;
export function priceShown(p) {
  const v = str(pget(p, 'price').val).trim();
  if (!v || !/\d/.test(v) || HAS_CUR.test(v)) return v;
  const code = str(isObj(p) && p.currency).trim().toUpperCase();
  const sign = CUR_SIGN[code];
  const amount = /\d[\d.,]*\d|\d/;                       // "24.90", "1.299,00" — the whole amount
  if (!sign) return /^[A-Z]{3}$/.test(code) ? v.replace(amount, m => `${m} ${code}`) : v;
  if (['CZK', 'PLN', 'HUF'].includes(code) || (code === 'EUR' && /\d,\d/.test(v))) return v.replace(amount, m => `${m} ${sign}`);
  return v.replace(amount, m => sign + m);
}

/** the batch's settings over the defaults (and over the last batch's, for a new one) — always complete and valid */
export function mergedSettings(b, last = null) {
  const s = Object.assign({}, isObj(last) ? last : {}, isObj(b && b.settings) ? b.settings : {});
  const o = { ...DEFAULTS, ...s };
  o.cta = { ...DEFAULTS.cta, ...(isObj(s.cta) ? s.cta : {}) };
  if (!CTAS.some(c => c.kind === o.cta.kind)) o.cta = { kind: o.cta.kind === 'url' ? 'custom' : 'bio', text: str(o.cta.text) };
  o.cta.text = str(o.cta.text).slice(0, 200);
  o.budget = { ...DEFAULTS.budget, ...(isObj(s.budget) ? s.budget : {}) };
  if (!TIERS.some(t => t.id === o.budget.tier)) o.budget.tier = DEFAULT_TIER;
  const cap = num(o.budget.usd_per_video);
  o.budget.usd_per_video = cap != null && cap > 0 ? Math.round(cap * 100) / 100 : null;
  o.count = clamp(Math.round(num(o.count) || DEFAULTS.count), 1, 20);
  o.seconds = LENGTHS.includes(+o.seconds) ? +o.seconds : DEFAULTS.seconds;
  // the batch's own choice, else the language the product was written in, else the last batch's
  o.language = str(b && isObj(b.settings) && b.settings.language) || (b && str(prod(b).language)) || str(isObj(last) && last.language) || DEFAULTS.language;
  o.formats = Array.isArray(o.formats) && o.formats.length ? o.formats.map(String).filter(Boolean) : ['auto'];
  if (o.formats.includes('auto')) o.formats = ['auto'];
  o.caption_style = CAPTIONS.some(c => c.id === String(o.caption_style).toLowerCase()) ? String(o.caption_style).toLowerCase() : 'editorial';
  o.music = o.music !== false;
  o.ai_label = o.ai_label === true;      // off unless asked: the platform's own AI toggle discloses it
  o.voice_room = ROOMS.some(r => r.id === String(o.voice_room)) ? String(o.voice_room) : o.voice_room === false ? 'off' : 'light';
  o.look = LOOKS.some(l => l.id === String(o.look)) ? String(o.look) : 'classic';
  o.talk_engine = TALKS.some(t => t.id === String(o.talk_engine)) ? String(o.talk_engine) : 'standard';
  o.cta.product = o.cta.product === 'dm' ? 'dm' : 'show';
  o.reference = isObj(o.reference) ? { url: str(o.reference.url).slice(0, 500), file: str(o.reference.file), changes: str(o.reference.changes).slice(0, 1500) } : {};
  o.exports = Array.isArray(o.exports) && o.exports.length ? o.exports : DEFAULTS.exports.slice();
  o.mix = isObj(o.mix) && num(o.mix.reach) != null && num(o.mix.sell) != null ? { reach: num(o.mix.reach), sell: num(o.mix.sell) }
    : MIXES.some(m => m.id === o.mix) ? o.mix : 'auto';
  return o;
}

/** an /api/shorts/estimate answer → {per, total, credits} (null where unknown) */
export function normEstimate(d, count) {
  if (!isObj(d)) return { per: null, total: null, credits: null };
  const line = str(d.line);
  const per = num(d.per_video_usd, d.usd_per_video, d.per_video, d.video_usd, isObj(d.video) ? d.video.usd : null, isObj(d.per_video) ? d.per_video.usd : null);
  let total = num(d.total_usd, d.batch_usd, d.usd_total, d.total, isObj(d.batch) ? d.batch.usd : null);
  if (total == null && per != null) total = per * count;
  let credits = num(d.heygen_credits_total, d.total_credits, isObj(d.batch) ? d.batch.heygen_credits : null);
  if (credits == null) {
    const pv = num(d.heygen_credits_per_video, isObj(d.video) ? d.video.heygen_credits : null);
    credits = pv != null ? pv * count : num(d.heygen_credits, d.credits, isObj(d.heygen) ? d.heygen.credits : null);
  }
  return line ? { per, total, credits, line } : { per, total, credits };
}

/** the last `=== Shorts: <step> ===` line of a log → a short step name ('' when there is none) */
const STEP_WORDS = [[/^shots?$/i, 'Shots'], [/voice|tts/i, 'Voice'], [/key ?frame|still|image/i, 'Keyframes'], [/qa|face|check/i, 'Checking'],
  [/presenter|talk|avatar|heygen/i, 'Presenter'], [/action|i2v|b-?roll|shot/i, 'Action shots'], [/lip/i, 'Lip-sync'],
  [/edit|caption|music|assembl/i, 'Edit'], [/export|cut|teaser/i, 'Exports'], [/publish|done|finish/i, 'Finishing'], [/brief|script/i, 'Brief']];
export function stepOf(lines) {
  const arr = Array.isArray(lines) ? lines : [lines];
  for (let i = arr.length - 1; i >= 0; i--) {
    const m = /^\s*=+\s*(?:shorts\s*[:·-]\s*)?(.+?)\s*=+\s*$/i.exec(String(arr[i] || ''));
    if (!m) continue;
    const t = m[1].replace(/\(.*\)$/, '').trim();
    for (const [re, label] of STEP_WORDS) if (re.test(t)) return label;
    return t.charAt(0).toUpperCase() + t.slice(1, 40);
  }
  return '';
}
export const formatName = (id, list) => {
  const f = (list || []).find(x => x && x.id === id);
  const n = f ? str(f.name) : String(id || '').replace(/[_-]+/g, ' ').replace(/^\w/, c => c.toUpperCase());
  return n.replace(/\s*->\s*/g, ' → ');
};
const LANG_CODES = { en: 'English', de: 'German', es: 'Spanish', fr: 'French', it: 'Italian', pt: 'Portuguese', nl: 'Dutch', pl: 'Polish',
  cs: 'Czech', sk: 'Slovak', sv: 'Swedish', da: 'Danish', no: 'Norwegian', fi: 'Finnish', ro: 'Romanian', hu: 'Hungarian', el: 'Greek',
  tr: 'Turkish', uk: 'Ukrainian', ru: 'Russian', ja: 'Japanese', ko: 'Korean', zh: 'Chinese', hi: 'Hindi', ar: 'Arabic', id: 'Indonesian', vi: 'Vietnamese' };
/** 'de' / 'german' / 'German' → 'German' */
const langName = v => { const t = String(v || '').trim(); if (!t) return ''; const c = LANG_CODES[t.toLowerCase()]; return c || t.charAt(0).toUpperCase() + t.slice(1).toLowerCase(); };
const plural = (n, one, many) => `${n} ${n === 1 ? one : (many || one + 's')}`;
const money = v => (v == null ? '—' : fmt.usd(v));
const agoIso = v => { const t = typeof v === 'number' ? v : Date.parse(v || ''); return isFinite(t) ? fmt.ago(t > 1e12 ? t / 1000 : t) : ''; };
const fileSafe = s => String(s || '').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 100) || 'short';
const abortError = () => { const e = new Error('aborted'); e.name = 'AbortError'; return e; };
const isAbort = e => !!(e && e.name === 'AbortError');
function wait(ms, signal) {
  return new Promise((resolve, reject) => {
    if (signal && signal.aborted) { reject(abortError()); return; }
    const on = () => { clearTimeout(t); reject(abortError()); };
    const t = setTimeout(() => { if (signal) signal.removeEventListener('abort', on); resolve(); }, ms);
    if (signal) signal.addEventListener('abort', on, { once: true });
  });
}
const mmss = s => { s = Math.max(0, Math.round(s)); return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`; };
/** query inside the mounted page — null / [] once the page is gone (async work may finish after a route change) */
const q = sel => (V.root ? $(sel, V.root) : null);
/** the address of this page without a re-render — only while the Short-form page is the one on screen */
function setHash(path) {
  if (!V.root || router.current().name !== 'shorts') return;
  try { history.replaceState(null, '', '#' + path); } catch { /* ignore */ }
}
const qa = sel => (V.root ? $$(sel, V.root) : []);

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// page state (module scope; one Short-form page at a time)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const V = {
  root: null, ac: null, ticker: 0, offs: [], timers: [],
  id: '', batch: null, loadErr: null,
  open: 'character', far: 'character', mode: 'steps',  // mode: steps | batch | loading | error
  draft: { files: [], text: '', url: '', offer: '' },
  sel: null, consent: false, voice: null, voiceNote: '',
  who: { archetype: '', setting: '' },               // the character's optional words: who they are, where they film
  subj: 'topic',                                     // step 2: 'topic' (value videos, no product) | 'product'
  tdraft: { niche: '', custom: '', topic: '', notes: '' }, niches: null,
  showSettings: false,                               // Scripts: the settings open above the written scripts
  ctaTouched: false,                                 // the call to action was picked by hand (a product keeps it)
  settings: mergedSettings(null), formats: null, products: null,
  est: new Map(), heygen: null,
  removed: new Set(), stale: false,
  waits: {},                                         // task name → {label, t0, line, progress}
  errs: {},                                          // step id → error message shown in that step
  live: new Map(), statusAt: 0, liveStep: '',
  batches: null, batchesErr: '',
  settingsDirty: false, batchPollT: 0, langTouched: false,
};

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// loading, steps, routing
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function maxAllowed(b) {
  if (!V.id || !hasChar(b)) return 'character';
  if (!hasSubject(b) || !hasPersona(b)) return 'topic';
  if (!concepts(b).length) return 'scripts';
  return 'video';
}
const at = s => ORDER.indexOf(s);
const later = (a, b) => (at(a) >= at(b) ? a : b);
const earlier = (a, b) => (at(a) <= at(b) ? a : b);
function dataFar(b) {
  if (concepts(b).length || (hasSubject(b) && hasPersona(b))) return 'scripts';
  if (hasChar(b)) return 'topic';
  return 'character';
}
function computeFar(b) {
  const stored = V.id ? ls.raw(farKey(V.id), '') : '';
  const want = ORDER.includes(stored) ? stored : 'character';      // a step name from the six-step page: none
  return later(dataFar(b), earlier(want, maxAllowed(b)));
}
function reach(step) {
  if (at(step) > at(V.far)) { V.far = step; if (V.id) ls.setRaw(farKey(V.id), step); }
}

/** a batch from the server → page state. initial: the first read of this batch (settings, picks, voice come from it) */
function takeBatch(b, { initial = false } = {}) {
  if (!isObj(b)) return;
  V.batch = b;
  if (b.id) V.id = String(b.id);
  const fl = Array.isArray(b.formats) ? b.formats : (isObj(b.library) && Array.isArray(b.library.formats) ? b.library.formats : null);
  if (fl && fl.length) V.formats = fl.filter(f => isObj(f) && f.id);
  if (initial) {
    V.settings = mergedSettings(b, b.settings ? null : carryOver(ls.get(LAST_KEY, null)));
    V.langTouched = hasProduct(b);                       // after the analysis the batch's language is the choice
    const p = persona(b), ch = charOf(b);
    const pv = p && isObj(p.voice) && (p.voice.voice_id || p.voice.id) ? p.voice : null;
    V.voice = pv || (ch && isObj(ch.voice) && ch.voice.voice_id ? ch.voice : null);
    V.sel = ch ? selFromChar(ch) : p && hasPersona(b) ? selFromPersona(p) : null;
    V.consent = !!(V.sel && V.sel.source === 'upload');
    V.ctaTouched = !!(isObj(b.settings) && isObj(b.settings.cta) && b.settings.cta.kind && b.settings.cta.kind !== 'follow');
    V.who = { archetype: str(ch ? ch.archetype : p && p.archetype), setting: str(ch ? ch.setting : '') };
    V.subj = hasProduct(b) ? (isTopic(b) ? 'topic' : 'product') : (b.mode === 'product' || (isObj(b.input) && (b.input.text || b.input.url || (b.input.images || []).length)) ? 'product' : 'topic');
    const t = isObj(b.topic) ? b.topic : {};
    const known = (V.niches || b.niches || []).some(n => n.id === t.niche);
    V.tdraft = { niche: t.niche ? (known ? t.niche : 'custom') : '', custom: t.niche && !known ? str(t.niche) : '', topic: str(t.topic), notes: str(t.notes) };
    if (Array.isArray(b.niches) && b.niches.length) V.niches = b.niches;
    let rm = ls.get(removedKey(V.id), []);
    V.removed = new Set(Array.isArray(rm) ? rm.map(Number).filter(isFinite) : []);
    V.stale = ls.raw(staleKey(V.id), '') === '1';
    V.far = computeFar(b);
  } else {
    V.far = later(V.far, dataFar(b));
    if (at(V.far) > at(maxAllowed(b))) V.far = later(dataFar(b), maxAllowed(b));
    // the voice the server matched when it drew the kept character shows on step 1 (a voice the user picked stays)
    const p = persona(b);
    if (p && isObj(p.voice) && p.voice.voice_id && (!V.voice || V.voice.auto) && (!V.sel || V.sel.persisted)) V.voice = p.voice;
  }
}
/** the Character step's kept choice → the page's pick (shown picked, sent again only when changed) */
function selFromChar(ch) {
  return { source: ch.source, avatar_id: str(ch.avatar_id), name: str(ch.name) || (ch.avatar_id ? avName(ch.avatar_id) : 'Your photo'),
    image: str(ch.image_url), persisted: true };
}
function selFromPersona(p) {
  const src = ['library', 'generated', 'upload'].includes(p.source) ? p.source : (p.avatar_id ? 'library' : 'generated');
  // the cast character carries no suggestion index: find its card again (same archetype), so it shows as picked
  let index = num(p.index);
  if (index == null && src === 'generated') {
    const k = suggestions().findIndex(x => str(x.archetype) && str(x.archetype) === str(p.archetype));
    index = k >= 0 ? k : null;
  }
  // a library face is shown by its name ("Priya"), never its raw id ("priya")
  return { source: src, avatar_id: p.avatar_id || '', index, archetype: str(p.archetype), name: str(p.name || p.archetype || (p.avatar_id ? avName(p.avatar_id) : '')),
    image: str(p.image_url) || (p.image ? mediaUrl(p.image) : ''), persisted: true };
}

/** a new batch. keepDraft: photos and words typed before (and not sent yet) stay — leaving the page loses nothing */
function freshBatch({ keepDraft = false } = {}) {
  stopWaits();
  if (!keepDraft) for (const f of V.draft.files) if (f.url) URL.revokeObjectURL(f.url);
  if (V.sel && V.sel.preview) URL.revokeObjectURL(V.sel.preview);
  Object.assign(V, {
    id: '', batch: null, loadErr: null, open: 'character', far: 'character', mode: 'steps',
    draft: keepDraft ? V.draft : { files: [], text: '', url: '', offer: '' }, sel: null, consent: false, voice: null,
    who: { archetype: '', setting: '' }, subj: 'topic', tdraft: { niche: '', custom: '', topic: '', notes: '' }, showSettings: false, ctaTouched: false,
    settings: mergedSettings(null, carryOver(ls.get(LAST_KEY, null))), est: new Map(), removed: new Set(), stale: false,
    errs: {}, live: new Map(), liveStep: '',
  });
  paintStage();
}

async function loadBatch(id) {
  stopWaits();
  Object.assign(V, { id, batch: null, loadErr: null, mode: 'loading', errs: {}, live: new Map(), est: new Map(), liveStep: '' });
  paintStage();
  let b;
  try {
    b = batchFrom(await SA.get(id, V.ac.signal)) || null;
    if (!b) throw new ApiError('Frontier answered without the batch.');
  } catch (e) {
    if (isAbort(e) || V.id !== id) return;
    if (e.status === 404) {
      if (ls.raw(CUR_KEY, '') === id) ls.del(CUR_KEY);
      ui.toast('That batch is not on this computer any more', { kind: 'warn' });
      setHash('/shorts');
      freshBatch();
      return;
    }
    V.loadErr = e; V.mode = 'error';
    paintStage();
    return;
  }
  if (V.id !== id) return;
  takeBatch(b, { initial: true });
  checkVoiceService();
  if (launched(b)) {
    if (ls.raw(CUR_KEY, '') === id) ls.del(CUR_KEY);
    V.mode = 'batch';
  } else {
    ls.setRaw(CUR_KEY, id);
    V.mode = 'steps';
    V.open = V.far;
  }
  paintStage();
  resumeTasks();
  if (V.mode === 'batch') startBatchPoll();
}

/** a step the server is still working on (after a reload, or another tab) → open it and keep waiting */
function resumeTasks() {
  const b = V.batch;
  if (!b || V.mode !== 'steps') return;
  const failed = (n, missing) => { const t = taskOf(b, n); return t && t.status === 'error' && missing ? (t.error || 'That step stopped with an error.') : ''; };
  let m;
  // the character is drawn in its scene by step 2's own task (topic / analyse) or, after a new face, by "cast": every
  // one of them is shown in step 2, where the drawn character is
  const ready = hasSubject(b) && hasPersona(b);
  if ((m = failed('analyse', !hasProduct(b) || !hasPersona(b)))) V.errs.topic = { msg: m, retry: () => startAnalyse() };
  if ((m = failed('topic', !ready))) V.errs.topic = { msg: m, retry: () => startTopic() };
  if ((m = failed('cast', !hasPersona(b)))) V.errs.topic = { msg: m, retry: () => doCast() };
  if ((m = failed('plan', !concepts(b).some(c => cState(c) === 'draft')))) V.errs.scripts = { msg: m, retry: () => planScripts() };
  if (Object.keys(V.errs).length) paintBody();
  const running = n => { const t = taskOf(b, n); return t && t.status === 'running'; };
  if (running('analyse')) { openStep('topic', { focus: false }); waitAnalyse(); return; }
  if (running('topic')) { openStep('topic', { focus: false }); startTopic({ resume: true }); return; }
  if (running('cast')) { openStep('topic', { focus: false }); doCast({ resume: true }); return; }
  if (running('plan')) { openStep('scripts', { focus: false }); planScripts({ resume: true }); return; }
  for (const c of concepts(b)) {
    const n = cIndex(c, 0);
    if (running(`script:${n}`)) regenScript(n, { resume: true });
  }
}

function stopWaits() {
  if (V.ac) V.ac.abort();
  V.ac = new AbortController();
  V.waits = {};
  clearTimeout(V.batchPollT);
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// long steps: start on the server, then poll the batch with a calm progress line
// ═══════════════════════════════════════════════════════════════════════════════════════════════
/**
 * waitTask(name, {done(b), sig(b), label}) → the batch once the background step is over.
 * Done = the task says done, or (no task info) done(b) holds and — with sig — the result differs from before.
 */
async function waitTask(name, { done, sig, sig0 = undefined, label, step, paint, onPoll }) {
  const signal = V.ac.signal, id = V.id;
  const t0 = (V.waits[name] && V.waits[name].t0) || Date.now();
  if (sig && sig0 === undefined) sig0 = sig(V.batch);
  let delay = 1200, fails = 0;
  const mine = { label, t0, line: '', progress: 0, step };
  V.waits[name] = mine;
  (paint || (() => paintWait(step)))();
  try {
    for (;;) {
      await wait(delay, signal);
      if (V.id !== id) throw abortError();
      let b = null;
      try {
        b = batchFrom(await SA.get(id, signal));
        fails = 0;
      } catch (e) {
        if (isAbort(e)) throw e;
        if (e.status === 404) throw new ApiError('This batch is no longer on this computer.', { status: 404 });
        if (++fails >= 6) throw new ApiError('Frontier stopped answering. Is it still running?', { status: 0 });
        mine.line = 'Reconnecting…';
        delay = 3000;
        continue;
      }
      if (!b) continue;
      takeBatch(b);
      if (onPoll) { try { onPoll(b); } catch (e) { console.error(e); } }
      const t = taskOf(b, name);
      const elapsed = Date.now() - t0;
      if (t && t.status === 'error') throw new ApiError(t.error || 'That step stopped with an error.');
      if (t && t.status === 'done') return b;
      if ((!t || t.status === 'idle') && done(b) && (!sig || sig(b) !== sig0 || elapsed > 45000)) return b;
      if (t) { mine.line = t.line || ''; mine.progress = t.progress || 0; }
      // while the server says its thread runs (a dead one is marked error by the server) keep waiting: 20 scripts at
      // 1–5 min of Claude each pass 20 min with nothing wrong. Without that word from the server, stop at 20 min.
      if (elapsed > (t && t.status === 'running' ? 120 : 20) * 60e3) throw new ApiError('This is taking far longer than usual. Check again in a minute.', { status: 408 });
      delay = Math.min(3000, Math.round(delay * 1.2));
    }
  } finally {
    if (V.waits[name] === mine) delete V.waits[name];      // a wait of another batch under the same name stays
  }
}
/** POST that starts a step, then wait. The answer may already carry the result (a quick server).
 *  The progress row shows from the click on, and a second click while it runs does nothing. */
async function runTask(name, start, opts) {
  if (V.waits[name]) return null;
  const before = opts.sig ? opts.sig(V.batch) : undefined;
  const mine = { label: opts.label, t0: Date.now(), line: '', progress: 0, step: opts.step };
  V.waits[name] = mine;
  const drop = () => { if (V.waits[name] === mine) delete V.waits[name]; };
  (opts.paint || (() => paintWait(opts.step)))();
  let r;
  try { r = await start(); }
  catch (e) {
    if (e && e.status === 409 && !isAbort(e)) {             // "already running": follow it instead of failing
      try { mergeAnswer(await SA.get(V.id, V.ac.signal)); } catch { /* the wait below reads it again */ }
      const t0 = taskOf(V.batch, name);
      if (t0 && t0.status === 'running') return waitTask(name, { ...opts, sig0: before });
    }
    drop();
    (opts.paint || (() => paintWait(opts.step)))();
    throw e;
  }
  mergeAnswer(r);
  const t = taskOf(V.batch, name);
  const fresh = !opts.sig || opts.sig(V.batch) !== before;
  if (!(t && t.status === 'running') && opts.done(V.batch) && fresh) { drop(); return V.batch; }
  return waitTask(name, { ...opts, sig0: before });
}
/** whatever a POST answered → merged into the batch we hold */
function mergeAnswer(r) {
  if (!isObj(r)) return;
  const b = batchFrom(r);
  if (b) { takeBatch(b); return; }
  if (!V.batch) return;
  const nb = { ...V.batch };
  if (Array.isArray(r.personas)) nb.personas = r.personas;
  if (Array.isArray(r.concepts)) nb.concepts = r.concepts;
  if (isObj(r.persona)) nb.persona = r.persona;
  if (isObj(r.product)) nb.product = r.product;
  if (isObj(r.settings)) nb.settings = r.settings;
  if (isObj(r.tasks)) nb.tasks = { ...(nb.tasks || {}), ...r.tasks };
  const c = isObj(r.concept) ? r.concept : (r.index != null && (r.hook || r.script || r.beats) ? r : null);
  if (c) {
    const list = concepts(nb).slice();
    const i = list.findIndex((x, k) => cIndex(x, k) === num(c.index));
    if (i >= 0) list[i] = { ...list[i], ...c }; else list.push(c);
    nb.concepts = list;
  }
  takeBatch(nb);
}
function stepError(step, e, retry) {
  if (isAbort(e)) return;
  V.errs[step] = { msg: (e && e.message) || String(e), retry };
  if (V.open === step) paintBody();
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// page
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function pageHtml() {
  return `<div class="page sf">
    <header class="page-head">
      <div class="ph-icon">${icon('zap', 20)}</div>
      <div class="ph-text"><h1>Short-form</h1><p>AI-avatar videos for TikTok, Reels and Shorts — any niche, with or without a product.</p></div>
      <div class="ph-actions"><a class="btn sm sf-new" href="#/shorts/new" hidden>${icon('plus', 16)}<span>New batch</span></a></div>
    </header>
    <div class="sf-stage"></div>
    <section class="sf-list" aria-labelledby="sfListH" hidden>
      <div class="section-head"><h2 id="sfListH">Your short-form batches</h2></div>
      <div class="sf-list-body"></div>
    </section>
  </div>`;
}

function paintStage() {
  const stage = V.root && q('.sf-stage');
  if (!stage) return;
  const nb = q('.sf-new');
  if (nb) nb.hidden = !V.id;
  if (V.mode === 'loading') {
    stage.replaceChildren(h(`<div class="card pad sf-loading" aria-busy="true">${ui.skeleton('line', 4).outerHTML}</div>`));
    return;
  }
  if (V.mode === 'error') {
    stage.replaceChildren(ui.empty({ icon: 'alert', title: 'This batch did not load', text: (V.loadErr && V.loadErr.message) || 'Unknown error',
      action: { label: 'Try again', icon: 'refresh', fn: () => loadBatch(V.id) } }));
    return;
  }
  if (V.mode === 'batch') {
    stage.replaceChildren(batchView());
    const face = q('.sf-bv-face');
    if (face) face.addEventListener('error', () => face.remove(), { once: true });
    paintVideos();
    return;
  }
  stage.replaceChildren(h(`<ol class="sf-steps" aria-label="Steps">${ORDER.map(s => `<li class="sf-step" data-step="${s}" aria-labelledby="sf-h-${s}">
      <div class="sf-head"></div><div class="sf-body" id="sf-body-${s}" hidden></div></li>`).join('')}</ol>`));
  paintHeads();
  paintBody();
}

function stepSummary(s) {
  const b = V.batch, st = V.settings;
  if (s === 'character') {
    const n = V.sel ? (V.sel.name || V.sel.archetype || 'Your photo') : '';
    const v = V.voice ? str(V.voice.name || V.voice.voice_name) : '';
    return [n, V.who.archetype, v && `voice ${v.split(' - ')[0]}`].filter(Boolean).join(' · ');
  }
  if (s === 'topic') {
    if (!hasSubject(b)) {
      const t = taskOf(b, 'topic') || taskOf(b, 'analyse');
      return t && t.status === 'running' ? 'Writing…' : '';
    }
    const p = prod(b);
    if (isTopic(b)) return [str(p.niche_name || p.category), str(pget(p, 'name').val)].filter(Boolean).join(' · ');
    return [str(pget(p, 'name').val), 'product'].filter(Boolean).join(' · ');
  }
  if (s === 'scripts') {
    const n = keptConcepts().length;
    const f = st.formats.includes('auto') ? 'Mix' : plural(st.formats.length, 'format');
    return n ? `${plural(n, 'script')} · ${st.seconds} s · ${st.language}` : `${st.count} × ${st.seconds} s · ${st.language} · ${f}`;
  }
  if (s === 'video') {
    const t = TIERS.find(x => x.id === st.budget.tier) || TIERS.find(x => x.id === DEFAULT_TIER);
    const e = V.est.get(estKey(t.id));
    const per = st.budget.usd_per_video || (e && e.value && e.value.per);
    return [t.label, per != null ? `≤ ${fmt.usd(per)} a video` : ''].filter(Boolean).join(' · ');
  }
  return '';
}

function paintHeads() {
  if (!V.root || V.mode !== 'steps') return;
  for (const li of qa('.sf-step')) {
    const s = li.dataset.step, i = at(s);
    const cur = s === V.open, reachable = at(s) <= at(V.far);
    const state = cur ? 'current' : reachable ? 'done' : 'todo';
    li.dataset.state = state;
    if (cur) li.setAttribute('aria-current', 'step'); else li.removeAttribute('aria-current');
    const sum = cur ? '' : stepSummary(s);
    const busy = Object.values(V.waits).some(w => w.step === s);
    const head = $('.sf-head', li);
    const hadFocus = head.contains(document.activeElement) && document.activeElement.classList.contains('sf-edit');
    head.innerHTML = `<span class="sf-num" aria-hidden="true">${state === 'done' && !busy ? icon('check', 14) : busy ? '<span class="spinner"></span>' : i + 1}</span>
      <h2 class="sf-title" id="sf-h-${s}" tabindex="-1">${esc(TITLES[s])}</h2>
      ${sum ? `<span class="sf-sum truncate" title="${esc(sum)}">${esc(sum)}</span>` : '<span class="spacer"></span>'}
      ${state === 'done' ? `<button type="button" class="btn ghost xs sf-edit" data-act="open" data-step="${s}" aria-label="${at(s) === at(V.far) ? 'Open' : 'Edit'} ${esc(TITLES[s])}">${at(s) === at(V.far) ? 'Open' : 'Edit'}</button>` : ''}`;
    if (hadFocus) { const b = $('.sf-edit', head); if (b) b.focus({ preventScroll: true }); }
  }
}

function openStep(s, { focus = true } = {}) {
  if (!ORDER.includes(s)) return;
  if (at(s) > at(V.far)) s = V.far;
  V.open = s;
  reach(s);
  paintHeads();
  paintBody();
  if (focus) {
    const t = q(`#sf-h-${s}`);
    if (t) { t.focus({ preventScroll: true }); t.closest('.sf-step').scrollIntoView({ block: 'nearest', behavior: 'smooth' }); }
  }
}
function next(from) { const i = at(from); if (i < ORDER.length - 1) { reach(ORDER[i + 1]); openStep(ORDER[i + 1]); } }

const BODIES = {};
function paintBody() {
  if (!V.root || V.mode !== 'steps') return;
  for (const s of ORDER) {
    const body = q(`#sf-body-${s}`);
    if (!body) continue;
    if (s !== V.open) { if (!body.hidden) { body.hidden = true; body.replaceChildren(); } continue; }
    body.hidden = false;
    const html = BODIES[s]();
    const keep = captureFocus(body);
    body.replaceChildren(h(`<div class="sf-inner">${html}</div>`));
    after[s] && after[s](body);
    restoreFocus(body, keep);
  }
}
const after = {};
function captureFocus(box) {
  const a = document.activeElement;
  if (!a || !box.contains(a)) return null;
  return a.dataset.fk || a.id || null;
}
function restoreFocus(box, k) {
  if (!k) return;
  const el = box.querySelector(`[data-fk="${CSS.escape(k)}"]`) || (document.getElementById(k) && box.contains(document.getElementById(k)) ? document.getElementById(k) : null);
  if (el) el.focus({ preventScroll: true });
}

function errHtml(step) {
  const e = V.errs[step];
  if (!e) return '';
  return `<div class="callout err sf-err" role="alert">${icon('alert-circle', 18)}<div class="callout-body"><p>${esc(e.msg)}</p>
    ${e.retry ? `<p class="fix"><button type="button" class="btn xs" data-act="retry" data-step="${step}">${icon('refresh', 14)}<span>Try again</span></button></p>` : ''}</div></div>`;
}
/** the progress row of a task (by its name), or of whatever runs in a step (by the step's id) */
function waitHtml(key) {
  const w = V.waits[key] ? [key, V.waits[key]] : Object.entries(V.waits).find(([, x]) => x.step === key);
  if (!w) return '';
  const [name, x] = w;
  return `<div class="sf-wait" role="status" data-task="${esc(name)}"><span class="spinner"></span>
    <span class="sf-wait-l">${esc(x.label)}</span><span class="sf-wait-t mono">${mmss((Date.now() - x.t0) / 1000)}</span>
    <span class="sf-wait-x subtle truncate">${esc(x.line || '')}</span></div>`;
}
function paintWait(step) {
  if (V.open === step) paintBody();
  paintHeads();
}
/** once a second: the elapsed time and the server's line on every progress row */
function tick() {
  if (!V.root) return;
  for (const el of qa('.sf-wait[data-task]')) {
    const w = V.waits[el.dataset.task];
    if (!w) continue;
    const t = $('.sf-wait-t', el), x = $('.sf-wait-x', el);
    if (t) t.textContent = mmss((Date.now() - w.t0) / 1000);
    if (x && x.textContent !== (w.line || '')) x.textContent = w.line || '';
  }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// 1 · Character — a presenter from the library or your own photo, who they are, where they film · the voice
// ═══════════════════════════════════════════════════════════════════════════════════════════════
// Robin 2026-10-22: the studio starts with the character, not the product. The pick is only kept here (POST
// /character); step 2 draws it in the scene its topic or product calls for.
const suggestions = () => (Array.isArray(V.batch && V.batch.personas) ? V.batch.personas : (Array.isArray(V.batch && V.batch.suggestions) ? V.batch.suggestions : [])).filter(isObj).slice(0, 3);
const avThumb = id => `/api/studio/avatar/${enc(id)}.jpg?w=360`;
const avName = id => String(id || '').replace(/[-_]+/g, ' ').replace(/(^|\s)\S/g, c => c.toUpperCase());

BODIES.character = () => {
  const s = V.sel;
  const busy = !!V.waits.character;
  const lib = s && s.source === 'library';
  const up = s && s.source === 'upload';
  const ai = s && s.source === 'generated';             // an older batch's character, drawn from one of its AI picks
  const libImg = lib && s.avatar_id ? avThumb(s.avatar_id) : (lib && s.image) || '';
  const upImg = up ? (s.preview || s.image) : '';
  return `${errHtml('character')}
    <p class="sf-lead">Who presents your videos? The niche and topic — or a product — come next.</p>
    <div class="sf-pcs" role="radiogroup" aria-label="Character">
      ${ai ? `<button type="button" class="sf-pc" role="radio" aria-checked="true" tabindex="0" data-fk="pc-ai">
        <span class="sf-pc-img">${s.image ? `<img src="${esc(s.image)}" alt="" loading="lazy" decoding="async">` : `<span class="sf-pc-ph">${icon('user', 22)}</span>`}
          <span class="badge accent sf-pc-ai">${icon('sparkles', 12)}AI pick</span></span>
        <span class="sf-pc-t"><b>${esc(s.name || s.archetype || 'Your character')}</b><small>This batch’s character</small></span></button>` : ''}
      <button type="button" class="sf-pc sf-pc-lib" role="radio" aria-checked="${!!lib}" tabindex="${lib || !s ? 0 : -1}" data-act="pick-lib" data-fk="pc-lib">
        <span class="sf-pc-img">${libImg ? `<img src="${esc(libImg)}" alt="" loading="lazy" decoding="async">` : `<span class="sf-pc-ph">${icon('users', 22)}</span>`}</span>
        <span class="sf-pc-t"><b>${lib ? esc(s.name || avName(s.avatar_id)) : 'Presenter library'}</b><small>${lib ? 'From the library · change' : 'Pick a ready face'}</small></span></button>
      <label class="sf-pc sf-pc-up" role="radio" aria-checked="${!!up}" tabindex="${up ? 0 : -1}" data-fk="pc-up">
        <input type="file" class="sr-only sf-upfile" accept="${IMG_ACCEPT}" tabindex="-1" aria-hidden="true">
        <span class="sf-pc-img">${upImg ? `<img src="${esc(upImg)}" alt="" decoding="async">` : `<span class="sf-pc-ph">${icon('upload', 22)}</span>`}</span>
        <span class="sf-pc-t"><b>Your own photo</b><small>${up ? 'Uploaded · change' : 'A face you may use'}</small></span></label>
    </div>
    ${up ? `<label class="sf-consent"><input type="checkbox" data-act="consent" data-fk="consent"${V.consent ? ' checked' : ''}><span>I have this person’s consent to use their face.</span></label>` : ''}
    <div class="sf-grid2">
      <div class="field"><label class="field-label" for="sfWho">Who they are <span class="opt">optional</span></label>
        <input id="sfWho" class="input" data-who="archetype" data-fk="who" maxlength="120" autocomplete="off" placeholder="A calm travel blogger" value="${esc(V.who.archetype)}"></div>
      <div class="field"><label class="field-label" for="sfWhere">Where they film <span class="opt">optional</span></label>
        <input id="sfWhere" class="input" data-who="setting" data-fk="where" maxlength="200" autocomplete="off" placeholder="A place that fits the topic" value="${esc(V.who.setting)}"></div>
    </div>
    <div class="sf-voice">${voiceLineHtml()}</div>
    ${busy ? waitHtml('character') : ''}
    <div class="sf-actions"><button type="button" class="btn primary" data-act="char-next" data-fk="char-next"${busy ? ' disabled' : ''}>Continue</button>
      <span class="sf-hint subtle" aria-live="polite"></span></div>`;
};
after.character = body => {
  getChannels().catch(() => {});                     // the presenter library needs it: warm it before the click
  for (const img of $$('.sf-pc-img img', body)) img.addEventListener('error', () => img.replaceWith(h(`<span class="sf-pc-ph">${icon('user', 22)}</span>`)), { once: true });
};
/** why Frontier matched this voice to the character (persona.voice_cast.reason), for an auto voice only */
function voiceWhy(v) {
  if (!v || !v.auto) return '';
  const id = str(v.voice_id || v.id);
  const p = persona(V.batch);
  if (p && isObj(p.voice) && str(p.voice.voice_id) === id && isObj(p.voice_cast)) return str(p.voice_cast.reason);
  const sg = suggestions().find(x => isObj(x.voice) && str(x.voice.voice_id) === id && isObj(x.voice_cast));
  return sg ? str(sg.voice_cast.reason) : '';
}
function voiceLineHtml() {
  const v = V.voice;
  const name = v ? str(v.name || v.voice_name || v.voice_id || v.id) : '';
  const prev = v && v.preview ? str(v.preview) : '';
  const why = voiceWhy(v);
  return `<span class="sf-voice-ic">${icon('voice', 16)}</span>
    <span class="sf-voice-t"><b>${name ? esc(name.split(' - ')[0]) : 'Voice'}</b>
      <small>${name ? esc([str(v.provider) === 'elevenlabs' ? 'ElevenLabs v4' : str(v.provider), v.auto ? 'matched to the character' : 'your pick'].filter(Boolean).join(' · ')) : 'Matched to the character'}</small>
      ${why ? `<small class="subtle">${esc(why.slice(0, 140))}</small>` : ''}
      ${V.voiceNote ? `<small class="warn-text">${esc(V.voiceNote)}</small>` : ''}</span>
    ${prev ? `<button type="button" class="btn icon ghost sm" data-act="voice-play" aria-label="Play ${esc(name)}" aria-pressed="false">${icon('play', 16)}</button>` : ''}
    <button type="button" class="btn ghost sm" data-act="voice" data-fk="voice">Change</button>`;
}

let _libOpening = false;
async function pickLibrary() {
  if (_libOpening) return;
  _libOpening = true;
  const card = q('[data-act=pick-lib]');
  if (card) { card.setAttribute('aria-busy', 'true'); card.classList.add('opening'); }
  const done = () => { _libOpening = false; const c = q('[data-act=pick-lib]'); if (c) { c.removeAttribute('aria-busy'); c.classList.remove('opening'); } };
  let m;
  try { m = await import('./avatars.js'); } catch (e) { done(); ui.toast('The presenter library did not load', { kind: 'err', description: e.message }); return; }
  const cur = V.sel && V.sel.source === 'library' ? V.sel.avatar_id : '';
  try {
    await m.openAvatarPicker({
      style: '', studio: 'avatar', current: cur, persist: false, purpose: 'shorts',
      onPick: v => {
        if (!v || !v.id) return;
        if (V.sel && V.sel.preview) URL.revokeObjectURL(V.sel.preview);
        V.sel = { source: 'library', avatar_id: v.id, name: v.name || avName(v.id) };
        // a voice Frontier matched to another face (auto) is not this presenter's: the server matches one to the face
        if (V.voice && V.voice.auto) V.voice = null;
        paintBody();
        setTimeout(() => q('[data-fk="pc-lib"]')?.focus({ preventScroll: true }), 0);
      },
    });
  } catch (e) { done(); ui.toast('The presenter library did not open', { kind: 'err', description: e.message }); return; }
  done();
  // the long-form-only parts (seconds, appearances, intro cost, the style's voice) are hidden for shorts
  const modals = $$('.ov .avp-modal');
  const mEl = modals[modals.length - 1];
  if (mEl) {
    mEl.classList.add('shorts-avp');
    const sub = $('.modal-head p', mEl);
    if (sub) sub.textContent = 'The face of your videos — Frontier sets it in a 9:16 scene that fits your topic.';
  }
}
function pickUpload(file) {
  if (!file) return;
  const ok = IMG_RE.test(file.type || '') || IMG_EXT.test(file.name || '');
  if (!ok) { ui.toast('Use a JPG, PNG or WebP photo', { kind: 'warn' }); return; }
  if (file.size > MAX_BYTES) { ui.toast('That photo is over 20 MB', { kind: 'warn' }); return; }
  if (V.sel && V.sel.preview) URL.revokeObjectURL(V.sel.preview);
  V.sel = { source: 'upload', file, preview: URL.createObjectURL(file), name: 'Your photo' };
  if (V.voice && V.voice.auto) V.voice = null;                // a voice matched to another face is not this person's
  V.consent = false;
  paintBody();
  setTimeout(() => q('[data-fk="consent"]')?.focus({ preventScroll: true }), 0);
}

let _voiceStyle = null;
/** the voice picker reads a style's voice services: 'shorts' when it ships, else the AI-avatar style */
async function voiceStyle() {
  if (_voiceStyle) return _voiceStyle;
  try {
    const ch = await getChannels();
    const c = ch.byName.shorts || ch.channels.find(x => x.tab === 'avatar' || (x.tabs || []).includes('avatar')) || ch.channels[0];
    _voiceStyle = c ? c.name : '';
  } catch { _voiceStyle = ''; }
  return _voiceStyle;
}
async function checkVoiceService() {
  const vs = V.batch && isObj(V.batch.voice_service) ? V.batch.voice_service : null;
  if (vs) {
    V.voiceNote = vs.provider === 'elevenlabs' ? '' : 'No ElevenLabs key — another voice service reads it.';
    const box = q('.sf-voice');
    if (box) box.innerHTML = voiceLineHtml();
    return;
  }
  const style = await voiceStyle();
  if (!style) return;
  try {
    const d = await api('/api/voice?style=' + enc(style));
    const el = (d.providers || []).find(p => p.key === 'elevenlabs');
    V.voiceNote = el && el.ok ? '' : 'No ElevenLabs key — another voice service reads it.';
  } catch { V.voiceNote = ''; }
  const box = V.root && q('.sf-voice');
  if (box) box.innerHTML = voiceLineHtml();
}
async function changeVoice() {
  let m;
  try { m = await import('./voices.js'); } catch (e) { ui.toast('The voice picker did not load', { kind: 'err', description: e.message }); return; }
  const style = await voiceStyle();
  const v = V.voice;
  const current = v ? { provider: str(v.provider), voice_id: str(v.voice_id || v.id), voice_name: str(v.name || v.voice_name), gender: str(v.gender) } : null;
  let p;
  try {
    p = m.openVoicePicker({
      style, save: false, purpose: 'shorts', current,
      onPicked: picked => {
        if (!picked) return;
        V.voice = { provider: str(picked.provider), voice_id: str(picked.id || picked.voice_id), name: str(picked.name), gender: str(picked.gender), preview: str(picked.preview) };
        const box = q('.sf-voice');
        if (box) box.innerHTML = voiceLineHtml();
        paintHeads();
        // the kept character takes its new voice at once (the drawn one keeps its face); an older batch's drawn
        // character gets it the old way
        if (V.id && charOf(V.batch) && V.sel && V.sel.persisted && faceSig(charChoice()) === storedSig()) saveCharacter().catch(e => ui.toast('The voice was not saved', { kind: 'err', description: e.message }));
        else if (hasPersona(V.batch) && V.sel && V.sel.persisted && !charOf(V.batch)) saveVoice();
        setTimeout(() => q('[data-act=voice]')?.focus({ preventScroll: true }), 0);
      },
    });
  } catch (e) { ui.toast('The voice picker did not open', { kind: 'err', description: e.message }); return; }
  if (p && p.el) {
    p.el.classList.add('shorts-vo');
    const sub = $('.modal-head p', p.el);
    if (sub) sub.replaceWith(h('<p>For every video in this batch.</p>'));      // the picker rewrites its own <p>; ours stays
  }
}
// the sample's link goes along: the server keeps it (persona.voice.preview), so ▶ still plays after the cast
// auto: Frontier matched it to the character (not your pick) — the server matches a new face its own voice
const voicePayload = v => (v ? { provider: str(v.provider), voice_id: str(v.voice_id || v.id), name: str(v.name || v.voice_name), gender: str(v.gender), preview: str(v.preview), ...(v.auto ? { auto: true } : {}) } : null);
async function saveVoice() {
  try { mergeAnswer(await SA.save(V.id, { persona: { voice: voicePayload(V.voice) } })); }
  catch (e) { ui.toast('The voice was not saved', { kind: 'err', description: e.message }); }
}
let _vAudio = null;
function playVoice(btn) {
  const url = V.voice && str(V.voice.preview);
  if (!url) return;
  if (!_vAudio) { _vAudio = new Audio(); _vAudio.addEventListener('ended', () => { const b = q('[data-act=voice-play]'); if (b) { b.setAttribute('aria-pressed', 'false'); b.innerHTML = icon('play', 16); } }); }
  const on = btn.getAttribute('aria-pressed') !== 'true';
  if (on) { _vAudio.src = url; _vAudio.play().catch(() => ui.toast('The sample did not play', { kind: 'warn' })); }
  else _vAudio.pause();
  btn.setAttribute('aria-pressed', String(on));
  btn.innerHTML = icon(on ? 'pause' : 'play', 16);
}

/** what the Character step sends: the face, who they are, where they film, a voice the user picked (null: an
 *  older batch's AI pick, kept as it is) */
function charChoice() {
  const s = V.sel;
  if (!s || !['library', 'upload'].includes(s.source)) return null;
  const voice = V.voice && !V.voice.auto ? voicePayload(V.voice) : null;
  const base = { source: s.source, name: str(s.name), archetype: V.who.archetype.trim(), setting: V.who.setting.trim(), voice };
  return s.source === 'library' ? { ...base, avatar_id: s.avatar_id } : { ...base, consent: true, file: s.file || null };
}
/** the face and its words (not the voice): a change of these needs the character drawn again */
const faceSig = c => JSON.stringify(c ? [c.source, c.avatar_id || '', c.file ? `${c.file.name}:${c.file.size}:${c.file.lastModified || 0}` : '',
  str(c.archetype).trim(), str(c.setting).trim()] : null);
function storedSig() {
  const ch = charOf(V.batch);
  return ch ? faceSig({ source: ch.source, avatar_id: ch.avatar_id, file: null, archetype: ch.archetype, setting: ch.setting }) : '';
}
/** POST /character: JSON, or a form when a new photo goes along (a kept photo stays on the server) */
async function saveCharacter() {
  const c = charChoice();
  if (!c || !V.id) return;
  let body;
  if (c.source === 'upload' && c.file) {
    body = new FormData();
    for (const k of ['source', 'name', 'archetype', 'setting']) body.append(k, c[k] || '');
    body.append('consent', '1');
    body.append('image', c.file, c.file.name);
    if (c.voice) body.append('voice', JSON.stringify(c.voice));
  } else {
    body = { ...c };
    delete body.file;
  }
  mergeAnswer(await SA.character(V.id, body));
}
/** a batch for the character picked first: empty, mode "topic" — the last batch's own settings (length, language,
 *  look …) carry over, never its call to action, mix or reference */
async function createTopicBatch() {
  const keep = { sel: V.sel, voice: V.voice, who: { ...V.who }, consent: V.consent, subj: V.subj, tdraft: { ...V.tdraft }, draft: V.draft };
  const r = await SA.create({ mode: 'topic' });
  const b = batchFrom(r);
  const id = String((b && b.id) || (r && r.id) || '');
  if (!id) throw new ApiError('Frontier did not return a batch id.');
  V.id = id;
  if (b) takeBatch(b, { initial: true }); else V.batch = { id, mode: 'topic', product: {} };
  Object.assign(V, keep);
  ls.setRaw(CUR_KEY, id);
  const last = ls.get(LAST_KEY, null);
  if (isObj(last)) {
    const st = { ...V.settings };
    for (const k of CARRY_KEYS) if (last[k] !== undefined) st[k] = JSON.parse(JSON.stringify(last[k]));
    st.budget = { ...(isObj(last.budget) ? last.budget : {}), tier: DEFAULT_TIER };
    V.settings = mergedSettings({ settings: st });
    V.settingsDirty = true;
    await saveSettingsNow();
  }
  setHash(`/shorts/${enc(id)}`);
  const nb = q('.sf-new');
  if (nb) nb.hidden = false;
  loadBatches();
}
let _charBusy = false;
async function charNext() {
  if (_charBusy) return;
  const hint = q('#sf-body-character .sf-hint');
  const s = V.sel;
  if (!s) { if (hint) hint.textContent = 'Pick a presenter or your own photo.'; return; }
  if (s.source === 'upload' && !s.persisted && !V.consent) { if (hint) hint.textContent = 'Tick the consent box to use this photo.'; return; }
  const c = charChoice();
  const ch = charOf(V.batch);
  const newFace = !!c && (!s.persisted || faceSig(c) !== storedSig());
  const newVoice = !!c && !!ch && str((c.voice || {}).voice_id) !== str((ch.voice || {}).voice_id) && !!c.voice;
  if (V.id && !newFace && !newVoice && (ch || hasPersona(V.batch))) { reach('topic'); next('character'); return; }
  _charBusy = true;
  delete V.errs.character;
  const btn = q('[data-act=char-next]');
  if (btn) btn.classList.add('loading');
  try {
    if (!V.id) await createTopicBatch();
    if (c) await saveCharacter();
  } catch (e) {
    if (btn) btn.classList.remove('loading');
    _charBusy = false;
    stepError('character', e, () => charNext());
    return;
  }
  _charBusy = false;
  const keep = V.sel;
  if (charOf(V.batch)) {
    V.sel = selFromChar(charOf(V.batch));
    if (keep && keep.preview && keep.source === 'upload') V.sel.image = V.sel.image || keep.preview;
  }
  if (newFace) markStale();                             // the scripts describe the face they were written for
  reach('topic');
  // the topic or product is done already: the new face is drawn in its scene now (step 2 shows it)
  if (newFace && hasSubject(V.batch) && !hasPersona(V.batch)) { openStep('topic'); doCast(); return; }
  next('character');
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// 2 · Niche & topic — value videos about a niche's topic (no product), or "Promote a product"
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const nicheList = () => (Array.isArray(V.niches) ? V.niches : []).filter(n => isObj(n) && n.id);
const langOptions = () => (LANGUAGES.includes(V.settings.language) ? LANGUAGES : [V.settings.language, ...LANGUAGES])
  .map(l => `<option${l === V.settings.language ? ' selected' : ''}>${esc(l)}</option>`).join('');
/** what the topic step sends: the niche (an id, or the user's own words), the topic, notes and the language */
function topicDraft() {
  const d = V.tdraft;
  return { niche: d.niche === 'custom' ? d.custom.trim() : d.niche, topic: d.topic.trim(), notes: d.notes.trim(), language: V.settings.language };
}
/** the topic card on the server was written from exactly this draft (else it is written again) */
function topicCurrent(b) {
  const t = isObj(b && b.topic) ? b.topic : null;
  if (!t || !isTopic(b) || !hasSubject(b)) return false;
  const d = topicDraft();
  return str(t.niche) === d.niche && str(t.topic) === d.topic && str(t.notes) === d.notes && langName(str(prod(b).language)) === d.language;
}

BODIES.topic = () => {
  const product = V.subj === 'product';
  return `${errHtml('topic')}
    <div class="seg sf-subj" role="group" aria-label="What the videos do">
      <button type="button" data-act="subj" data-v="topic" data-fk="subj-topic" aria-pressed="${!product}">Value videos · no product</button>
      <button type="button" data-act="subj" data-v="product" data-fk="subj-product" aria-pressed="${product}">Promote a product</button>
    </div>
    <small class="subtle sf-subj-note">${product ? 'Your product in the videos: the presenter shows it, the call to action sells it.'
      : 'Tips, ideas and stories for a niche — nothing to sell. Health, inspiration, travel, relationships and more.'}</small>
    ${product ? productStepHtml() : topicStepHtml()}`;
};
after.topic = body => {
  for (const img of $$('img[data-probe]', body)) img.addEventListener('error', () => img.remove(), { once: true });
  const img = $('.sf-pack img', body);
  if (img) img.addEventListener('error', function onErr() {
    if (img.dataset.alt && img.dataset.alt !== img.getAttribute('src')) { const a = img.dataset.alt; delete img.dataset.alt; img.src = a; return; }
    img.closest('.sf-pack').remove(); img.removeEventListener('error', onErr);
  });
  if (V.subj === 'product' && !(productDone(V.batch) && !V.draft.again)) paintProducts(body);
  if (V.subj === 'topic' && !V.niches) loadNiches();
};
async function loadNiches() {
  try { const d = await SA.niches(V.ac.signal); V.niches = Array.isArray(d && d.niches) ? d.niches : []; }
  catch (e) { if (isAbort(e)) return; V.niches = []; }
  if (V.open === 'topic' && V.subj === 'topic') paintBody();
}

function topicStepHtml() {
  const b = V.batch, d = V.tdraft;
  const busy = !!(V.waits.topic || V.waits.cast);
  const list = nicheList();
  const ex = ((list.find(n => n.id === d.niche) || {}).examples || [])[0] || '';
  return `<div class="sf-ctl"><span class="sf-cl" id="sfNicheL">Niche</span>
      <div class="chips sf-niches" role="group" aria-labelledby="sfNicheL">${list.length ? list.map(n => `<button type="button" class="chip" data-act="niche" data-v="${esc(n.id)}" data-fk="n-${esc(n.id)}" aria-pressed="${d.niche === n.id}"${n.line ? ` data-tip="${esc(str(n.line))}"` : ''}>${esc(str(n.name))}</button>`).join('') : `<span class="skeleton sk-line" style="width:60%"></span>`}
        <button type="button" class="chip" data-act="niche" data-v="custom" data-fk="n-custom" aria-pressed="${d.niche === 'custom'}">Your own…</button></div>
      ${d.niche === 'custom' ? `<input class="input" data-tdraft="custom" data-fk="n-own" maxlength="80" autocomplete="off" aria-label="Your niche" placeholder="Your niche, e.g. Woodworking for beginners" value="${esc(d.custom)}">` : ''}</div>
    <div class="field"><label class="field-label" for="sfTopic">Topic <span class="opt">optional</span></label>
      <input id="sfTopic" class="input" data-tdraft="topic" data-fk="topic" maxlength="300" autocomplete="off" placeholder="${esc(ex ? `e.g. ${ex}` : 'What should the videos be about?')}" value="${esc(d.topic)}">
      <span class="field-hint">Leave it empty and Frontier picks a strong topic for the niche.</span></div>
    <div class="field"><label class="field-label" for="sfNotes">Anything to keep in mind <span class="opt">optional</span></label>
      <textarea id="sfNotes" class="textarea" rows="2" data-tdraft="notes" data-fk="notes" maxlength="1500" placeholder="For beginners, no gear needed; a warm, calm tone">${esc(d.notes)}</textarea></div>
    <div class="sf-ctl"><label class="sf-cl" for="sfLangT">Language of the videos</label>
      <select id="sfLangT" class="select" data-set="language" data-fk="lang-t">${langOptions()}</select></div>
    ${isTopic(b) && hasSubject(b) ? cardHtml() : ''}
    ${busy ? (waitHtml('topic') || waitHtml('cast')) : ''}
    ${topicActionsHtml()}`;
}
function topicActionsHtml() {
  const b = V.batch;
  const busy = !!(V.waits.topic || V.waits.cast);
  const card = isTopic(b) && hasSubject(b);
  const current = topicCurrent(b);
  let main;
  if (current && hasPersona(b)) main = `<button type="button" class="btn primary" data-act="topic-next" data-fk="tn">Continue</button>
    <button type="button" class="btn" data-act="topic-go" data-force="1" data-fk="tg2">${icon('refresh', 16)}<span>Write it again</span></button>`;
  else main = `<button type="button" class="btn primary" data-act="topic-go" data-fk="tg"${busy ? ' disabled' : ''}>${icon('sparkles', 16)}<span>${current ? 'Set the character in the scene' : card ? 'Write the topic card again' : 'Write the topic card'}</span></button>`;
  return `<div class="sf-actions sf-topic-acts">${busy ? '' : main}<span class="sf-saved subtle" aria-live="polite"></span><span class="sf-hint subtle" aria-live="polite"></span></div>`;
}
/** the buttons of the topic step follow the draft as it is typed (Continue ↔ Write the topic card again) */
function refreshTopicActions() {
  const el = V.open === 'topic' && V.subj === 'topic' && q('#sf-body-topic .sf-topic-acts');
  if (!el) return;
  const keep = captureFocus(el);
  const fresh = h(topicActionsHtml());
  el.replaceWith(fresh);
  restoreFocus(fresh, keep);
}

// the product of a "Promote a product" batch (the old Product step)
const productDone = b => hasProduct(b) && !isTopic(b);
/** the product photos' URLs (the server lists them; an older server: probe p1…p6) */
function productImages(b) {
  const p = prod(b);
  const list = [b && b.images, p.images, isObj(b && b.input) ? b.input.images : null].find(x => Array.isArray(x));
  if (list) return list.map(x => mediaUrl(x)).filter(Boolean).slice(0, MAX_IMAGES);
  return Array.from({ length: MAX_IMAGES }, (_, i) => SA.media(V.id, `product/p${i + 1}.jpg`));
}
function productInput(b) {
  const inp = isObj(b && b.input) ? b.input : {};
  return { text: str(inp.text || (b && b.text) || prod(b).input_text), url: str(inp.url || (b && b.url) || prod(b).source_url), offer: str(inp.offer || (b && b.offer)) };
}
function productStepHtml() {
  const b = V.batch;
  const analysing = !!V.waits.analyse || (taskOf(b, 'analyse') || {}).status === 'running';
  const busy = analysing || !!V.waits.cast;
  if (productDone(b) && !V.draft.again) {
    const inp = productInput(b);
    const imgs = productImages(b);
    return `<div class="sf-thumbs sf-thumbs-sent" aria-label="Product photos">${imgs.map(u => `<img src="${esc(u)}" alt="" loading="lazy" decoding="async" data-probe>`).join('')}</div>
      ${inp.url ? `<p class="sf-line">${icon('link', 14)}<span class="truncate">${esc(inp.url)}</span></p>` : ''}
      ${inp.text ? `<p class="sf-line sf-quote">${esc(inp.text)}</p>` : ''}
      ${cardHtml()}
      ${busy ? (waitHtml('analyse') || waitHtml('cast')) : ''}
      <div class="sf-actions">${busy ? '' : `${hasPersona(b) ? '<button type="button" class="btn primary" data-act="topic-next" data-fk="pn">Continue</button>'
        : `<button type="button" class="btn primary" data-act="cast-now" data-fk="pc">${icon('sparkles', 16)}<span>Set the character in the scene</span></button>`}
        <button type="button" class="btn" data-act="reanalyse" data-fk="pr">${icon('refresh', 16)}<span>Analyse again</span></button>
        <button type="button" class="btn ghost" data-act="other-product" data-fk="po">Other product</button>`}
        <span class="sf-saved subtle" aria-live="polite"></span></div>`;
  }
  const d = V.draft;
  return `<label class="sf-drop" data-fk="drop">
      <input type="file" class="sr-only sf-file" accept="${IMG_ACCEPT}" multiple aria-label="Choose product photos">
      <span class="icon-tile">${icon('upload', 18)}</span>
      <span class="sf-drop-t"><b>Drop 1–6 product photos</b><small>or choose files · JPG, PNG, WebP</small></span>
    </label>
    <div class="sf-thumbs" aria-label="Chosen photos">${d.files.map((f, i) => `<span class="sf-thumb"><img src="${esc(f.url)}" alt="${esc(f.file.name)}">
      <button type="button" class="sf-thumb-x" data-act="unfile" data-i="${i}" aria-label="Remove ${esc(f.file.name)}">${icon('x', 12)}</button></span>`).join('')}</div>
    <div class="field"><label class="field-label" for="sfUrl">Product link <span class="opt">optional</span></label>
      <input id="sfUrl" class="input" type="url" inputmode="url" autocomplete="off" spellcheck="false" placeholder="https://…" value="${esc(d.url)}" data-draft="url"></div>
    <div class="field"><label class="field-label" for="sfText">What is it, price, where to buy</label>
      <textarea id="sfText" class="textarea" rows="3" placeholder="Magnesium gummies, €24, on Amazon — for better sleep" data-draft="text">${esc(d.text)}</textarea></div>
    <div class="sf-prods" hidden></div>
    ${busy ? waitHtml('analyse') : ''}
    <div class="sf-actions"><button type="button" class="btn primary" data-act="analyse" data-fk="pa"${busy ? ' disabled' : ''}>${icon('sparkles', 16)}<span>Analyse</span></button>
      ${productDone(b) ? '<button type="button" class="btn ghost" data-act="keep-product" data-fk="pk">Keep the product I have</button>' : ''}
      <span class="sf-hint subtle" aria-live="polite"></span></div>`;
}
async function paintProducts(body) {
  const box = $('.sf-prods', body);
  if (!box) return;
  if (!V.products) {
    try { const m = await import('./products.js'); V.products = ((await m.loadProducts()).products || []).filter(p => p && p.slug); }
    catch { V.products = []; }
  }
  if (!box.isConnected || !V.products.length) return;
  box.hidden = false;
  const on = V.draft.offer;
  box.innerHTML = `<span class="field-label" id="sfProdL">Or one of your products</span>
    <div class="sf-prod-list" role="radiogroup" aria-labelledby="sfProdL">${V.products.slice(0, 12).map((p, i) => `<button type="button" class="sf-prod" role="radio"
      aria-checked="${p.slug === on}" tabindex="${p.slug === on || (!on && i === 0) ? 0 : -1}" data-act="offer" data-slug="${esc(p.slug)}" data-fk="pr-${esc(p.slug)}">
      ${p.cover ? `<img src="/api/products/${enc(p.slug)}/cover.jpg" alt="" loading="lazy" decoding="async">` : `<span class="sf-prod-ph">${icon('box', 16)}</span>`}
      <span class="sf-prod-t"><b class="truncate">${esc(p.title || p.slug)}</b>${p.price ? `<small class="mono">${esc(p.price)}</small>` : ''}</span></button>`).join('')}</div>`;
  for (const img of $$('img', box)) img.addEventListener('error', () => img.replaceWith(h(`<span class="sf-prod-ph">${icon('box', 16)}</span>`)), { once: true });
}

function addFiles(list) {
  const d = V.draft;
  let skipped = 0, big = 0;
  for (const f of Array.from(list || [])) {
    const ok = IMG_RE.test(f.type || '') || IMG_EXT.test(f.name || '');
    if (!ok) { skipped++; continue; }
    if (f.size > MAX_BYTES) { big++; continue; }
    if (d.files.length >= MAX_IMAGES) { ui.toast(`Up to ${MAX_IMAGES} photos`, { kind: 'warn', timeout: 2400 }); break; }
    if (d.files.some(x => x.file.name === f.name && x.file.size === f.size)) continue;
    d.files.push({ file: f, url: URL.createObjectURL(f) });
  }
  if (skipped) ui.toast(`${plural(skipped, 'file')} skipped — use JPG, PNG or WebP`, { kind: 'warn' });
  if (big) ui.toast(`${plural(big, 'photo')} over 20 MB skipped`, { kind: 'warn' });
  paintBody();
}

let _creating = false;
/** "Analyse": the product for this batch (POST /product — photos as multipart, words alone as JSON), then the
 *  server reads it and draws the character where the product is used (task "analyse") */
async function analyse() {
  if (_creating || !V.id) return;
  const d = V.draft;
  const url = d.url.trim(), text = d.text.trim();
  const hint = q('#sf-body-topic .sf-hint');
  if (!d.files.length && !text && !url && !d.offer) {
    if (hint) hint.textContent = 'Add a photo, a link or a line about it.';
    return;
  }
  if (url && !/^https?:\/\/[^\s/]+\.[^\s]+/i.test(url)) {
    if (hint) hint.textContent = 'The link should start with https://';
    q('#sfUrl')?.focus();
    return;
  }
  delete V.errs.topic;
  let form;
  if (d.files.length) {
    form = new FormData();
    for (const f of d.files) form.append('images', f.file, f.file.name);
    form.append('text', text.slice(0, 4000));
    form.append('url', url.slice(0, 2000));
    form.append('offer', d.offer || '');
  } else form = { text: text.slice(0, 4000), url: url.slice(0, 2000), offer: d.offer || '' };
  if (hint) hint.textContent = d.files.length ? `Uploading ${plural(d.files.length, 'photo')}…` : '';
  _creating = true;
  const sent = () => { for (const f of d.files) if (f.url) URL.revokeObjectURL(f.url); V.draft = { files: [], text: '', url: '', offer: '', again: false }; };
  try {
    await runTask('analyse', () => SA.product(V.id, form).then(r => { sent(); return r; }),
      { done: b => productDone(b) && (hasPersona(b) || !charOf(b)), label: 'Reading your product and setting your character in the scene', step: 'topic' });
    analysed();
  } catch (e) {
    if (!isAbort(e)) { paintHeads(); stepError('topic', e, () => (V.draft.files.length || V.draft.text || V.draft.url || V.draft.offer ? analyse() : startAnalyse())); }
  } finally { _creating = false; }
}
async function startAnalyse() {
  if (V.waits.analyse || !V.id) return;
  delete V.errs.topic;
  const sig = b => JSON.stringify([prod(b), persona(b)]);
  const before = sig(V.batch);
  // "Analyse again": the inputs did not change, so without force the server hands back the saved card unchanged
  const again = productDone(V.batch);
  try {
    const b = await runTask('analyse', () => SA.analyse(V.id, again),
      { done: b2 => productDone(b2) && (hasPersona(b2) || !charOf(b2)), sig, label: 'Reading your product and setting your character in the scene', step: 'topic' });
    if (b) analysed({ changed: sig(V.batch) !== before });
  } catch (e) {
    if (isAbort(e)) return;
    paintHeads();
    stepError('topic', e, () => startAnalyse());
  }
}
async function waitAnalyse() {
  try { await waitTask('analyse', { done: b => productDone(b) && (hasPersona(b) || !charOf(b)), label: 'Reading your product and setting your character in the scene', step: 'topic' }); analysed(); }
  catch (e) { if (isAbort(e)) return; paintHeads(); stepError('topic', e, () => startAnalyse()); }
}
function analysed({ changed = true } = {}) {
  paintHeads();
  if (!hasProduct(V.batch)) { stepError('topic', new ApiError('The analysis came back empty. Add a clearer photo or a line about the product.'), () => startAnalyse()); return; }
  if (changed) markStale();                              // a new brief makes written scripts out of date
  // a product video asks for the link (the batch started on a topic's "Follow for more" unless it was chosen)
  if (!V.ctaTouched && V.settings.cta.kind === 'follow') { V.settings.cta = { ...V.settings.cta, kind: 'bio', text: '' }; V.settingsDirty = true; saveSettings(); }
  const lang = langName(str(prod(V.batch).language));
  if (lang && !V.langTouched && lang !== V.settings.language) { V.settings.language = lang; V.settingsDirty = true; saveSettings(); }
  V.draft.again = false;
  if (V.open === 'topic') paintBody();
  ui.toast(`${str(pget(prod(V.batch), 'name').val) || 'Product'} analysed`, { kind: 'ok', timeout: 2200 });
  loadBatches();                                         // the list row gets the product's name and picture
}

/** "Write the topic card": the niche and topic saved, then the card (Claude) and the character drawn in the topic's
 *  scene (task "topic"). force: written again even when nothing changed. */
async function startTopic({ resume = false, force = false } = {}) {
  if (V.waits.topic || !V.id) return;
  delete V.errs.topic;
  const d = topicDraft();
  const hint = q('#sf-body-topic .sf-hint');
  if (!resume && !d.niche && !d.topic) { if (hint) hint.textContent = 'Pick a niche or write a topic.'; return; }
  const opts = { done: b => isTopic(b) && hasSubject(b) && (hasPersona(b) || !charOf(b)), sig: b => JSON.stringify([prod(b), persona(b)]),
    label: 'Writing the topic card and setting your character in the scene', step: 'topic' };
  try {
    if (resume) await waitTask('topic', opts);
    else {
      await saveSettingsNow();
      await runTask('topic', () => SA.topic(V.id, { ...d, force }), opts);
    }
  } catch (e) {
    if (isAbort(e)) return;
    paintHeads();
    stepError('topic', e, () => startTopic());
    return;
  }
  markStale();
  paintHeads();
  if (V.open === 'topic') paintBody();
  loadBatches();
  ui.toast(`${str(pget(prod(V.batch), 'name').val) || 'The topic'} is ready`, { kind: 'ok', timeout: 2200 });
}
function topicGo(a) {
  const force = a && a.dataset.force === '1';
  if (!force && topicCurrent(V.batch) && !hasPersona(V.batch)) { doCast(); return; }
  startTopic({ force });
}

/** the kept character drawn in this batch's scene again (a new face after the topic or product was done) */
async function doCast({ resume = false } = {}) {
  if (V.waits.cast || !V.id) return;
  delete V.errs.topic;
  const label = 'Setting your character in the scene';
  const sig = b => JSON.stringify(persona(b) || {});
  try {
    if (resume) await waitTask('cast', { done: hasPersona, sig, label, step: 'topic' });
    else await runTask('cast', () => SA.cast(V.id, {}), { done: hasPersona, sig, label, step: 'topic' });
  } catch (e) {
    if (isAbort(e)) return;
    paintHeads();
    stepError('topic', e, () => doCast());
    return;
  }
  if (!hasPersona(V.batch)) { stepError('topic', new ApiError('No character picture came back.'), () => doCast()); return; }
  const p = persona(V.batch);
  if (isObj(p.voice) && (p.voice.voice_id || p.voice.id)) V.voice = p.voice;
  markStale();
  paintHeads();
  if (V.open === 'topic') paintBody();
}

// the card of step 2 — every line editable in place: the topic card (no product) or the product's brief
const BRIEF_FIELDS = [
  { f: 'name', label: 'Name', kind: 'input' },
  { f: 'what', label: 'What it is', kind: 'area' },
  { f: 'who', label: 'Who it’s for', kind: 'input' },
  { f: 'benefits', label: 'Benefits', kind: 'list', n: 3 },
  { f: 'avoid', label: 'Claims to avoid', kind: 'lines' },
  { f: 'where', label: 'Where to buy', kind: 'input' },
  { f: 'price', label: 'Price', kind: 'input', optional: true },
];
const TOPIC_FIELDS = [
  { f: 'name', label: 'Topic', kind: 'input' },
  { f: 'what', label: 'What viewers get', kind: 'area' },
  { f: 'who', label: 'Who it’s for', kind: 'input' },
  { f: 'benefits', label: 'Key points', kind: 'list', n: 3 },
  { f: 'avoid', label: 'Never say', kind: 'lines' },
];
const cardFields = b => (isTopic(b) ? TOPIC_FIELDS : BRIEF_FIELDS);
function cardHtml() {
  const b = V.batch, p = prod(b);
  const rows = cardFields(b).map(F => {
    const { val } = pget(p, F.f);
    if (F.optional && !str(val)) return '';
    const id = `sfB-${F.f}`;
    if (F.kind === 'list') {
      const items = strs(val);
      while (items.length < F.n) items.push('');
      return `<div class="sf-bf"><span class="sf-bl" id="${id}">${esc(F.label)}</span><div class="sf-bval sf-blist" role="group" aria-labelledby="${id}">
        ${items.slice(0, Math.max(F.n, items.length)).map((t, i) => `<input class="sf-inline" data-brief="${F.f}" data-i="${i}" data-fk="b-${F.f}-${i}" value="${esc(t)}" aria-label="${esc(F.label)} ${i + 1}" placeholder="—">`).join('')}</div></div>`;
    }
    if (F.kind === 'lines') {
      const t = strs(val).join('\n');
      return `<div class="sf-bf"><label class="sf-bl" for="${id}">${esc(F.label)}</label><textarea id="${id}" class="sf-inline sf-area" rows="${Math.max(2, Math.min(5, strs(val).length || 2))}" data-brief="${F.f}" data-fk="b-${F.f}" placeholder="One per line">${esc(t)}</textarea></div>`;
    }
    if (F.kind === 'area') return `<div class="sf-bf"><label class="sf-bl" for="${id}">${esc(F.label)}</label><textarea id="${id}" class="sf-inline sf-area" rows="2" data-brief="${F.f}" data-fk="b-${F.f}">${esc(str(val))}</textarea></div>`;
    const shown = F.f === 'price' ? priceShown(p) : isObj(val) ? str(val.url || val.text || '') : str(val);   // product.cta = {kind, url, text}
    return `<div class="sf-bf"><label class="sf-bl" for="${id}">${esc(F.label)}</label><input id="${id}" class="sf-inline" data-brief="${F.f}" data-fk="b-${F.f}" value="${esc(shown)}" placeholder="—"></div>`;
  }).join('');
  const per = persona(b);
  const face = per && per.image_url ? str(per.image_url) : '';
  // the character as it will be filmed (9:16, in its scene) next to the card; a product batch also shows its packshot
  const pack = !isTopic(b) ? str(b.packshot_url) || productImages(b)[0] || '' : '';     // words alone: no picture
  const side = (face ? `<figure class="sf-scene"><img src="${esc(face)}" alt="Your character in the scene" loading="lazy" decoding="async"><figcaption class="subtle truncate">${esc(str(per.setting).split(',')[0] || 'In the scene')}</figcaption></figure>` : '')
    + (pack ? `<div class="sf-pack"><img src="${esc(pack)}" alt="The product" loading="lazy" decoding="async" data-alt="${esc(productImages(b)[0] || '')}"></div>` : '');
  return `<div class="sf-brief">${side ? `<div class="sf-card-side">${side}</div>` : ''}<div class="sf-bfields">${rows}</div></div>`;
}
const briefPatch = {};
const flushBrief = debounce(() => saveBrief(), 700);
function briefInput(el) {
  const f = el.dataset.brief;
  const F = cardFields(V.batch).find(x => x.f === f);
  if (!F) return;
  const p = prod(V.batch);
  const { key, val } = pget(p, f);
  let v;
  if (F.kind === 'list') v = qa(`[data-brief="${f}"]`).map(x => x.value.trim()).filter(Boolean);
  else if (F.kind === 'lines') v = el.value.split('\n').map(s => s.trim()).filter(Boolean);
  else v = el.value;
  if (F.kind === 'lines' && typeof val === 'string') v = v.join('\n');     // keep the type it came in
  if (F.kind === 'list' && typeof val === 'string') v = v.join('\n');
  const extra = {};
  if (f === 'where') {
    // one line for "where to buy": the words go to where / where_to_buy (normalise_product keeps them in step); a
    // link also becomes the card's cta url — a link replaced by words drops that url (the video's own CTA is the
    // Scripts step's choice, set apart)
    const isLink = s => /^https?:\/\/\S+$/i.test(s) || /^[^\s/@]+\.[a-z]{2,}(\/\S*)?$/i.test(s);
    const t = el.value.trim(), link = isLink(t);
    const url = link ? (/^https?:\/\//i.test(t) ? t : 'https://' + t) : '';
    const prev = isObj(val) ? str(val.url || val.text) : str(val);          // the line as it read before this key
    Object.assign(extra, { where: t, where_to_buy: t });
    if (link || isLink(prev)) {
      extra.cta_url = url;
      if (isObj(p.cta)) extra.cta = { ...p.cta, url };
    }
    Object.assign(briefPatch, extra);
    V.batch = { ...V.batch, product: { ...p, ...extra } };
    markStale();
    const s0 = q('#sf-body-topic .sf-saved');
    if (s0) s0.textContent = '';
    flushBrief();
    return;
  }
  briefPatch[key] = v;
  Object.assign(briefPatch, extra);
  V.batch = { ...V.batch, product: { ...p, ...extra, [key]: v } };
  markStale();
  const s = q('#sf-body-topic .sf-saved');
  if (s) s.textContent = '';
  flushBrief();
}
async function saveBrief() {
  const patch = { ...briefPatch };
  if (!Object.keys(patch).length || !V.id) return true;
  for (const k of Object.keys(patch)) delete briefPatch[k];
  try {
    const r = await SA.save(V.id, { product: patch });
    const b = batchFrom(r);
    if (b && isObj(b.product)) V.batch = { ...V.batch, product: { ...b.product, ...briefPatch } };   // typing since keeps winning
    const s = q('#sf-body-topic .sf-saved');
    if (s) s.textContent = 'Saved';
    return true;
  } catch (e) {
    Object.assign(briefPatch, patch, { ...briefPatch });
    ui.toast('The card was not saved', { kind: 'err', description: e.message });
    return false;
  }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// 3 · Scripts — how many, how long, the formats and the call to action; then the scripts, each editable
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function settingsHtml() {
  const s = V.settings;
  const mix = s.formats.includes('auto');
  const flist = V.formats || [];
  const topic = isTopic(V.batch);
  const ctas = ctasFor(V.batch);
  const cta = ctas.find(c => c.kind === s.cta.kind) || ctas[0];
  return `<div class="sf-grid2">
      <div class="sf-ctl"><span class="sf-cl" id="sfCountL">How many</span>
        <div class="sf-count" role="group" aria-labelledby="sfCountL">
          <button type="button" class="btn icon sm" data-act="count" data-d="-1" aria-label="Fewer videos"${s.count <= 1 ? ' disabled' : ''}>${icon('minus', 16)}</button>
          <input class="input mono" type="number" min="1" max="20" step="1" value="${s.count}" data-set="count" data-fk="count" aria-labelledby="sfCountL" inputmode="numeric">
          <button type="button" class="btn icon sm" data-act="count" data-d="1" aria-label="More videos"${s.count >= 20 ? ' disabled' : ''}>${icon('plus', 16)}</button>
        </div></div>
      <div class="sf-ctl"><span class="sf-cl" id="sfLenL">Length</span>
        <div class="chips" role="group" aria-labelledby="sfLenL">${LENGTHS.map(l => `<button type="button" class="chip" data-act="len" data-v="${l}" data-fk="len-${l}" aria-pressed="${s.seconds === l}">${l} s</button>`).join('')}</div></div>
      <div class="sf-ctl"><label class="sf-cl" for="sfLang">Language</label>
        <select id="sfLang" class="select" data-set="language" data-fk="lang">${langOptions()}</select></div>
      <div class="sf-ctl"><span class="sf-cl" id="sfFmtL">Formats</span>
        <div class="seg" role="group" aria-labelledby="sfFmtL">
          <button type="button" data-act="fmt-mode" data-v="mix" aria-pressed="${mix}" data-fk="fm-mix">Mix — recommended</button>
          <button type="button" data-act="fmt-mode" data-v="choose" aria-pressed="${!mix}" data-fk="fm-choose"${flist.length ? '' : ' disabled data-tip="The format list is not available yet"'}>Choose</button>
        </div></div>
      ${topic ? '' : `<div class="sf-ctl"><span class="sf-cl" id="sfMixL">Reach / sell mix</span>
        <div class="seg" role="group" aria-labelledby="sfMixL">${MIXES.map(m => `<button type="button" data-act="mix" data-v="${m.id}" data-fk="mix-${m.id}" aria-pressed="${s.mix === m.id}">${esc(m.label)}</button>`).join('')}</div>
        <small class="subtle sf-mix-note">Reach: pure value, no pitch, 30–45 s. Sell: the product video. Reach + sell makes 2 reach for every sell from 3 videos.</small></div>`}
    </div>
    ${!mix && flist.length ? `<div class="chips sf-fmts" role="group" aria-label="Formats">${flist.map(f => `<button type="button" class="chip" data-act="fmt" data-v="${esc(f.id)}" data-fk="f-${esc(f.id)}" aria-pressed="${s.formats.includes(f.id)}"${f.why || f.line ? ` data-tip="${esc(str(f.line || f.why).slice(0, 160))}"` : ''}>${esc(formatName(f.id, flist))}</button>`).join('')}</div>` : ''}
    <div class="sf-ctl"><span class="sf-cl" id="sfCtaL">Call to action</span>
      <div class="chips" role="group" aria-labelledby="sfCtaL">${ctas.map(c => `<button type="button" class="chip" data-act="cta" data-v="${c.kind}" data-fk="cta-${c.kind}" aria-pressed="${cta.kind === c.kind}">${esc(c.label)}</button>`).join('')}</div>
      ${cta.field ? `<input class="input sf-cta-in" data-set="cta-text" data-fk="cta-text" aria-label="${esc(cta.field)}" placeholder="${esc(topic && cta.kind === 'comment' ? 'STEPS' : cta.ph)}" value="${esc(s.cta.text)}" maxlength="200">` : ''}
      ${topic && cta.kind === 'comment' ? `<small class="subtle">Every video ends with "comment ${esc((s.cta.text || 'YES').toUpperCase())} and I'll send you the full steps" + follow — answer the comments with the steps (ManyChat).</small>` : ''}
      ${!topic && s.cta.kind === 'comment' ? `<div class="seg sf-cta-prod" role="group" aria-label="The product in the video">
        <button type="button" data-act="cta-prod" data-v="show" data-fk="ctap-show" aria-pressed="${s.cta.product !== 'dm'}">Show the product</button>
        <button type="button" data-act="cta-prod" data-v="dm" data-fk="ctap-dm" aria-pressed="${s.cta.product === 'dm'}">Only in the DM (ManyChat)</button></div>
      <small class="subtle">${s.cta.product === 'dm' ? `Every video is pure value and ends with "comment ${esc((s.cta.text || 'YES').toUpperCase())} and I'll send you the secret ingredient" + follow. The product never shows — your ManyChat sends it.` : 'The product can be shown and named at the end.'}</small>` : ''}</div>
    <div class="sf-ctl"><span class="sf-cl" id="sfRefL">Copy a video <small class="subtle">(optional)</small></span>
      <div class="sf-ref">
        <input class="input" data-set="ref-url" data-fk="ref-url" aria-labelledby="sfRefL" placeholder="Paste a reel link (Instagram, TikTok, Facebook reel, YouTube Shorts)" value="${esc(s.reference.url || '')}" maxlength="500">
        <label class="btn sm sf-ref-up">${icon('upload', 14)} ${s.reference.file ? 'Uploaded ✓' : 'or upload a video'}<input type="file" class="sf-reffile" accept="video/*" hidden></label>
        ${s.reference.url || s.reference.file ? `<button type="button" class="btn sm ghost" data-act="ref-clear" data-fk="ref-clear">Clear</button>` : ''}
      </div>
      ${s.reference.url || s.reference.file ? `<textarea class="input sf-ref-ch" data-set="ref-changes" data-fk="ref-changes" rows="2" maxlength="1500" placeholder="${topic ? 'What should be different? e.g. our topic instead of theirs, a calmer hook' : 'What should be different? e.g. use cinnamon milk instead of lemon water, a calmer hook, our product in the last shot'}">${esc(s.reference.changes || '')}</textarea>
      <small class="subtle">Frontier keeps its hook, structure, scenes and pacing, puts your character and call to action in, writes it in ${esc(s.language)} — and rewrites any health promises (the claims check still runs). Formats are not used.</small>` : `<small class="subtle">A proven reel to remake: its hook, structure and pacing, with your character, language and call to action.</small>`}</div>
    <div class="sf-ctl"><span class="sf-cl" id="sfLookL">Look</span>
      <div class="sf-looks" role="group" aria-labelledby="sfLookL">${LOOKS.map(l => `<button type="button" class="sf-look" data-act="look" data-v="${l.id}" data-fk="look-${l.id}" aria-pressed="${s.look === l.id}">
        <span class="sf-look-prev ${l.id}" aria-hidden="true"></span><span><b>${esc(l.label)}</b><small>${esc(l.line)}</small></span></button>`).join('')}</div></div>
    <div class="sf-ctl"><span class="sf-cl" id="sfTalkL">Presenter</span>
      <div class="sf-looks" role="group" aria-labelledby="sfTalkL">${TALKS.map(t => `<button type="button" class="sf-look" data-act="talk" data-v="${t.id}" data-fk="talk-${t.id}" aria-pressed="${s.talk_engine === t.id}">
        <span><b>${esc(t.label)}</b><small>${esc(t.line)}</small></span></button>`).join('')}</div></div>
    ${s.look === 'fire' ? `<div class="sf-ctl"><span class="sf-cl">Captions</span>
      <small class="subtle">FIRE draws its own captions: Instrument Serif, dark inside a hand-drawn loop on the white panel, white over full-frame shots.</small></div>` : `<div class="sf-ctl"><span class="sf-cl" id="sfCapL">Captions</span>
      <div class="sf-caps" role="group" aria-labelledby="sfCapL">${CAPTIONS.map(c => `<button type="button" class="sf-cap" data-act="cap" data-v="${c.id}" data-fk="cap-${c.id}" aria-pressed="${s.caption_style === c.id}">
        <span class="sf-cap-prev ${c.id}" aria-hidden="true">${c.id === 'editorial' ? 'This is <i>it</i>' : c.id === 'punch' ? 'THIS IS <em>IT</em>' : c.id === 'clean' ? 'This is it' : ''}</span>
        <span>${esc(c.label)}</span></button>`).join('')}</div></div>`}
    <div class="sf-ctl"><span class="sf-cl" id="sfRoomL">Room sound</span>
      <div class="seg" role="group" aria-labelledby="sfRoomL">${ROOMS.map(r => `<button type="button" data-act="room" data-v="${r.id}" data-fk="room-${r.id}" aria-pressed="${s.voice_room === r.id}">${esc(r.label)}</button>`).join('')}</div>
      <small class="subtle">The voice as if filmed on a phone in a real room.</small></div>
    <div class="sf-switches">
      <label class="switch"><input type="checkbox" data-set="music" data-fk="music"${s.music ? ' checked' : ''}><span class="sw-track"></span><span class="sw-label">Music</span></label>
      <label class="switch"><input type="checkbox" data-set="ai_label" data-fk="ailabel"${s.ai_label ? ' checked' : ''}><span class="sw-track"></span><span class="sw-label">AI label in the video<small>Off: tick "AI-generated" when you post</small></span></label>
    </div>`;
}
/** the settings in one line, above written scripts */
function settingsLine() {
  const st = V.settings;
  const f = st.formats.includes('auto') ? 'Mix of formats' : plural(st.formats.length, 'format');
  const cta = (CTAS.find(c => c.kind === st.cta.kind) || CTAS[0]).label;
  return `${st.count} × ${st.seconds} s · ${st.language} · ${f} · ${cta}${st.look === 'fire' ? ' · FIRE' : ''}`;
}

/** the settings that shape the scripts, as one signature (a change offers a rewrite) */
const scriptSig = s => JSON.stringify(SCRIPT_KEYS.map(x => (x === 'split' ? SPLIT_TIERS.includes(s.budget.tier) : s[x])));
function setSetting(k, v) {
  const s = V.settings;
  const before = scriptSig(s);
  if (k === 'count') s.count = clamp(Math.round(+v || 1), 1, 20);
  else if (k === 'language') { s.language = String(v); V.langTouched = true; }
  else if (k === 'seconds') s.seconds = LENGTHS.includes(+v) ? +v : s.seconds;
  else if (k === 'cta-kind') { s.cta = { kind: v, text: s.cta.kind === v ? s.cta.text : '' }; V.ctaTouched = true; }
  else if (k === 'cta-text') s.cta = { ...s.cta, text: String(v).slice(0, 200) };
  else if (k === 'caption_style' || k === 'music' || k === 'ai_label') s[k] = v;
  else if (k === 'voice_room') s.voice_room = ROOMS.some(r => r.id === v) ? v : 'light';
  else if (k === 'look') s.look = LOOKS.some(l => l.id === v) ? v : 'classic';
  else if (k === 'talk_engine') s.talk_engine = TALKS.some(t => t.id === v) ? v : 'standard';
  else if (k === 'cta-prod') s.cta = { ...s.cta, product: v === 'dm' ? 'dm' : 'show' };
  else if (k === 'reference') s.reference = isObj(v) && (v.url || v.file) ? { url: str(v.url), file: str(v.file), changes: str(v.changes) } : {};
  else if (k === 'mix') s.mix = MIXES.some(m => m.id === v) ? v : 'auto';
  else if (k === 'formats') s.formats = v.length ? v : ['auto'];
  else if (k === 'tier') s.budget = { ...s.budget, tier: v };
  else if (k === 'cap') s.budget = { ...s.budget, usd_per_video: v };
  if (scriptSig(s) !== before) markStale();
  V.settingsDirty = true;
  saveSettings();
}
function markStale() {
  if (!concepts(V.batch).length || !V.id) return;
  V.stale = true;
  ls.setRaw(staleKey(V.id), '1');
}
const saveSettings = debounce(() => saveSettingsNow(), 600);
async function saveSettingsNow() {
  saveSettings.cancel();
  ls.set(LAST_KEY, { ...V.settings, budget: { ...V.settings.budget } });
  if (!V.id) return true;
  V.settingsDirty = false;
  // "#ad" follows the batch (a product's video discloses it, a topic's does not): never sent from the page
  const { ad_label: _ad, ...send } = V.settings;
  try {
    await SA.save(V.id, { settings: send });
    if (V.batch) V.batch = { ...V.batch, settings: { ...send } };
    return true;
  } catch (e) {
    V.settingsDirty = true;
    ui.toast('Settings were not saved', { kind: 'err', description: e.message });
    return false;
  }
}

const keptConcepts = () => concepts(V.batch).filter((c, i) => !V.removed.has(cIndex(c, i)) && !['removed', 'writing', 'error'].includes(cState(c)));
/** the kept scripts that still need a video: a made one (or one already in the queue) is not sent again — the run
 *  would only re-cut and re-publish it. An edited or regenerated script is a draft again, so it is made anew. */
const toMake = () => keptConcepts().filter(c => !(c.slug && ['done', 'queued', 'running'].includes(cState(c))));
const _scripts = new Map();          // a script.json that lives in a file (not inline) → loaded once
function scriptOf(c) {
  if (isObj(c.script)) return c.script;
  if (Array.isArray(c.beats)) return c;
  const k = typeof c.script === 'string' ? c.script : '';
  return k && _scripts.has(k) ? _scripts.get(k) : null;
}
async function ensureScript(c) {
  const s = scriptOf(c);
  if (s) return s;
  const path = typeof c.script === 'string' ? c.script : '';
  if (!path) return null;
  const d = await api(/^(\/|https?:)/.test(path) ? path : SA.media(V.id, path));
  if (isObj(d)) _scripts.set(path, d);
  return isObj(d) ? d : null;
}
const editing = new Map();           // concept index → true while its card is in edit mode
const regenBusy = new Set();

function scriptCard(c, i, { locked = false } = {}) {
  const n = cIndex(c, i);
  const st = cState(c);
  if (st === 'writing') return `<article class="card sf-sc sk" data-n="${n}" aria-label="Script ${n}, being written" aria-busy="true">
    <header class="sf-sc-h"><span class="badge mono">#${n}</span>${trackBadge(c)}${c.format_name || c.format_id ? `<span class="badge outline truncate">${esc(str(c.format_name) || formatName(c.format_id, V.formats))}</span>` : ''}</header>
    ${str(c.angle) ? `<p class="sf-onscreen">${esc(str(c.angle))}</p>` : ''}${ui.skeleton('line', 3).outerHTML}</article>`;
  const sc = scriptOf(c) || {};
  const hook = isObj(sc.hook) ? sc.hook : isObj(c.hook) ? c.hook : { verbal: str(c.hook) };
  const beats = Array.isArray(sc.beats) ? sc.beats.filter(isObj) : [];
  const flags = [isObj(sc.linter) ? sc.linter.flags : null, isObj(c.linter) ? c.linter.flags : null, c.flags]
    .find(x => Array.isArray(x) && x.length) || [];
  const open = flags.filter(f => isObj(f) && !['fixed', 'resolved', 'rewritten', 'ok'].includes(String(f.status || '').toLowerCase()));
  const rewritten = (isObj(sc.linter) && sc.linter.rewritten) || (isObj(c.linter) && c.linter.rewritten);
  const fname = str(c.format_name) || formatName(c.format_id || sc.format_id, V.formats);
  const secs = num(sc.seconds_target, c.seconds) || V.settings.seconds;
  const busy = regenBusy.has(n) || !!V.waits[`script:${n}`];
  const inQueue = c.slug && (st === 'queued' || st === 'running');
  const off = busy || locked || inQueue;
  const made = c.slug && st === 'done' ? '<span class="badge ok">Made</span>' : inQueue ? `<span class="badge run">${st === 'running' ? 'Rendering' : 'In the queue'}</span>` : '';
  const ed = editing.get(n);
  if (ed) {
    // only the beats' lines: they are what the voice reads. The hook (script.hook.verbal) and the CTA (cta.spoken)
    // follow the hook / CTA beat on save — separate boxes for them changed the card but never the video.
    return `<article class="card sf-sc editing" data-n="${n}" aria-label="Script ${n}, editing">
      <header class="sf-sc-h"><span class="badge mono">#${n}</span><span class="badge outline">${esc(fname)}</span></header>
      ${beats.length ? beats.map((bt, k) => `<label class="sf-bl" for="sfE${n}-${k}">${esc(roleName(bt.role) || `Beat ${k + 1}`)}</label>
        <textarea id="sfE${n}-${k}" class="textarea sf-ed" rows="2" data-ed="beat" data-k="${k}" data-fk="ed-${n}-${k}">${esc(str(bt.line))}</textarea>`).join('')
        : `<p class="sf-line subtle">${icon('info', 14)}<span>This script has no lines to edit — regenerate it.</span></p>`}
      <footer class="sf-sc-f"><button type="button" class="btn sm primary" data-act="sc-save" data-n="${n}" data-fk="sv-${n}">Save</button>
        <button type="button" class="btn sm ghost" data-act="sc-cancel" data-n="${n}">Cancel</button></footer></article>`;
  }
  return `<article class="card sf-sc${busy ? ' busy' : ''}" data-n="${n}" aria-label="Script ${n}" aria-busy="${busy}">
    <header class="sf-sc-h"><span class="badge mono">#${n}</span>${trackBadge(c)}<span class="badge outline truncate">${esc(fname)}</span>${made}<span class="spacer"></span>
      <span class="mono subtle sf-sc-len">${beats.length ? `${beats.length} beats · ` : ''}~${secs} s</span></header>
    ${st === 'error' && c.error ? `<p class="sf-verr err-text">${icon('alert-circle', 14)} ${esc(str(c.error))}</p>` : ''}
    ${c.note ? `<p class="sf-line subtle">${icon('info', 14)}<span>${esc(str(c.note))}</span></p>` : ''}
    ${busy ? `<div class="sf-sc-busy">${ui.skeleton('line', 3).outerHTML}${waitHtml(`script:${n}`) || ''}</div>` : `
    <p class="sf-hook">“${esc(str(hook.verbal) || str(c.hook_line) || str(c.angle) || '—')}”</p>
    ${str(hook.on_screen) ? `<p class="sf-onscreen"><span class="subtle">On screen</span> ${esc(str(hook.on_screen))}</p>` : ''}
    ${flags.length || rewritten ? `<p class="sf-lint">${open.length ? `<span class="badge warn" tabindex="0" data-tip="${esc(open.map(f => `${str(f.label || f.rule)}: ${str(f.fix || f.text)}`).join('\n').slice(0, 600))}">${icon('shield', 12)}${open.length} to check</span>` : ''}${rewritten || flags.length > open.length ? `<span class="badge ok">${icon('shield', 12)}Claims checked</span>` : ''}</p>` : ''}
    ${beats.length ? `<details class="sf-beats"><summary>Beats</summary><ol>${beats.map(bt => `<li><span class="sf-role">${esc(roleName(bt.role))}</span>
      <span class="sf-bline">${esc(str(bt.line))}</span>${isObj(bt.shot) && bt.shot.type ? `<small class="subtle">${esc(String(bt.shot.type).replace(/_/g, ' '))}${bt.shot.framing ? ` · ${esc(bt.shot.framing)}` : ''}</small>` : ''}</li>`).join('')}</ol></details>`
      : typeof c.script === 'string' ? `<button type="button" class="btn xs ghost" data-act="sc-load" data-n="${n}">Show beats</button>` : ''}`}
    <footer class="sf-sc-f">
      <button type="button" class="btn sm" data-act="sc-edit" data-n="${n}" data-fk="e-${n}"${off || st === 'error' ? ' disabled' : ''}>${icon('edit', 14)}<span>Edit</span></button>
      <button type="button" class="btn sm ghost" data-act="sc-regen" data-n="${n}" data-fk="r-${n}"${off ? ' disabled' : ''}>${icon('refresh', 14)}<span>${st === 'error' ? 'Try again' : 'Regenerate'}</span></button>
      <span class="spacer"></span>
      <button type="button" class="btn icon sm ghost" data-act="sc-remove" data-n="${n}" aria-label="Remove script ${n}" data-tip="Remove"${off ? ' disabled' : ''}>${icon('trash', 16)}</button>
    </footer></article>`;
}
const ROLE = { hook: 'Hook', problem: 'Problem', proof: 'Proof', value: 'Value', mechanism: 'How it works', product: 'Product', offer: 'Offer', cta: 'Call to action', transition: 'Bridge' };
const roleName = r => ROLE[String(r || '').toLowerCase()] || str(r);

BODIES.scripts = () => {
  const all = concepts(V.batch), kept = keptConcepts();
  const planning = !!V.waits.plan;
  const open = V.showSettings || (!all.length && !planning);
  let html = errHtml('scripts');
  if (open) {
    html += settingsHtml() + `<div class="sf-actions"><button type="button" class="btn primary" data-act="plan" data-fk="plan"${planning ? ' disabled' : ''}>${icon('sparkles', 16)}<span>${esc(`${all.length ? 'Rewrite' : 'Write'} ${plural(V.settings.count, 'script')}`)}</span></button>
      ${all.length ? '<button type="button" class="btn ghost" data-act="hide-settings" data-fk="hide-settings">Keep these scripts</button>' : ''}</div>`;
  } else {
    html += `<p class="sf-line sf-setline">${icon('sliders', 14)}<span class="truncate">${esc(settingsLine())}</span>
      <button type="button" class="btn xs ghost" data-act="show-settings" data-fk="show-settings"${planning ? ' disabled' : ''}>Change</button></p>`;
  }
  if (planning) {
    const fresh = all.length && all.some(c => cState(c) === 'writing') ? all : [];
    const left = Math.max(0, Math.min(V.settings.count, 6) - fresh.length);
    return html + `${waitHtml('plan') || `<div class="sf-wait" role="status"><span class="spinner"></span><span class="sf-wait-l">Getting ready</span></div>`}
      <div class="sf-scs">${fresh.map((c, i) => scriptCard(c, i, { locked: true })).join('')}
        ${Array.from({ length: fresh.length ? 0 : Math.min(left, 3) }, () => `<div class="card sf-sc sk">${ui.skeleton('line', 4).outerHTML}</div>`).join('')}</div>`;
  }
  if (!all.length) return html;
  return html + `${launched(V.batch) ? `<p class="sf-line">${icon('video', 14)}<span>Some of these are already videos.</span> <button type="button" class="btn xs" data-act="to-videos">See the videos</button></p>` : ''}
    ${V.stale && !open ? `<div class="callout info sf-stale">${icon('info', 18)}<div class="callout-body"><p>Settings changed since these were written.</p></div>
      <button type="button" class="btn sm" data-act="rewrite">${icon('refresh', 14)}<span>Rewrite all</span></button></div>` : ''}
    <div class="sf-scs">${all.map((c, i) => (V.removed.has(cIndex(c, i)) || cState(c) === 'removed') ? '' : scriptCard(c, i)).join('')}</div>
    ${all.every((c, i) => V.removed.has(cIndex(c, i))) ? `<p class="sf-line subtle">${icon('info', 14)}<span>Every script is removed.</span> <button type="button" class="btn xs" data-act="unremove">Bring them back</button></p>` : ''}
    <div class="sf-actions"><button type="button" class="btn primary" data-act="scripts-next" data-fk="scripts-next"${kept.length ? '' : ' disabled'}>Continue</button>
      <span class="sf-cost mono subtle">${costLine()}</span></div>`;
};
after.scripts = () => {
  const paintCost = () => { const c = V.root && q('#sf-body-scripts .sf-cost'); if (c) c.textContent = costLine(); };
  estimate(V.settings.budget.tier).then(paintCost, () => {});
};

async function plan() {
  delete V.errs.scripts;
  await saveSettingsNow();
  const rewrite = concepts(V.batch).length > 0;
  V.showSettings = false;
  reach('scripts');
  if (rewrite) { rewriteAll(); return; }
  planScripts();
}
/** "Rewrite all": new cards replace every card of the batch — made videos leave this page (not the library), so ask */
async function rewriteAll() {
  const made = concepts(V.batch).filter(c => c.slug && cState(c) === 'done').length;
  if (made && !(await ui.confirm({ title: 'Write new scripts?', ok: 'Write new scripts',
    text: `${plural(made, 'video')} of this batch ${made === 1 ? 'is' : 'are'} made. New scripts replace every card here — the made videos stay in All Projects.` }))) { if (V.open === 'scripts') paintBody(); return; }
  planScripts();
}
async function planScripts({ resume = false } = {}) {
  if (V.waits.plan || !V.id) return;
  delete V.errs.scripts;
  const n = V.settings.count;
  const label = `Writing ${plural(n, 'script')}`;
  const sig = b => JSON.stringify(concepts(b).map(c => [c.index, c.uid, c.hook, c.format_id]));
  const hadAny = concepts(V.batch).length > 0;
  let seen = '';
  const onPoll = b => {                                    // each script shows as soon as it is written
    const now = JSON.stringify(concepts(b).map(c => [c.index, c.state, c.hook_line || '']));
    if (now !== seen) { seen = now; if (V.open === 'scripts') paintBody(); }
  };
  const opts = { done: b => concepts(b).length > 0 && !concepts(b).some(c => cState(c) === 'writing'), sig: hadAny ? sig : null, label, step: 'scripts', onPoll };
  try {
    if (resume) await waitTask('plan', opts);
    else await runTask('plan', () => SA.plan(V.id, V.settings), opts);
  } catch (e) {
    if (isAbort(e)) return;
    paintHeads();
    // 409: the batch is not there yet — no character drawn ("Pick a character first."), or no topic / product: the
    // step that is missing opens, with the server's words
    if (e && e.status === 409 && (!hasPersona(V.batch) || !hasSubject(V.batch))) {
      ui.toast(e.message || 'Finish the steps before it first.', { kind: 'warn' });
      const step = hasChar(V.batch) ? 'topic' : 'character';
      reach(step);
      openStep(step);
      return;
    }
    stepError('scripts', e, () => planScripts());
    return;
  }
  if (!concepts(V.batch).length) { stepError('scripts', new ApiError('No scripts came back.'), () => planScripts()); return; }
  V.stale = false;
  ls.del(staleKey(V.id));
  V.removed = new Set();
  ls.del(removedKey(V.id));
  paintHeads();
  if (V.open === 'scripts') paintBody();
}
function findConcept(n) { return concepts(V.batch).find((c, i) => cIndex(c, i) === n) || null; }
function repaintCard(n) {
  const card = V.root && q(`.sf-sc[data-n="${n}"]`);
  const c = findConcept(n);
  if (!card || !c) { if (V.open === 'scripts') paintBody(); return; }
  const i = concepts(V.batch).indexOf(c);
  const keep = captureFocus(card);
  const fresh = h(scriptCard(c, i));
  card.replaceWith(fresh);
  restoreFocus(fresh, keep);
}
async function editScript(n) {
  const c = findConcept(n);
  if (!c) return;
  try { await ensureScript(c); } catch (e) { ui.toast('The script did not load', { kind: 'err', description: e.message }); return; }
  editing.set(n, true);
  repaintCard(n);
  q(`[data-fk="ed-${n}-0"]`)?.focus();
}
const untagged = s => String(s || '').replace(/\[[^[\]\n]{1,60}\]/g, ' ').replace(/\s{2,}/g, ' ').trim();   // v4 audio tags out
async function saveScript(n) {
  const c = findConcept(n);
  const card = q(`.sf-sc[data-n="${n}"]`);
  if (!c || !card) return;
  const base = JSON.parse(JSON.stringify(scriptOf(c) || {}));
  const beats = Array.isArray(base.beats) ? base.beats : [];
  const was = beats.map(b => (isObj(b) ? str(b.line) : ''));
  for (const el of $$('[data-ed=beat]', card)) { const k = +el.dataset.k; if (isObj(beats[k])) beats[k].line = el.value.trim(); }
  if (beats.some(b => isObj(b) && !str(b.line) && !(isObj(b.shot) && b.shot.type === 'card'))) { ui.toast('A beat is empty — write a line or regenerate', { kind: 'warn' }); return; }
  // the card's hook and the CTA line follow the beats the voice reads
  const role = r => k => isObj(beats[k]) && String(beats[k].role || '').toLowerCase() === r;
  const ks = beats.map((_, k) => k);
  const hk = ks.find(role('hook')) ?? 0;
  const ck = ks.filter(role('cta')).pop();
  if (isObj(beats[hk]) && str(beats[hk].line) !== was[hk]) base.hook = { ...(isObj(base.hook) ? base.hook : {}), verbal: untagged(beats[hk].line) };
  if (ck != null && str(beats[ck].line) !== was[ck]) base.cta = { ...(isObj(base.cta) ? base.cta : {}), spoken: untagged(beats[ck].line) };
  const btn = $('[data-act=sc-save]', card);
  if (btn) btn.classList.add('loading');
  try {
    mergeAnswer(await SA.script(V.id, n, { script: base }));
    const cc = findConcept(n);
    if (cc && !isObj(cc.script) && !Array.isArray(cc.beats)) {
      if (typeof cc.script === 'string') _scripts.set(cc.script, base); else cc.script = base;
    }
    editing.delete(n);
    repaintCard(n);
    q(`[data-fk="e-${n}"]`)?.focus({ preventScroll: true });
    ui.toast(`Script ${n} saved`, { kind: 'ok', timeout: 1800 });
  } catch (e) {
    if (btn) btn.classList.remove('loading');
    ui.toast(`Script ${n} was not saved`, { kind: 'err', description: e.message });
  }
}
async function regenScript(n, { resume = false } = {}) {
  const name = `script:${n}`;
  if (V.waits[name] || regenBusy.has(n)) return;
  regenBusy.add(n);
  editing.delete(n);
  repaintCard(n);
  const sig = b => { const c = concepts(b).find((x, i) => cIndex(x, i) === n); return JSON.stringify(c ? [c.hook, c.format_id, c.script] : null); };
  try {
    const opts = { done: b => !!concepts(b).find((x, i) => cIndex(x, i) === n), sig, label: 'Rewriting', step: 'scripts', paint: () => repaintCard(n) };
    if (resume) await waitTask(name, opts);
    else await runTask(name, () => SA.script(V.id, n, { regenerate: true }), opts);
    const c = findConcept(n);
    if (c && typeof c.script === 'string') _scripts.delete(c.script);
  } catch (e) {
    if (!isAbort(e)) ui.toast(`Script ${n} was not rewritten`, { kind: 'err', description: e.message });
  } finally {
    regenBusy.delete(n);
    if (V.root) repaintCard(n);
  }
}
function removeScript(n) {
  V.removed.add(n);
  ls.set(removedKey(V.id), [...V.removed]);
  paintBody();
  paintHeads();
  ui.toast(`Script ${n} removed`, { kind: 'info', timeout: 5000, action: { label: 'Undo', fn: () => { V.removed.delete(n); ls.set(removedKey(V.id), [...V.removed]); if (V.open === 'scripts') paintBody(); paintHeads(); } } });
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// 4 · Video — the budget, then "Make N videos"
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const estKey = tier => [tier, V.settings.count, V.settings.seconds, mixParam(V.settings.mix), V.id, V.settings.talk_engine].join('|');
function estimate(tier) {
  const k = estKey(tier);
  const hit = V.est.get(k);
  if (hit) return hit.p;
  const count = V.settings.count;
  const e = { p: null, value: null, err: '' };
  const q0 = { tier, count, seconds: V.settings.seconds, mix: mixParam(V.settings.mix), batch: V.id || '', talk_engine: V.settings.talk_engine || 'standard' };
  e.p = SA.estimate(q0).then(d => {
    if (isObj(d) && isObj(d.tiers)) {
      // the answer carries every tier: fill their entries too, so the other chips need no call of their own
      for (const t of TIERS) {
        if (t.id === tier || !isObj(d.tiers[t.id])) continue;
        const kk = estKey(t.id);
        const other = V.est.get(kk);
        const val = normEstimate(d.tiers[t.id], count);
        if (other && other.value) continue;
        V.est.set(kk, { p: Promise.resolve(val), value: val, err: '' });
      }
      if (isObj(d.tiers[tier])) { e.value = normEstimate(d.tiers[tier], count); e.cap = num(d.cap_usd); e.notes = Array.isArray(d.notes) ? d.notes.map(str) : []; return e.value; }
    }
    e.value = normEstimate(d, count);
    e.cap = num(d && d.cap_usd);
    return e.value;
  }).catch(err => { e.err = (err && err.message) || 'unavailable'; V.est.delete(k); throw err; });
  V.est.set(k, e);
  return e.p;
}
async function loadHeygen() {
  // a connected account whose credit read failed answers {connected: true, error: …} — api() throws on any `error`,
  // and that must not turn into "HeyGen isn't connected" + a second sign-in
  try { V.heygen = await api(HEYGEN_STATUS); }
  catch (e) { V.heygen = e && isObj(e.data) && typeof e.data.connected === 'boolean' ? e.data : { connected: false, error: e.message }; }
  if (V.open === 'video') paintHeygen();
}
function heygenHtml() {
  const g = V.heygen;
  if (!g) return '';
  if (g.connected) {
    const c = num(g.credits);
    return c != null ? `<p class="sf-line subtle">${icon('check-circle', 14)}<span>HeyGen · ${fmt.num(Math.round(c))} credits left</span></p>` : '';
  }
  return `<div class="callout warn sf-hg" role="status">${icon('alert', 18)}<div class="callout-body"><p>HeyGen isn’t connected — presenters fall back to a slower engine.</p></div>
    <button type="button" class="btn sm primary" data-act="hg-connect">${icon('link', 14)}<span>Connect HeyGen</span></button></div>`;
}
function paintHeygen() {
  const box = V.root && q('.sf-hg-host');
  if (box) box.innerHTML = heygenHtml();
}
BODIES.video = () => {
  const s = V.settings;
  const cap = s.budget.usd_per_video;
  const make = toMake(), kept = keptConcepts();
  return `${errHtml('video')}
    <div class="sf-hg-host">${heygenHtml()}</div>
    <div class="sf-tiers" role="radiogroup" aria-label="Budget">${TIERS.map(t => `<button type="button" class="sf-tier" role="radio" aria-checked="${s.budget.tier === t.id}"
      tabindex="${s.budget.tier === t.id ? 0 : -1}" data-act="tier" data-v="${t.id}" data-fk="tier-${t.id}">
      <span class="sf-tier-h"><b>${esc(t.label)}</b>${t.id === DEFAULT_TIER ? '<span class="badge accent">Recommended</span>' : ''}</span>
      <span class="sf-tier-e mono" data-est="${t.id}"><span class="skeleton sk-line" style="width:80%"></span></span>
      <small>${esc(t.gets)}</small></button>`).join('')}</div>
    ${V.stale ? `<div class="callout info sf-stale">${icon('info', 18)}<div class="callout-body"><p>Settings changed since the scripts were written — Lean and Standard write a talking action as two shots.</p></div>
      <button type="button" class="btn sm" data-act="to-scripts-step">${icon('refresh', 14)}<span>Rewrite in Scripts</span></button></div>` : ''}
    <div class="field sf-cap-f"><label class="field-label" for="sfCap">Cap per video <span class="opt">optional</span></label>
      <div class="sf-money"><span aria-hidden="true">$</span><input id="sfCap" class="input mono" type="number" min="0.5" max="500" step="0.5" inputmode="decimal" data-set="cap" data-fk="cap" value="${cap != null ? cap : ''}" placeholder="—"></div>
      <span class="field-hint">Frontier picks cheaper shots instead of going over.</span></div>
    <div class="sf-actions sf-make">
      ${!make.length && kept.length && launched(V.batch) ? `<button type="button" class="btn primary lg" data-act="to-videos" data-fk="run">${icon('video', 18)}<span>See the videos</span></button>`
        : `<button type="button" class="btn primary lg" data-act="run" data-fk="run"${make.length ? '' : ' disabled'}>${icon('video', 18)}<span>Make ${plural(make.length, 'video')}</span></button>`}
      <span class="sf-cost mono subtle">${costLine()}</span>
    </div>`;
};
after.video = () => {
  if (!V.heygen) loadHeygen();
  // the picked tier first: its answer carries the others, so four chips cost one request
  const first = V.settings.budget.tier;
  paintEstimate(first);
  estimate(first).catch(() => {}).finally(() => { for (const t of TIERS) if (t.id !== first) paintEstimate(t.id); });
};
function paintEstimate(tier) {
  const cell = () => V.root && q(`[data-est="${tier}"]`);
  const show = e => {
    const c = cell();
    if (!c) return;
    if (!e) { c.innerHTML = '<span class="subtle">estimate unavailable</span>'; return; }
    const parts = [e.per != null ? `≈ ${fmt.usd(e.per)} a video` : '', e.total != null ? `${fmt.usd(e.total)} total` : '',
      e.credits != null ? `${fmt.num(Math.round(e.credits))} HeyGen credits` : ''].filter(Boolean);
    c.textContent = parts.join(' · ') || '—';
    const gets = e.line && c.closest('.sf-tier') && $('small', c.closest('.sf-tier'));
    if (gets) gets.textContent = e.line;                  // the server's own words for what the tier gets
    if (tier === V.settings.budget.tier) {
      const cap = q('#sfCap'), ent = V.est.get(estKey(tier));
      const sugg = ent && ent.cap != null ? ent.cap : e.per;
      if (cap && sugg != null) cap.placeholder = sugg.toFixed(2);
      const hint = q('.sf-cap-f .field-hint'), set = V.settings.budget.usd_per_video;
      if (hint) hint.textContent = set && e.per != null && set < e.per * 0.8
        ? `Under this tier’s ≈ ${fmt.usd(e.per)} — Frontier uses cheaper shots to stay inside it.`
        : 'Frontier picks cheaper shots instead of going over.';
      const cost = q('#sf-body-video .sf-cost');
      if (cost) cost.textContent = costLine();
      paintHeads();
    }
  };
  estimate(tier).then(show, () => show(null));
}
/** "≈ $14.20 · 85 HeyGen credits" for the scripts that will be made, from the picked tier's estimate */
function costLine() {
  const e = V.est.get(estKey(V.settings.budget.tier));
  const est = e && e.value, n = toMake().length, count = V.settings.count || 1;
  if (!est || est.per == null || !n) return '';
  const credits = est.credits != null ? est.credits * n / count : null;
  return `≈ ${fmt.usd(est.per * n)}${credits != null ? ` · ${fmt.num(Math.round(credits))} HeyGen credits` : ''}`;
}

async function makeVideos(btn) {
  const kept = toMake();
  if (!kept.length) return;
  if (Object.keys(V.waits).length) { ui.toast('Wait for the scripts to finish', { kind: 'warn' }); return; }
  btn.classList.add('loading');
  await saveSettingsNow();
  const all = concepts(V.batch);
  const indexes = kept.map(c => cIndex(c, all.indexOf(c)));
  let r;
  try { r = await SA.run(V.id, indexes); }
  catch (e) {
    btn.classList.remove('loading');
    stepError('video', e, null);
    return;
  }
  mergeAnswer(r);
  ls.del(CUR_KEY);
  // the removed cards stay removed (they are drafts the server still holds): back on Scripts they must not come
  // back and be counted into the next "Make N videos"
  const n = Array.isArray(r && r.slugs) ? r.slugs.length : indexes.length;
  ui.toast(`${plural(n, 'video')} in the queue`, { kind: 'ok', description: 'They render one after another.' });
  poll.now();
  try { const b = batchFrom(await SA.get(V.id, V.ac.signal)); if (b) takeBatch(b); } catch { /* the batch poll catches up */ }
  if (!launched(V.batch) && Array.isArray(r && r.slugs)) {
    // an older answer without states: mark the sent concepts queued so the batch view shows them
    const slugs = r.slugs;
    V.batch = { ...V.batch, concepts: all.map(c => { const k = indexes.indexOf(cIndex(c, all.indexOf(c))); return k >= 0 ? { ...c, slug: c.slug || slugs[k], state: 'queued' } : c; }) };
  }
  V.mode = 'batch';
  paintStage();
  startBatchPoll();
  loadBatches();
  q('.sf-bv h2')?.focus({ preventScroll: true });
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// the batch view — 9:16 players, state per video, Download, Copy caption, cost
// ═══════════════════════════════════════════════════════════════════════════════════════════════
const _exists = new Map();           // url → Promise<boolean> (HEAD, once)
function exists(url) {
  if (!_exists.has(url)) {
    const p = fetch(url, { method: 'HEAD', cache: 'no-store' }).then(r => r.ok).catch(() => false);
    _exists.set(url, p);
    p.then(ok => { if (!ok) setTimeout(() => _exists.delete(url), 15000); });
  }
  return _exists.get(url);
}
/** a card's files. The server lists only the files on disk (then a missing one is really missing); without a list
 *  the app's own job routes are tried (and the tabs check them with a HEAD). */
function filesOf(c) {
  const s = c.slug ? enc(c.slug) : '';
  const listed = isObj(c.files);
  const f = listed ? c.files : {};
  const u = (k, file) => (typeof f[k] === 'string' && f[k]) || (listed && k !== 'costs' && k !== 'poster' ? ''
    : s ? (k === 'master' ? `/f/video/${s}` : k === 'poster' ? jobPoster(c.slug) : `/f/thumb/${s}/${file}`) : '');
  return { listed, master: u('master', 'video.mp4'), ad_cut: u('ad_cut', 'ad_cut.mp4'), teaser: u('teaser', 'teaser.mp4'),
    poster: u('poster', 'poster.jpg'), post: u('post', 'post.txt'), costs: u('costs', 'costs.json') };
}
function liveOf(c) {
  const st = cState(c);
  const job = isObj(c.job) ? { state: c.job.state, progress: num(c.job.progress) || 0, line: str(c.job.line), error: str(c.job.error) } : null;
  const l = (c.slug ? V.live.get(c.slug) : null) || job;
  if (l && (l.state === 'running' || l.state === 'queued') && st !== 'done' && st !== 'error') return l;
  if (l && (l.state === 'done' || l.state === 'error') && st !== 'done' && st !== 'error') return l;
  return { state: st === 'draft' && c.slug ? 'stopped' : st, progress: 0, error: str(c.error || c.note) };
}
function batchView() {
  const b = V.batch, p = prod(b);
  const sent = concepts(b).filter(c => c.slug && cState(c) !== 'removed');
  return h(`<section class="sf-bv" aria-labelledby="sfBvH">
    <header class="sf-bv-head">
      <img class="sf-bv-face" src="${esc(str((persona(b) || {}).image_url) || SA.media(V.id, str((persona(b) || {}).image) || 'persona/master.jpg'))}" alt="" loading="lazy" decoding="async">
      <div class="sf-bv-t"><h2 id="sfBvH" tabindex="-1">${esc(str(pget(p, 'name').val) || 'Your videos')}</h2>
        <p class="sf-bv-sum subtle" aria-live="polite"></p></div>
      <div class="sf-bv-cost mono" aria-live="polite"></div>
      <button type="button" class="btn sm ghost" data-act="to-scripts">${icon('edit', 14)}<span>Scripts</span></button>
    </header>
    <div class="sf-bv-line" role="status" aria-live="polite"></div>
    <div class="sf-vgrid">${sent.map(c => `<article class="sf-vc" data-slug="${esc(c.slug)}" data-n="${cIndex(c, concepts(b).indexOf(c))}"></article>`).join('')}</div>
    ${!sent.length ? '<p class="sf-line subtle">Nothing was sent to the queue.</p>' : ''}
  </section>`);
}
function paintVideos() {
  if (!V.root || V.mode !== 'batch') return;
  const b = V.batch;
  const all = concepts(b);
  const sent = all.filter(c => c.slug && cState(c) !== 'removed');
  const counts = { done: 0, running: 0, queued: 0, error: 0, stopped: 0 };
  let spent = 0, spentKnown = false, running = null;
  for (const c of sent) {
    const l = liveOf(c);
    counts[l.state] = (counts[l.state] || 0) + 1;
    if (l.state === 'running') running = { c, l };
    const usd = costOf(c);
    if (usd != null) { spent += usd; spentKnown = true; }
    const card = $(`.sf-vc[data-slug="${CSS.escape(c.slug)}"]`, V.root);
    if (card) paintVideoCard(card, c, l);
  }
  const sum = q('.sf-bv-sum');
  if (sum) sum.textContent = [plural(sent.length, 'video'), counts.done ? `${counts.done} done` : '', counts.running ? `${counts.running} rendering` : '',
    counts.queued ? `${counts.queued} queued` : '', counts.error ? `${counts.error} failed` : '', counts.stopped ? `${counts.stopped} stopped` : ''].filter(Boolean).join(' · ');
  const cost = q('.sf-bv-cost');
  const total = num(b.usd_total);
  if (cost) cost.textContent = spentKnown || total ? `${fmt.usd(spentKnown ? Math.max(spent, total || 0) : total)} spent` : '';
  const line = q('.sf-bv-line');
  if (line) {
    if (running) {
      const k = sent.indexOf(running.c) + 1;
      const step = V.liveStep || stepOf(running.l.line || '');
      line.innerHTML = `<span class="spinner"></span><span>Rendering ${k} of ${sent.length}${step ? ` · ${esc(step)}` : ''}${running.l.progress ? ` · ${fmt.pct(running.l.progress)}` : ''}</span>`;
      line.hidden = false;
    } else if (counts.queued) {
      line.innerHTML = `<span class="status queued"><i class="dot"></i>Queued</span><span class="subtle">Waits for the video before it.</span>`;
      line.hidden = false;
    } else line.hidden = true;
  }
}
function costOf(c) {
  const cc = isObj(c.costs) ? c.costs : null;
  const v = num(cc && cc.usd_total, c.usd_total, c.usd);
  if (v != null) return v;
  const loaded = c.slug && _costs.get(c.slug);
  return loaded && num(loaded.usd_total);
}
const _costs = new Map();
function loadCosts(c) {
  if (!c.slug || _costs.has(c.slug) || isObj(c.costs)) return;
  _costs.set(c.slug, null);
  api(filesOf(c).costs).then(d => { if (isObj(d)) { _costs.set(c.slug, d); paintVideos(); } }).catch(() => {});
}
function paintVideoCard(card, c, l) {
  const sig = `${l.state}|${c.title || ''}|${JSON.stringify(c.files || null)}`;
  const files = filesOf(c);
  const title = str(c.title) || str(isObj(c.hook) ? c.hook.verbal : c.hook) || `Video ${card.dataset.n}`;
  if (card.dataset.sig !== sig) {
    card.dataset.sig = sig;
    const done = l.state === 'done';
    const tab = card.dataset.tab || 'master';
    card.innerHTML = `
      <div class="sf-player${done ? '' : ' wait'}" id="sf-pl-${esc(card.dataset.n)}"${done ? ' role="tabpanel"' : ''}>
        ${done ? `<video controls playsinline preload="metadata" poster="${esc(files.poster)}" aria-label="${esc(title)}"></video>`
          : `<img src="${esc(files.poster)}" alt="" loading="lazy" decoding="async" data-probe><span class="sf-pstate">${stateHtml(l)}</span>`}
      </div>
      ${done ? `<div class="seg sf-vtabs" role="tablist" aria-label="Version of video ${esc(card.dataset.n)}">${EXPORTS.map(x => `<button type="button" role="tab" data-act="vtab" data-tab="${x.id}" aria-controls="sf-pl-${esc(card.dataset.n)}" aria-selected="${x.id === tab}" tabindex="${x.id === tab ? 0 : -1}">${esc(x.label)}</button>`).join('')}</div>` : ''}
      <div class="sf-vmeta"><b class="clamp-2" title="${esc(title)}">${esc(title)}</b>${done ? '' : `<span class="sf-vstate">${stateHtml(l)}</span>`}</div>
      ${(l.state === 'error' || l.state === 'stopped') && l.error ? `<p class="sf-verr ${l.state === 'error' ? 'err-text' : 'subtle'} clamp-2" title="${esc(l.error)}">${esc(l.error)}</p>` : ''}
      ${l.state === 'error' || l.state === 'stopped' ? `<div class="sf-vacts"><button type="button" class="btn sm" data-act="vagain">${icon('refresh', 14)}<span>Make again</span></button></div>` : ''}
      ${done ? `<div class="sf-vacts"><a class="btn sm primary" data-act="vdl" href="${esc(files.master)}" download="${esc(fileSafe(title))}.mp4">${icon('download', 14)}<span>Download</span></a>
        <button type="button" class="btn sm" data-act="vcap">${icon('copy', 14)}<span>Copy caption</span></button></div>` : ''}
      <div class="sf-vcost mono subtle"></div>`;
    for (const img of $$('img[data-probe]', card)) img.addEventListener('error', () => img.remove(), { once: true });
    if (done) { setVideoTab(card, c, tab); loadCosts(c); checkTabs(card, c); }
  } else if (l.state === 'running') {
    for (const el of $$('.sf-vstate, .sf-pstate', card)) el.innerHTML = stateHtml(l);
  }
  const usd = costOf(c);
  const cc = isObj(c.costs) ? c.costs : (_costs.get(c.slug) || null);
  const credits = num(cc && cc.heygen_credits);
  const budget = num(cc && cc.budget_usd) ?? V.settings.budget.usd_per_video;
  const cl = $('.sf-vcost', card);
  if (cl) cl.textContent = usd != null ? [fmt.usd(usd), credits ? `${fmt.num(Math.round(credits))} HeyGen credits` : '', budget ? `budget ${fmt.usd(budget)}` : ''].filter(Boolean).join(' · ') : '';
}
function stateHtml(l) {
  if (l.state === 'running') {
    const step = V.liveStep || stepOf(l.line || '');
    return `<span class="status run"><i class="dot"></i>${esc(step || 'Rendering')}${l.progress ? ` · ${fmt.pct(l.progress)}` : ''}</span>`;
  }
  if (l.state === 'queued') return '<span class="status queued"><i class="dot"></i>Queued</span>';
  if (l.state === 'error') return '<span class="status err"><i class="dot"></i>Failed</span>';
  if (l.state === 'done') return '<span class="status ok"><i class="dot"></i>Done</span>';
  if (l.state === 'stopped') return '<span class="status warn"><i class="dot"></i>Stopped</span>';
  return '<span class="status queued"><i class="dot"></i>Waiting</span>';
}
function setVideoTab(card, c, tab) {
  const files = filesOf(c);
  const url = files[tab] || files.master;
  card.dataset.tab = tab;
  const v = $('video', card);
  if (v && v.getAttribute('src') !== url) { try { v.pause(); } catch { /* ignore */ } v.src = url; }
  for (const b of $$('[data-act=vtab]', card)) { const on = b.dataset.tab === tab; b.setAttribute('aria-selected', String(on)); b.tabIndex = on ? 0 : -1; }
  const dl = $('[data-act=vdl]', card);
  const title = $('.sf-vmeta b', card)?.textContent || 'short';
  if (dl) { dl.href = url; dl.setAttribute('download', `${fileSafe(title)}${tab === 'master' ? '' : ` — ${tab === 'ad_cut' ? 'ad cut' : 'teaser'}`}.mp4`); }
}
function checkTabs(card, c) {
  const files = filesOf(c);
  for (const x of EXPORTS) {
    if (x.id === 'master') continue;
    (files[x.id] ? (files.listed ? Promise.resolve(true) : exists(files[x.id])) : Promise.resolve(false)).then(ok => {
      const b = card.isConnected && $(`[data-act=vtab][data-tab="${x.id}"]`, card);
      if (!b) return;
      b.disabled = !ok;
      if (!ok) b.dataset.tip = 'Not made for this video';
      else delete b.dataset.tip;
    });
  }
}
async function copyCaption(c, btn) {
  let text = str(c.caption);
  if (!text && isObj(c.post)) text = [str(c.post.caption), strs(c.post.hashtags).map(t => (t.startsWith('#') ? t : '#' + t)).join(' '), str(c.post.disclosure)].filter(Boolean).join('\n\n');
  if (!text && filesOf(c).post) {
    btn.classList.add('loading');
    try {
      const r = await fetch(filesOf(c).post, { cache: 'no-store' });
      if (r.ok) text = (await r.text()).trim();
    } catch { /* below */ }
    btn.classList.remove('loading');
  }
  if (!text) { ui.toast('No caption for this video yet', { kind: 'warn' }); return; }
  copyText(text);
}

/** a failed or stopped video into the queue again (finished steps are reused, so only the rest is paid) */
async function remake(n, btn) {
  if (!n) return;
  btn.classList.add('loading');
  try {
    mergeAnswer(await SA.run(V.id, [n]));
    poll.now();
    const b = batchFrom(await SA.get(V.id, V.ac.signal));
    if (b) takeBatch(b);
    ui.toast('Back in the queue', { kind: 'ok', timeout: 2200 });
  } catch (e) {
    if (isAbort(e)) return;
    btn.classList.remove('loading');
    ui.toast('It did not go into the queue', { kind: 'err', description: e.message });
    return;
  }
  paintVideos();
  startBatchPoll();
}

// polling while videos are on their way: the batch every few seconds, the running one's step from its log
function startBatchPoll() {
  clearTimeout(V.batchPollT);
  const id = V.id;
  const loop = async () => {
    if (!V.root || V.mode !== 'batch' || V.id !== id) return;
    const pending = concepts(V.batch).some(c => c.slug && ['queued', 'running'].includes(liveOf(c).state));
    try {
      const b = batchFrom(await SA.get(id, V.ac.signal));
      if (b && V.id === id) { takeBatch(b); paintVideos(); }
    } catch (e) { if (isAbort(e)) return; }
    const still = concepts(V.batch).some(c => c.slug && ['queued', 'running'].includes(liveOf(c).state));
    if (!still && !pending) return;
    V.batchPollT = setTimeout(loop, document.hidden ? 30000 : 8000);
  };
  V.batchPollT = setTimeout(loop, 8000);
}
function onQueue(q) {
  if (!V.root || V.mode !== 'batch' || !q) return;
  const slugs = new Set(concepts(V.batch).map(c => c.slug).filter(Boolean));
  let changed = false, run = null;
  // /api/queue lists the running and queued rows first, then the last finished ones — a video made again (Make
  // again) is in both, and its history row carries no progress: the first row of a slug is the live one
  const seen = new Set();
  for (const j of q.jobs || []) {
    if (!j || !slugs.has(j.slug) || seen.has(j.slug)) continue;
    seen.add(j.slug);
    const prev = V.live.get(j.slug);
    const cur = { state: j.state, progress: num(j.progress) || 0, line: str(j.line), error: str(j.error) };
    if (!prev || prev.state !== cur.state || prev.progress !== cur.progress || prev.line !== cur.line) { V.live.set(j.slug, cur); changed = true; }
    if (j.state === 'running') run = j.slug;
  }
  if (run && Date.now() - V.statusAt > 5000) {
    V.statusAt = Date.now();
    api(`/api/status/${enc(run)}`, { signal: V.ac.signal }).then(d => {
      const s = stepOf(d && d.lines);
      if (s && s !== V.liveStep) { V.liveStep = s; paintVideos(); }
    }).catch(() => {});
  }
  if (!run && V.liveStep) { V.liveStep = ''; changed = true; }
  if (changed) paintVideos();
}
function onJobDone({ slug }) {
  if (!V.root || V.mode !== 'batch' || !concepts(V.batch).some(c => c.slug === slug)) return;
  clearTimeout(V.batchPollT);
  setTimeout(() => startBatchPollNow(), 600);
}
function startBatchPollNow() {
  const id = V.id;
  SA.get(id, V.ac.signal).then(r => { const b = batchFrom(r); if (b && V.id === id) { takeBatch(b); paintVideos(); } }).catch(() => {}).finally(() => startBatchPoll());
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// Your short-form batches
// ═══════════════════════════════════════════════════════════════════════════════════════════════
async function loadBatches() {
  try {
    const d = await SA.list(V.ac.signal);
    V.batches = (Array.isArray(d && d.batches) ? d.batches : Array.isArray(d) ? d : []).filter(isObj);
    V.batchesErr = '';
  } catch (e) {
    if (isAbort(e)) return;
    V.batchesErr = e.status === 404 ? '' : e.message;
    V.batches = V.batches || [];
  }
  paintBatches();
}
function paintBatches() {
  const sec = V.root && q('.sf-list');
  if (!sec) return;
  const list = V.batches || [];
  sec.hidden = !list.length && !V.batchesErr;
  const body = $('.sf-list-body', sec);
  if (V.batchesErr && !list.length) { body.innerHTML = `<p class="subtle">${esc(V.batchesErr)}</p>`; return; }
  body.innerHTML = `<div class="row-list divided">${list.map(b => {
    const id = String(b.id || '');
    const cs = concepts(b);
    const count = num(b.count, b.videos, cs.length) || 0;
    const done = num(b.done, cs.filter(c => cState(c) === 'done').length) || 0;
    // the open batch: its live name — the list was read when the batch was made, before the analysis named it
    const live = id === V.id && isObj(V.batch) ? V.batch : null;
    const name = (live && str(pget(prod(live), 'name').val)) || str(b.name) || str(pget(prod(b), 'name').val) || 'Untitled batch';
    const firstDone = cs.find(c => c.slug && cState(c) === 'done');
    const poster = str(b.poster) || (firstDone ? jobPoster(firstDone.slug) : SA.media(id, 'persona/master.jpg'));
    const usd = num(b.usd_total, b.cost_usd);
    const meta = [count ? plural(count, 'video') : 'Draft', count && done < count ? `${done} done` : '', agoIso(b.created || b.updated)].filter(Boolean);
    return `<a class="row sf-brow${id === V.id ? ' on' : ''}" href="#/shorts/${enc(id)}"${id === V.id ? ' aria-current="true"' : ''}>
      <span class="sf-bthumb"><img src="${esc(poster)}" alt="" loading="lazy" decoding="async"></span>
      <span class="row-main"><span class="row-title">${esc(name)}</span><span class="row-meta">${meta.map(esc).join('<span aria-hidden="true">·</span>')}</span></span>
      <span class="row-side">${usd != null ? `<span class="mono subtle">${fmt.usd(usd)}</span>` : ''}${icon('chevron-right', 16)}</span></a>`;
  }).join('')}</div>`;
  for (const img of $$('.sf-bthumb img', body)) img.addEventListener('error', () => img.replaceWith(h(`<span class="sf-bthumb-ph">${icon('zap', 16)}</span>`)), { once: true });
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// HeyGen connect (the same flow as Models & Keys: a window opened inside the click, then the status)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
async function connectHeygen(btn) {
  btn.disabled = true;
  const w = window.open('about:blank', 'frontier-heygen', 'width=540,height=780');
  let url;
  try { url = (await api(HEYGEN_CONNECT, { method: 'POST', body: {} })).url; }
  catch (e) {
    if (w) w.close();
    btn.disabled = false;
    ui.toast(e.message || 'HeyGen could not be reached', { kind: 'err', action: { label: 'Models & Keys', fn: () => router.go('/models') } });
    return;
  }
  if (!url) { if (w) w.close(); btn.disabled = false; router.go('/models'); return; }
  if (w && !w.closed) w.location.href = url; else { location.href = url; return; }
  ui.toast('Approve Frontier in the HeyGen window', { kind: 'info', timeout: 6000 });
  const t0 = Date.now();
  let over = false;
  const finish = async () => {
    if (over) return;
    over = true;
    window.removeEventListener('message', onMsg);
    clearInterval(iv);
    await loadHeygen();
    V.est.clear();
    if (V.open === 'video') for (const t of TIERS) paintEstimate(t.id);
    if (V.heygen && V.heygen.connected) ui.toast('HeyGen is connected', { kind: 'ok' });
  };
  const onMsg = e => { if (e.origin === location.origin && e.data && e.data.source === 'frontier-heygen') finish(); };
  window.addEventListener('message', onMsg);
  const iv = setInterval(() => { if (!V.root || w.closed || Date.now() - t0 > 10 * 60e3) finish(); }, 1500);
  V.timers.push(iv);
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// events (delegated on the page root)
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function onClick(e) {
  const a = e.target.closest('[data-act]');
  if (!a || !V.root.contains(a)) return;
  const act = a.dataset.act;
  if (a.disabled || a.getAttribute('aria-disabled') === 'true') return;
  switch (act) {
    case 'open': openStep(a.dataset.step); break;
    case 'retry': { const er = V.errs[a.dataset.step]; delete V.errs[a.dataset.step]; paintBody(); if (er && er.retry) er.retry(); break; }
    case 'unfile': { const i = +a.dataset.i; const f = V.draft.files[i]; if (f && f.url) URL.revokeObjectURL(f.url); V.draft.files.splice(i, 1); paintBody(); q('.sf-file')?.focus(); break; }
    case 'offer': {
      V.draft.offer = V.draft.offer === a.dataset.slug ? '' : a.dataset.slug;
      for (const b of qa('.sf-prod')) { b.setAttribute('aria-checked', String(b.dataset.slug === V.draft.offer)); b.tabIndex = b === a ? 0 : -1; }
      { const hint = q('.sf-hint'); if (hint) hint.textContent = ''; }
      break;
    }
    case 'analyse': analyse(); break;
    case 'reanalyse': startAnalyse(); break;
    case 'other-product': V.draft.again = true; paintBody(); q('.sf-file')?.focus(); break;
    case 'keep-product': V.draft.again = false; paintBody(); break;
    case 'pick-lib': pickLibrary(); break;
    case 'voice': changeVoice(); break;
    case 'voice-play': playVoice(a); break;
    case 'char-next': charNext(); break;
    case 'subj': {
      if (V.subj === a.dataset.v) break;
      V.subj = a.dataset.v === 'product' ? 'product' : 'topic';
      delete V.errs.topic;
      paintBody();
      q(`[data-fk="subj-${V.subj}"]`)?.focus({ preventScroll: true });
      break;
    }
    case 'niche': {
      V.tdraft.niche = V.tdraft.niche === a.dataset.v ? '' : a.dataset.v;
      paintBody();
      if (V.tdraft.niche === 'custom') q('[data-fk="n-own"]')?.focus(); else q(`[data-fk="n-${CSS.escape(a.dataset.v)}"]`)?.focus({ preventScroll: true });
      break;
    }
    case 'topic-go': topicGo(a); break;
    case 'topic-next': saveBrief().then(ok => { if (ok) { reach('scripts'); next('topic'); } }); break;
    case 'cast-now': doCast(); break;
    case 'show-settings': V.showSettings = true; paintBody(); q('[data-fk="count"]')?.focus(); break;
    case 'hide-settings': V.showSettings = false; paintBody(); break;
    case 'scripts-next': saveSettingsNow().then(() => { reach('video'); next('scripts'); }); break;
    case 'to-scripts-step': V.showSettings = true; openStep('scripts'); break;
    case 'count': setSetting('count', V.settings.count + (+a.dataset.d || 0)); paintBody(); break;
    case 'len': setSetting('seconds', +a.dataset.v); paintBody(); break;
    case 'mix': setSetting('mix', a.dataset.v); paintBody(); break;
    case 'fmt-mode': {
      if (a.dataset.v === 'mix') setSetting('formats', ['auto']);
      else if (V.settings.formats.includes('auto')) setSetting('formats', (V.formats || []).slice(0, 3).map(f => f.id));
      paintBody();
      break;
    }
    case 'fmt': {
      const cur = V.settings.formats.filter(f => f !== 'auto');
      const id = a.dataset.v, i = cur.indexOf(id);
      if (i >= 0) cur.splice(i, 1); else cur.push(id);
      setSetting('formats', cur);
      paintBody();
      break;
    }
    case 'cta': setSetting('cta-kind', a.dataset.v); paintBody(); break;
    case 'cap': setSetting('caption_style', a.dataset.v); paintBody(); break;
    case 'room': setSetting('voice_room', a.dataset.v); paintBody(); break;
    case 'look': setSetting('look', a.dataset.v); paintBody(); break;
    case 'talk': setSetting('talk_engine', a.dataset.v); paintBody(); break;
    case 'cta-prod': setSetting('cta-prod', a.dataset.v); paintBody(); break;
    case 'ref-clear': setSetting('reference', {}); paintBody(); break;
    case 'tier': {
      setSetting('tier', a.dataset.v);
      for (const b of qa('.sf-tier')) { const on = b.dataset.v === a.dataset.v; b.setAttribute('aria-checked', String(on)); b.tabIndex = on ? 0 : -1; }
      paintEstimate(a.dataset.v);
      paintHeads();
      break;
    }
    case 'hg-connect': connectHeygen(a); break;
    case 'plan': plan(); break;
    case 'rewrite': rewriteAll(); break;
    case 'unremove': V.removed = new Set(); ls.del(removedKey(V.id)); paintBody(); paintHeads(); break;
    case 'sc-edit': editScript(+a.dataset.n); break;
    case 'sc-cancel': editing.delete(+a.dataset.n); repaintCard(+a.dataset.n); q(`[data-fk="e-${a.dataset.n}"]`)?.focus(); break;
    case 'sc-save': saveScript(+a.dataset.n); break;
    case 'sc-regen': regenScript(+a.dataset.n); break;
    case 'sc-remove': removeScript(+a.dataset.n); break;
    case 'sc-load': { const c = findConcept(+a.dataset.n); if (c) ensureScript(c).then(() => repaintCard(+a.dataset.n), err => ui.toast('The script did not load', { kind: 'err', description: err.message })); break; }
    case 'run': makeVideos(a); break;
    case 'vtab': { const card = a.closest('.sf-vc'); const c = concepts(V.batch).find(x => x.slug === card.dataset.slug); if (c) setVideoTab(card, c, a.dataset.tab); break; }
    case 'vagain': { const card = a.closest('.sf-vc'); remake(+card.dataset.n, a); break; }
    case 'to-scripts': V.mode = 'steps'; V.far = later(V.far, maxAllowed(V.batch)); V.open = 'scripts'; clearTimeout(V.batchPollT); paintStage(); q('#sf-h-scripts')?.focus(); break;
    case 'to-videos': V.mode = 'batch'; paintStage(); startBatchPoll(); q('.sf-bv h2')?.focus(); break;
    case 'vcap': { const card = a.closest('.sf-vc'); const c = concepts(V.batch).find(x => x.slug === card.dataset.slug); if (c) copyCaption(c, a); break; }
    default: break;
  }
}
function onInput(e) {
  const t = e.target;
  if (t.dataset.draft) { V.draft[t.dataset.draft] = t.value; const hint = q('#sf-body-topic .sf-hint'); if (hint) hint.textContent = ''; return; }
  if (t.dataset.who) { V.who[t.dataset.who] = t.value.slice(0, 200); paintHeads(); return; }
  if (t.dataset.tdraft) { V.tdraft[t.dataset.tdraft] = t.value; const hint = q('#sf-body-topic .sf-hint'); if (hint) hint.textContent = ''; refreshTopicActions(); return; }
  if (t.dataset.brief) { briefInput(t); return; }
  if (t.dataset.set === 'cta-text') { setSetting('cta-text', t.value); return; }
  if (t.dataset.set === 'ref-changes') { V.settings.reference = { ...V.settings.reference, changes: t.value.slice(0, 1500) }; markStale(); return; }
}
function onChange(e) {
  const t = e.target;
  if (t.classList.contains('sf-file')) { addFiles(t.files); t.value = ''; return; }
  if (t.classList.contains('sf-upfile')) { pickUpload(t.files && t.files[0]); t.value = ''; return; }
  if (t.classList.contains('sf-reffile')) { uploadReference(t.files && t.files[0]); t.value = ''; return; }
  if (t.dataset.set === 'ref-url') {
    const url = t.value.trim();
    const ok = !url || /^https?:\/\//i.test(url);
    if (!ok) { ui.toast('Paste the full link, starting with https://', 'warn'); return; }
    setSetting('reference', url ? { ...V.settings.reference, url, file: '' } : (V.settings.reference.file ? { ...V.settings.reference, url: '' } : {}));
    paintBody();
    return;
  }
  if (t.dataset.act === 'consent') { V.consent = t.checked; const hint = q('#sf-body-character .sf-hint'); if (hint) hint.textContent = ''; return; }
  const k = t.dataset.set;
  if (!k) return;
  if (k === 'count') { setSetting('count', t.value); paintBody(); }
  else if (k === 'language') { setSetting('language', t.value); refreshTopicActions(); }
  else if (k === 'music' || k === 'ai_label') setSetting(k, t.checked);
  else if (k === 'cap') {
    const v = num(t.value);
    setSetting('cap', v != null && v > 0 ? clamp(Math.round(v * 100) / 100, 0.5, 500) : null);
    if (v != null && v > 0 && V.settings.budget.usd_per_video !== v) t.value = V.settings.budget.usd_per_video;
    if (!(v > 0)) t.value = '';
    paintEstimate(V.settings.budget.tier);
    paintHeads();
  }
}
async function uploadReference(file) {
  if (!file || !V.id) return;
  if (file.size > 300 * 1024 * 1024) { ui.toast('The video is over 300 MB — export a shorter one.', 'warn'); return; }
  const form = new FormData();
  form.append('file', file, file.name);
  ui.toast(`Uploading ${file.name}…`);
  try {
    const r = await SA.reference(V.id, form);
    if (!r || !r.file) throw new ApiError('The upload came back without a file.');
    setSetting('reference', { url: '', file: r.file, changes: (V.settings.reference || {}).changes || '' });
    await saveSettingsNow();
    paintBody();
    ui.toast('Reference uploaded — Frontier will remake it when the scripts are written.');
  } catch (e) {
    if (!isAbort(e)) ui.toast(`The upload failed: ${e.message || e}`, 'error');
  }
}
function onKey(e) {
  // arrow keys inside a radio group (tiers, characters, products)
  const r = e.target.closest && e.target.closest('[role=radio]');
  if (r && e.target === r) {
    const g = r.closest('[role=radiogroup]');
    if (g) {
      const items = $$('[role=radio]', g).filter(x => !x.disabled);
      const i = items.indexOf(r);
      let j = -1;
      if (e.key === 'ArrowRight' || e.key === 'ArrowDown') j = (i + 1) % items.length;
      else if (e.key === 'ArrowLeft' || e.key === 'ArrowUp') j = (i - 1 + items.length) % items.length;
      else if (e.key === 'Home') j = 0;
      else if (e.key === 'End') j = items.length - 1;
      else if ((e.key === ' ' || e.key === 'Enter') && r.tagName !== 'BUTTON') { e.preventDefault(); r.click(); return; }
      if (j >= 0 && items[j]) {
        e.preventDefault();
        items.forEach((x, k) => { x.tabIndex = k === j ? 0 : -1; });
        items[j].focus();
        if (!items[j].classList.contains('sf-pc-lib') && !items[j].classList.contains('sf-pc-up')) items[j].click();
      }
      return;
    }
  }
  // the version tabs of a video: ← →
  const tab = e.target.closest && e.target.closest('[data-act=vtab]');
  if (tab && (e.key === 'ArrowRight' || e.key === 'ArrowLeft')) {
    const tabs = $$('[data-act=vtab]', tab.parentElement).filter(b => !b.disabled);
    const i = tabs.indexOf(tab);
    const n = tabs[(i + (e.key === 'ArrowRight' ? 1 : -1) + tabs.length) % tabs.length];
    if (n) { e.preventDefault(); n.focus(); n.click(); }
    return;
  }
  // ⌘/Ctrl+Enter = the open step's primary button
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter' && V.mode === 'steps') {
    const p = $(`#sf-body-${V.open} .sf-actions .btn.primary:not([disabled])`, V.root);
    if (p) { e.preventDefault(); p.click(); }
  }
  // Enter in the brief's one-line fields moves on, like a form
  if (e.key === 'Enter' && e.target.matches && e.target.matches('input.sf-inline')) {
    e.preventDefault();
    const all = qa('.sf-inline');
    const n = all[all.indexOf(e.target) + 1];
    if (n) n.focus(); else q('[data-act=topic-next]')?.focus();
  }
}
function onDrop(e) {
  const zone = e.target.closest && e.target.closest('.sf-drop');
  if (e.type === 'dragover' || e.type === 'dragenter') {
    if (!zone) return;
    e.preventDefault();
    zone.classList.add('over');
    return;
  }
  if (e.type === 'dragleave') { if (zone && !zone.contains(e.relatedTarget)) zone.classList.remove('over'); return; }
  if (e.type === 'drop' && zone) {
    e.preventDefault();
    zone.classList.remove('over');
    addFiles(e.dataTransfer && e.dataTransfer.files);
  }
}
function onVideoPlay(e) {
  if (e.target.tagName !== 'VIDEO') return;
  for (const v of qa('.sf-vc video')) if (v !== e.target && !v.paused) { try { v.pause(); } catch { /* ignore */ } }
}

// ═══════════════════════════════════════════════════════════════════════════════════════════════
// router entry
// ═══════════════════════════════════════════════════════════════════════════════════════════════
function enter(route) {
  const p = (route && route.params && route.params[0]) || '';
  if (p === 'new') {
    ls.del(CUR_KEY);
    setHash('/shorts');
    freshBatch();
    return;
  }
  if (p) { if (p !== V.id || V.mode === 'error' || !V.batch) loadBatch(p); return; }
  if (V.id && V.batch) { setHash(`/shorts/${enc(V.id)}`); return; }
  const cur = ls.raw(CUR_KEY, '');
  if (cur) { setHash(`/shorts/${enc(cur)}`); loadBatch(cur); return; }
  freshBatch({ keepDraft: true });
}

function render(root, route) {
  V.root = root;
  V.ac = new AbortController();
  V.mode = 'steps';
  V.id = ''; V.batch = null;
  root.innerHTML = pageHtml();
  const page = $('.sf', root);
  page.addEventListener('click', onClick);
  page.addEventListener('input', onInput);
  page.addEventListener('change', onChange);
  page.addEventListener('keydown', onKey);
  for (const t of ['dragenter', 'dragover', 'dragleave', 'drop']) page.addEventListener(t, onDrop);
  page.addEventListener('play', onVideoPlay, true);
  V.offs.push(bus.on('queue', onQueue), bus.on('job-done', onJobDone));
  V.ticker = setInterval(tick, 1000);
  enter(route);
  loadBatches();
  checkVoiceService();
  const lastQueue = poll.last();
  if (lastQueue) onQueue(lastQueue);
  return () => {
    stopWaits();
    clearInterval(V.ticker);
    clearTimeout(V.batchPollT);
    V.timers.forEach(t => { clearInterval(t); clearTimeout(t); });
    V.timers = [];
    V.offs.forEach(off => off());
    V.offs = [];
    flushBrief.cancel && flushBrief.cancel();
    if (Object.keys(briefPatch).length) saveBrief();
    saveSettings.cancel();
    if (V.id && V.settingsDirty) saveSettingsNow();
    if (_vAudio) { try { _vAudio.pause(); } catch { /* ignore */ } }
    for (const v of $$('video', root)) { try { v.pause(); } catch { /* ignore */ } v.removeAttribute('src'); }
    V.root = null;
  };
}
function update(route) {
  if (!V.root) return;
  enter(route);
  paintBatches();
}

export default {
  id: 'shorts',
  title: 'Short-form',
  icon: 'zap',
  render,
  update,
};

// helpers and state for the offline UI tests (node, no DOM) — nothing in the app uses this export
export const __test = { taskOf, mergedSettings, normEstimate, stepOf, formatName, pget, launched, batchFrom, normStatus,
  V, BODIES, stepSummary, scriptCard, voiceLineHtml, costLine, mergeAnswer, takeBatch, computeFar, filesOf, liveOf, keptConcepts,
  editing, regenBusy, estKey, toMake, briefInput, selFromPersona, planScripts, priceShown, isTopic, hasChar, charChoice, faceSig,
  topicDraft, topicCurrent, settingsHtml, cardHtml, selFromChar, maxAllowed, dataFar, ctasFor };
