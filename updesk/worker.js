/* Frontier · Upload desk — a Cloudflare Worker that lives in YOUR Cloudflare account (Frontier deploys and updates it:
 * updesk.py). It is the page the person who uploads your videos opens: every finished video with its thumbnails,
 * title, description, tags and the settings to pick, ready to upload BY HAND in YouTube Studio — and a tick when it is
 * up. The files go `keep_hours` after the tick (an hourly sweep); the video's line stays a week, then it goes too.
 *
 * Bindings (Frontier sets them when it deploys):  DESK (the R2 bucket) · VA_KEY, OWNER_KEY (secrets) · DESK_VERSION,
 * ACCOUNT_ID, SCRIPT_NAME (plain text).
 * In the bucket:  items/<id>.json (one per video) · files/<id>/<name> (the video, the thumbnails) · c/<name> (channel
 * pictures) · config.json ({keep_hours, desk_name, notes}).
 *
 * Who may do what: the uploader's link carries the uploader's key (?k=…, then a cookie) — read the desk, download,
 * tick, untick. Frontier sends OWNER_KEY in X-Desk-Key — and may also put files and items, remove them, change the
 * settings, sweep. The uploader's key lives in config.json (va_key; VA_KEY is only the first one), so "new link" from
 * any computer of the owner changes it for all of them, and no later deploy can bring an old link back.
 * A second computer of the same owner joins with POST /api/claim {token}: a Cloudflare API token that may WRITE this
 * very Worker's settings (checked with Cloudflare itself) gets the keys — whoever holds such a token owns the desk.
 *
 *   GET  /                                   the uploader's page (?k=<key> sets the cookie, then redirects to /)
 *   POST /api/claim                          {token} → {owner_key, va_key}   (Frontier on another computer)
 *   GET  /api/items                          {items, config, now, role}
 *   POST /api/items/<id>/done                {url?}  → ticked (url: the YouTube link, optional)
 *   POST /api/items/<id>/undo                         → back on the desk (while its files are still there)
 *   GET  /f/<id>/<name>[?dl=<file name>]     a video or thumbnail (Range requests: the preview can seek)
 *   GET  /c/<name>                           a channel picture
 *   owner only (X-Desk-Key):
 *   GET  /api/owner/ping                     {ok, version, items, config (with va_key)}
 *   GET  /api/owner/states                   {states: [{id, state, uploaded_at, files_removed_at, youtube_url}]} — every line
 *   PUT  /api/owner/file/<id>/<name>         a small file (≤ 90 MB) in one request
 *   POST /api/owner/mpu/<id>/<name>          {action: create|complete|abort, upload?, parts?}  a big file in parts
 *   PUT  /api/owner/mpu/<id>/<name>?upload=&part=   one part (≤ 90 MB: Workers take 100 MB a request)
 *   PUT  /api/owner/channel/<name>           a channel picture
 *   PUT  /api/owner/items/<id>               the video's line (its state and tick are kept)
 *   DELETE /api/owner/items/<id>             the line and its files
 *   GET|PUT /api/owner/config                {keep_hours, desk_name, notes, va_key}
 *   POST /api/owner/sweep                    the hourly clean-up, now
 */

const ID = /^\d{8}-\d{6}-[0-9a-f]{6}$/;
const NAME = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
const DAY = 86400;
const FORGET_AFTER = 7 * DAY;            // a line whose files are gone stays a week (the uploader's history), then goes
const KEEP_DEFAULT = 24;
const TYPES = { mp4: 'video/mp4', mov: 'video/quicktime', webm: 'video/webm', m4v: 'video/x-m4v', jpg: 'image/jpeg',
  jpeg: 'image/jpeg', png: 'image/png', webp: 'image/webp', srt: 'text/plain; charset=utf-8', txt: 'text/plain; charset=utf-8' };
const KEEP = ['created', 'channel', 'title', 'titles', 'description', 'tags', 'pinned_comment', 'video', 'thumbs', 'ab',
  'publish', 'settings', 'notes', 'source'];
const TICK = ['state', 'uploaded_at', 'youtube_url', 'uploaded_by', 'files_removed_at'];

export default {
  async fetch(request, env, ctx) {
    try {
      return await route(request, env, ctx);
    } catch (e) {
      return json({ error: `The desk tripped: ${String((e && e.message) || e).slice(0, 200)}` }, 500);
    }
  },
  async scheduled(event, env, ctx) {
    ctx.waitUntil(sweep(env));
  },
};

// ── who is asking ─────────────────────────────────────────────────────────────────────────────

function same(a, b) {
  if (typeof a !== 'string' || typeof b !== 'string' || !a || !b) return false;
  const x = new TextEncoder().encode(a), y = new TextEncoder().encode(b);
  if (x.length !== y.length) return false;
  if (crypto.subtle && typeof crypto.subtle.timingSafeEqual === 'function') return crypto.subtle.timingSafeEqual(x, y);
  let d = 0;
  for (let i = 0; i < x.length; i++) d |= x[i] ^ y[i];
  return d === 0;
}

function cookie(request, name) {
  const raw = request.headers.get('cookie') || '';
  for (const part of raw.split(';')) {
    const i = part.indexOf('=');
    if (i > 0 && part.slice(0, i).trim() === name) return decodeURIComponent(part.slice(i + 1).trim());
  }
  return '';
}

const vaKey = (env, cfg) => (cfg && cfg.va_key) || env.VA_KEY;

/** 'owner' | 'va' | '' — X-Desk-Key, then the desk's cookie. */
function role(request, env, cfg) {
  const k = request.headers.get('x-desk-key') || cookie(request, 'fd');
  if (same(k, env.OWNER_KEY)) return 'owner';
  if (same(k, vaKey(env, cfg))) return 'va';
  return '';
}

// ── answers ───────────────────────────────────────────────────────────────────────────────────

const SECURITY = {
  'cache-control': 'no-store',
  'x-robots-tag': 'noindex, nofollow',
  'referrer-policy': 'no-referrer',
  'x-content-type-options': 'nosniff',
};

function json(data, status = 200, extra = {}) {
  return new Response(JSON.stringify(data), { status, headers: { 'content-type': 'application/json; charset=utf-8', ...SECURITY, ...extra } });
}

function html(body, status = 200, extra = {}) {
  return new Response(body, {
    status,
    headers: {
      'content-type': 'text/html; charset=utf-8', ...SECURITY, 'x-frame-options': 'DENY',
      'content-security-policy': "default-src 'self'; img-src 'self' https: data:; media-src 'self'; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
      ...extra,
    },
  });
}

const now = () => Math.floor(Date.now() / 1000);
const typeOf = name => TYPES[(String(name).split('.').pop() || '').toLowerCase()] || 'application/octet-stream';

async function body(request, limit = 262144) {
  const t = await request.text();
  if (t.length > limit) throw new HttpError(413, 'Too big.');
  try { return t ? JSON.parse(t) : {}; } catch { throw new HttpError(400, 'Send JSON.'); }
}

class HttpError extends Error {
  constructor(status, message) { super(message); this.status = status; }
}

// ── the bucket ────────────────────────────────────────────────────────────────────────────────

async function readConfig(env) {
  let c = {};
  try {
    const o = await env.DESK.get('config.json');
    if (o) c = await o.json();
  } catch { c = {}; }
  const keep = Number(c.keep_hours);
  return {
    keep_hours: Number.isFinite(keep) && keep >= 1 && keep <= 720 ? Math.round(keep) : KEEP_DEFAULT,
    desk_name: String(c.desk_name || '').slice(0, 80),
    notes: String(c.notes || '').slice(0, 4000),
    va_key: VA_KEY_RE.test(String(c.va_key || '')) ? String(c.va_key) : '',
  };
}

const VA_KEY_RE = /^[A-Za-z0-9_-]{20,100}$/;
const publicConfig = c => ({ keep_hours: c.keep_hours, desk_name: c.desk_name, notes: c.notes });

async function getItem(env, id) {
  const o = await env.DESK.get(`items/${id}.json`);
  if (!o) return null;
  try { return await o.json(); } catch { return null; }
}

