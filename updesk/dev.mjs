// updesk/dev.mjs — the Upload desk's Worker (worker.js) on this computer, over an in-memory R2 (fake_r2.mjs): for the
// tests (tests/test_updesk.py talks to it as if it were the real desk) and to look at the uploader's page.
//
//   node updesk/dev.mjs [--port 8791] [--keys keys.json] [--cf <api base>] [--seed <folder: video.mp4, thumb-1.jpg, thumb-2.jpg>]
//
// --keys: a JSON file {VA_KEY, OWNER_KEY, ACCOUNT_ID, SCRIPT_NAME} read on every request (the tests' stand-in
// Cloudflare writes it when Frontier "deploys"). Without it the keys are va-demo-key / owner-demo-key.
// --seed: three demo videos on the desk (two to upload, one uploaded) — open http://localhost:<port>/?k=va-demo-key
// POST /__dev/sweep?at=<unix seconds> runs the hourly sweep as if it were that time (dev only — not in the Worker).
import http from 'node:http';
import fs from 'node:fs';
import path from 'node:path';
import { Readable } from 'node:stream';
import worker, { sweep } from './worker.js';
import { FakeR2 } from './fake_r2.mjs';

const args = {};
for (let i = 2; i < process.argv.length; i++) {
  const a = process.argv[i];
  if (a.startsWith('--')) args[a.slice(2)] = process.argv[i + 1] && !process.argv[i + 1].startsWith('--') ? process.argv[++i] : true;
}
const env = { DESK: new FakeR2(), VA_KEY: 'va-demo-key', OWNER_KEY: 'owner-demo-key', DESK_VERSION: 'dev', ACCOUNT_ID: '', SCRIPT_NAME: '' };
if (args.cf) {                       // --cf <base>: the Worker's calls to Cloudflare's API go to a stand-in (the tests)
  const real = globalThis.fetch;
  globalThis.fetch = (u, init) => real(String(u).replace('https://api.cloudflare.com/client/v4', String(args.cf)), init);
}
const loadKeys = () => {
  if (!args.keys) return;
  try { Object.assign(env, JSON.parse(fs.readFileSync(args.keys, 'utf-8'))); } catch { /* not written yet */ }
};

function toRequest(req) {
  const h = new Headers();
  for (let i = 0; i < req.rawHeaders.length; i += 2) h.append(req.rawHeaders[i], req.rawHeaders[i + 1]);
  const url = `http://${req.headers.host || 'localhost'}${req.url}`;
  const body = req.method === 'GET' || req.method === 'HEAD' ? undefined : Readable.toWeb(req);
  return new Request(url, { method: req.method, headers: h, body, duplex: 'half' });
}

async function send(res, response, head) {
  const headers = {};
  response.headers.forEach((v, k) => { headers[k] = k === 'set-cookie' ? [v] : v; });
  res.writeHead(response.status, headers);
  if (response.body && !head) for await (const chunk of response.body) res.write(chunk);
  res.end();
}

