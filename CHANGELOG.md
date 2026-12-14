# Frontier — what changed in each version

Newest first. Every Frontier version brings its own copy of this file, so an update replaces it: keep notes about
**your own** changes in a file of your own, for example `MY-CHANGES.md` — an update never touches a file Frontier does
not ship. (A member's idea: such notes tell your work and a release's apart the next time an update asks you to
merge.)

How updates treat your files: [UPDATING.md](UPDATING.md).

## 6.1 — 25 October 2026

### Frontier app 6.1 — installing, updating, uninstalling
- **Uninstalling never deletes your files.** Windows: the uninstaller removes only the files the app installed, a
  folder only when it is empty, and asks first, naming the folder. (6.0.0 and 6.0.1 deleted their whole install
  folder — a member had installed the app into his folder of Frontier versions and lost it. The 6.1 installer
  never runs that old uninstaller.) The installer has no folder choice any more: the app goes into its own folder.
- **Help → Uninstall Frontier…** in the app: shows every path — what goes to the Trash (only the app's own tools)
  and what stays (your Frontier folder, your videos, the app's settings).
- **Updates ask less.** A file you changed that the update did not change stays as it is, with no `.new` beside it
  (6.0.1 called those "conflicts" too). A file you merged is not asked about again until a release changes it.
- **A `requirements.txt` you edited** no longer blocks new packages: the app installs the update's
  `requirements.txt.new` together with yours.
- **Chromium**: the app checks the exact Chromium version Frontier's Playwright needs (an update to Playwright left
  the old one behind), and downloads it through the app's own connection — your system's proxy settings and
  certificates, resumed where it broke — when Playwright's own download fails (Windows: first).
- **The tools step never hangs on "working…"**: a step that shows no sign of life for many minutes is stopped with
  Try again / Repair, there is a Stop button, and Repair no longer freezes the app while it removes the old Python.
- **"Not Found" in the window is gone**: when the engine runs but its Studio does not load, the window says why
  (from the engine log) and hands Claude Code a request to fix it.
- **Claude works in Claude Code now.** The chat inside the app ("Special instructions", ⌘J) is gone: open Claude
  Code in your Frontier folder — **Claude Code** in the studio's sidebar, or Engine → Open Claude Code in the Frontier
  folder — and ask there, exactly as before the app. When the app has work for Claude (merging an update into files
  you changed), it copies the request for you to paste. The Undo history moved to Settings → Frontier engine.
- **A Frontier 5 folder** picked with "Use a Frontier folder I already have" is updated right in the setup.
- **Claude**: "Sign in again" in Settings → Claude; a render that stops on an expired sign-in, a Team organisation
  that blocks Claude Code, a missing `claude` or an API key without credit says so with the one button that fixes
  it; Windows finds Claude Code installed while Frontier runs; "Choose the claude program…" for unusual installs;
  the engine gets the `claude` the app found on its PATH.
- **System requirements, written down**: macOS 13 Ventura or newer, Apple silicon or Intel (the app and the Chromium
  that draws the graphics both need 13 — macOS 12 is not supported), Windows 10/11.

### Engine 6.1
- **Real photos through Wagami, cheaper.** With a Wagami key, the photos of the people, places and things your
  script names are searched on Wagami first: $2 per 1,000 searches (nothing when none is found) against Brave's $5,
  with the picture's own address, so Frontier downloads it from its page as before. Brave is asked only when Wagami
  finds fewer than 8 usable pictures, then Algrow and Wikimedia Commons. A key that may not search images, or has no
  credits left, stops only the photo search for 6 hours — the footage keeps using Wagami.
  `FRONTIER_FAST_WAGAMI_IMAGES=0` leaves the photos to Brave, Algrow and Commons.
- **Stop, Continue, Cancel.** In Progress and a render's own page: **Stop** ends a render within seconds, at any step,
  and keeps what it made; **Continue** picks it up where it stopped (what is finished is not made again); **Cancel
  video** stops it and moves what it made to the Trash — never a video you finished before. **✕** takes a video out of
  the queue, a failed render has **Try again**. Every video renders in a process of its own now, so Stop ends
  everything it started (ffmpeg, Chromium, downloads). A stopped video — and one rendering when Frontier was closed —
  is back after a restart, with Continue.
- **Maps are back in Documentary videos.** 6.0 and 6.0.1 left out the MERIDIAN map engine the Documentary style draws
  its maps with, so those videos came without maps. It is in 6.1, with TERRA (the animated relief map, for the Style
  Copier's map presets — its icon library and every country's flag included). If a map engine cannot load, the
  classic maps draw the whole video's maps instead. The imagery credit on every map is shown whole. Classic maps: an
  overseas region (Réunion, Hawaii, Guadeloupe…) starts the camera around itself instead of over the mainland.
- **Faster renders.** Footage express (`FRONTIER_FOOTAGE_EXPRESS=1`: a 20-minute video's footage in about 25 minutes),
  replacement clips judged while the others are still being cut, VideoToolbox on a Mac for the segments and the final
  mix, one final mix per video, the segment join without idle waits. **Local + Modal**: stage 4 on ~50 Modal machines
  (Home → the pill under the title; needs your own Modal account — Cloud Render shows how).
- **A render never waits without saying so.** In Progress shows what it waits for and what to do: room for a browser
  (once per render, at most 5 minutes), memory, disk, a step taking far longer than usual, a service that hangs.
- **A start check** before a video is queued: the keys and services its steps need are checked in seconds, and what is
  missing is said with how to fix it — not hours into the render.
- **One service down never stops a video.** A backup voice service reads the same voice when the channel's is stuck,
  down or out of credit; stock footage without Pexels (Pixabay, Openverse); the footage watchers' free daily quota is
  counted, so a used-up one goes last; an image service without credit is skipped at once; cut-outs fall back to this
  Mac's own subject lifting.
- **Every API swappable** (Models & Keys): your own voice, picture and writing services, OpenAI-compatible.
- **Better edits.** XEDIT gives 22 main styles one edit language per film (a film bible, motion graphics that belong
  together), labels never sit in a box or a bottom corner, the self-review runs before the one final mix, and a
  composition that keeps failing no longer loops.
- **New**: **Logo intro** in the Studio (an animated intro from your logo or channel name, by its topic and vibe);
  AI-avatar channels make the thumbnails for every video; host photos on GPT Image 2.
- **Wagami** clips come as download links (Wagami's API changed on 18 October; 6.0.1 sent every clip to yt-dlp).
- **Linux**: Frontier runs 24/7 on an Ubuntu 24.04 server (README-LINUX.md).
- **A free voice on this computer** (Models & Keys → Voice → Local voice): Kokoro, 41 voices in English, Spanish,
  French, Italian, Portuguese and Hindi — no voice subscription; it installs itself (~500 MB) the first time.
  **Clone your own voice** (Apple Silicon Mac — Voices → Local voice → Your cloned voices): 10–20 seconds of you
  talking, free and on your Mac, in English, German, Spanish, French, Italian and Portuguese. Frontier's whisper
  checks every piece word by word, numbers too, and reads it again when it does not match. **OpenRouter v4 Turbo**:
  the same quality at half the price ($0.04 per 1,000 characters).
- **Fewer wasted pictures and maps**: a painted backdrop is never painted twice, satellite map shots are not drawn
  again on every Continue, and a v6-map style draws its maps once.
- Fixes: Claude Opus 5.5 calls (✨ AI Style) are no longer ended as "stalled" while the model thinks; a slot whose
  picture is missing never ends the render (it holds the nearest picture); the Style Copier
  recognises AI-avatar references; several videos can gather their script, voice and footage at once
  (`FRONTIER_PIPELINE_SLOTS`).

## 6.0.1 — 17 October 2026

### Engine
- Packages 6.0 was missing are in `requirements.txt`: scipy, fonttools, soundfile, psutil, pillow-heif, PySocks
  ("Copy a style" stopped with "No module named 'scipy'").
- `fast/sound.py` no longer imports a module that does not ship.

### Frontier app 6.0.1
- A build for Macs with Intel.
- Windows: the Chromium download tries 3 times, waits longer, and uses the system's certificates on the last try.
- Packages install as ready-made builds first, so older Macs never have to compile one.

## 6.0 — 17 October 2026

The Frontier app (Mac, Windows beta), the new Studio, the XEDIT motion-graphics editor with 8 new styles, real posts
and pages for modern topics, Translate a channel, Channels / Ideation / Workflows, the Shorts studio, Style Copier,
the Offer generator, the WORKSHOP presenter with HeyGen, the Upload desk, Wagami for footage. The full list is in
README.md under "What's new in Frontier 6.0".