// Each line's state also rides in the object's custom metadata, so the list and the sweep see every video's state
// from the listing alone and read only the lines they need — the Free plan gives a request 10 ms of CPU.
async function putItem(env, it) {
  await env.DESK.put(`items/${it.id}.json`, JSON.stringify(it), {
    httpMetadata: { contentType: 'application/json' },
    customMetadata: { state: String(it.state || 'waiting'), uploaded_at: String(it.uploaded_at || ''),
      files_removed_at: String(it.files_removed_at || ''), youtube_url: String(it.youtube_url || '').slice(0, 100) },
  });
}

async function listMeta(env) {
  const out = [];
  let cursor;
  do {
    const page = await env.DESK.list({ prefix: 'items/', cursor, limit: 1000, include: ['customMetadata'] });
    for (const o of page.objects) out.push({ key: o.key, meta: o.customMetadata && o.customMetadata.state ? o.customMetadata : null });
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor && out.length < 5000);
  out.sort((a, b) => (a.key < b.key ? 1 : -1));            // ids start with the time: the newest first
  return out;
}

/** What the page shows: every video still to upload (at most 150) and the 40 ticked last (by the tick, not by when
 *  they came: a late tick on an old video must show). */
async function listItems(env) {
  const rows = await listMeta(env);
  const todo = rows.filter(r => !r.meta || r.meta.state !== 'uploaded').slice(0, 150);
  const done = rows.filter(r => r.meta && r.meta.state === 'uploaded')
    .sort((a, b) => Number(b.meta.uploaded_at || 0) - Number(a.meta.uploaded_at || 0)).slice(0, 40);
  const keys = [...todo, ...done].map(r => r.key).sort().reverse();
  const got = await Promise.all(keys.map(k => env.DESK.get(k).then(o => (o ? o.json() : null)).catch(() => null)));
  return got.filter(x => x && ID.test(String(x.id || '')));
}

async function listStates(env) {
  const out = [];
  for (const r of await listMeta(env)) {
    const id = r.key.slice(6, -5);
    if (!ID.test(id)) continue;
    let m = r.meta;
    if (!m) {
      const it = await getItem(env, id);
      if (!it) continue;
      m = { state: it.state, uploaded_at: it.uploaded_at, files_removed_at: it.files_removed_at, youtube_url: it.youtube_url };
    }
    out.push({ id, state: m.state === 'uploaded' ? 'uploaded' : 'waiting', uploaded_at: Number(m.uploaded_at) || null,
      files_removed_at: Number(m.files_removed_at) || null, youtube_url: String(m.youtube_url || '') });
  }
  return out;
}

async function removePrefix(env, prefix) {
  let cursor, n = 0;
  do {
    const page = await env.DESK.list({ prefix, cursor, limit: 1000 });
    const keys = page.objects.map(o => o.key);
    if (keys.length) await env.DESK.delete(keys);
    n += keys.length;
    cursor = page.truncated ? page.cursor : undefined;
  } while (cursor);
  return n;
}

/** The hourly clean-up: the files of a video ticked `keep_hours` ago go; a line whose files went a week ago goes. */
export async function sweep(env, at = now()) {
  const cfg = await readConfig(env);
  const keep = cfg.keep_hours * 3600;
  const out = { removed: [], forgotten: [] };
  for (const r of await listMeta(env)) {
    let m = r.meta;
    if (!m) {                                              // a line from before the metadata: read it once
      const o = await env.DESK.get(r.key);
      const it = o ? await o.json().catch(() => null) : null;
      if (!it) continue;
      m = { state: it.state, uploaded_at: String(it.uploaded_at || ''), files_removed_at: String(it.files_removed_at || '') };
    }
    const id = r.key.slice(6, -5);
    if (!ID.test(id)) continue;
    if (m.state === 'uploaded' && !Number(m.files_removed_at) && Number(m.uploaded_at) > 0 && at - Number(m.uploaded_at) >= keep) {
      const it = await getItem(env, id);
      if (!it || it.state !== 'uploaded') continue;
      await removePrefix(env, `files/${id}/`);
      it.files_removed_at = at;
      await putItem(env, it);
      out.removed.push(id);
    } else if (Number(m.files_removed_at) > 0 && at - Number(m.files_removed_at) >= FORGET_AFTER) {
      await env.DESK.delete(r.key);
      out.forgotten.push(id);
    }
  }
  return out;
}

// ── a file, with Range ────────────────────────────────────────────────────────────────────────

