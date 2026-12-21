// ═══════════════════════════════════════════════════════════════════════════════════════════════
// FRONTIER STUDIO · progress/stages.js (P4)
// The render as stages, read off the engine's own log lines. The regexes and the state rules are ported
// EXACTLY from the classic page (ui.html drawStages, STAGES, STAGES_3D, LOOP3D, fmtLine, the look line).
// Pure functions only (no DOM) so they can be tested in Node.
// ═══════════════════════════════════════════════════════════════════════════════════════════════

/* The AI presenter (make_video _maybe_presenter / offer_cta): "=== Avatar intro (8s, …) ===" or "=== Avatar (16
   appearances …) ===", its "presenter: …" lines, then the product overlay "=== The product in the video (offer) ===".
   It runs after the final render, so the stage sits before "Final video" and is only drawn when the log has it. */
const PRESENTER_ON = /^=+\s*(Avatar\b|The product in the video)|^\s*presenter: |^\s*avatar: /;
const PRESENTER_DONE = /^\s*avatar: (already in|taken out)|avatar skipped|^=== DONE/;
const hasPresenter = lines => lines.some(l => /^=+\s*Avatar\b/.test(l));

/* Each stage knows the lines that show it working (on) and the line that shows it finished (done).
   Stages that run side by side can be active together. */
