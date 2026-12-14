# Copy a style — the Style Copier

Paste a YouTube video, a YouTube channel or an X post (or upload a video file) and Frontier studies how that video
looks and is edited, builds a Frontier style that copies it, renders a short sample in it and puts it under
**Your styles**. From then on you make videos in that look like in any other style.

## What's new

**NEW: Copy a style** (Styles → *Copy a style*). Paste a YouTube video, a channel, an X post — or upload a video — and
Frontier copies its look and edit: the graphics, transitions, typography, colours, captions, pacing, camera moves,
sound design and the shape of the script. It measures the video (every cut, the words a minute, the loudness, the
palette), Claude studies it, builds the style with its own animated graphics, checks our frames against the reference
and renders a 25-second sample. Quick takes 30–40 minutes, Standard about an hour, Deep 1:1 two to three hours. The
Claude part runs on your Claude Code plan — a Quick copy used about $4 of it at API prices (most of it Claude Code
writing the graphics), a map style about $0.30 — plus a few cents of voice and footage for the sample. It copies the
look, never the channel: no name, logo, presenter, voice, words or sponsor reads.

---

## How to use it

1. **Studio → Styles → Copy a style** (the button top right, or the first tile on the wall, or the same tile in the
   style picker when you start a video).
2. **Link** tab: paste a YouTube video, a YouTube channel (`/@name`, `/channel/…`) or an X/Twitter post with a video.
   The box says what it recognised ("YouTube video", "YouTube channel", "X post"). **Upload** tab: drop a video file
   (mp4, mov, m4v, webm, mkv, avi; up to 4 GB) — the most faithful copy, because nothing depends on YouTube.
3. Pick how closely to study it: **Quick**, **Standard** (recommended) or **Deep 1:1** (times and costs below).
4. Optionally name it (Frontier names it otherwise), tick **"I have the right to use this video as a style
   reference"** and press **Start copying**. The copy cannot start without the tick.

The copy runs in the background as its own process: you can close the window, keep working, even restart Frontier.
Its tile on the Styles wall shows the step, a progress bar and "about N min left"; **Details** opens the job sheet with
the steps, the contact sheets and side-by-side checks as they appear, and the live log ("What it is doing").

When it is done the style is under **Your styles** with its sample video. Its sheet shows **Copied from** (the link —
for your own reference only), the **fidelity** score, the study depth, **Refine with Claude Code** and **See the study**.

### What each source does

| You paste | What Frontier does |
|---|---|
| A YouTube video | Downloads it (≤ 1080p, the first 2 hours at most) with Frontier's yt-dlp settings (cookies, proxy, JS runtime from `.env`). |
| A YouTube channel | Lists its last 30 long-form uploads (≥ 3 min, no Shorts or lives), copies the best outlier (views ÷ the channel's median) and keeps the next best as a cross-check. The pick is saved, so a Resume never switches video. |
| An X / Twitter post | Downloads the post's video with yt-dlp. |
| An uploaded file | Uses it as it is (re-encoded to h264 ≤ 1080p). |

**When YouTube refuses this computer** ("Sign in to confirm you're not a bot", or "Video unavailable" for a public
video): Frontier does not stop. A Gemini model watches the video online, window by window (Quick: the first 3 min +
two 1-min windows; Standard: the whole video up to 12 min, else 3 min + four 90-s windows; Deep: the whole video up to
20 min, else 3 min + eight 90-s windows), with YouTube's own thumbnail frames as pictures. This needs `GEMINI_API_KEY`
or `OPENLUX_API_KEY`. It is a looser copy — Claude never sees the frames — so the study runs as Quick whatever you
picked, and the style says so ("A looser copy … Upload the video file and copy it again for a closer one"). Standard
and Deep refuse to go on when less than 60 % of the planned minutes could be watched; the message then leads with the
fix (upload the file / Resume in a few minutes / add a Gemini key in Models & Keys).

---

## Depths, real times and costs

Every copy runs the same eight steps: **get the video → measure → Claude studies it → style bible → build → compare
with the reference → sample video → add to Your styles**. The depth changes how much Claude studies (and how hard the
build and the checks work); the sample render takes 10–20 minutes whatever the depth.

| Depth | What Claude does | Time (measured 2026-10-13) | Claude, at API prices* |
|---|---|---|---|
| **Quick** | two vision passes over contact sheets (a first look, then close-ups of every device) | **39 min** for a 10:26 YouTube video (download 3½, measure 2, study 1½, bible 2, build 11, compare 10 in 2 rounds, sample 10). 30 min for an uploaded map video (TERRA preset, sample 21 min). 27 min when YouTube refused and Gemini watched it. | **$3.90** for a footage style (kit agent $2.85, one fix round $0.73, study $0.28, sample $0.14); **≈ $0.30** for a map style (no kit agent) |
| **Standard** (recommended) | 3–5 Claude Code analysts study the video part by part (every overlay, transition and caption), then a synthesis | study + bible measured at 12–18 min; the whole copy ≈ 45–75 min (not yet timed end to end with a download) | study ≈ $7–8 (measured); the whole copy ≈ $11–14 (estimate: + kit + 3 check rounds) |
| **Deep 1:1** | 6–10 analysts + six specialists (camera/transitions, type/captions, colour/grade, graphics/icons, sound/pacing, script shape) + a critic who checks frames + a patch pass | ≈ 1½–3 h (estimate: the study alone 50–70 min, not run whole) | ≈ $30–40 (estimate) |

\* On `CLAUDE_PROVIDER=claudecode` (the default) none of this is billed — it is your Claude Code plan's usage, shown at
API prices so you can compare. The sample adds its voice (≈ 25 s of narration, a few cents), stock/YouTube footage
watching (free on the Gemini free tier) and nothing else: no presenter, no 3D, no collage in a sample.

The tile's "about N min left" comes from these measured minutes. A Standard or Deep order whose study cannot run at
that depth (YouTube refused the download, Claude Code is not installed, the analysts did not deliver) becomes a Quick
study and says so: "ran as Quick" on the job sheet and the style.

**What you get:** `styles/<slug>.json` with the measured pace (words a minute, cuts a minute, events per 10 s), the
grade, the frame and caption treatment, the sound moods, a voice from the library picked by character, and outline and
script prompts that carry the reference's script shape; its own graphics kit (one scene type per signature device —
14 in the Quick test) or, for a map video, a fitted TERRA or MERIDIAN look; the sample; and a **fidelity** score
0–10 — Claude comparing the finished sample with the reference (5.0 in the Quick test; the per-device scores of the
graphics check are on the job sheet).