async function seed(dir) {
  const own = { 'x-desk-key': env.OWNER_KEY };
  const put = (p, body, type) => worker.fetch(new Request(`http://dev${p}`, { method: 'PUT', headers: { ...own, 'content-type': type }, body }), env, {});
  const json = (p, method, obj) => worker.fetch(new Request(`http://dev${p}`, { method, headers: { ...own, 'content-type': 'application/json' }, body: JSON.stringify(obj) }), env, {});
  const file = n => fs.readFileSync(path.join(dir, n));
  const now = Math.floor(Date.now() / 1000);
  const today17 = new Date(); today17.setHours(17, 0, 0, 0);
  const tomorrow = Math.floor(today17.getTime() / 1000) + (today17.getTime() / 1000 < now + 1800 ? 86400 : 0);
  const desc = 'Kim Čong-un žije v luxusu, zatímco jeho země hladoví. Odkud bere peníze — a kolik jich doopravdy má?\n\nCHAPTERS\n0:00 Úvod\n1:12 Palác v Pchjongjangu\n4:40 Kapitola 39\n9:05 Jachty, koně a koňak\n14:30 Kolik to stojí lidi\n\nSOURCES\nDaily NK, BBC, Reuters';
  const items = [
    { id: '20261016-081500-a1b2c3', title: 'Jak bohatý je doopravdy Kim Čong-un', titles: ['Jak bohatý je doopravdy Kim Čong-un', 'Kim Čong-un má víc peněz, než si myslíš'], ab: 'pairs',
      channel: { name: 'Temné režimy', handle: '@temnerezimy', id: 'UCwc0On6GS_XBwf9toPCsL2g' }, publish: { mode: 'schedule', at: tomorrow, tz: 'Europe/Prague' },
      settings: { altered: true, language: 'Czech' }, tags: ['kim čong-un', 'severní korea', 'diktátor', 'bohatství'], pinned_comment: '📖 Celá kniha o Severní Koreji: example.com/kniha',
      notes: 'Přidej do playlistu „Severní Korea“.', thumbs: ['thumb-1.jpg', 'thumb-2.jpg'] },
    { id: '20261016-093000-d4e5f6', title: 'Jesteś strażnikiem w pałacu Kim Dzong Una', titles: ['Jesteś strażnikiem w pałacu Kim Dzong Una'], ab: 'thumbs',
      channel: { name: 'Świat Za Murem', handle: '@swiatzamurem' }, publish: { mode: 'schedule', at: now - 3600, tz: 'Europe/Prague' },
      settings: { altered: false, language: 'Polish' }, tags: ['korea północna', 'kim dzong un'], thumbs: ['thumb-2.jpg', 'thumb-1.jpg'] },
    { id: '20261015-170000-0a0b0c', title: 'The Doolittle Raid in 3D', titles: ['The Doolittle Raid in 3D'], ab: '',
      channel: { name: 'Nocturne' }, publish: { mode: 'now', tz: 'Europe/Prague' }, settings: { altered: false, language: 'English' }, tags: ['ww2'], thumbs: ['thumb-1.jpg'] },
  ];
  const video = file('video.mp4');
  for (const it of items) {
    await put(`/api/owner/file/${it.id}/video.mp4`, video, 'video/mp4');
    const thumbs = [];
    for (const [i, t] of it.thumbs.entries()) {
      const b = file(t);
      await put(`/api/owner/file/${it.id}/thumb-${i + 1}.jpg`, b, 'image/jpeg');
      thumbs.push({ name: `thumb-${i + 1}.jpg`, size: b.length });
    }
    await json(`/api/owner/items/${it.id}`, 'PUT', { ...it, created: now - 3000, description: desc, video: { name: 'video.mp4', size: video.length, seconds: 1834 }, thumbs });
  }
  const r = await worker.fetch(new Request(`http://dev/api/items/20261015-170000-0a0b0c/done`, { method: 'POST', headers: { ...own, 'content-type': 'application/json' }, body: JSON.stringify({ url: 'https://youtu.be/dQw4w9WgXcQ' }) }), env, {});
  if (!r.ok) throw new Error('seed tick failed');
  await json('/api/owner/config', 'PUT', { desk_name: 'Robin’s channels', notes: 'Upload before 16:00 Prague time, please. Questions → WhatsApp.' });
}

if (args.seed) await seed(String(args.seed));
const port = Number(args.port || 8791);
http.createServer(async (req, res) => {
  try {
    loadKeys();
    const u = new URL(req.url, 'http://x');
    if (u.pathname === '/__dev/sweep' && req.method === 'POST') {
      const at = Number(u.searchParams.get('at')) || Math.floor(Date.now() / 1000);
      return send(res, new Response(JSON.stringify(await sweep(env, at)), { headers: { 'content-type': 'application/json' } }));
    }
    await send(res, await worker.fetch(toRequest(req), env, { waitUntil() {} }), req.method === 'HEAD');
  } catch (e) {
    res.writeHead(500, { 'content-type': 'text/plain' });
    res.end(String(e && e.stack || e));
  }
}).listen(port, '127.0.0.1', () => console.log(`upload desk (dev) on http://127.0.0.1:${port}/?k=${env.VA_KEY}`));
