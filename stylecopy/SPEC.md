# STYLE COPIER — spec (contract for every builder)

Robin 2026-10-13: in the new Frontier (Studio), when picking a style the user can paste a YouTube video or channel link,
an X/Twitter link, or upload a video; Frontier analyses the style in detail, copies it 1:1 and the user then makes videos
in it. This is the productised version of how TERRA (~/frontier_mapmotion) and MERIDIAN (~/frontier_geoff) were learned:
read those studies (learned/*.md, tools/, ARCHITECTURE.md) — they are the quality bar and the recipe.

## Rules
- Copy the LOOK and the EDIT 1:1 (graphics, transitions, typography, colours, captions, pacing, camera, sound design,
  script shape). Never copy the channel's identity: no channel name, logo, watermark, mascot name, presenter face/voice,
  and never its narration text. The style card says "Copied from <link>" for the user's own reference only.
- The user must tick "I have the right to use this video as a style reference" before a job starts.
- Everything heavy runs as ONE background job (subprocess) with progress, cancel and resume; the server never blocks.
- Mac safety (shared machine, 24 GB): Chromium renders through the machine lock (`~/pharos3d/gpurun.py` when it exists,
  else Frontier's own browser gate motion._PW_START); no whole-video frame dumps beyond the analysis windows; delete
  frames/sheets the job no longer needs when it finishes; refuse to start with < 6 GB free disk (say why in the UI).
- Claude: through Frontier's own path (make_video.claude / claude_vision; agentic stages run the user's `claude -p` with
  a fixed tool allowlist and cwd = the job folder). Never print or store API keys. Gemini only as the watch fallback.
- Files you edit outside stylecopy/: backup first as `<file>.bak-stylecopy-1013`, re-read right before each Edit, keep
  edits small and additive (other sessions edit app.py, studio/, kits.py, styles.py).

## Package layout (new, `~/Desktop/Frontier/stylecopy/`)
- `job.py` — job folder + state. Jobs live in `~/.frontier/stylecopy/<id>/`:
  `job.json {id, created, source:{kind: youtube|channel|x|upload, url, file, title, channel, duration},
  depth: quick|standard|deep, name, state: queued|running|done|error|stopped, step, progress 0..1, line,
  lines[-40:], error, style (slug when done), cost:{usd, minutes}, steps:{<step>: {state, started, ended}}}`
  written atomically. `ref/` (ref.mp4, info.json, audio.wav), `frames/` (f2/, f5/ windows), `sheets/`, `measure.json`,
  `learned/` (segments/, specialists/, STYLE_BIBLE.md, DEVICE_LIBRARY.md, STYLE_SPEC.json), `build/`, `sample/`, `log.txt`.
  Steps (resumable: a finished step is skipped on resume): ingest → measure → analyse → synthesise → build → verify →
  sample → publish.
- `ingest.py` — `ingest(job)`: YouTube video (youtube.ytdlp() flags: cookies/proxy/js runtime), YouTube channel (list its
  uploads with yt-dlp flat playlist / channels.read_channel; pick the primary = the best recent long-form outlier by views
  ÷ channel median, plus one secondary for cross-checking rules), X/Twitter (yt-dlp handles x.com/twitter.com), upload
  (already on disk). Output ref/ref.mp4 (≤1080p, ≤ 2 h; trims analysis windows for long videos), info.json, audio.wav.
  If YouTube refuses the download: Gemini watches the link (reflearn._gemini_watch) and the job continues in
  "remote" mode with thumbnails + the watch log (lower fidelity — say so in the UI).
- `measure.py` — tooling only (no LLM): cuts (ffmpeg scene + a novelty pass for dark/graphic videos), frames f2 (2 fps,
  640 px) over the analysis windows and f5 (5 fps, 960 px) around detected transitions, timestamped contact sheets, words
  (faster-whisper if importable, else YouTube auto-subs, else Gemini), loudness/onsets/music-vs-voice levels (numpy),
  wpm, cuts/min, events per 10 s (frame-difference spikes), text-zone heatmap, palette (k-means), shot-scale mix.
  CLI tools for the agents (all take the JOB DIR): `python -m stylecopy.tools sheet JOB START END STEP OUT [--src f2|f5]`,
  `still JOB T OUT [--crop x,y,w,h] [--scale s]`, `clip JOB START END OUT` (short mp4 for motion study), `measure JOB`.
- `brain.py` — the analysis + synthesis by Claude, depth presets:
  - quick (~15-25 min): 1-2 vision spec calls over the sheets (generalise reflearn.learn_spec) → STYLE_SPEC.json.
  - standard (~45-90 min): 3-5 segment analysts in parallel (briefs/SEGMENT.md, sections A-E: shot table, every overlay
    with hex/px/entry frames, device catalogue, craft numbers, hard parts) → synth → STYLE_BIBLE + DEVICE_LIBRARY +
    STYLE_SPEC.json.
  - deep 1:1 (~2-4 h): 6-10 analysts + specialists (camera/transitions, typography+captions, colour+grade, graphics+icons,
    sound+pacing, script shape) + synth + critic (spot-checks the frames) + patch.
  Agentic stages = `claude -p` sessions (stream-json, tool allowlist: Read, Write, Edit, Bash limited to
  `python -m stylecopy.tools ...` and ffprobe), bounded concurrency (≤ 3 at once), per-stage time budget, retry once,
  progress lines into job.json. briefs/*.md are generalised from ~/frontier_geoff/learned/BRIEF_SEGMENT.md and the TERRA
  study prompts (segment/specialist/synth/critic).
- `STYLE_SPEC.json` (the machine contract between brain and build): {name, one_line, shape: footage_kit | map_world |
  illustration | presenter, palette{...hex}, fonts[{role, look, bundled_face}], captions{mode, position, size, colours,
  per-word}, grade{...}, frame{...}, transitions[{name, when, dur, ease}], camera{...}, graphics[{type, look, motion,
  timing, when_used, priority A|B|C}], text_treatments[...], footage{share, sources, treatment}, maps{use, engine:
  terra|meridian|maps, palette}, pacing{wpm, cuts_per_min, events_per_10s, hook_s, longest_hold_s}, sound{music_moods,
  sfx_kit[{name, when}], mix{voice_lufs, bed_lu_under}}, voice{character, gender, pace}, script{structure, hook_shape,
  sentence_rules, chapter_shape, ending}, avoid[...], fidelity_notes[...]}.
- `build.py` — from the study to a usable Frontier style:
  1. style JSON `styles/<slug>.json` from styles/_TEMPLATE.json + horizon/terra/meridian/documentary patterns, every
     STYLE_SPEC field mapped onto real Frontier look keys (captions modes, frames.py treatments, cinema, footage_grade,
     maps skin, pacing, sound moods, voice by character from the voice library, prompts.outline/script carrying the
     script shape), plus `"copied": {source, url, created, depth, job}`.
  2. graphics: shape footage_kit/illustration → a kit written by a Claude Code agent to the kits.py contract
     (README-STYLES.md, kits.PAGE renderFrame(t), reflearn CONTRACT) with one scene type per A/B device, stored in
     `learned/copies/<slug>/kit/{kit.js, kit.json}` and registered at load time (small hook in kits.py/styles.py: scan
     learned/copies/*/kit and kits.register_gen_kit each). shape map_world → a preset for the TERRA or MERIDIAN engine
     (palette/LOOK params fitted to the reference frames + which devices to favour) — no new engine.
  3. verify loop (≤ 3 rounds): render every scene type (kits.py check/preview pattern) and 3-4 representative frames; build
     side-by-side sheets reference vs ours (`build/compare_*.jpg`); a vision critic scores 0-10 per device and lists
     fixes; the agent applies them; stop at ≥ 8 or 3 rounds (record the scores in job.json).
  4. sample: a 20-30 s English script in the reference's niche and script shape (fact-checked via Frontier's factcheck),
     voice through the configured provider, rendered through Frontier itself (run_custom, style=<slug>) → `samples/<slug>.mp4`
     + a card still `assets/styles/<slug>.jpg` taken from OUR render. Mark the style `draft` if the sample fails.
