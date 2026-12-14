// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · data.js (foundation)
// Shared cached loaders, the ONE poller, and job-done detection. Pages never poll on their own
// (except the focused job's /api/status in the job theatre). Contract: SPEC section 4.
// ═══════════════════════════════════════════════════════════════════════════════════════════════
import { api, ApiError, bus, ls, platform } from './core.js';

// ── /api/channels ─────────────────────────────────────────────────────────────────────────────
let _ch = null, _chP = null;
/** GET /api/channels once (cached; force reloads) → {channels, byName, features, caps:{base, features}, prices, dlc} */
export async function getChannels(force = false) {
  if (!force && _ch) return _ch;
  if (!force && _chP) return _chP;
  const p = (async () => {
    const d = await api('/api/channels');
    const channels = Array.isArray(d.channels) ? d.channels : [];
    const byName = {};
    for (const c of channels) byName[c.name] = c;
    const prices = { voice: { per_min: 0 }, features: {}, picture: 0.01, flat: {}, ...(d.prices || {}) };
    const out = {
      channels, byName,
      features: Array.isArray(d.features) ? d.features : [],
      caps: { base: (d.caps && d.caps.base) || {}, features: (d.caps && d.caps.features) || {} },
      prices,
      dlc: d.dlc || {},
      quality: d.quality || null,          // the Quality dial's tiers (quality.py studio_info)
    };
    _ch = out;
    bus.emit('channels', out);
    return out;
  })();
  _chP = p;
  try { return await p; } finally { if (_chP === p) _chP = null; }
}
/** the base capabilities that are missing: [{key, why}] (extra) */
export function baseMissing(ch = _ch) {
  const base = (ch && ch.caps && ch.caps.base) || {};
  return Object.entries(base).filter(([, v]) => v && v.ok === false).map(([key, v]) => ({ key, why: v.why || '' }));
}
/** last loaded channels without a request (extra) */
export const channelsCached = () => _ch;

// ── library ───────────────────────────────────────────────────────────────────────────────────
let _jobs = null, _jobsAt = 0, _jobsP = null;
/** GET /api/studio/library (falls back to /api/jobs if 404) → {jobs, platform}; sets platform; cached 10 s */
export async function getJobs(force = false) {
  if (!force && _jobs && Date.now() - _jobsAt < 10000) return _jobs;
  if (!force && _jobsP) return _jobsP;
  const p = (async () => {
    let d;
    try {
      d = await api('/api/studio/library');
    } catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 405 || e.status >= 500)) d = await api('/api/jobs');
      else throw e;
    }
    const jobs = (Array.isArray(d.jobs) ? d.jobs : []).map(j => ({ ...j, poster: j.poster || jobPoster(j.slug) }));
    if (d.platform) platform.set(d.platform);
    const out = { jobs, platform: d.platform || platform.name };
    _jobs = out;
    _jobsAt = Date.now();
    bus.emit('jobs', out);
    return out;
  })();
  _jobsP = p;
  try { return await p; } finally { if (_jobsP === p) _jobsP = null; }
}
/** last loaded library without a request (extra) */
export const jobsCached = () => _jobs;

// ── balances ──────────────────────────────────────────────────────────────────────────────────
let _bal = null, _balP = null, _balFreshP = null;
/** GET /api/studio/balances[?fresh=1] → {rows, at}; emits 'balances' (and 'balances-loading' true/false) */
export async function getBalances(fresh = false) {
  if (fresh && _balFreshP) return _balFreshP;
  if (!fresh && (_balP || _balFreshP)) return _balP || _balFreshP;
  bus.emit('balances-loading', true);
  const p = (async () => {
    try {
      const d = await api('/api/studio/balances' + (fresh ? '?fresh=1' : ''));
      const out = { rows: Array.isArray(d.rows) ? d.rows : [], at: d.at ?? null };
      _bal = out;
      bus.emit('balances', out);
      return out;
    } finally {
      if (fresh) { if (_balFreshP === p) _balFreshP = null; } else if (_balP === p) _balP = null;
      if (!_balP && !_balFreshP) bus.emit('balances-loading', false);
    }
  })();
  if (fresh) _balFreshP = p; else _balP = p;
  return p;
}
/** last loaded balances without a request (extra) */
export const balancesCached = () => _bal;

// ── brand profiles ────────────────────────────────────────────────────────────────────────────
let _brands = null, _brandsP = null;
/** GET /api/studio/brands → {brands:[...]}; emits 'brands' */
export async function getBrands(force = false) {
  if (!force && _brands) return _brands;
  if (!force && _brandsP) return _brandsP;
  const p = (async () => {
    const d = await api('/api/studio/brands');
    const out = { brands: Array.isArray(d.brands) ? d.brands : [] };
    _brands = out;
    bus.emit('brands', out);
    return out;
  })();
  _brandsP = p;
  try { return await p; } finally { if (_brandsP === p) _brandsP = null; }
}