---

## The identity rule — the look, never the channel

A copied style copies **the look and the edit 1:1**: graphics and how they move, transitions, typography, colours and
grade, captions, pacing, camera, sound design and the shape of the script. It **never** copies who made it:

- no channel name, logo, watermark, channel ident or mascot name — Claude drops any device that is the channel's mark,
  and the channel's name is scrubbed from the study (`brain.drop_marks`, `identity_mark`);
- no presenter face and no presenter voice — the voice comes from Frontier's voice library, picked by character;
- never the narration — any run of 9 or more words from the reference's transcript is cut out of the study
  (`strip_narration`), and the sample is a **new** title in the same niche, never the reference's story;
- no credits for footage you did not use (a copied kit's "courtesy of …" lines need a real source in the script);
- no sponsor reads and no plugs for the channel's podcast, newsletter, Patreon or merch — they are the channel's
  business, not its style (`build_style.no_plugs`); your own product mention, when you set one up, comes from
  `offer.py` as always.

"Copied from <link>" on the style is for your own reference only; it never appears in a video. Before a copy starts
you confirm you have the right to use the video as a style reference. A copied style is yours and is never shipped in
a Frontier release (its files are added to `.shipignore`).

## Stop, Resume, Delete

- **Stop** (on the tile or in the job sheet) stops the copy within a second or two — a step in the middle of a long
  call shows **Stopping…** until it lets go. Everything already finished is kept.
- **Resume** carries on where it stopped: finished steps are skipped (a downloaded video is not downloaded again, a
  channel's pick is reused, a remote watch only watches the windows still missing, the build's check rounds continue
  from the last scored round). Resume also retries a step that failed.
- A copy whose process died (a crash, a reboot) shows as stopped, ready to resume.
- **Delete** removes the job folder (the study) — never the published style. A copied style leaves the library with
  `python -m stylecopy.build unpublish <slug>` (it goes to the Trash; Frontier's own styles are refused).
- One copy works at a time; up to three can be started, the others wait in line first come, first served (their
  tile says "Waiting — … in line" and which copy is running now).
- The Mac is kept awake while a copy runs (a sleeping laptop would blow every time budget).

When something fails the tile and the sheet say what happened in one plain sentence with the fix first (for example
"Only 4.2 GB free … Empty the Trash … then press Resume"). **Ask Claude Code** in the sheet writes a help message with
the job folder for Claude Code; raw tool and provider errors go only to the job's `log.txt` (keys masked).

## Files

**One job = one folder** in `~/.frontier/stylecopy/<id>/` (`FRONTIER_STYLECOPY_DIR` moves it):

| Path | What it is |
|---|---|
| `job.json` | the state the UI shows: source, depth (and `depth_asked` when it fell back), step, progress, line, steps with times, cost, verify scores, sample, error and `fix` |
| `log.txt` / `runner.log` | everything that happened, raw errors included (keys masked) |
| `ref/` | `ref.mp4` (h264 ≤ 1080p), `audio.wav`, `info.json`, `thumb.jpg`, `words.json`, `transcript.txt`, `cuts.txt`; remote mode: `remote_watch.json/.md` + YouTube's frames; channel: `pick.json` |
| `frames/` | 2 fps / 5 fps frames of the analysis windows — deleted when the job finishes |
| `sheets/` | timestamped contact sheets (overview + one frame per shot) |
| `measure.json` | cuts, shots, cuts a minute, events per 10 s, words a minute, loudness, music vs voice, text zones, palette, shot scale |
| `learned/` | the study: `STYLE_SPEC.json` (the contract build reads), `STYLE_BIBLE.md`, `DEVICE_LIBRARY.md`, `camera_motion.json`, `quick/` passes or `segments/` + `specialists/` |
| `build/` | the kit as it was built, `compare_*.jpg` (reference beside ours), verify rounds |
| `sample/` | the sample's script, the framing fixes, the render log and the pictures Claude scored it on (the render folders are deleted at the end) |

When the job finishes, the frames, the reference video and audio, and the sample's working folders are deleted (a
10-min reference left a study of 30 MB in the test, after 1.8 GB of working files were deleted). The study stays until you press **Delete the study**.

**The published style** (what Frontier uses to make videos):

- `styles/<slug>.json` — the style, with a `"copied"` block (source, link, depth, job, fidelity, created);
- `learned/copies/<slug>/kit/` — its own graphics kit (`kit.js`, `kit.json`), registered whenever styles load; a map
  style (TERRA / MERIDIAN preset) has no kit — its fitted look lives in the style file;
- `samples/<slug>.mp4` — the sample; `assets/styles/<slug>.jpg` — the card picture, taken from our render.

Moving to a new Frontier version: bring those four along (`learned/` is not part of a release).

## Command line

```bash
python -m stylecopy.run --new "<youtube / x link or video file>" --depth quick|standard|deep [--name "My copy"] [--detach]
python -m stylecopy.run <job-id>              # run or resume a job (finished steps are skipped)
python -m stylecopy.ingest detect <url>       # what kind of link it is
python -m stylecopy.ingest pick <channel-url> # which video of a channel would be copied (no download)
python -m stylecopy.tools info <job-id>       # the reference, its windows and the measured summary
python -m stylecopy.tools sheet|still|clip|words|cuts|color|diff <job-id> …   # the analysts' tools
python -m stylecopy.build unpublish <slug>    # a copied style out of the library, into the Trash
```

Never run the CLI and the app on the same job at once — each job takes one runner (a second one exits).

## Limits

- **A copy, not a clone.** Quick scored 5.0/10 on its own sample in the test (Standard and Deep exist for the closer
  copy). What the copy cannot bring along: the reference's own footage and 3D renders (your videos use real YouTube
  footage, stock, AI pictures and maps of *your* topic), its presenter, its voice and its exact fonts (the nearest
  bundled face is used).