- `run.py` — `python -m stylecopy.run <job-id>` runs/resumes the steps, handles SIGTERM (stop: kill child process groups,
  state=stopped), writes job.json; `python -m stylecopy.run --new <url|file> --depth quick|standard|deep [--name N]` for CLI.
- `stylecopy_api.py` (Flask blueprint, registered in app.py inside a try block like channels_api):
  POST /api/stylecopy (JSON {url, depth, name, consent} or multipart file+fields; same-origin check like studio_api
  `_same_origin`; stream uploads to disk with a 4 GB cap; validate url kinds), GET /api/stylecopy (list), GET
  /api/stylecopy/<id>, POST /api/stylecopy/<id>/stop, POST /api/stylecopy/<id>/resume, DELETE /api/stylecopy/<id> (job
  folder; never the published style), GET /api/stylecopy/<id>/file/<name> (sheets, compare images, sample — whitelisted).
- Studio UI (studio/js/pages/styles.js + a new studio/js/pages/stylecopy.js module + css/stylecopy.css): a primary
  "Copy a style" button in the Styles header and a first tile in the wall (also in the composer's style picker); modal
  modelled on composer/thumbref.js (segmented tabs: Link | Upload; link field accepting YouTube video/channel and X links
  with live kind detection; drag-and-drop upload with an XHR progress bar; depth choice Quick / Standard / Deep 1:1 with
  honest time estimates; optional name; the consent checkbox). Running jobs show as tiles with a progress bar, the current
  step line, stop/resume; a job page/sheet shows the steps, sheets and compare images as they appear. Finished styles
  appear under a new "Your styles" category with their sample; the detail sheet shows "Copied from" + fidelity score +
  "Refine with Claude Code" (window.frontierDesktop?.prefillInstructions(...) in the desktop app, else the copy-message
  modal). Follow CLAUDE.md UI conventions (tokens, components, copy in plain English).