// ── media urls ────────────────────────────────────────────────────────────────────────────────
/** '/sample/<style>' (+ '?plain=1') — the style's sample video */
export function sampleUrl(style, plain = false) {
  return `/sample/${encodeURIComponent(style)}${plain ? '?plain=1' : ''}`;
}
/** '/ref/<style>' — the style card image (look.reference = assets/styles/<name>.jpg; 404 when a style has none) */
export function posterUrl(style) {
  return `/ref/${encodeURIComponent(style)}`;
}
/** '/api/studio/poster/<slug>.jpg' — a finished job's poster */
export function jobPoster(slug) {
  return `/api/studio/poster/${encodeURIComponent(slug)}.jpg`;
}

// ── the ONE poller ────────────────────────────────────────────────────────────────────────────
const FAST = 1500, IDLE = 6000, HIDDEN = 20000, FARM_EVERY = 10000, FARM_HIDDEN = 30000;

function _shape(d) {
  const jobs = Array.isArray(d && d.jobs) ? d.jobs : [];
  const active = jobs.filter(j => j.state === 'running');
  const running = active.find(j => !j.external) || active[0] || null;
  const queued = jobs.filter(j => j.state === 'queued');
  const external = jobs.filter(j => j.external && j.state === 'running');
  const history = jobs.filter(j => j.state === 'done' || j.state === 'error');
  const count = active.length + queued.length;
  return { jobs, busy: count > 0, running, queued, external, history, count, active, serverBusy: !!(d && d.busy), at: Date.now() };
}

export const poll = (() => {
  let started = false, timer = 0, inflight = null, again = false, last = null, prev = null, online = true;
  let farmTimer = 0, farmLast = null, farmInflight = null;
  const announcedDone = new Set();

  const firstBySlug = jobs => {           // running/queued rows come before history rows, so the first one wins
    const m = new Map();
    for (const j of jobs) if (j && j.slug && !m.has(j.slug)) m.set(j.slug, j);
    return m;
  };

  function detect(payload) {
    const cur = firstBySlug(payload.jobs);
    for (const [slug, j] of cur) if (j.state === 'running' || j.state === 'queued') announcedDone.delete(slug);
    if (prev) {
      for (const [slug, was] of prev) {
        if (was.state !== 'running' && was.state !== 'queued') continue;
        const now = cur.get(slug);
        if (!now || (now.state !== 'done' && now.state !== 'error')) continue;
        if (announcedDone.has(slug)) continue;
        announcedDone.add(slug);
        bus.emit('job-done', { slug, title: now.title || was.title || slug, state: now.state, error: now.error || null, external: !!(now.external || was.external) });
      }
    }
    prev = cur;
  }

  function delay() {
    if (document.hidden) return HIDDEN;
    return last && last.count > 0 ? FAST : IDLE;
  }
  function schedule(ms = delay()) {
    clearTimeout(timer);
    timer = setTimeout(tick, ms);
  }
  function setOnline(ok, err) {
    if (ok === online) return;
    online = ok;
    bus.emit('connection', { ok, error: err ? String(err.message || err) : null });
  }
  function tick() {
    if (inflight) { again = true; return inflight; }
    clearTimeout(timer);
    inflight = (async () => {
      try {
        const d = await api('/api/queue');
        const payload = _shape(d);
        detect(payload);
        last = payload;
        setOnline(true);
        bus.emit('queue', payload);
      } catch (e) {
        setOnline(false, e);
      } finally {
        inflight = null;
        if (again) { again = false; schedule(0); } else schedule(online ? delay() : IDLE);
      }
      return last;
    })();
    return inflight;
  }

  // the farm (cloud render) state, only while the classic switch fr.farm is on
  const farmOn = () => !!ls.raw('fr.farm', '');
  function farmSchedule() {
    clearTimeout(farmTimer);
    farmTimer = setTimeout(farmTick, document.hidden ? FARM_HIDDEN : FARM_EVERY);
  }
  function farmTick(forced = false) {
    if (farmInflight) return farmInflight;
    if (!farmOn() && !forced) { farmSchedule(); return Promise.resolve(farmLast); }
    farmInflight = (async () => {
      try {
        farmLast = await api('/api/farm');
        bus.emit('farm', farmLast);
      } catch (e) {
        bus.emit('farm-error', { error: String(e.message || e) });
      } finally {
        farmInflight = null;
        farmSchedule();
      }
      return farmLast;
    })();
    return farmInflight;
  }

  function onVisible() {
    if (!started) return;
    if (!document.hidden) { schedule(250); if (farmOn()) { clearTimeout(farmTimer); farmTimer = setTimeout(farmTick, 400); } }
  }

  return {
    /** start the shared loop (once) */
    start() {
      if (started) return;
      started = true;
      document.addEventListener('visibilitychange', onVisible);
      tick();
      farmTick();
    },
    /** poll immediately (after a submit); returns a promise of the payload */
    now() { return tick(); },
    /** last 'queue' payload */
    last() { return last; },
    /** last /api/farm payload (extra) */
    farm() { return farmLast; },
    /** fetch /api/farm now, even when fr.farm is off (extra) */
    farmNow() { return farmTick(true); },
    /** is the server answering (extra) */
    online() { return online; },
  };
})();