function asciiName(s) {
  return String(s).replace(/[^\x20-\x7e]/g, '_').replace(/["\\]/g, "'").slice(0, 150) || 'file';
}

async function serveFile(request, env, key, dl) {
  const head = request.method === 'HEAD';
  const opts = {};
  if (!head && request.headers.has('range')) opts.range = request.headers;
  if (request.headers.has('if-none-match') || request.headers.has('if-modified-since')) opts.onlyIf = request.headers;
  const obj = head ? await env.DESK.head(key) : await env.DESK.get(key, opts);
  if (!obj) return json({ error: 'This file is not on the desk any more.' }, 404);
  const h = new Headers();
  if (typeof obj.writeHttpMetadata === 'function') obj.writeHttpMetadata(h);
  if (!h.get('content-type')) h.set('content-type', typeOf(key));
  h.set('etag', obj.httpEtag || '');
  h.set('accept-ranges', 'bytes');
  h.set('cache-control', 'private, max-age=3600');
  h.set('x-robots-tag', 'noindex, nofollow');
  if (dl) {
    const name = String(dl).slice(0, 180);
    h.set('content-disposition', `attachment; filename="${asciiName(name)}"; filename*=UTF-8''${encodeURIComponent(name)}`);
  }
  if (head) {
    h.set('content-length', String(obj.size));
    return new Response(null, { status: 200, headers: h });
  }
  if (!('body' in obj) || !obj.body) return new Response(null, { status: 304, headers: h });
  if (opts.range && obj.range) {
    const size = obj.size;
    let off = 0, len = size;
    if ('suffix' in obj.range && obj.range.suffix != null) {
      len = Math.min(size, obj.range.suffix);
      off = size - len;
    } else {
      off = obj.range.offset || 0;
      len = obj.range.length != null ? obj.range.length : size - off;
    }
    h.set('content-range', `bytes ${off}-${off + len - 1}/${size}`);
    h.set('content-length', String(len));
    return new Response(obj.body, { status: 206, headers: h });
  }
  return new Response(obj.body, { status: 200, headers: h });
}

// ── the tick ──────────────────────────────────────────────────────────────────────────────────

/** A YouTube link of any shape (watch, youtu.be, shorts, live, Studio's edit page) → https://youtu.be/<id>, '' for
 *  nothing, null for something that is not a YouTube video link. */
export function youtubeLink(raw) {
  const s = String(raw || '').trim();
  if (!s) return '';
  const m = s.match(/(?:youtu\.be\/|[?&]v=|\/shorts\/|\/live\/|\/video\/|\/embed\/)([A-Za-z0-9_-]{11})(?![A-Za-z0-9_-])/);
  if (m && /youtu\.?be|youtube\.com/i.test(s)) return `https://youtu.be/${m[1]}`;
  if (/^[A-Za-z0-9_-]{11}$/.test(s)) return `https://youtu.be/${s}`;
  return null;
}

// ── another computer of the owner ─────────────────────────────────────────────────────────────

const CF_API = 'https://api.cloudflare.com/client/v4';

async function claim(request, env) {
  let d;
  try { d = await body(request, 4096); } catch (e) { return json({ error: 'Send JSON.' }, 400); }
  const tok = String(d.token || '');
  if (!/^[A-Za-z0-9_.-]{30,200}$/.test(tok) || !env.ACCOUNT_ID || !env.SCRIPT_NAME) return json({ error: 'No.' }, 400);
  // a token that may CHANGE this Worker (switching its workers.dev address on again changes nothing) belongs to
  // someone who controls the account — a read-only token is not enough
  const r = await fetch(`${CF_API}/accounts/${encodeURIComponent(env.ACCOUNT_ID)}/workers/scripts/${encodeURIComponent(env.SCRIPT_NAME)}/subdomain`,
    { method: 'POST', headers: { authorization: `Bearer ${tok}`, 'content-type': 'application/json' },
      body: JSON.stringify({ enabled: true, previews_enabled: false }) });
  if (!r.ok) return json({ error: 'That key cannot manage this desk.' }, 403);
  return json({ owner_key: env.OWNER_KEY, va_key: vaKey(env, await readConfig(env)) });
}

/** R2's "this multipart upload does not exist" (aborted after a week, or completed already) as a 404. */
async function gone(fn) {
  try {
    return await fn();
  } catch (e) {
    if (/does not exist|10024|NoSuchUpload/i.test(String((e && e.message) || e))) throw new HttpError(404, 'This upload is gone — start it again.');
    throw e;
  }
}

// ── the routes ────────────────────────────────────────────────────────────────────────────────

async function route(request, env, ctx) {
  const url = new URL(request.url);
  const path = url.pathname.replace(/\/+$/, '') || '/';
  const method = request.method;

  if (path === '/robots.txt') return new Response('User-agent: *\nDisallow: /\n', { headers: { 'content-type': 'text/plain' } });
  if (path === '/favicon.ico') return new Response(null, { status: 204 });
  if (path === '/api/claim' && method === 'POST') return claim(request, env);
  const cfg = await readConfig(env);                       // the uploader's key lives in it

  if (path === '/' && (method === 'GET' || method === 'HEAD')) {
    const k = url.searchParams.get('k');
    if (k != null) {
      if (same(k, vaKey(env, cfg)) || same(k, env.OWNER_KEY)) {
        return new Response(null, {
          status: 302,
          headers: { location: '/', ...SECURITY,
            'set-cookie': `fd=${encodeURIComponent(k)}; Path=/; Max-Age=31536000; HttpOnly; Secure; SameSite=Lax` },
        });
      }
      return html(lockedPage(true), 401);
    }
    if (!role(request, env, cfg)) return html(lockedPage(false), 401);
    return html(PAGE(env.DESK_VERSION || ''));
  }

  const who = role(request, env, cfg);
  if (!who) return json({ error: 'This desk is private — open the link you were sent.' }, 401);

  try {
    // the uploader (and the owner)
    if (path === '/api/items' && method === 'GET') {
      return json({ items: await listItems(env), config: publicConfig(cfg), now: now(), role: who, version: env.DESK_VERSION || '' });
    }
    let m = path.match(/^\/api\/items\/([^/]+)\/(done|undo)$/);
    if (m && method === 'POST') {
      const id = m[1];
      if (!ID.test(id)) throw new HttpError(404, 'No such video.');
      const it = await getItem(env, id);
      if (!it) throw new HttpError(404, 'This video is not on the desk any more.');
      if (m[2] === 'done') {
        const d = await body(request);
        const link = youtubeLink(d.url);
        if (link === null) throw new HttpError(400, 'That is not a YouTube video link — copy “Video link” in YouTube Studio, or leave the box empty.');
        it.state = 'uploaded';
        it.uploaded_at = now();
        it.youtube_url = link || '';
        it.uploaded_by = who;
      } else {
        if (it.files_removed_at) throw new HttpError(409, 'Its files are already deleted — ask for the video again.');
        it.state = 'waiting';
        it.uploaded_at = null;
        it.youtube_url = '';
        it.uploaded_by = '';
      }
      await putItem(env, it);
      return json({ item: it });
    }
    m = path.match(/^\/f\/([^/]+)\/([^/]+)$/);
    if (m && (method === 'GET' || method === 'HEAD')) {
      if (!ID.test(m[1]) || !NAME.test(m[2])) throw new HttpError(404, 'No such file.');
      return serveFile(request, env, `files/${m[1]}/${m[2]}`, url.searchParams.get('dl'));
    }
    m = path.match(/^\/c\/([^/]+)$/);
    if (m && (method === 'GET' || method === 'HEAD')) {
      if (!NAME.test(m[1])) throw new HttpError(404, 'No such picture.');
      return serveFile(request, env, `c/${m[1]}`, null);
    }

    // Frontier
    if (!path.startsWith('/api/owner/')) throw new HttpError(404, 'Nothing here.');
    if (who !== 'owner') throw new HttpError(403, 'Only Frontier may do that.');
    if (path === '/api/owner/ping') {
      const page = await env.DESK.list({ prefix: 'items/', limit: 1000 });
      return json({ ok: true, version: env.DESK_VERSION || '', items: page.objects.length, now: now(),
        config: { ...publicConfig(cfg), va_key: vaKey(env, cfg) } });
    }
    if (path === '/api/owner/states' && method === 'GET') return json({ states: await listStates(env), now: now() });
    if (path === '/api/owner/config') {
      if (method === 'GET') return json({ config: { ...publicConfig(cfg), va_key: vaKey(env, cfg) } });
      if (method === 'PUT') {
        const d = await body(request);
        const c = { ...cfg };
        if (d.va_key != null) {
          if (!VA_KEY_RE.test(String(d.va_key))) throw new HttpError(400, 'va_key: 20 to 100 letters, digits, - or _.');
          c.va_key = String(d.va_key);
        }
        if (d.keep_hours != null) {
          const k = Math.round(Number(d.keep_hours));
          if (!(k >= 1 && k <= 720)) throw new HttpError(400, 'keep_hours: 1 to 720.');
          c.keep_hours = k;
        }
        if (d.desk_name != null) c.desk_name = String(d.desk_name).slice(0, 80);
        if (d.notes != null) c.notes = String(d.notes).slice(0, 4000);
        await env.DESK.put('config.json', JSON.stringify(c), { httpMetadata: { contentType: 'application/json' } });
        return json({ config: { ...publicConfig(c), va_key: vaKey(env, c) } });
      }
    }
    if (path === '/api/owner/sweep' && method === 'POST') return json(await sweep(env));
    m = path.match(/^\/api\/owner\/items\/([^/]+)$/);
    if (m) {
      const id = m[1];
      if (!ID.test(id)) throw new HttpError(400, 'Bad id.');
      if (method === 'PUT') {
        const d = await body(request);
        const old = await getItem(env, id);
        const it = { id };
        for (const k of KEEP) if (d[k] !== undefined) it[k] = d[k];
        for (const k of TICK) it[k] = old && old[k] !== undefined ? old[k] : null;
        if (it.state !== 'uploaded') it.state = 'waiting';
        if (!it.created) it.created = now();
        it.updated = now();
        await putItem(env, it);
        return json({ item: it });
      }
      if (method === 'DELETE') {
        const n = await removePrefix(env, `files/${id}/`);
        await env.DESK.delete(`items/${id}.json`);
        return json({ ok: true, files: n });
      }
    }
    m = path.match(/^\/api\/owner\/(file|channel)\/(?:([^/]+)\/)?([^/]+)$/);
    if (m && method === 'PUT') {
      const [, kind, id, name] = m;
      if (!NAME.test(name) || (kind === 'file' ? !ID.test(id || '') : id)) throw new HttpError(400, 'Bad name.');
      const key = kind === 'file' ? `files/${id}/${name}` : `c/${name}`;
      const obj = await env.DESK.put(key, request.body, { httpMetadata: { contentType: request.headers.get('content-type') || typeOf(name) } });
      return json({ ok: true, key, size: obj ? obj.size : null });
    }
    m = path.match(/^\/api\/owner\/mpu\/([^/]+)\/([^/]+)$/);
    if (m) {
      const [, id, name] = m;
      if (!ID.test(id) || !NAME.test(name)) throw new HttpError(400, 'Bad name.');
      const key = `files/${id}/${name}`;
      if (method === 'PUT') {
        const upload = url.searchParams.get('upload') || '';
        const part = Number(url.searchParams.get('part'));
        if (!upload || !(part >= 1 && part <= 10000)) throw new HttpError(400, 'upload and part (1–10000) please.');
        const up = env.DESK.resumeMultipartUpload(key, upload);
        const done = await gone(() => up.uploadPart(part, request.body));
        return json({ part: done.partNumber, etag: done.etag });
      }
      if (method === 'POST') {
        const d = await body(request, 1048576);
        if (d.action === 'create') {
          const up = await env.DESK.createMultipartUpload(key, { httpMetadata: { contentType: d.type || typeOf(name) } });
          return json({ upload: up.uploadId, key });
        }
        const up = env.DESK.resumeMultipartUpload(key, String(d.upload || ''));
        if (d.action === 'complete') {
          const parts = (Array.isArray(d.parts) ? d.parts : []).map(p => ({ partNumber: Number(p.part), etag: String(p.etag) }))
            .sort((a, b) => a.partNumber - b.partNumber);
          if (!parts.length) throw new HttpError(400, 'No parts.');
          const obj = await gone(() => up.complete(parts));
          return json({ ok: true, key, size: obj ? obj.size : null });
        }
        if (d.action === 'abort') {
          try { await up.abort(); } catch { /* already gone */ }
          return json({ ok: true });
        }
        throw new HttpError(400, 'action: create, complete or abort.');
      }
    }
    throw new HttpError(404, 'Nothing here.');
  } catch (e) {
    if (e instanceof HttpError) return json({ error: e.message }, e.status);
    throw e;
  }
}

// ── the pages ─────────────────────────────────────────────────────────────────────────────────

function lockedPage(bad) {
  return `<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="robots" content="noindex,nofollow"><title>Upload desk</title><style>${CSS}</style></head>
<body class="locked"><main class="lock"><div class="lock-ic" aria-hidden="true">${ICON.lock}</div>
<h1>${bad ? 'This link doesn’t work any more' : 'This upload desk is private'}</h1>
<p>${bad ? 'The owner made a new link. Ask them to send it to you again.' : 'Open the link you were sent — it lets you in on this browser.'}</p></main></body></html>`;
}

const ICON = {
  lock: '<svg viewBox="0 0 24 24" width="28" height="28" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"><rect x="4" y="11" width="16" height="10" rx="2"/><path d="M8 11V7a4 4 0 0 1 8 0v4"/></svg>',
};

const CSS = `
:root{--bg:#f5f6f8;--card:#fff;--soft:#f0f2f5;--line:#e2e5ea;--line2:#d3d8df;--text:#15171b;--muted:#5d6572;--faint:#8b929d;
--accent:#3456f5;--accent-soft:#eaeefe;--ok:#14853d;--ok-soft:#e5f5eb;--warn:#a85b00;--warn-soft:#fff3e0;--err:#c62b31;--err-soft:#fdeaea;
--r:12px;--shadow:0 1px 2px rgba(16,24,40,.06),0 1px 3px rgba(16,24,40,.05);color-scheme:light}
@media (prefers-color-scheme:dark){:root{--bg:#0e1013;--card:#16191e;--soft:#1d2127;--line:#262b33;--line2:#323843;--text:#e8eaee;
--muted:#a0a8b4;--faint:#717a87;--accent:#7d93ff;--accent-soft:#1d2440;--ok:#4cc77b;--ok-soft:#14261b;--warn:#f0a53a;--warn-soft:#2a1f0f;
--err:#ff7a7f;--err-soft:#2c1517;--shadow:none;color-scheme:dark}}
*{box-sizing:border-box}html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}
a{color:var(--accent)}button,input,textarea{font:inherit;color:inherit}
.wrap{max-width:1040px;margin:0 auto;padding:0 16px 64px}
.top{position:sticky;top:0;z-index:5;background:color-mix(in srgb,var(--bg) 88%,transparent);backdrop-filter:saturate(1.4) blur(10px);-webkit-backdrop-filter:saturate(1.4) blur(10px);border-bottom:1px solid var(--line)}
.top .wrap{display:flex;align-items:center;gap:12px;padding-top:12px;padding-bottom:12px;flex-wrap:wrap}
.brand{display:flex;align-items:center;gap:10px;margin-right:auto;min-width:0}
.brand-ic{width:34px;height:34px;border-radius:10px;display:grid;place-items:center;background:var(--accent);color:#fff;flex:none}
.brand b{display:block;font-size:16px;line-height:20px}.brand small{display:block;color:var(--muted);font-size:12px;line-height:16px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.tabs{display:inline-flex;gap:2px;padding:3px;border-radius:10px;background:var(--soft);border:1px solid var(--line)}
.tabs button{border:0;background:none;padding:6px 12px;border-radius:7px;font-size:14px;font-weight:500;color:var(--muted);cursor:pointer;display:inline-flex;gap:6px;align-items:center}
.tabs button[aria-selected=true]{background:var(--card);color:var(--text);box-shadow:var(--shadow)}
.tabs .n{font:600 12px/1 ui-monospace,SFMono-Regular,Menlo,monospace;padding:3px 6px;border-radius:99px;background:var(--line);color:var(--muted)}
.tabs button[aria-selected=true] .n{background:var(--accent-soft);color:var(--accent)}
.btn{display:inline-flex;align-items:center;justify-content:center;gap:8px;height:38px;padding:0 14px;border-radius:9px;border:1px solid var(--line2);background:var(--card);color:var(--text);font-size:14px;font-weight:500;cursor:pointer;text-decoration:none;white-space:nowrap;transition:background-color .15s,border-color .15s}
.btn:hover{border-color:var(--faint)}.btn:disabled{opacity:.55;cursor:default}
.btn.primary{background:var(--accent);border-color:var(--accent);color:#fff}.btn.primary:hover{filter:brightness(1.07)}
.btn.ok{background:var(--ok);border-color:var(--ok);color:#fff}.btn.ok:hover{filter:brightness(1.07)}
.btn.sm{height:30px;padding:0 10px;font-size:13px;border-radius:7px}.btn.ghost{background:none;border-color:transparent;color:var(--muted)}.btn.ghost:hover{color:var(--text);background:var(--soft)}
.btn.copied{border-color:var(--ok);color:var(--ok)}
.btn svg{flex:none}
.notes{margin:18px 0 0;padding:12px 14px;border-radius:var(--r);background:var(--warn-soft);border:1px solid color-mix(in srgb,var(--warn) 30%,transparent);white-space:pre-wrap;font-size:14px}
.notes b{display:block;font-size:12px;letter-spacing:.04em;text-transform:uppercase;color:var(--warn);margin-bottom:2px}
.chips{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0 0}
.chip{display:inline-flex;align-items:center;gap:8px;height:32px;padding:0 12px 0 4px;border-radius:99px;border:1px solid var(--line2);background:var(--card);cursor:pointer;font-size:13px;font-weight:500;color:var(--muted)}
.chip.all{padding-left:12px}.chip[aria-pressed=true]{border-color:var(--accent);color:var(--text);background:var(--accent-soft)}
.chip img,.chip .av{width:24px;height:24px;border-radius:50%;object-fit:cover;background:var(--soft)}
.list{display:flex;flex-direction:column;gap:16px;margin-top:18px}
.item{background:var(--card);border:1px solid var(--line);border-radius:16px;box-shadow:var(--shadow);overflow:hidden}
.it-head{display:flex;align-items:center;gap:12px;padding:14px 18px;border-bottom:1px solid var(--line);flex-wrap:wrap}
.chan{display:flex;align-items:center;gap:10px;min-width:0;margin-right:auto}
.chan img,.chan .av{width:36px;height:36px;border-radius:50%;object-fit:cover;flex:none;background:var(--soft);display:grid;place-items:center;font-weight:700;color:var(--muted)}
.chan b{display:block;font-size:15px;line-height:19px}.chan small{display:block;color:var(--muted);font-size:12px;line-height:16px}
.due{display:inline-flex;align-items:center;gap:6px;font-size:13px;font-weight:600;padding:5px 10px;border-radius:99px;background:var(--soft);color:var(--muted);white-space:nowrap}
.due.soon{background:var(--warn-soft);color:var(--warn)}.due.now{background:var(--err-soft);color:var(--err)}.due.sched{background:var(--accent-soft);color:var(--accent)}
.it-body{display:grid;grid-template-columns:minmax(0,360px) minmax(0,1fr);gap:22px;padding:18px}
.media{display:flex;flex-direction:column;gap:12px;min-width:0}
.player{position:relative;aspect-ratio:16/9;border-radius:12px;overflow:hidden;background:#000;border:0;padding:0;cursor:pointer;display:block;width:100%}
.player img,.player video{width:100%;height:100%;object-fit:cover;display:block}.player video{object-fit:contain}
.player .play{position:absolute;inset:0;display:grid;place-items:center;background:linear-gradient(transparent 55%,rgba(0,0,0,.45))}
.player .play span{width:54px;height:54px;border-radius:50%;background:rgba(0,0,0,.6);display:grid;place-items:center;color:#fff}
.player .len{position:absolute;right:8px;bottom:8px;font:600 12px/1 ui-monospace,Menlo,monospace;color:#fff;background:rgba(0,0,0,.7);padding:4px 6px;border-radius:5px}
.dl{height:46px;font-size:15px}.dl small{font-weight:400;opacity:.85}
.thumbs{display:grid;grid-template-columns:repeat(auto-fill,minmax(150px,1fr));gap:10px}
.thumb{display:flex;flex-direction:column;gap:6px;margin:0}
.thumb img{width:100%;aspect-ratio:16/9;object-fit:cover;border-radius:8px;border:1px solid var(--line);background:var(--soft)}
.thumb figcaption{display:flex;align-items:center;justify-content:space-between;gap:6px;font-size:12px;color:var(--muted)}
.hint{margin:0;font-size:13px;color:var(--muted)}
.steps{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:2px;min-width:0}
.step{display:grid;grid-template-columns:28px minmax(0,1fr);gap:10px;padding:10px 6px;border-radius:10px}
.step + .step{border-top:1px dashed var(--line)}
.tick{width:24px;height:24px;border-radius:50%;border:1.5px solid var(--line2);background:var(--card);display:grid;place-items:center;cursor:pointer;padding:0;font:600 12px/1 ui-monospace,Menlo,monospace;color:var(--muted);margin-top:1px}
.tick:hover{border-color:var(--accent)}
.step.ticked .tick{background:var(--ok);border-color:var(--ok);color:#fff}
.step.ticked .s-title{color:var(--muted)}
.s-title{font-weight:600;font-size:15px;line-height:22px;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.s-body{display:flex;flex-direction:column;gap:8px;margin-top:4px;font-size:14px;color:var(--muted)}
.s-body p{margin:0}.s-body b,.s-body strong{color:var(--text)}
.copy{display:flex;align-items:flex-start;gap:8px;min-width:0}
.copy .val{flex:1;min-width:0;padding:8px 10px;border-radius:8px;background:var(--soft);border:1px solid var(--line);color:var(--text);font-size:14px;line-height:20px;overflow-wrap:anywhere}
.copy .val.long{max-height:132px;overflow:auto;white-space:pre-wrap;font-size:13px;line-height:19px}
.copy .val.long.open{max-height:none}
.alt{display:flex;flex-direction:column;gap:6px}.alt > span{font-size:12px;font-weight:600;color:var(--muted);letter-spacing:.03em;text-transform:uppercase}
.kv{display:grid;grid-template-columns:auto minmax(0,1fr);gap:4px 12px;margin:0}.kv dt{color:var(--muted)}.kv dd{margin:0;color:var(--text);font-weight:500}
.tagx{display:inline-block;font-size:12px;font-weight:600;padding:2px 7px;border-radius:6px;background:var(--soft);border:1px solid var(--line);color:var(--muted)}
.done-row{display:flex;gap:10px;align-items:center;flex-wrap:wrap;padding:14px 18px;border-top:1px solid var(--line);background:var(--soft)}
.done-row input{flex:1;min-width:220px;height:42px;padding:0 12px;border-radius:9px;border:1px solid var(--line2);background:var(--card);font-size:14px}
.done-row input:focus,.btn:focus-visible,.tick:focus-visible,.chip:focus-visible,.tabs button:focus-visible,.player:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.done-row .btn{height:42px}.err-line{flex-basis:100%;margin:0;color:var(--err);font-size:13px}
.up{display:grid;grid-template-columns:120px minmax(0,1fr) auto;gap:14px;align-items:center;padding:12px 14px}
.up img{width:120px;aspect-ratio:16/9;object-fit:cover;border-radius:8px;background:var(--soft);border:1px solid var(--line)}
.up b{display:block;font-size:15px;line-height:20px;overflow:hidden;text-overflow:ellipsis;display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical}
.up small{display:flex;flex-wrap:wrap;gap:4px 10px;color:var(--muted);font-size:13px;margin-top:2px}
.ok-ic{color:var(--ok);display:inline-flex;align-items:center;gap:4px;font-weight:600}
.empty{text-align:center;padding:64px 16px;color:var(--muted)}
.empty .big{width:56px;height:56px;border-radius:50%;margin:0 auto 14px;display:grid;place-items:center;background:var(--ok-soft);color:var(--ok)}
.empty h2{color:var(--text);font-size:19px;margin:0 0 6px}.empty p{margin:0 auto;max-width:44ch}
.banner{margin:16px 0 0;padding:10px 14px;border-radius:10px;background:var(--err-soft);color:var(--err);font-size:14px}
.how{margin:18px 0 0;background:var(--card);border:1px solid var(--line);border-radius:16px;padding:6px 18px}
.how summary{cursor:pointer;font-weight:600;padding:10px 0;list-style:none;display:flex;align-items:center;gap:8px}
.how summary::-webkit-details-marker{display:none}.how summary .chev{transition:transform .15s;margin-left:auto;color:var(--muted)}
.how[open] summary .chev{transform:rotate(180deg)}
.how ol{margin:0 0 14px;padding-left:20px;display:flex;flex-direction:column;gap:8px;color:var(--muted)}.how ol b{color:var(--text)}
.how .rule{margin:0 0 14px;padding:10px 12px;border-radius:10px;background:var(--accent-soft);font-size:14px}
.toast{position:fixed;left:50%;bottom:24px;transform:translateX(-50%);background:var(--text);color:var(--bg);padding:10px 16px;border-radius:10px;font-size:14px;font-weight:500;box-shadow:0 8px 24px rgba(0,0,0,.25);z-index:20;max-width:calc(100% - 32px)}
.foot{margin-top:28px;text-align:center;color:var(--faint);font-size:12px}
.locked{display:grid;place-items:center;min-height:100vh;padding:16px}
.lock{max-width:420px;text-align:center;background:var(--card);border:1px solid var(--line);border-radius:18px;padding:32px 24px;box-shadow:var(--shadow)}
.lock-ic{width:56px;height:56px;border-radius:50%;margin:0 auto 14px;display:grid;place-items:center;background:var(--soft);color:var(--muted)}
.lock h1{font-size:20px;margin:0 0 8px}.lock p{margin:0;color:var(--muted)}
.sr{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap}
@media (max-width:760px){.it-body{grid-template-columns:minmax(0,1fr)}.up{grid-template-columns:84px minmax(0,1fr)}.up img{width:84px}.up .acts{grid-column:1/-1}
.top .wrap{gap:10px}.tabs{order:3;width:100%}.tabs button{flex:1;justify-content:center}}
`;

// The page's own script: runs in the uploader's browser (this function is sent as its source text).
function client() {
  const $ = (s, r = document) => r.querySelector(s);
  const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const enc = encodeURIComponent;
  const I = {
    up: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M6 10l6-6 6 6"/><path d="M4 20h16"/></svg>',
    dl: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 4v12M6 10l6 6 6-6"/><path d="M4 20h16"/></svg>',
    copy: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="9" y="9" width="12" height="12" rx="2"/><path d="M5 15V5a2 2 0 0 1 2-2h10"/></svg>',
    check: '<svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>',
    play: '<svg viewBox="0 0 24 24" width="22" height="22" fill="currentColor"><path d="M8 5.5v13l11-6.5z"/></svg>',
    ext: '<svg viewBox="0 0 24 24" width="14" height="14" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M14 4h6v6M20 4l-9 9"/><path d="M19 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1h5"/></svg>',
    chev: '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>',
    undo: '<svg viewBox="0 0 24 24" width="15" height="15" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M9 14L4 9l5-5"/><path d="M4 9h11a5 5 0 0 1 0 10h-3"/></svg>',
  };
  const S = { items: [], cfg: { keep_hours: 24 }, tab: 'todo', chan: 'all', error: '', sig: '', drafts: {}, offset: 0 };
  try { S.tab = sessionStorage.getItem('fd.tab') === 'done' ? 'done' : 'todo'; } catch (e) { /* private window */ }

  // ── small helpers ──
  const bytes = n => { n = +n || 0; if (n >= 1e9) return (n / 1e9).toFixed(n >= 1e10 ? 0 : 1) + ' GB'; if (n >= 1e6) return Math.round(n / 1e6) + ' MB'; return Math.max(1, Math.round(n / 1e3)) + ' kB'; };
  const dur = s => { s = Math.round(+s || 0); if (!s) return ''; const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(x).padStart(2, '0'); };
  const nowS = () => Date.now() / 1000 + S.offset;
  const ago = t => { const d = Math.max(0, nowS() - t); if (d < 90) return 'just now'; if (d < 3600) return Math.round(d / 60) + ' min ago'; if (d < 86400 * 1.5) return Math.round(d / 3600) + ' h ago'; return Math.round(d / 86400) + ' days ago'; };
  const inH = s => { s = Math.max(0, s); if (s < 3600) return Math.max(1, Math.round(s / 60)) + ' min'; if (s < 86400 * 1.5) return Math.round(s / 3600) + ' h'; return Math.round(s / 86400) + ' days'; };
  const city = tz => String(tz || '').split('/').pop().replace(/_/g, ' ');
  const when = (t, tz) => {
    const o = { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false };
    try { return new Intl.DateTimeFormat('en-GB', tz ? { ...o, timeZone: tz } : o).format(new Date(t * 1000)); } catch (e) { return new Date(t * 1000).toLocaleString(); }
  };
  const initials = s => String(s || '?').trim().split(/\s+/).slice(0, 2).map(w => w[0] || '').join('').toUpperCase() || '?';
  const pic = (c, cls = '') => {
    const p = c && c.picture ? String(c.picture) : '';
    const src = /^https:\/\//.test(p) ? p : (p ? '/c/' + enc(p) : '');
    return src ? `<img class="${cls}" src="${esc(src)}" alt="" loading="lazy" referrerpolicy="no-referrer">` : `<span class="av ${cls}" aria-hidden="true">${esc(initials(c && c.name))}</span>`;
  };
  const fileUrl = (it, name, dl) => `/f/${enc(it.id)}/${enc(name)}${dl ? '?dl=' + enc(dl) : ''}`;
  const safe = s => String(s || 'video').replace(/[\\/:*?"<>|\u0000-\u001f]+/g, ' ').replace(/\s+/g, ' ').trim().slice(0, 120) || 'video';

  function toast(msg) {
    const t = document.createElement('div');
    t.className = 'toast'; t.setAttribute('role', 'status'); t.textContent = msg;
    document.body.append(t);
    setTimeout(() => t.remove(), 3200);
  }
  async function copy(text) {
    try { await navigator.clipboard.writeText(text); return true; } catch (e) {
      const t = document.createElement('textarea');
      t.value = text; t.setAttribute('readonly', ''); t.style.position = 'fixed'; t.style.opacity = '0';
      document.body.append(t); t.select();
      let ok = false; try { ok = document.execCommand('copy'); } catch (x) { ok = false; }
      t.remove(); return ok;
    }
  }
  const ticks = id => { try { return JSON.parse(localStorage.getItem('fd.t.' + id) || '{}'); } catch (e) { return {}; } };
  const setTick = (id, step, on) => {
    const t = ticks(id); if (on) t[step] = 1; else delete t[step];
    try { localStorage.setItem('fd.t.' + id, JSON.stringify(t)); } catch (e) { /* private window */ }
  };

  // ── what to do with one video ──
  function publishPlan(it) {
    const p = it.publish || {};
    const tz = p.tz || '';
    if (p.mode === 'private') return { badge: 'Private', cls: '', html: '<p>Visibility → <b>Private</b> → <b>Save</b>. The owner makes it public.</p>' };
    if (p.mode === 'unlisted') return { badge: 'Unlisted', cls: '', html: '<p>Visibility → <b>Unlisted</b> → <b>Save</b>.</p>' };
    if (p.mode === 'schedule' && +p.at > 0) {
      const left = +p.at - nowS();
      if (left > 15 * 60) {
        const their = when(+p.at, tz), mine = when(+p.at, '');
        const same = their === mine;
        return {
          badge: `Goes live ${their}${tz ? ' · ' + city(tz) : ''}`, cls: left < 6 * 3600 ? 'soon' : 'sched', at: +p.at,
          html: `<p>Visibility → <b>Schedule</b> → <b>${esc(their)}</b>${tz ? ` (${esc(city(tz))} time)` : ''}${same ? '' : ` — that is <b>${esc(mine)}</b> your time`} → <b>Schedule</b>.</p>`,
        };
      }
      return {
        badge: 'Publish now', cls: 'now', at: +p.at,
        html: `<p>Visibility → <b>Public</b> → <b>Publish</b>.</p><p>It was planned for ${esc(when(+p.at, tz))}${tz ? ` ${esc(city(tz))} time` : ''} — that has passed, so it goes out right away.</p>`,
      };
    }
    return { badge: 'Publish now', cls: 'now', html: '<p>Visibility → <b>Public</b> → <b>Publish</b>.</p>' };
  }

  function copyRow(id, key, text, long) {
    return `<div class="copy"><div class="val${long ? ' long' : ''}" data-val="${esc(key)}">${esc(text)}</div>
      <button type="button" class="btn sm" data-copy="${esc(key)}" data-step-of="${esc(key)}" aria-label="Copy">${I.copy}<span>Copy</span></button></div>`;
  }

  function stepsHtml(it) {
    const t = ticks(it.id);
    const c = it.channel || {};
    const s = it.settings || {};
    const titles = (Array.isArray(it.titles) && it.titles.length ? it.titles : [it.title]).filter(Boolean);
    const thumbs = Array.isArray(it.thumbs) ? it.thumbs : [];
    const plan = publishPlan(it);
    const studio = c.id && /^UC[\w-]{20,}$/.test(c.id) ? `https://studio.youtube.com/channel/${enc(c.id)}` : 'https://studio.youtube.com/';
    const steps = [];
    const step = (key, title, inner) => steps.push(`<li class="step${t[key] ? ' ticked' : ''}" data-step="${key}">
      <button type="button" class="tick" data-tick="${key}" aria-pressed="${t[key] ? 'true' : 'false'}" aria-label="Done: ${esc(title.replace(/<[^>]+>/g, ''))}">${t[key] ? I.check : steps.length + 1}</button>
      <div><div class="s-title">${title}</div><div class="s-body">${inner}</div></div></li>`);
    step('studio', `Upload it on ${esc(c.name || 'the channel')}`,
      `<p>Download the video (left), then in YouTube Studio: <b>Create</b> → <b>Upload videos</b> → pick the file.${c.name ? ` Check the channel name at the top right is <b>${esc(c.name)}</b>.` : ''}</p>
       <p><a class="btn sm" href="${esc(studio)}" target="_blank" rel="noopener noreferrer">Open YouTube Studio ${I.ext}</a></p>`);
    let tt = copyRow(it.id, 'title', titles[0] || '');
    if (titles.length > 1 && it.ab === 'pairs') {
      tt += `<div class="alt"><span>Test &amp; compare — the other titles</span>${titles.slice(1).map((x, i) => copyRow(it.id, 'title' + (i + 2), x)).join('')}</div>`;
    }
    step('title', 'Title', tt);
    step('desc', 'Description', copyRow(it.id, 'desc', it.description || '', true) +
      `<p><button type="button" class="btn ghost sm" data-more="desc">Show all</button></p>`);
    let th;
    if (thumbs.length > 1 && it.ab === 'pairs') th = `<p>Press <b>Test &amp; compare</b> → <b>Title and thumbnail</b>, and add each title with its thumbnail: title 1 + thumbnail 1, title 2 + thumbnail 2${thumbs.length > 2 ? ', title 3 + thumbnail 3' : ''}.</p>`;
    else if (thumbs.length > 1) th = `<p>Press <b>Test &amp; compare</b> → <b>Thumbnail</b> and add ${thumbs.length > 2 ? 'all three' : 'both'} thumbnails. No “Test &amp; compare” button? Use <b>Upload file</b> with thumbnail 1.</p>`;
    else if (thumbs.length) th = '<p>Thumbnail → <b>Upload file</b> → the thumbnail you downloaded.</p>';
    else th = '<p>No thumbnail came with this video — ask the owner before you publish it.</p>';
    step('thumb', 'Thumbnail', th);
    const tags = Array.isArray(it.tags) ? it.tags.join(', ') : '';
    step('details', 'The rest of the details',
      `<dl class="kv"><dt>Audience</dt><dd>No, it’s not made for kids</dd>
        <dt>Show more → Altered content</dt><dd>${s.altered ? 'Yes' : 'No'}</dd>
        ${s.language ? `<dt>Video language</dt><dd>${esc(s.language)}</dd>` : ''}
        ${s.category ? `<dt>Category</dt><dd>${esc(s.category)}</dd>` : ''}
        ${s.playlist ? `<dt>Playlist</dt><dd>${esc(s.playlist)}</dd>` : ''}</dl>
       ${tags ? `<p>Show more → <b>Tags</b>:</p>${copyRow(it.id, 'tags', tags)}` : ''}`);
    step('money', 'Monetization <span class="tagx">only if YouTube shows it</span>',
      '<p>Monetization → <b>On</b> → <b>Done</b>. Ad suitability → tick <b>None of the above</b> → <b>Submit rating</b>.</p>');
    step('vis', 'Visibility', plan.html);
    if (it.pinned_comment) step('pin', 'Pinned comment', `<p>Once the video is public: post this as a comment from the channel and pin it.</p>${copyRow(it.id, 'pin', it.pinned_comment, true)}`);
    if (it.notes) step('notes', 'From the owner', `<p style="white-space:pre-wrap;color:var(--text)">${esc(it.notes)}</p>`);
    return `<ol class="steps">${steps.join('')}</ol>`;
  }

  function cardTodo(it) {
    const c = it.channel || {};
    const v = it.video || {};
    const thumbs = Array.isArray(it.thumbs) ? it.thumbs : [];
    const plan = publishPlan(it);
    const base = safe(it.title);
    const first = thumbs[0] ? fileUrl(it, thumbs[0].name) : '';
    const ext = n => (String(n).split('.').pop() || 'jpg').toLowerCase();
    const missing = it.files_removed_at;
    return `<article class="item" data-id="${esc(it.id)}">
      <header class="it-head">
        <div class="chan">${pic(c)}<div><b>${esc(c.name || 'Channel not named')}</b><small>${esc([c.handle, it.created ? 'on the desk ' + ago(it.created) : ''].filter(Boolean).join(' · '))}</small></div></div>
        <span class="due ${plan.cls}">${esc(plan.badge)}</span>
      </header>
      <div class="it-body">
        <div class="media">
          ${missing ? '<p class="hint">The files of this video are deleted.</p>' : `
          <button type="button" class="player" data-play aria-label="Preview the video">${first ? `<img src="${esc(first)}" alt="">` : ''}<span class="play"><span>${I.play}</span></span>${v.seconds ? `<span class="len">${esc(dur(v.seconds))}</span>` : ''}</button>
          <a class="btn primary dl" href="${esc(fileUrl(it, v.name || 'video.mp4', base + '.' + ext(v.name || 'video.mp4')))}" data-step-of="studio" download>${I.dl}<span>Download the video</span><small>${esc(bytes(v.size))}</small></a>
          ${thumbs.length ? `<div class="thumbs">${thumbs.map((x, i) => `<figure class="thumb"><img src="${esc(fileUrl(it, x.name))}" alt="Thumbnail ${i + 1}" loading="lazy">
            <figcaption><span>Thumbnail ${i + 1}</span><a class="btn sm" href="${esc(fileUrl(it, x.name, `${base} - thumbnail ${i + 1}.${ext(x.name)}`))}" data-step-of="thumb" download aria-label="Download thumbnail ${i + 1}">${I.dl}</a></figcaption></figure>`).join('')}</div>` : ''}`}
        </div>
        ${stepsHtml(it)}
      </div>
      <div class="done-row">
        <input type="url" inputmode="url" autocomplete="off" spellcheck="false" placeholder="Paste the video link from YouTube Studio (optional)" data-link value="${esc(S.drafts[it.id] || '')}" aria-label="YouTube link of the uploaded video">
        <button type="button" class="btn ok" data-done>${I.check}<span>Mark as uploaded</span></button>
        <p class="err-line" data-err hidden></p>
      </div>
    </article>`;
  }

  function cardDone(it) {
    const c = it.channel || {};
    const thumbs = Array.isArray(it.thumbs) ? it.thumbs : [];
    const gone = +it.files_removed_at > 0;
    const left = (+it.uploaded_at || 0) + S.cfg.keep_hours * 3600 - nowS();
    return `<article class="item" data-id="${esc(it.id)}"><div class="up">
      ${!gone && thumbs[0] ? `<img src="${esc(fileUrl(it, thumbs[0].name))}" alt="" loading="lazy">` : `<img alt="" src="data:image/gif;base64,R0lGODlhAQABAAAAACw=">`}
      <div><b>${esc(it.title || '')}</b><small><span class="ok-ic">${I.check}Uploaded ${esc(ago(+it.uploaded_at || 0))}</span><span>${esc(c.name || '')}</span>
        ${it.youtube_url ? `<a href="${esc(it.youtube_url)}" target="_blank" rel="noopener noreferrer">${esc(it.youtube_url.replace(/^https:\/\//, ''))}</a>` : '<span>no link pasted</span>'}
        <span>${gone ? 'files deleted' : `files deleted in ${esc(inH(left))}`}</span></small></div>
      <div class="acts">${gone ? '' : `<button type="button" class="btn ghost sm" data-undo>${I.undo}<span>Not uploaded after all</span></button>`}</div>
    </div></article>`;
  }

  // ── the page ──
  function filtered() {
    const todo = S.items.filter(i => i.state !== 'uploaded');
    const done = S.items.filter(i => i.state === 'uploaded');
    const key = i => { const p = i.publish || {}; return p.mode === 'schedule' && +p.at > 0 ? +p.at : (+i.created || 0); };
    todo.sort((a, b) => key(a) - key(b));
    done.sort((a, b) => (+b.uploaded_at || 0) - (+a.uploaded_at || 0));
    const ch = i => (i.channel && i.channel.name) || '';
    const f = l => (S.chan === 'all' ? l : l.filter(i => ch(i) === S.chan));
    return { todo: f(todo), done: f(done), all: { todo, done } };
  }

  function render() {
    const { todo, done, all } = filtered();
    $('[data-n=todo]').textContent = all.todo.length;
    $('[data-n=done]').textContent = all.done.length;
    for (const b of document.querySelectorAll('.tabs button')) b.setAttribute('aria-selected', String(b.dataset.tab === S.tab));
    $('.brand small').textContent = S.cfg.desk_name || 'Upload by hand in YouTube Studio, then tick it off';
    document.title = (all.todo.length ? `(${all.todo.length}) ` : '') + (S.cfg.desk_name || 'Upload desk');
    const notes = $('#notes');
    notes.hidden = !S.cfg.notes;
    notes.innerHTML = S.cfg.notes ? `<b>From the owner</b>${esc(S.cfg.notes)}` : '';
    $('#keep').textContent = S.cfg.keep_hours >= 48 ? Math.round(S.cfg.keep_hours / 24) + ' days' : S.cfg.keep_hours === 24 ? 'a day' : S.cfg.keep_hours + ' hours';
    const chans = [...new Map(S.items.filter(i => i.channel && i.channel.name).map(i => [i.channel.name, i.channel])).values()];
    const chips = $('#chips');
    if (chans.length > 1) {
      chips.hidden = false;
      chips.innerHTML = `<button type="button" class="chip all" data-chan="all" aria-pressed="${S.chan === 'all'}">All channels</button>` +
        chans.map(c => `<button type="button" class="chip" data-chan="${esc(c.name)}" aria-pressed="${S.chan === c.name}">${pic(c)}${esc(c.name)}</button>`).join('');
    } else { chips.hidden = true; chips.innerHTML = ''; if (S.chan !== 'all') S.chan = 'all'; }
    const banner = $('#banner');
    banner.hidden = !S.error; banner.textContent = S.error;
    const list = $('#list');
    const rows = S.tab === 'todo' ? todo : done;
    if (!rows.length) {
      list.innerHTML = S.tab === 'todo'
        ? `<div class="empty"><div class="big">${I.check}</div><h2>All done</h2><p>Nothing to upload right now. New videos appear here by themselves — this page checks every minute.</p></div>`
        : '<div class="empty"><h2>Nothing uploaded yet</h2><p>Videos you mark as uploaded show up here.</p></div>';
      return;
    }
    // keep the cards that did not change (a playing preview, a half-typed link, an open description)
    const keep = new Map([...list.querySelectorAll('.item[data-id]')].map(el => [el.dataset.id + '|' + el.dataset.sig, el]));
    const frag = document.createDocumentFragment();
    for (const it of rows) {
      // a card is drawn again only when what it shows changes (a playing preview survives the minute's refresh)
      const sig = S.tab + JSON.stringify(it) + (S.tab === 'todo' ? publishPlan(it).badge
        : inH((+it.uploaded_at || 0) + S.cfg.keep_hours * 3600 - nowS()));
      const old = keep.get(it.id + '|' + sig);
      if (old) { frag.append(old); continue; }
      const tmp = document.createElement('div');
      tmp.innerHTML = S.tab === 'todo' ? cardTodo(it) : cardDone(it);
      const el = tmp.firstElementChild;
      el.dataset.sig = sig;
      frag.append(el);
    }
    list.replaceChildren(frag);
  }

  async function load(quiet) {
    try {
      const r = await fetch('/api/items', { cache: 'no-store', credentials: 'same-origin' });
      if (r.status === 401) { location.reload(); return; }
      const d = await r.json();
      if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status);
      S.items = Array.isArray(d.items) ? d.items : [];
      S.cfg = Object.assign({ keep_hours: 24 }, d.config || {});
      if (d.now) S.offset = d.now - Date.now() / 1000;
      S.error = '';
    } catch (e) {
      S.error = 'Can’t reach the desk right now — it tries again in a minute.';
      if (!quiet) console.warn(e);
    }
    render();
  }

  async function post(it, what, data) {
    const r = await fetch(`/api/items/${enc(it.id)}/${what}`, { method: 'POST', credentials: 'same-origin', headers: { 'content-type': 'application/json' }, body: JSON.stringify(data || {}) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(d.error || 'HTTP ' + r.status);
    return d.item;
  }

  document.addEventListener('click', async ev => {
    const tab = ev.target.closest('.tabs button');
    if (tab) { S.tab = tab.dataset.tab; try { sessionStorage.setItem('fd.tab', S.tab); } catch (e) { /* ignore */ } render(); window.scrollTo({ top: 0 }); return; }
    const chip = ev.target.closest('[data-chan]');
    if (chip) { S.chan = chip.dataset.chan; render(); return; }
    const card = ev.target.closest('.item[data-id]');
    if (!card) return;
    const it = S.items.find(x => x.id === card.dataset.id);
    if (!it) return;
    const markStep = key => {
      const li = card.querySelector(`.step[data-step="${CSS.escape(key)}"]`);
      if (!li || li.classList.contains('ticked')) return;
      setTick(it.id, key, true); li.classList.add('ticked');
      const b = li.querySelector('.tick'); b.innerHTML = I.check; b.setAttribute('aria-pressed', 'true');
    };
    const cp = ev.target.closest('[data-copy]');
    if (cp) {
      const key = cp.dataset.copy;
      const titles = (Array.isArray(it.titles) && it.titles.length ? it.titles : [it.title]);
      const text = key === 'title' ? titles[0] : key.startsWith('title') ? titles[+key.slice(5) - 1] : key === 'desc' ? it.description
        : key === 'tags' ? (it.tags || []).join(', ') : key === 'pin' ? it.pinned_comment : '';
      if (await copy(String(text || ''))) {
        cp.classList.add('copied'); cp.querySelector('span').textContent = 'Copied';
        setTimeout(() => { cp.classList.remove('copied'); const s = cp.querySelector('span'); if (s) s.textContent = 'Copy'; }, 1600);
        markStep(key.startsWith('title') ? 'title' : key === 'tags' ? 'details' : key);
      } else toast('Copy did not work — select the text and copy it by hand.');
      return;
    }
    const tk = ev.target.closest('[data-tick]');
    if (tk) {
      const li = tk.closest('.step');
      const on = !li.classList.contains('ticked');
      setTick(it.id, tk.dataset.tick, on);
      li.classList.toggle('ticked', on);
      tk.setAttribute('aria-pressed', String(on));
      tk.innerHTML = on ? I.check : String([...li.parentNode.children].indexOf(li) + 1);
      return;
    }
    const dl = ev.target.closest('a[data-step-of]');
    if (dl) { if (dl.dataset.stepOf === 'thumb') markStep('thumb'); return; }
    const more = ev.target.closest('[data-more]');
    if (more) { const v = card.querySelector('[data-val=desc]'); const open = !v.classList.contains('open'); v.classList.toggle('open', open); more.textContent = open ? 'Show less' : 'Show all'; return; }
    const pl = ev.target.closest('[data-play]');
    if (pl) {
      const v = document.createElement('video');
      v.controls = true; v.autoplay = true; v.preload = 'metadata'; v.playsInline = true;
      v.src = fileUrl(it, (it.video && it.video.name) || 'video.mp4');
      const img = pl.querySelector('img'); if (img) v.poster = img.src;
      pl.replaceWith(Object.assign(document.createElement('div'), { className: 'player' }));
      card.querySelector('.media .player').append(v);
      return;
    }
    const done = ev.target.closest('[data-done]');
    if (done) {
      const inp = card.querySelector('[data-link]');
      const err = card.querySelector('[data-err]');
      done.disabled = true; err.hidden = true;
      try {
        await post(it, 'done', { url: inp.value.trim() });
        delete S.drafts[it.id];
        toast(`Marked as uploaded ✓ The files are deleted in ${$('#keep').textContent}.`);
        await load(true);
      } catch (e) { err.textContent = e.message; err.hidden = false; done.disabled = false; }
      return;
    }
    const undo = ev.target.closest('[data-undo]');
    if (undo) {
      undo.disabled = true;
      try { await post(it, 'undo'); toast('Back on the list to upload.'); await load(true); } catch (e) { toast(e.message); undo.disabled = false; }
    }
  });
  document.addEventListener('input', ev => { const i = ev.target.closest('[data-link]'); if (i) S.drafts[i.closest('.item').dataset.id] = i.value; });
  document.addEventListener('visibilitychange', () => { if (!document.hidden) load(true); });
  setInterval(() => { if (!document.hidden) load(true); }, 60000);
  load();
}

const PAGE = version => `<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<meta name="referrer" content="no-referrer"><title>Upload desk</title><style>${CSS}</style></head><body>
<header class="top"><div class="wrap">
  <div class="brand"><span class="brand-ic" aria-hidden="true"><svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="M12 16V4M6 10l6-6 6 6"/><path d="M4 20h16"/></svg></span>
    <div><b>Upload desk</b><small></small></div></div>
  <nav class="tabs" role="tablist" aria-label="Videos">
    <button type="button" role="tab" data-tab="todo" aria-selected="true">To upload <span class="n" data-n="todo">0</span></button>
    <button type="button" role="tab" data-tab="done" aria-selected="false">Uploaded <span class="n" data-n="done">0</span></button>
  </nav>
</div></header>
<main class="wrap">
  <div class="notes" id="notes" hidden></div>
  <details class="how"><summary>How this works<svg class="chev" viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg></summary>
    <p class="rule"><b>Upload by hand</b>, in YouTube Studio, from your own browser — never with upload tools, bots or VPNs, and never with the owner’s password: the owner adds your Google account to each channel (YouTube Studio → Settings → Permissions → Editor).</p>
    <ol>
      <li><b>One video at a time.</b> Download it, upload it on the channel shown on its card, then go down the steps — each <b>Copy</b> button copies exactly what goes in that box.</li>
      <li><b>Tick the steps</b> as you go (the circles) — they are only for you.</li>
      <li><b>Paste the video link</b> from YouTube Studio and press <b>Mark as uploaded</b>. The video moves to “Uploaded”.</li>
      <li>The files are deleted from this page <b id="keep">a day</b> after you mark a video as uploaded.</li>
    </ol></details>
  <div class="banner" id="banner" role="alert" hidden></div>
  <div class="chips" id="chips" hidden></div>
  <section class="list" id="list" aria-live="polite"><div class="empty"><p>Loading…</p></div></section>
  <p class="foot">Frontier upload desk${version ? ' · ' + version : ''}</p>
</main>
<script>(${client.toString()})();</script></body></html>`;