export const STAGES = [
  { k: 'script', label: 'Script', on: /Script \(Claude\)|Claude: outline|^\s*outline: |writing full script|writing the script|script: part \d+\/|tightening/i,
    done: /^\s*script: \d+ words|cached: script/i },
  { k: 'voice', label: 'Voice', on: /algrow voice|WaveSpeed voice|ai33|ai84|recording \d+ parts|voiceover/i,
    done: /voiceover: audio|cached: audio\.mp3|voice: [\d.]+s/i },
  { k: 'footage', label: 'Real footage', on: /YouTube|usable shots|Pexels|Stock footage \(|real footage each|footage judge/i,
    done: /YouTube: \d+ clips|cached: \d+ YouTube|(Pexels|Stock footage \(\w+\)): downloading|footage: .*skipped/i },
  { k: 'edit', label: 'Edit plan', on: /director/i, done: /director: \d+|  director: .* text labels/i },
  { k: 'scenes', label: 'Maps, pages, photos, collage', on: /maps:|headlines:|photofx:|vox:|collage|WaveSpeed: drawing/i,
    done: /vox: \d+ collage|vox: no moment|=== 4\// },
  { k: 'graphics', label: 'Graphics', on: /docgfx|Graphics \(|motion: |designing .*graphics|^\s*xedit\b/i,
    done: /docgfx: \d+ graphics|motion: \d+ scenes|=== 4\// },
  { k: 'render', label: 'Timeline & render', on: /^\s*(story )?plan: |rendering \d+ segments|segments \d+\/\d+/i,
    done: /segments (\d+)\/\1\b/ },
  { k: 'sound', label: 'Sound, captions & labels', on: /^\s*sound:(?!.*\bfetch(ed)? ahead\b)|^\s*subtitles:|text labels: \d+ lines/i,
    done: /^\s*subtitles:/i },
  { k: 'presenter', label: 'Presenter', on: PRESENTER_ON, done: PRESENTER_DONE },
  { k: 'final', label: 'Final video', on: /final render|named copy/i, done: /^=== DONE/ },
];

/* A 3D video draws its own steps, each with its own icon: the director, the preview stills, Claude checking
   the shots (round N/3), the final render (K/N scenes) and the assembly. */
const notIn3D = re => ({ test: l => !/\b3D:/.test(l) && re.test(l) });
export const STAGES_3D = [
  { k: 'script', ic: 'script', label: 'Script', seq: true, on: STAGES[0].on, done: STAGES[0].done },
  { k: 'voice', ic: 'voice', label: 'Voice', seq: true, on: STAGES[1].on, done: STAGES[1].done },
  { k: 'footage', ic: 'film', label: 'Real footage', on: STAGES[2].on, done: STAGES[2].done },
  { k: 'graphics', ic: 'chart', label: 'Graphics & maps', on: /docgfx|Graphics \(|motion: |designing .*graphics|maps:|headlines:/i,
    done: /docgfx: \d+ graphics|motion: \d+ scenes|=== 3D scenes/ },
  { k: 'director', ic: 'clapper', label: '3D director', seq: true, on: /\b3D: (moments|director)/, done: /\b3D: director — (\d+ scenes|cached)/ },
  { k: 'previews', ic: 'camera', label: '3D previews', seq: true, on: /\b3D: previews/, done: /\b3D: final render/ },
  { k: 'review', ic: 'eye', label: 'Claude checks the shots', seq: true, on: /\b3D: review/,
    done: /\b3D: final render|\b3D: review .*(signs off|cached)/, fracRe: /\b3D: review (\d+)\/(\d+)/ },
  { k: 'r3d', ic: 'cube', label: '3D final render', seq: true, on: /\b3D: final render/,
    done: /\b3D: assembly|\b3D: \d+ clips on the timeline|\b3D: skipped/, fracRe: /\b3D: final render (\d+)\/(\d+)/ },
  { k: 'render', ic: 'layers', label: 'Assembly', seq: true, on: /\b3D: assembly|^\s*(story )?plan: |rendering \d+ segments|segments \d+\/\d+/i,
    done: /segments (\d+)\/\1\b/, fracRe: /segments (\d+)\/(\d+)/ },
  { k: 'sound', ic: 'wave', label: 'Sound & captions', seq: true, on: STAGES[7].on, done: STAGES[7].done },
  { k: 'presenter', ic: 'camera', label: 'Presenter', seq: true, on: PRESENTER_ON, done: PRESENTER_DONE },
  { k: 'final', ic: 'play', label: 'Final video', seq: true, on: notIn3D(/final render|named copy|^\s*published:/i), done: /^=== DONE/ },
];
export const LOOP3D = ['previews', 'review'];     // they take turns round by round, so both stay lit until the final render

/* A render from the timeline editor (timeline.py render) re-renders only the changed shots and mixes again: its log
   opens with "=== Timeline edit: <title> ===" and "timeline: N slots, K to render, the rest from the cache", then
   "=== Edited timeline: segments ===" and "=== Edited timeline: joining and the final mix ===". Its steps follow
   each other, like the 3D ones. */
export const STAGES_TL = [
  { k: 'prep', label: 'Your edits', seq: true, on: /^=+\s*Timeline edit:|^\s*timeline: \d+ slots/, done: /^=+\s*Edited timeline: segments/ },
  { k: 'render', label: 'Changed shots', seq: true, on: /^=+\s*Edited timeline: segments|rendering \d+ segments|segments \d+\/\d+/i,
    done: /segments (\d+)\/\1\b|^=+\s*Edited timeline: joining/, fracRe: /segments (\d+)\/(\d+)/ },
  { k: 'final', label: 'Join & final mix', seq: true, on: /^=+\s*Edited timeline: joining|final render|named copy/i, done: /^=== DONE/ },
];
const TL_MARK = /^=+\s*(Timeline edit:|Edited timeline:)|^\s*timeline: \d+ slots, \d+ to render/;

/* A short (shorts.py, the Short-form studio): "=== Shorts: brief / voice / keyframes / presenter / action shots /
   edit / exports / publish ===", then "=== DONE -> …". Its steps follow each other like the 3D ones; inside a step
   a "K/N" (or "K of N") line fills that step's small bar. The job's `shorts` flag switches this list on. */
const SH = name => new RegExp(`^=+\\s*Shorts: ${name}\\b`);
const SH_FRAC = /\b(\d+)\s*(?:\/|of)\s*(\d+)\b/;
export const STAGES_SHORTS = [
  { k: 'brief', ic: 'script', label: 'Brief', seq: true, on: SH('brief'), done: SH('voice') },
  { k: 'voice', ic: 'voice', label: 'Voice', seq: true, on: SH('voice'), done: SH('keyframes') },
  { k: 'keyframes', ic: 'camera', label: 'Keyframes', seq: true, on: SH('keyframes'), done: SH('presenter'), secFrac: true },
  { k: 'presenter', ic: 'eye', label: 'Presenter', seq: true, on: SH('presenter'), done: SH('action shots'), secFrac: true },
  { k: 'action', ic: 'film', label: 'Action shots', seq: true, on: SH('action shots'), done: SH('edit'), secFrac: true },
  { k: 'cut', ic: 'layers', label: 'Edit', seq: true, on: /^=+\s*Shorts: (edit|exports|publish)\b/, done: /^=== DONE/ },
  { k: 'done', ic: 'play', label: 'Done', seq: true, on: /^=== DONE/, done: /^=== DONE/ },
];
/** a short, told from its own log lines (for a row that carries no flag) */
export function isShortsLog(lines) {
  return Array.isArray(lines) ? lines.some(l => /^=+\s*Shorts: /.test(String(l ?? ''))) : /^=+\s*Shorts: /.test(String(lines ?? ''));
}
/** a timeline-editor render, told from its own log lines (the server's rows carry no ✂ title for it) */
export function isTimelineLog(lines) {
  return Array.isArray(lines) ? lines.some(l => TL_MARK.test(String(l ?? ''))) : TL_MARK.test(String(lines ?? ''));
}

/** the classic 3D line icons → core.js icon names */
export const IC3_ICON = { script: 'type', voice: 'mic', film: 'film', chart: 'chart', clapper: 'clapper', camera: 'camera',
  eye: 'eye', cube: 'cube', layers: 'layers', wave: 'wave', play: 'play' };

/**
 * drawStages(lines, done, error, threed) as data — the classic state rules, unchanged:
 * → [{k, label, ic, cls:'wait'|'active'|'done'|'skip'|'error', note, fr, frK, frN, mini, first, last, fin}]
 * `mini` = the classic condition for the small bar (fraction known and, 2D: not done / 3D: active).
 * timeline = a timeline-editor render (Studio): its own short list, with the 3D rule for steps that follow each other.
 * shorts = a short (Short-form studio): STAGES_SHORTS, steps that follow each other.
 * The Presenter stage of a long video is drawn only when its log has an "=== Avatar" step — or from the start when
 * the job plans one (opts.presenter: a channel with an AI presenter, 10-16 Robin: "the avatar video shows the same
 * pipeline as a normal one"). opts.doneKeys: stages the server saw finished in the WHOLE log — /api/status sends the
 * last 500 lines, so a page opened mid-render never saw "script: N words" and said "0 of 9 stages done".
 */
export function computeStages(lines, done, error, threed, timeline = false, shorts = false, opts = {}) {
  lines = Array.isArray(lines) ? lines.map(l => String(l ?? '')) : [];
  const sh = !!shorts;
  const tl = !sh && !!timeline && !threed;
  if (!sh && !tl && !threed) {
    // run again in the same app, a video keeps the earlier run's lines above its own: count from this run's
    // "=== Title: …" on (app.py _est_stages cuts the same)
    let t = -1;
    lines.forEach((l, i) => { if (/^=+\s*Title: /.test(l)) t = i; });
    if (t > 0) lines = lines.slice(t);
  }
  let list = sh ? STAGES_SHORTS : tl ? STAGES_TL : threed ? STAGES_3D : STAGES;
  if (!sh && !tl && !hasPresenter(lines) && !(opts && opts.presenter)) list = list.filter(x => x.k !== 'presenter');
  const doneKeys = new Set(!sh && !tl && !threed && opts && Array.isArray(opts.doneKeys) ? opts.doneKeys : []);
  const seqRule = threed || tl || sh;
  const st = list.map(x => ({ ...x, first: -1, last: -1, fin: -1, note: '', fr: null, frK: null, frN: null }));
  let sec = null;                                       // a short: the step whose "=== Shorts: …" header came last
  lines.forEach((l, i) => {
    // a timing summary ("⏱ stage 2/3 Voiceover + … YouTube footage: 83:11") names finished stages: read as activity
    // it lit Voice again and the percent fell from 33 to 12 (Mac mini 10-16); the step watch (⏳, 10-21) names a step
    // that runs long; app.py _est_stages skips both too
    if (/^\s*[⏱⏳]/.test(l)) return;
    const txt = l.replace(/^=+\s*|\s*=+\s*(\[[\d:]+\])?\s*$/g, '').trim();
    if (sh) {
      const hit = /^===/.test(l) ? st.find(x => x.on.test(l)) : null;
      if (hit) sec = hit;
      else if (sec && sec.secFrac) {
        const m = l.match(SH_FRAC);
        if (m && +m[2] > 0 && +m[2] <= 200 && +m[1] <= +m[2]) { sec.fr = (+m[1]) / (+m[2]); sec.frK = +m[1]; sec.frN = +m[2]; }
      }
    }
    st.forEach(x => {
      // a finished 3D step keeps the line that finished it, not a later warning that happens to match
      if (x.on.test(l)) { if (x.first < 0) x.first = i; x.last = i; if (!/^===/.test(l) && !(seqRule && x.fin >= 0)) x.note = txt; }
      if (x.done.test(l)) { x.fin = i; if (!/^===/.test(l) && (!x.seq || !st.some(y => y !== x && y.on.test(l)))) x.note = txt; }
      if (x.fracRe) { const m = l.match(x.fracRe); if (m) { x.fr = (+m[1]) / Math.max(1, +m[2]); x.frK = +m[1]; x.frN = +m[2]; } }
    });
    const m = l.match(/segments (\d+)\/(\d+)/);
    if (m && !seqRule) { const r = st.find(x => x.k === 'render'); r.fr = (+m[1]) / Math.max(1, +m[2]); r.frK = +m[1]; r.frN = +m[2]; }
    // the footage stage in steps: "YouTube: searched 40/176", "YouTube: watched 86/145", "YouTube: cut 12/120",
    // "footage judge: 3/9" (youtube.Progress) — one bar for the whole stage, never backwards
    const fm = !seqRule && l.match(FOOT_RX);
    if (fm) {
      const f = st.find(x => x.k === 'footage');
      const [a, b] = FOOT_PHASE[fm[1] || 'judge'];
      const k = +fm[2], N = Math.max(1, +fm[3]);
      const fr = a + (b - a) * Math.min(1, k / N);
      if (f && (f.fr == null || fr >= f.fr)) { f.fr = fr; f.frK = k; f.frN = +fm[3]; f.phase = fm[1] || 'judged'; }
    } else if (!seqRule) {
      const mk = FOOT_MARKS.find(([re]) => re.test(l));
      const f = mk && st.find(x => x.k === 'footage');
      if (f && (f.fr == null || mk[1] > f.fr)) f.fr = mk[1];
    }
    // the script in steps: "Claude: outline …", "outline: 2300 words", "script: part 3/6 — 1200 words"
    const sm = !seqRule && l.match(SCRIPT_RX);
    if (sm) {
      const sc = st.find(x => x.k === 'script');
      const fr = sm[1] ? 0.25 + 0.7 * Math.min(1, +sm[1] / Math.max(1, +sm[2])) : /^\s*outline:/.test(l) ? 0.25 : 0.05;
      if (sc && (sc.fr == null || fr >= sc.fr)) { sc.fr = fr; if (sm[1]) { sc.frK = +sm[1]; sc.frN = +sm[2]; sc.phase = 'parts'; } }
    }
  });
  const n = lines.length, lastStart = Math.max(...st.map(x => x.first));
  // 3D: the sequential steps take turns (previews and review alternate round by round) — the one that spoke
  // last is working, every earlier one is done
  const cur = seqRule ? st.filter(x => x.seq && x.first >= 0).reduce((a, x) => (!a || x.last > a.last ? x : a), null) : null;
  return st.map((x, idx) => {
    let cls = 'wait';
    if (seqRule && x.seq) {
      if (done) cls = x.first >= 0 || x.fin >= 0 ? 'done' : 'skip';
      else if (x === cur || (x.first >= 0 && LOOP3D.includes(x.k) && LOOP3D.includes(cur && cur.k))) cls = 'active';
      else if (x.first >= 0) cls = 'done';
    } else {
      const later = st.slice(idx + 1).some(y => y.first >= 0 && y.k !== 'edit' && y.k !== 'scenes' && y.k !== 'footage')
        && ['script', 'render', 'sound'].includes(x.k);
      if (x.fin >= 0 || done || later) cls = x.first >= 0 || x.fin >= 0 ? 'done' : (done ? 'skip' : 'wait');
      else if (x.first >= 0) cls = (n - 1 - x.last) < 40 || x.last === lastStart ? 'active' : 'done';
      // the footage bar says it is partway ("YouTube: watched 86/145") and nothing after it has started: still working,
      // however many lines the maps and graphics drawn beside it have logged since
      if (cls === 'done' && x.k === 'footage' && x.fin < 0 && !done && x.fr != null && x.fr < 1
          && !st.some(y => (y.k === 'render' || y.k === 'sound' || y.k === 'final') && y.first >= 0)) cls = 'active';
    }
    if (cls === 'wait' && doneKeys.has(x.k)) cls = 'done';      // finished before the last 500 lines
    if (error && cls === 'active') cls = !seqRule || x === cur ? 'error' : 'done';
    const note = cls === 'wait' ? '' : (x.note || '').replace(/^3D:\s*/, '').slice(0, 120);
    const mini = x.fr != null && (seqRule ? cls === 'active' : cls !== 'done');
    return { k: x.k, label: x.label, ic: x.ic || null, cls, note, fr: x.fr, frK: x.frK, frN: x.frN, mini,
      phase: x.phase || null, first: x.first, last: x.last, fin: x.fin, isCur: x === cur };
  });
}

/**
 * Presentation on top of the classic rules (Studio): a failed job is `done` too, so the classic page drew every
 * stage it had reached as a green tick. Here the stage that was working when it stopped is marked as the one that
 * failed, and the ones it never reached say so. Nothing changes while the job runs or after it succeeds.
 */
export function markFailure(stages, error) {
  if (!error || stages.some(s => s.cls === 'error')) return stages;
  let at = null;
  for (const s of stages) if (s.first >= 0 && (!at || s.last > at.last)) at = s;
  return stages.map(s => {
    if (s === at) return { ...s, cls: 'error' };
    if (s.first < 0 && s.fin < 0 && (s.cls === 'skip' || s.cls === 'wait')) return { ...s, cls: 'unreached' };
    return s;
  });
}

/**
 * Studio: /api/status carries only the last 500 log lines, so the lines that showed an early stage working fall out
 * of a long render and the classic rules then read that stage as 'wait' — or 'skip' once the video is done. `mem`
 * (a Map the caller keeps per render) remembers what each stage was seen doing; a stage seen working or done never
 * goes back: done stays done, one seen working is done once the render ended or a later stage has started (else it
 * is still the one working). Stages never seen keep the classic rule. Updates `mem`; returns new stage objects.
 */
export function stickStages(mem, stages, { ended = false } = {}) {
  if (!mem) return stages;
  const seen = c => c === 'active' || c === 'done' || c === 'error';
  const lost = c => c === 'wait' || c === 'skip' || c === 'unreached';
  const out = stages.map((s, i) => {
    const was = mem.get(s.k);
    if (!was || !lost(s.cls)) return s;
    const later = stages.slice(i + 1).some(y => seen(y.cls) || seen((mem.get(y.k) || {}).cls));
    const cls = was.cls === 'done' || ended || later ? 'done' : 'active';
    return { ...s, cls, note: s.note || was.note || '', mini: cls === 'active' && s.mini };
  });
  for (const s of out) if (seen(s.cls)) mem.set(s.k, { cls: s.cls === 'error' ? 'active' : s.cls, note: s.note || (mem.get(s.k) || {}).note || '' });
  return out;
}

/** a run started outside the app that the server gave up on: its log has not moved for 3 hours (or was deleted).
    The server lists it as failed; the Studio files it away as stopped instead of alarming at the top. */
export function isStoppedOutside(j) {
  return !!(j && j.external && j.state === 'error' && /^stopped\b.*\blog has not moved/i.test(String(j.error || '')));
}

/** the stage that is working now (the one that spoke last), or null */
export function currentStage(stages) {
  let best = null;
  for (const s of stages) if ((s.cls === 'active' || s.cls === 'error') && (!best || s.last > best.last)) best = s;
  return best;
}

/** the look "Let AI create the style for you" made for this video: {name, line} or null (classic: last match) */
export function lookOf(lines) {
  let m = null;
  for (const l of lines || []) { const x = /look: ✨ (.+?) — (.*)/.exec(String(l)); if (x) m = x; }
  return m ? { name: m[1], line: m[2].slice(0, 160) } : null;
}

/** in a 3D video's log every 3D step carries its stage's icon (classic IC3_LINE) → core icon name or null */
const IC3_LINE = [[/\b3D: (moments|director)/, 'clapper'], [/\b3D: previews/, 'camera'], [/\b3D: review/, 'eye'],
  [/\b3D: final render/, 'cube'], [/\b3D: (assembly|\d+ clips)/, 'layers'], [/\b3D:|=== 3D scenes/, 'cube']];
export function lineKind(l, threed) {
  l = String(l ?? '');
  const err = /^(ERROR|Traceback)/.test(l);
  const head = !err && /^===/.test(l);
  const hit = threed && !err ? IC3_LINE.find(([re]) => re.test(l)) : null;
  return { err, head, icon: hit ? IC3_ICON[hit[1]] || hit[1] : null };
}

/** a short stage name for a single log line (the queue rows only carry the last line) */
export function stageOfLine(line, threed = false) {
  const l = String(line || '');
  if (!l.trim()) return '';
  if (/^=== DONE/.test(l)) return 'Done';
  if (/^(ERROR|Traceback)/.test(l)) return 'Error';
  // a step header names itself: "=== 4/4  Assemble the video (ffmpeg) === [41:10]"
  const head = /^===\s*(?:\d+\/\d+\s+)?(.+?)\s*===/.exec(l);
  if (head) {
    const t = head[1].trim().replace(/^Shorts:\s*/, '');
    return t.charAt(0).toUpperCase() + t.slice(1);
  }
  const list = threed ? STAGES_3D : STAGES;
  // later stages first: a line naming the final render also mentions earlier words now and then
  for (let i = list.length - 1; i >= 0; i--) if (list[i].on.test(l)) return list[i].label;
  for (let i = list.length - 1; i >= 0; i--) if (list[i].done.test(l)) return list[i].label;
  return '';
}

/** a human sentence for what the job is doing right now */
export function directorLine(stage, { state = 'running', error = null, timeline = false, threed = false, shorts = false } = {}) {
  if (state === 'queued') return 'Waiting for the video in front of it to finish.';
  if (error) return 'It stopped. The log below says why.';
  if (state === 'done') return shorts ? 'Done. Your short is ready.' : 'Done. Your video is ready.';
  if (!stage) return timeline ? 'Getting the edited timeline ready to render…' : 'Getting started…';
  const f = stage.frK != null && stage.frN ? { k: stage.frK, n: stage.frN } : null;
  if (shorts) {
    switch (stage.k) {
      case 'brief': return 'Reading the script and the brief.';
      case 'voice': return 'Recording the voice.';
      case 'keyframes': return f ? `Drawing the keyframes — ${f.k} of ${f.n}.` : 'Drawing the keyframes: your character with your product.';
      case 'presenter': return f ? `The presenter is speaking the lines — shot ${f.k} of ${f.n}.` : 'The presenter is speaking the lines.';
      case 'action': return f ? `Animating the action shots — ${f.k} of ${f.n}.` : 'Animating the action and product shots.';
      case 'cut': return 'Cutting the short: captions, music, the ad cut and the teaser.';
      case 'done': return 'Done. Your short is ready.';
      default: break;
    }
  }
  switch (stage.k) {
    case 'presenter': return 'The presenter is being drawn into the video.';
    case 'prep': return 'Reading your edits — only the shots you changed are rendered again.';
    case 'script': return f && stage.phase === 'parts' ? `Claude is writing the script — part ${f.k} of ${f.n}.`
      : 'Claude is writing the script in your channel’s voice.';
    case 'voice': return 'Recording the narration.';
    case 'footage':
      if (f && stage.phase === 'searched') return `Searching YouTube for real footage — ${f.k} of ${f.n} searches done.`;
      if (f && stage.phase === 'watched') return `Watching real footage — ${f.k} of ${f.n} videos watched.`;
      if (f && stage.phase === 'watched more') return `Watching more footage for the thin stretches — ${f.k} of ${f.n}.`;
      if (f && stage.phase === 'cut') return `Cutting the shots that fit each line — ${f.k} of ${f.n} cut.`;
      if (f && stage.phase === 'judged') return `Checking every shot against its words — sheet ${f.k} of ${f.n}.`;
      return 'Watching real footage and logging the shots that fit each line.';
    case 'edit': return 'The director is planning every shot against the narration.';
    case 'scenes': return 'Making the maps, newspaper pages, photos and collage scenes.';
    case 'graphics': return threed ? 'Designing the graphics and the maps.' : 'Designing the graphics.';
    case 'director': return 'The 3D director is staging every scene.';
    case 'previews': return 'Rendering preview stills of the 3D shots.';
    case 'review': return f ? `Claude checks the shots — round ${f.k} of ${f.n}.` : 'Claude checks the shots.';
    case 'r3d': return f ? `Rendering the 3D scenes — ${f.k} of ${f.n}.` : 'Rendering the 3D scenes.';
    case 'render':
      if (timeline) return f ? `Re-rendering your edited timeline — segment ${f.k} of ${f.n}.` : 'Re-rendering your edited timeline.';
      if (threed) return f ? `Assembling the video — segment ${f.k} of ${f.n}.` : 'Assembling the video.';
      return f ? `Rendering the timeline — segment ${f.k} of ${f.n}.` : 'Building the timeline and rendering it.';
    case 'sound': return 'Laying in the sound design, captions and labels.';
    case 'final': return timeline ? 'Joining the segments and the final mix.' : 'The final render and mix — almost there.';
    default: return stage.label ? `${stage.label}…` : 'Working…';
  }
}

const FOOT_RX = /^\s*(?:YouTube: (searched|watched more|watched|cut)|footage judge:) (\d+)\/(\d+)/;
const SCRIPT_RX = /^\s*(?:Claude: outline|outline: \d+ words|script: part (\d+)\/(\d+))/;
/* the footage stage's share of itself by step (FOOT_RX's capture 1 is the step; the judge has none) */
const FOOT_PHASE = { searched: [0, 0.15], watched: [0.15, 0.5], 'watched more': [0.5, 0.55], cut: [0.55, 0.85],
  judge: [0.85, 1] };
/* the same steps told by lines an engine without youtube.Progress prints too (a render started before the update):
   the watching starts, the spare videos for the stretches that found little, the cutting */
const FOOT_MARKS = [[/^\s*YouTube: \d+ searches — .* is watching \d+ videos/, 0.15],
  [/stretch\(es\) found little — watching \d+ more video/, 0.5], [/^\s*cutting \d+ shot\(s\)/, 0.55]];
/* Where a normal (2D) render is, as a share of its whole time — measured on Frontier 6 renders of ~30-minute videos:
   the script ~12 %, the voice ~3 %, the footage (searching, watching, cutting, judging) ~40 %, the assembly
   (segments) ~30 %, then sound, the presenter and the final mix. The edit plan, maps and graphics are drawn WHILE the
   footage is cut, so they add nothing until the footage is done (the old count put a run at 67 % in its 20th minute). */
const WEIGHTS = { script: [0, 0.12], voice: [0.12, 0.15], footage: [0.15, 0.55], edit: [0.55, 0.57],
  scenes: [0.57, 0.6], graphics: [0.57, 0.6], render: [0.6, 0.9], sound: [0.9, 0.94], presenter: [0.94, 0.96],
  final: [0.96, 0.99] };
const PARALLEL = new Set(['edit', 'scenes', 'graphics']);
/* a working step with no bar yet counts this share of itself; the footage and the render get their own bar a moment
   later, so they start near 0 (a bigger guess would hold the number still until the bar caught up) */
const START = { script: 0.05, footage: 0.02, render: 0.02 };

/** A realistic 0..0.99 for a normal render from its stages (computeStages), or null when the log says nothing yet.
 *  Done stages count their whole share, the working one its own bar (else START, or a fifth of its share); nothing
 *  after the step working now counts. app.py _progress_est counts the same for the list rows. */
export function estimateProgress(stages) {
  if (!Array.isArray(stages) || !stages.some(s => s.cls === 'active' || s.cls === 'done')) return null;
  const foot = stages.find(s => s.k === 'footage');
  const footDone = !foot || foot.cls === 'done' || foot.cls === 'skip';
  let p = 0;
  for (const s of stages) {
    const w = WEIGHTS[s.k];
    if (!w || (PARALLEL.has(s.k) && !footDone)) continue;
    const [a, b] = w;
    if (s.cls === 'done') p = Math.max(p, b);
    else if (s.cls === 'active' || s.cls === 'error') {
      p = Math.max(p, a + (b - a) * (s.fr != null ? Math.max(0, Math.min(1, s.fr)) : START[s.k] ?? 0.2));
      // the step working now is where the render is: a later step's early line (the music fetched ahead beside the
      // pictures) is not progress yet
      if (!PARALLEL.has(s.k)) break;
    }
  }
  return Math.min(0.99, p);
}

/** the footage bar's words: "86 of 145 videos watched" */
export function phaseText(s) {
  if (!s || !s.phase || s.frN == null) return '';
  const unit = { searched: 'searches done', watched: 'videos watched', 'watched more': 'more videos watched',
    cut: 'shots cut', judged: 'sheets judged', parts: 'parts written' }[s.phase] || '';
  return `${s.frK} of ${s.frN} ${unit}`.trim();
}

/** "≈ 40–55 min left" — only after 10 % and 3 minutes, and never above 95 % (then it is "Finishing") */
export function etaText(elapsed, p) {
  const e = +elapsed, q = +p;
  if (!isFinite(e) || !isFinite(q) || q < 0.1 || e < 180 || q > 0.95) return '';
  const rem = e * (1 - q) / q;                                  // seconds
  const lo = Math.max(0, Math.floor(rem * 0.85 / 60 / 5) * 5);
  const hi = Math.max(5, Math.ceil(rem * 1.25 / 60 / 5) * 5);
  if (hi <= 5) return '≈ under 5 min left';
  const m = v => v >= 60 ? (v % 60 ? `${Math.floor(v / 60)} h ${v % 60} min` : `${v / 60} h`) : `${v} min`;
  if (lo <= 0) return `≈ under ${m(hi)} left`;
  if (lo >= 60 || hi >= 60) return `≈ ${m(lo)} – ${m(hi)} left`;
  return `≈ ${lo}–${hi} min left`;
}

/** timeline-editor renders are queued as "✂ <title>"; farm-driver runs carry "  [cloud]" */
export function titleInfo(raw) {
  let t = String(raw || '');
  const timeline = /^✂\s*/.test(t);
  t = t.replace(/^✂\s*/, '');
  const cloud = /\s*\[cloud\]\s*$/i.test(t);
  t = t.replace(/\s*\[cloud\]\s*$/i, '');
  return { title: t.trim() || String(raw || ''), timeline, cloud };
}

/** a run started outside the app (CLI chain, cloud driver) that has gone quiet: 12 h+, or an hour+ without any
    progress reported. The server still lists it as running; the Studio says so instead of pulsing. */
export function isQuietRun(j) {
  return !!(j && j.external && ((j.elapsed || 0) >= 12 * 3600 || (!((j.progress || 0) > 0) && (j.elapsed || 0) >= 3600)));
}