- **The reference:** the first 2 hours at most; Claude studies the whole video up to 20 min, a longer one through the
  first 6 min + four 2-min windows. A channel copies one video (the best recent outlier) plus a cross-check.
- **YouTube** may refuse this computer; the copy then goes on as a looser, watched-online copy (above). Uploading the
  file is always the most faithful way.
- **Disk and machine:** a copy refuses to start with less than 6 GB free and pauses before a step under 2 GB; it
  downloads about 200 MB for a 10-minute 1080p video and frees it at the end. Graphics checks and the sample render
  take the machine's render lock, so they wait for another render to finish instead of running beside it.
- **Claude Code** is needed for Standard/Deep studies (without it the study falls back to Quick through the API path)
  and for writing a footage or illustration style's graphics (without it that build step stops with an error; a map
  style needs no agent). A plan limit pauses the copy for up to about 5 hours, like a video; a longer one (a weekly
  limit) stops the step — press Resume after the reset.
- **Look at the sample before you make videos in it.** A copied kit can draw something the narration does not back
  up (a number on a counter, the shape of a map); tell Refine with Claude Code which device and what is wrong.
- **Windows:** written for it (process groups, the python shim for the agents) but only tested on macOS.

## Make it closer — Refine with Claude Code

The style's sheet → **Refine with Claude Code** writes a message for the Claude panel (desktop app) or shows it to copy:
it points Claude Code at the style file, the kit and the study (`STYLE_BIBLE.md`, `DEVICE_LIBRARY.md`,
`STYLE_SPEC.json`, the `build/compare_*.jpg` pictures and the critic's notes) and keeps the identity rule. Say what
looks off — a graphic, the captions, the colours, the pacing — and reload the page afterwards. **See the study** opens
the job sheet with the contact sheets and every side-by-side check.

## For developers

- Code: `stylecopy/` (`job.py` state + locks, `run.py` runner/queue, `ingest.py`, `measure.py`, `brain.py` + `briefs/`,
  `build.py` + `build_style.py` + `build_map.py`, `sample.py`, `tools.py`), the routes in `stylecopy_api.py`, the UI
  in `studio/js/pages/stylecopy.js` + `studio/css/stylecopy.css` (wired into `styles.js`). Contract: `SPEC.md`.
- Agents (`claude -p --restricted`, cwd = the job folder): the analysts may write only under `learned/` and run only
  `python -m stylecopy.tools …` on `.`; the kit agent writes only `build/kit/` and runs only the kit check and
  `node --check`; no `.env` or secrets in their environment; at most 3 sessions at once.
- Settings (env): `FRONTIER_STYLECOPY_DIR` (job folders), `FRONTIER_STYLECOPY_MIN_GB` (6),
  `FRONTIER_STYLECOPY_MODEL` / `FRONTIER_STYLECOPY_MODEL_<STAGE>` (opus), `STYLECOPY_KIT_MODEL`, `STYLECOPY_KIT_MIN`,
  `STYLECOPY_FIX_MIN`, `STYLECOPY_ROUNDS`, `STYLECOPY_SAMPLE_S` (25), `STYLECOPY_SAMPLE_MIN` (75),
  `STYLECOPY_SAMPLE_FEATURES`, `STYLECOPY_WHISPER` (small), `FRONTIER_TRUSTED_HOSTS`. Dev stubs:
  `FRONTIER_STYLECOPY_STUB=all|missing` (+ `_S`, `_FAIL`, `_DEAF`).
- Tests: `python3 tests/test_stylecopy_build.py` (offline, 92 checks), `python3 -m unittest tests.test_stylecopy_speed`
  (the speed switches below, 36 tests: no Claude, no network, no Chromium).

### Speed switches (2026-10-23)

Every speed change is on by default; `STYLECOPY_FAST_<NAME>=0` brings back the behaviour before it, `STYLECOPY_FAST=0`
all of them (`job.fast`). Measured on a 6:58 YouTube reference, Standard depth — see the times table above.

| Switch | What it does |
|---|---|
| `KIT_SPLIT` | 6+ A/B devices: two Claude Code designers build half the devices each, side by side (balanced groups; a device family stays together; shared layers — ground, grain, bloom, camera travel — are applied by both, built by one). Their parts (`build/kitparts/pN/`) are joined into one `build/kit` (each part's JS in its own scope, `build()`/`frame(t)` handed to the part that owns `S.type`; kit.json joined). Parts covering < 70 % of the devices: one designer builds it all, as before. |
| `REUSE_CHECK` | Verify's round 1 reuses build's own Chromium check of the very same kit (hash of kit.json + kit.js) instead of rendering it again. |
| `CRITIC` | The verify critic's calls (5 graphics each) run side by side. |
| `CRITIC_CHANGED` | From round 2 on, a graphic whose frames are the same pictures as in the round before keeps its score; only what a fix changed goes to the critic. Fewer calls — and an untouched graphic no longer drifts on the critic's noise (measured: 12 of 20 unchanged graphics moved by up to 2 points between rounds). |
| `PLATEAU` | A fix round that lifts the average by less than 0.3 ends the rounds (the best version is kept, as always). |
| `FIX_BUDGET` | The fix sessions' cap: 7 / 9 / 13 min (Quick / Standard / Deep) instead of 10 / 14 / 20 (measured sessions ended by themselves after 1.8-6.2 min). |
| `CHECK_TYPES` | `python -m stylecopy.build check build/kit --types a,b` renders only those types; the kit and fix briefs teach it (the full check once at the end). |
| `SAMPLE_PREP` | The sample's title, script, fact checks and voice are made by their own child (`python -m stylecopy.sample prep JOB`) beside verify; the render finds `sample/prep.json` and goes straight to the render (a stale or failed prep is made inline, as before). |

Two fixes found on the way (not switchable, they are bugs): a footage treatment that leads with "full-bleed" no longer
puts every shot inside a frame because one kind of clip gets a window (`build_style.frame_kind`); the sample's title
never carries the reference's series or channel name (`sample.clean_title` — the 10-23 baseline's sample title ended
in "| <the reference's series name>").
