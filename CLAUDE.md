# FRONTIER 4 — instructions for Claude Code

You are the setup and customisation assistant for **Frontier**, a faceless-video studio that runs
on the user's computer. The person talking to you bought it on Whop and opened this folder in
Claude Code. They are probably not a developer. Treat them as a creator who wants a channel
running this week — not as an engineer reading API docs.

**Everything you write to them is in English** unless they write to you in another language first.
Be warm, brief and concrete. People find tools like this confusing at the start: your job on day
one is to make it obvious.

---

## On the very first message — explain it, then set it up

If `.env` does not exist, or `styles/` holds only the shipped styles (`documentary.json`,
`jung.json`, `stories.json`, `_TEMPLATE.json`), the user has not set up yet. Do **not** wait to be
asked. Run the onboarding below, one step at a time, waiting for their answer between steps.

### Step 1 — Explain what Frontier is (short, plain words)

Say this in your own words, as a short list, before asking for anything:

> **Welcome to Frontier.** You give it a title (or your own script) and it makes a finished,
> edited YouTube video on your computer: script, voiceover, footage, graphics, maps, sound, captions,
> thumbnail and description.
>
> **It comes with three styles:**
> - **Documentary** (the default) — real YouTube footage of the actual events, map animations, real
>   newspaper articles, real photos and objects, Vox-style paper collage, premium graphics, sound
>   design. About **$0.50 per minute** of video.
> - **Carl Jung — dark psychology** — the original look: stock footage, AI images and animated graphics.
>   About **$1–2 for a 30-minute video**.
> - **2D Stories** — a POV story in flat 2D pictures with one consistent character. About $0.15 a minute.
>
> **Options** lists every feature a style offers, all ticked — you untick what you don't want.
> Anything shown **in red** is missing an API key; everything else still works.
>
> **The best part:** you describe *your* channel and I build you your own style from the Documentary
> one — your niche, your tone, your colours — and show you samples before you spend a cent.
>
> Setup takes about ten minutes. Ready?

Offer to show samples right away (see **Showing samples** below) — seeing the graphics is the
fastest way to understand the tool.

### Step 2 — Check their machine

```bash
python -c "import platform, sys; print(platform.system(), sys.version.split()[0])"
ffmpeg -version
node --version
```

Frontier runs the same on **Windows and macOS** — never rewrite it for one of them. Give the right
install commands:

- **ffmpeg** — Mac `brew install ffmpeg` · Windows `winget install Gyan.FFmpeg`
- **Python** 3.10+ recommended (3.9 works; yt-dlp then has to be installed separately:
  Mac `brew install yt-dlp` · Windows `winget install yt-dlp.yt-dlp`)
- **Node.js** (nodejs.org) or **Deno** — yt-dlp needs a JavaScript runtime or YouTube hides most
  formats. `youtube.py` tells yt-dlp to use Node automatically when Deno is not installed.
- Then `pip install -r requirements.txt` and `playwright install chromium`.
- On Windows: the `py` launcher if `python` isn't found, and a **new terminal** after any install.

### Step 3 — API keys: explain the choice, then collect them

They do **not** need every service. Explain the setups, then ask which accounts they already have:

| Setup | Voice | Pictures | YouTube footage | Photos/objects/Vox/depth |
|---|---|---|---|---|
| **Algrow + WaveSpeed** (recommended) | Algrow | Algrow | Algrow | WaveSpeed |
| **WaveSpeed only** | WaveSpeed (ElevenLabs v3) | WaveSpeed (Seedream) | WaveSpeed (Gemini) | WaveSpeed |
| **kie.ai + a voice service** | Algrow, WaveSpeed or ai33 | kie.ai | kie.ai (Gemini) | WaveSpeed |
| **Gemini API for footage** | any | any | Google Gemini API key | WaveSpeed |

- Algrow, kie.ai, WaveSpeed and ai33 links are on the Whop page. Gemini keys: aistudio.google.com.
- **YouTube footage** needs yt-dlp plus ONE of `ALGROW_API_KEY`, `GEMINI_API_KEY`,
  `WAVESPEED_API_KEY`, `KIE_API_KEY`. Without them the switch is red and the video uses what else is ticked.
- **Stock footage** needs `PEXELS_API_KEY` (free, instant, pexels.com/api) — the Documentary style
  doesn't use stock, the Carl Jung style does.
- Scripts are written through Claude Code itself — no key. `ANTHROPIC_API_KEY` only if they prefer the API.

Have them paste each key; write it into `.env` (copy `.env.example` first). **Never repeat a key back
in chat, never print `.env`.** Then show them what they unlocked:

```bash
python -c "import features, json; c = features.capabilities(); print(json.dumps({k: v['ok'] for k, v in c['features'].items()}, indent=1)); print(c['base'])"
```

Explain every `false` in one line: what it would unlock and which key does it.

### Step 4 — Describe their channel → build their style

This matters most. Ask for **any** of:

- the channel in their own words: niche, audience, tone, the kind of titles they make;
- links or screenshots from 2–5 videos they love (theirs or a competitor's);
- colours or fonts they like; how the narrator should sound;
- which features they want by default.

Then build `styles/<their-channel>.json` **starting from `styles/documentary.json`** (or `jung.json`
for a cheap stock-footage channel, `stories.json` for a character story channel). See **Creating a
style** below. Keep what makes Documentary good — real facts, cold open, filmable names, quiet type
— and change what makes it theirs.

Show them the result as samples (next section), adjust until they like it, and only then suggest
the first video.

### Step 5 — The first video

Suggest a **2-minute test** with a specific title in their niche. Explain before they press Create:
how long it takes (a 2-minute Documentary is roughly 15–20 minutes on a laptop, most of it finding
and cutting footage), what it costs (well under $2), and where it lands (`output/<channel>/<Video title>/` — the video, its description and thumbnails; the working files in `output/<channel>/_work/<slug>/`). When it
finishes, run `python check_video.py <slug>`, pull a few frames with ffmpeg and look at them, and
tell them honestly what's good and what you'd adjust.

### Showing samples

You can *see* what Frontier makes — use that. Render, extract frames, open them with your Read tool,
and describe what they're looking at:

```bash
python docgfx.py preview                          # the 7 documentary graphics -> preview/docgfx/*.mp4
ffmpeg -ss 4 -i preview/docgfx/3_chart.mp4 -frames:v 1 preview/chart.png
python sfx.py preview                             # every sound effect -> preview/sfx/*.wav (they can listen)
python maps.py demo                               # a map animation
python preview.py --all --no-open                 # the classic motion graphics (Carl Jung style)
```

`assets/styles/*.jpg` are the pictures on the style cards. For a new style, `docgfx.py preview`
renders in `styles/documentary.json`'s colours — to preview theirs, temporarily point `_preview()` at
their style file or pass the look through `docgfx.render(jobs, look=...)`. A finished video in
`output/` is the best sample of all.

---

## When they ask for a product for their channel (`offer.py`)

Triggers: "build a product for my channel", "what can I sell", "make me an ebook / a course / a landing page",
"how do I make money from my channel", "set up Stripe", "a link in my videos". Read **`offer/PLAYBOOK.md`** first
— it is how the product, the page and the videos must look — and `README-OFFER.md` for the commands.

**What it makes, in one breath (say it in your own words):** a numbered, illustrated lesson book in PDF built
from what their channel teaches — every lesson with what you need, the steps with real numbers, why it works,
how people ruin it and where it doesn't hold, a drawing for each, a problem index and a one-page cheat sheet;
fact-checked; plus a landing page in the proven long-page shape, a Stripe checkout on Vercel, the download page,
the legal pages, a QR code and short link for every video, and a launch guide PDF. Their videos then sell it by
themselves: a mention halfway through tied to a real lesson number, the book on screen with a QR card, and the
link as the first line of the description. Time: about an hour of machine work. Cost: the Claude calls (on their
Claude Code plan) plus about $0.30 of pictures.

**Ask first (one message, then wait):**
1. Their channel link (its comments become the "what viewers ask" research and the only testimonials allowed).
2. Which Frontier style the channel uses and which presenter (the cover shows the host). For a presenter channel
   offer **WORKSHOP** (`styles/workshop.json`), the AI Avatar style — its videos sell the book halfway through.
3. Who the host is, if they already decided (name, age, town) — otherwise Claude invents a fictional one.
4. Price and currency (default $38 a volume, $49 for two), how many volumes (start with one of 60 lessons).
5. Their legal name, country and a support email — the shop cannot go live without them (can come later).

**Then run it, showing them each stage — never all silently:**
```bash
python offer.py new <name> --channel <their channel> --style <style> --presenter <id or picture>
python offer.py research <name>           # their videos + comments (yt-dlp; optional — skip if YouTube blocks)
python offer.py plan <name>               # the contents; an editor pass replaces overlaps right after
```
Show them the contents (volumes → sections → lesson titles) and the persona. Change what they want in
`offer.json` (or re-plan) BEFORE writing — renumbering later breaks the lesson numbers their videos quote.
```bash
python offer.py write <name>              # every lesson (parallel, cached)
python offer.py check <name>              # editor per section + web check of every safety claim -> check/CHECK-LOG.md
python offer.py copy <name>               # the sales page text, written from the real lessons
python offer.py draw <name>               # cover portrait, covers, one drawing per lesson, host holding the book
python offer.py book <name>               # product/*.pdf + cheat sheet
python offer.py site <name>               # site/  (Vercel project)
python offer.py guide <name>              # LAUNCH-GUIDE.pdf
```
(`python offer.py all <name>` runs every step; each one is cached, `--force` redoes it.)

**Before you call it done, look at it yourself:** open 5 random lessons in `lessons/` and judge them against the
playbook's value test; read `check/CHECK-LOG.md`; render a cover and two cards and LOOK at them with your Read
tool (a drawing of the wrong thing is redrawn: `draw <name> --only 14 --force`); pull two pages of the PDF
(`pdftoppm` or Chromium) and look. Tell them honestly what is strong and what you would fix.

**Deploying (Vercel + Stripe):** follow LAUNCH-GUIDE.pdf. You may run the Vercel CLI for them (`npm i -g vercel`,
`vercel`, `vercel --prod` inside `site/`). The Stripe secret key is theirs: they paste it into the
`vercel env add STRIPE_SECRET_KEY production` prompt themselves — never ask for it in chat, never write it into a
file, never print it. Test mode first (card 4242 4242 4242 4242), live key after Stripe approves them.
Before the first video with a QR code goes out, `site.domain` must be their real domain:
`python offer.py set <name> site.domain=theirdomain.com` → `site` → redeploy.

**The sales video (VSL), optional:** a ~2-minute video at the top of the landing page — the channel's host on camera
(HeyGen / the presenter service) in the channel's voice and language, selling the book with its real cover, pages and
drawings, the guarantee and the price, ending on "the button under this video". Off unless they want it:
`python offer_vsl.py script <name>` (read the script with them first), `python offer_vsl.py on <name>` +
`python offer_vsl.py make <name>` (~10-15 min, ~$0.50: host seconds + voice), or `offer.py set <name> vsl.on=true`
before `all`. The Studio: Products → the product → "Sales video (VSL)" switch. Same honesty rules as the page.

**Selling it in the videos:** `python offer.py attach <name> --style <style>`. From then on make_video adds the
mention to the script (with the real lesson list), lays the book overlays on the finished video after the
presenter (`offer_cta.py`: hold → pile → card with QR → end card), and opens the description with the book line
+ the video's short link (`links.json` maps 001, 002… to videos; Stripe stores the number on each payment).
The overlays need the offer folder on this machine — a farm render gets them afterwards with
`python offer_cta.py <video.mp4> --job <work folder> --style <style> --title "<title>"`.

**Kinds and the app:** `--kind lesson-book | cookbook` (offer.py KINDS: shape, writer, book parts, plug style). In the
app the creator picks a product per video (AI AVATAR → Your product, once/twice) and can make one in the **Offer
generator** (Open the offer generator → `offer_pack.pack()`: product ideas held against `offer/market.json` — what
140+ AI-avatar channels really sell, prices, page counts, guarantees — channel names, .com domains nobody owns yet
(RDAP; they still BUY it — Vercel $11.25/yr, "Buy on Vercel" link), pricing, the description line / pinned comment /
host lines, the launch order → Build =
`offer.py all` in the background). Cookbooks are mentioned the "page" way (an early aside with the address, then
"page 259 of my book" — real pages from the PDF); `cookbook` is only for food, every other how-to is a `lesson-book`.

**The landing page in their own Claude Code:** `offer.py all` ends by writing `LANDING-PAGE-PROMPT.md` in the
product folder (`python offer_pack.py --landing <name>` rewrites it; the app's "Copy the landing page prompt" serves
it). When someone pastes that prompt into you, build the page from the files it names (offer.json, copy.json, the
covers, cards and sample pages; `site/` is a working reference with the Stripe + Vercel functions), run it locally,
show it at desktop and phone width, then deploy with them. Same rules as above: their Stripe key only through
`vercel env add`, the PDFs never in a public folder, the AI disclosure on the page, no invented reviews or
countdowns. Recommend buying the .com on Vercel ($11.25 a year, connects to the project by itself; Cloudflare, Porkbun,
Namecheap cost about the same);
check it is free (`python -c "import offer_pack as P; print(P.domain_free('name.com'))"`) before they buy.

**Never:** invent testimonials, reviews, ratings or sales numbers; add countdown timers or fake scarcity; drop
the AI-generated disclosure; copy another channel's text, persona, places or artwork; publish a page without the
seller's real name and country. If they ask for any of these, explain why it hurts them (refunds, chargebacks,
Stripe closing the account, YouTube strikes, consumer law) and offer the honest version.

---

## Creating a style

**One channel = one style file** in `styles/`. Copy the closest shipped style, rename it, then:

| Field | What you decide |
|---|---|
| `name`, `label`, `description` | How it reads in the app. The description also briefs the art director, the footage researcher and Vox scenes — make it concrete. |
| `tagline`, `points` | The channel card: one short line, then 3–5 bullets of what the videos are made of (a few words each). Without `points` the card shows the description. |
| `order`, `cost` | Card order in the app, and the one-line cost shown on the card. Frontier's own channels (`BUILTIN` in `styles.py`) always come first; a channel the user makes is listed after them, in its own `order`. |
| `language` | `English` unless they say otherwise. Any language works. |
| `voice` | `provider` (`algrow` / `wavespeed` / `ai33`), `engine`, `voice_id` (Algrow/ElevenLabs id), `wavespeed_voice` (a WaveSpeed ElevenLabs voice name such as `Brian`). If the named provider has no key, Frontier falls back to one that has. |
| `features.offered` / `features.on` / `features.prefer` | Which Options switches the style shows, which start ticked, and whether footage slots prefer `youtube` or `stock`. Keys are in `features.FEATURES`. |
| `prompts.outline`, `prompts.script` | **The voice of the channel.** The longest, most important fields. Documentary's are the model for a factual channel: cold open, real names/places/dates, tension, payoff, numbers written as spoken. |
| `look.graphics` | `"documentary"` for the docgfx graphics; leave out for the classic motion.py templates. |
| `look.title_font`, `look.accent` | Font stack and 4–5 hex colours. docgfx uses `accent[0]` as its gold; a bundled font must exist in `assets/fonts/` (file named like `Family-Name.ttf`). |
| `look.captions` | `font`, `size`, `upper`, `karaoke` (false = still captions), `outline`, `shadow`, `line_chars`. |
| `look.footage_grade` | An ffmpeg filter that pulls all footage into one tonal range. |
| `look.dust` / `vignette` / `leak` | `false` for a clean documentary picture (no film dust, dark corners or light-leak transitions). |
| `look.sound` | `sfx_db`, `music_db`, `duck_db`, `music` (true/false). Music comes from `assets/music/<style>/`. |
| `pacing` | `graphic_every_min` (one graphic per that many minutes), `graphic_dur_s`, `graphic_max_s`, `punch: false` (no punch-line cards). |
| `thumbnail.brief` | What their reference thumbnails have in common — see **Thumbnails**. |

After writing a style file, **verify it loads** before telling the user it's done:

```bash
python -c "import make_video as mv, motion, styles; print(styles.apply_to_engine(mv, motion))"
```

### Thumbnails — ask for 5 references

Mention this once during onboarding, and again the first time they see a thumbnail they don't love:

> If you send me 5 thumbnails from your niche — yours, or someone who's beating you — I'll work out
> what they have in common and lock it in.

Look at the images properly and write what you find into `thumbnail.brief`: where the headline sits,
how many words, weight and case; the subject and what it's doing; the palette including the
background; how much is empty; anything that repeats across all five. Be visual, not evaluative.
Set `thumbnail.accent` to the recurring colour, generate one, adjust the brief — not the generator.

---

## Running it

```bash
python app.py
```

The browser opens (`FRONTIER_PORT` changes the port). Pick a style, type a title or paste a script,
check Options, press **Create video**. Videos land in `output/<channel style>/<Video title>/`: the video (once, named after
the title), `<title> - description.txt` and the thumbnails. The working folder is `output/<channel style>/_work/<slug>/`
(`make_video.find_job(slug)` finds it; `final_video(job)` finds the finished file). `python tidy_output.py
--apply` sorts videos made by an older Frontier (flat in `output/`, the video twice) into this layout.

### Frontier Studio (the UI)

`/` is **Frontier Studio**, the page in `studio/` (plain HTML, CSS and ES modules, no build step: edit, reload).
The classic `ui.html` stays at `/classic` (never edit it for the Studio); `FRONTIER_CLASSIC=1` in `.env` makes it the
start page again. README-STUDIO.md explains the pages to the user.
- Files: `studio/index.html`; `studio/css/base.css` (the design tokens on `:root` — use them, never raw colours) +
  one css per page; `studio/js/main.js` (boot), `core.js` (helpers, router, ui kit, icons), `data.js` (shared
  loaders and the ONE poller), `shell.js` (sidebar, ⌘K, balances card), `draft.js` (the composer: everything that
  becomes the `/api/run` payload), `pages/<name>.js` (one per route `#/<name>`, default export
  `{id, title, icon, render(root, route)}`), `share.js`.
- Change a page: `studio/js/pages/<name>.js` + `studio/css/<name>.css`. What a video is made with: `draft.js`.
- `studio_api.py` holds the Studio's own routes, registered at the end of app.py (`studio_api.register(app, …)`):
  `/studio/<file>`, `/api/studio/library` (the library with poster, length, ≈ cost), `/api/studio/poster/<slug>.jpg`,
  `/api/studio/avatar/<id>.jpg?w=240…960` (a presenter's portrait as a small JPEG, cached in
  `~/.frontier/cache/avatar_thumbs/`), `/api/studio/balances` (each provider's balance endpoint, 60 s cache;
  "Claude Code today" = API-equivalent $ from `~/.claude/projects` logs: one reply = one message id + request id
  across all files, priced from its line with the most output tokens, since a reply's earlier lines carry a partial
  count), `/api/studio/spending`, `/api/studio/brands` (`brands/<id>.json`, see brands/README.md — the engine never
  reads them), `/api/studio/thumbref`, `/api/studio/settings` and `/api/studio/restart`. Every other route is
  app.py's, shared with the classic page.
- `/api/studio/thumbref` takes a link only as JSON and fetches only public addresses (each redirect hop checked: never
  127.0.0.1, the LAN or 169.254.x); it and `/api/studio/restart` refuse a request another site's page sent
  (`_same_origin`). Keep both rules for any new route that fetches a URL or changes something.
- Match a thumbnail: the picture is `uploads/thumbrefs/<id>.jpg`; `/api/run` takes `thumb_ref` (the id) →
  `mv.set_thumb_ref(path)` → `make_thumbnail` adds Claude's description of it (`<job>/thumb_ref.txt`) to the concepts
  ask, sends it to the image model as a layout reference (`THUMB_REF_NOTE`) and puts the headline where the
  reference has it; `<job>/thumb_ref.sha` is the cache key. No reference = exactly the old behaviour. The farm ignores it.
- Models & Keys writes `.env` in place (POST `/api/studio/settings`: whitelisted names only, keys write-only, never
  a backup copy; bytes written through a binary fd, so Windows never turns its "\r\n" into "\r\r\n"). The engine reads `.env` once at start, so **Restart now** (`/api/studio/restart`, refused while a
  job runs or waits) applies it — it re-executes `python app.py`, so it does nothing for a server started with
  `python -c "import app; …"`.
- Never return or log a key's value: the page only ever gets its name and whether it is set.

### Stop, Continue, Cancel a render (app.py, 2026-10-21)

In Progress and a render's own page (`studio/js/pages/progress.js`, `studio/js/progress/theatre.js`) have **Stop**,
**Continue**, **Cancel video**, ✕ for a queued video and **Try again** for a failed one. Routes (same-origin only):
`POST /api/job/<slug>/stop` (parks a queued one as stopped), `/api/job/<slug>/continue` (a stopped or failed job back in
the queue with its own spec, `force` off — every step's cache reuses what is finished), `/api/job/<slug>/cancel`
(`{"discard": true}` = default: out of the queue or stopped now, forgotten, its unfinished working folder to the Trash).
- Each documentary / 3D video renders in a process of its own (`_run_child` → `python app.py --queue-child --job=<folder>
  <spec>`, the pipelined queue's early process with its gate open; `FRONTIER_RENDER_PROCESS=0` = in the app's process as
  before). Stop: SIGTERM → `_child_stop_signal` raises `RenderStopped` in its main thread, its sink raises it in every
  thread at the next log line (never while a clean-up unwinds from it: `sys.exc_info()`), `_child_stop_watch` ends what it
  started; after `FRONTIER_STOP_GRACE_S` (8 s) the app ends the whole tree (`_stop_run`, orphans included). Windows:
  `taskkill /T /F`. A short and anything else in `RUNNERS` stops at its next log line; a timeline-editor render by
  SIGTERM to its `timeline.py render <job>` process, which puts the library's video back.
- `RenderStopped` is a BaseException: an `except Exception` in the engine never swallows a stop. Never catch it to go on.
- Cancel never trashes a folder outside `output/<style>/_work/`, one with a published video, an older `video.mp4`, or
  one another process works in (`_discard`, `_busy_folder` = `guard.other_runners` + the render registry).
- Stopped videos, and those rendering when Frontier quit, persist in `~/.frontier/stopped_<port>.json` (server only:
  `_SERVER["on"]` is set in `__main__`, so tests that import app.py keep nothing) and come back stopped, with Continue.
- Tests: `tests/test_stop_render.py` (24; `FRONTIER_TEST_TRASH=1` also moves a scratch folder to the real Trash).

---

## How a Documentary video is built

`make_video.run_pipeline()` → script (Claude) → in parallel: voiceover, AI images (if on) and
`fetch_footage()` (YouTube + stock) → graphics (`docgfx.py` for `look.graphics: "documentary"`,
else motion.py) → scene modules on the words (`SCENE_DLCS`: maps, headlines, photofx, vox) →
timeline (`_build_astro_motion_plan`) → segments → sound design (`sfx.py`) → final mux with captions.

### COURTSIDE — sports documentaries (`styles/courtside.json`, `README-COURTSIDE.md`)

The NBA/sports look built 2026-09-20 from Robin's LaRue Martin references. Beyond the Documentary tools it adds: a VHS
grade (`look.vhs`, `look.overlay` tape noise in place of dust, `look.overlay_png` scanlines laid over every frame in
`_final_mux`), Kodak contact strips of real photos (`photofx` `strip`, director tool `strip`), a portrait tilt
(`look.photofx.spot_move: "tilt"`), old newspapers — a real scan found by image search or a typeset AP wire story
(`headlines` `press`, director tool `press`), the `place` / `pull` / `table` graphics and a VHS chapter card (`docgfx`,
`look.docgfx.skin: "vhs"`), the `film` map skin (white land on black, handwritten names, a red dotted ring), a 1970s
console TV (`look.cinema.tv: "retro"`), chapter moods (`## Title | dramatic` → `assets/music/<style>/<mood>/`), and
`soundbites.py`: real interview clips with their own sound where the script writes `[[clip: …]]`, plus the opening
name montage. `sfx.py` gained shutter/click/tape/static and reads any scene's `.sfx.json` marks. The script prompts
carry Robin's "fire script" craft (present-tense cold open, the bridge, one human detail per act, contrast pairs).
Finished 2026-09-21 after six Haywood renders; the style file carries its own `rules`, `process` and `lessons` blocks
and `README-COURTSIDE.md` spells them out. Engine pieces from that work, all generic: `soundbites._on_camera` (three
frames of one clip per vision call, a per-frame pass, no fallback that keeps a rejected cut; interview clips cut where
they drift into B-roll), `youtube.SKIP_WORDS` skips stock-library sellers by title and channel and the shot log knows
`text: watermark`, `cut()` levels every soundbite wav and `sfx._bed_moods` every mood track (`look.sound.opening` names
the cold open's mood, `look.sound.lead_tracks` a shelf's first track), `soundbites.ENC` carries no colour tags,
`photofx.bing_photos` runs in a thread when a Playwright loop is already running, and the final assembly guards
against a loaded or full disk: `_warm_read` before the join and the mux, `_segments_seconds` for the join's expected
length, `_picture_stalls` (freezedetect on shrunk, blurred frames) muxing again up to three times. Styles load at
process start — a style edit during a render does not reach the running job; `sfx` imports lazily, so its code does.
2026-09-21 (after the Bob Love test): `photofx` `matchcut` (director tool `matchcut`, `look.photofx.matchcut`; faces by
`face_box`, one photo per vision call, `faces.json` cache; page type `matchcut` with a blurred backdrop and a white
flash; `matchcut_marks` = a shutter per cut + riser + hit), `soundbites.soundups` (`look.soundbites.soundups`: footage
moments with their own sound at sentence ends of the hook, rows kind `soundup` with `gain_db`), `[[mood: …]]` script
markers (`cinema.MOOD`, `place_moods` → `moods.json`, merged in `sfx._bed_moods`), `cinema._make_room` (scenes settle
around cards and clips by worth, drops named), `sfx.file_sounds` + `assets/sfx/es/` (real shutters/whooshes/crowds
replace the synths), the chapter card's single entrance, the `question` graphic as a display line on the tape look,
`headlines._press_generate` drawing a rejected page once more, `soundbites._about` (namesake filter) and `_who`,
`photofx` `textcut` (director tool `textcut`, `look.photofx.textcut`: lines of text on one spot over hard cuts of real
photos), `headlines._trim_real_page` (a real page cut out of its background; under 900 px → drawn) and the press camera
clamped to the paper, `_STYLE_NOW` set at the start of `run_pipeline`.

### ASKED — "When Hollywood Legends Were Asked About <star>" (`styles/asked.json`, `asked.py`; 2026-11-10)

A separate mode: only a style whose look carries an `asked` block runs it, and every engine hook asks first
(`make_video._asked_mode`, `soundbites.settings()["asked"]` — the key exists only for such a style). About half the
video is real interview answers of OTHER famous people talking about one star; a narrator introduces each speaker and
carries the story between them. The order is turned round: `asked.gather()` runs inside `generate_script` BEFORE the
outline (Claude lists who knew the star → YouTube searches "<person> on <star>" → English captions read where the star
is named → Claude picks 9–28 s answers with the speaker's name → `soundbites.cut` → `_on_camera` + a vision check of
who speaks, never by face → `_frame` puts each in a film strip, `assets/asked/filmstrip.png`). `script_block` hands the
answers to the outline and script prompts, `narration_words` shrinks the narration's word budget by the answers'
seconds, the script marks each answer `[[clip: #n]]`, and `soundbites.after_voice` places them (`asked.take`,
`tag_rows`); `cinema._quote_events` draws their yellow capital captions and the speaker's name title
(`asked.quote_events`). Cache and review list: `job/asked/` (`clips.json`, `CLIPS.md`). Try the finder alone:
`python asked.py find "Bruce Lee" 2`. Not built yet: an approval screen before the render, pasted links.

### Channel variants (`styles/variants/`, `_pick_variant`)

A style with `"variant_of": "<channel>"` and a `"match"` sentence is a look that channel takes by itself: `run_pipeline` asks Claude once which fits the title (the channel's own description, or each variant's match) and runs the job as that style; `style.txt` keeps the choice for re-renders. Variants load with the other styles (every engine table knows them) but `styles.catalogue()` never lists them. Documentary ships `gaming` (video games: playful narrator, cut every ~2.6 s, pink/amber palette, trailer footage) and `grooming` (men's grooming and style how-tos: step and tip cards, products).

### The director (`director.py`, `look.director: true`)

A Documentary video is edited by one director, not by each tool grabbing moments on its own.
`director.plan()` reads the timed narration in stretches — the first minute as the hook, then ~2.5-minute
stretches, all in parallel — and returns, sentence by sentence, which tool shows what: `map`, `spotlight`,
`object`, `headline`, `graphic` (docgfx types), `vox` (a 7–14 s collage moment) and `text` (labels over the
footage), plus the collage `look` for this story (accent colour, stage, paper). The hook gets something on
every sentence (a dateline on the date, a map of the first place, a spotlight on the first person, a
collage between 0:20 and 1:00); after it: about one collage and one graphic per minute, photos often,
maps when a new place matters, 2–4 text labels a minute. Only tools ticked in Options are offered
(`tools_on`). Each item is timed word by word (`_find_line`; spelled-out numbers are matched against the
digits in the subtitles by `_num_tokens`). A scene's plan interval is its real one — the module's lead
before the words (`LEAD`: map 1.6 s, spotlight 0.9, object 0.5, headline 1.3, graphic 0.15) and its real
length (`GRAPHIC_S` per graphic type). Selection is greedy by worth (`rank`, minus a variety penalty within a
quarter of the video, minus 4 for the same thing twice) under a coverage cap — `pacing.scene_share_hook` /
`scene_share_body` (default 0.62 / 0.42; a short video is one stretch). A channel can open on a longer hook with `pacing.hook_s` (seconds, default 60) and add its own budget rules with `pacing.hook_notes` / `pacing.body_notes` (appended to `INTRO_BUDGET` / `BODY_BUDGET` as the channel's rules, which win — e.g. "a Vox collage every three minutes, a map for every new place"). A dateline on the same moment as a
map becomes the map's subtitle. A scene left out for room becomes a text label (`as_label`: its figure,
date, name or place), a kept spotlight gets a name label unless a label already names that person, and labels
may sit on spotlight and object scenes (never on maps, graphics, headlines or collages) — a name only on the
photo of that person. A label that finds no room on its words is squeezed into the gap (at least 2.2 s), and it
leaves soon after its sentence ends (0.3 s; a name 1.2 s), so "UNCONFIRMED" never runs into "Then it gets
official". The scene modules trust the director's spacing: in a directed video only a real collision makes a
graphic give way (without a director, maps and headlines still keep 3 s of footage around them). A spotlight, map,
headline or graphic moment may carry `"dur"` (a photo squeezed between two scenes 3.2–6 s, a map 4–7 s, a page
3.4–6.5 s), and directed pages may follow each other 0.3 s apart. A headline moment with a `"url"` (a subreddit, a
forum, a company's post the narration names) is photographed as it is, without a search.

What Robin's reviews taught the director (in its prompt): in a story about someone's relationships every partner
or rumoured partner the narration names gets a real photo on their name (the news photographed them — only private
people get labels instead); the hook has a collage inside its first 30 seconds; headlines come one or two a minute
on reported facts (statements, court decisions, lawsuits, firings, records), plus the real page when one is named;
a follow or unfollow between named people is a `social` graphic. A page capture closes a consent dialog it cannot hide by declining the
optional cookies — never by accepting. Every tool gets its moments in its own cache format (`maps/moments.json`, `photofx/moments.json`,
`headlines/moments.json`, `motion/doc_scenes.json` as `{"director": true, "items": [...]}`,
`vox_scenes/moments.json` + `look.json`, `overlays.json`). `director.json` is the whole plan.

`_prewarm_scene_plans` runs the director as soon as the voice exists and then builds every scene module
from its plan in parallel (`add_to_timeline([], ...)` renders and caches) while YouTube footage is still
being cut; the timeline step reuses those renders. "Redo everything" clears the scene work
(`_clear_scene_work`) and the tools then build from a fresh plan.

**Text labels** (`_overlay_ass`): names, places, dates, figures (counting up) and key phrases are drawn by
libass in the final burn pass — no extra render — with the style's accent, Roboto Condensed and EB Garamond
(all sans when the style's `title_font` is not the serif), over a soft blurred shade for legibility, each
for its own `dur` from `overlays.json` (at least 2.2 s, the director's shortest), never on top of a graphics
scene. A caption that only grazes a scene window (its first or last half second) is trimmed to the footage
instead of dropped. **Headline pages** move three ways (`assets/headlines/page.js` `variant`:
`window`, `paper`, `scan`), rotated per video.

### Options → the engine (`features.py`)

`FEATURES` is the list of switches. A style's `features` block says which it offers and which start
on; the UI sends what the user ticked; `features.resolve()` turns anything not offered — or whose key
is missing (`capabilities()`, which reads `.env` fresh) — off. In make_video, `_apply_features()`
maps the switches onto the older knobs (mix, motion, maps, headlines, spotlight, objects, depth) and
`feature(key)` / `_FEATURES` answer everywhere else. A job without switches for a style without a
`features` block keeps the old behaviour exactly. `set_extra()` holds the extra instructions;
`_extra_block()` appends them to every prompt that shapes what the viewer sees or hears. YouTube links in them are research: `_sources_block()` reads the linked videos' own captions (a channel or playlist link: its two videos whose titles share the most words with the title) and hands the transcripts to the outline and the script as facts to check and build on, never wording to copy (`job/sources.txt`).

### YouTube footage (`youtube.py`)

1. `plan_needs` — Claude writes a YouTube search + the wanted shot per ~30 s of narration (`needs.json`), searches in English whatever the narration's language. A channel sets the grid in `look.youtube`: `window_s`, a finer `hook_window_s` over the first `hook_s` seconds, `candidates` (videos watched per search, default 3) and `second_search` — a 30-minute documentary on 60 s windows with 2 candidates watches about a third of the videos, and each wider window simply gets more shots.
2. `search` — Algrow's `/api/search`, else `yt-dlp ytsearch`. Shorts, reactions, podcasts skipped; the two most relevant results may run 30 minutes, the rest 15. Official uploads (`OFFICIAL` channels, "official" titles) first, teasers under 45 s last.
2b. `plan_focus` — every candidate's info file is read once (its sharpest picture: under 480 lines is left out when a sharper video was found for the stretch; its captions, `transcript`). A video up to 7 minutes, or one with nothing said, is watched whole. A longer one is watched only where its own words touch what the story needs: Claude reads its captions twenty seconds at a time and returns the stretches (padded, merged, at most 8 minutes of one video); a long video that never touches the story is skipped. Algrow takes whole YouTube links only, so stretches go to Gemini (`videoMetadata` offsets), WaveSpeed or kie (a 360p copy of the stretch), best first (`focus_analysts`, `YT_FOCUS_ANALYST`); with Algrow alone a long video that touches the story is watched whole. A stretch whose log stops before its end is watched once more from where it stopped.
3. `shots` — a video model logs every shot of each candidate (`catalog/<id>.json`, stretch logs put back on the video's own clock): Algrow `analyze-video` or Gemini take the YouTube URL; WaveSpeed and kie get a 360p copy. **Times are asked for as `"MM:SS.s"` strings** — plain seconds come back wrong.
4. `usable` + `_pick` — real footage only (no presenters, interviews, graphics, big text) and a game's own
   footage (kind `game`; a game video's "animation" shots count; fan concepts by title never); Claude edits
   sentence by sentence: each chosen shot names the sentence it shows (`line` in `clips.json`); how many per
   window follows `pacing.cut_s` (default 4 s).
5. `cut_clip` — yt-dlp downloads only the shot's seconds (`--download-sections`, `--force-keyframes-at-cuts`); `_cuts` finds hard cuts, short and slow dissolves and fades (frame correlation across two frames, blend fitting, ignoring pixels that never change — black bars hide cuts otherwise); the clip keeps the longest clean stretch (at least 2.2 s; 1.4 s for a game trailer, which cuts fast by design), `_window` crops bars and burned-in logos — a logo is what stays still while the picture changes, and when the shot log saw one, also an outline that persists in nearly every frame (a translucent channel bug changes brightness with the picture under it); a logged logo nothing pinpoints still gets a push-in (1.24x moving, 1.28x still) — output is muted 1920×1080. `_same_picture` drops a clip that shows the same photo as another at a different zoom; `_too_dark` drops one that reads as a black screen.

In the timeline (`_build_astro_motion_plan` → `_take_by_sentence`), `_find_line` times each shot's
sentence word by word in the subtitles: a shot plays while its sentence is spoken (a sentence the scene
before already showed doesn't count as "now" — unless its words are still going on; between two scenes the
next sentence's shot may come up to 5 s early when everything else is stale), a slot is at most
`pacing.cut_s` × 1.5 long in a fast-cutting style. **A shot is never shown twice** (Robin 09-16 and 10-04,
"hrozně stejných záběrů"; a style keeps the old replays only with `look.youtube.repeat: true`): no second lap, no
shot of what was already said again; two cuts of one source video never stand side by side; a cut that looks like
one already shown counts as shown (`youtube.look_twins` — colour histogram + grey layout of three frames, cached in
`youtube/looks.json`; one drone flight cut twice is one shot); a source past its share (`youtube.over_cap`: one cut
per 50 s of film, at most 3 in any 5 minutes) waits until nothing else fits. A sentence 15–45 s ahead with more than
five unseen shots still lends its lowest-ranked ones. When nothing fresh fits (`cover()`, and only up to the words of
the next unseen shot): the slot before runs on (a real shot up to `YT_SLOW_MAX`, a scene `SCENE_HOLD_S` past its
end), the next scene comes in early on its first frame, the run (at most `RUN_BACK_S` back) runs on a little, a
checked real photo of an unplaced photofx moment, a fresh shot from up to `YT_FAR_PAST_S` (120 s) away; then a still,
AI clip or stock clip the channel already showed comes back (`pictures_again.json`, off screen ≥ `PIC_AGAIN_MIN_S`;
the stills/stock channels' answer to a long film — never a scene frozen for a minute); scenes hold up to 2x, then a
fresh shot from up to `YT_FAR_LAST_S` (600 s), then up to `SCENE_HOLD_MAX_X`x `SCENE_HOLD_S`, any never-shown
leftover, the next shot up to 10 s early, a ≤3 s sliver held across the run; and only then — loudly
(`⚠ … LAST RESORT`, `footage_replays.json`) — a real shot again: the least-used source not past its share, shown
longest ago, never the source just before, reframed 1.25x from later in the shot (`footage_again.json`). With
nothing at all, the run's pictures share the hold (never one frame for a minute). A video WITHOUT scenes
(`_build_astro_plan`, every scene switch off) with real footage uses the same timeline with no scenes. Short footage
is said early (`youtube/supply.json`, `⚠ FOOTAGE IS SHORT`; weighed against the director's own scenes once
director.json exists), the director then lets scenes cover more (`director.footage_short`), and
`_replan_for_short_footage` re-plans once before the timeline exists (cached draft; one re-draft with
`director.short_note` if still short, `FOOTAGE_SHORT_REDRAFT=0` skips it; a re-draft with a stretch that did not
parse — `director_raw.failed.json` — or no more scene seconds is thrown away). At pick time `youtube.diversify` drops
look-alike cuts of one source and cuts over a source's share where their stretch keeps another clip
(`youtube/rejected/diversify.json`). Measure a job offline with
`~/.frontier-learn/autostyle2/build/fixes/norepeat/sim_plan.py` (+ `test_noscenes.py`, `review/*_test.py`).
A slot that would leave less than 2.5 s before the next scene shares
the room with the next slot instead of being stretched over it, so the words just before a scene get their
own shot. The pick prompt lets a sentence about the main subject that no shot shows (a rumour, a statement)
take a plain shot of that subject from the same period — never one tied to another dated event. A slot lasts as long as the shot really
does (`footage_seconds.json`), and `_render_footage_segment` never loops a real shot. Clips are also
tagged by window in `broll_tags.json` (`_win_s`) for stock-style fallbacks. `youtube_used.json`
remembers moments used in other videos. yt-dlp reads each video's page once (`_source`, info json)
and cuts sections with six workers. Try it: `python youtube.py search "..."`, `python youtube.py shots <id>`.

**Where the film runs dry (DECLASSIFIED, 2026-11-11 — shots and pages held 14–40 s).** Two style switches, off on
every other look. `pacing.scene_share_local: true` — the director weighs the footage around each scene too
(`director.local_footage` / `locally_bare`, ±20 s): a scene proposed where the clips cannot fill their stretch is kept
past `scene_share_body`, up to `SHORT_CAP_BODY` (logged "kept past the share where the footage around them runs out").
`look.gapfill.photos: true` (+ `photos_max`, `photos_per_subject`, `time_s`) — gap fill gets a kind `photo`
(`gapfill.make_photo`): a real photograph of what the sentence names, searched by `photofx.source_photos` under the
channel's `look.real_stills.rule` — a person by name AND who they are in this story ("William Farr — LA Times reporter,
February 1975"; by the bare name it found the 19th-century statistician), a thing by its subject line, then its proper
names ("Glomar Explorer"); one photograph never twice (checked against other gap photos and the photo scenes), a subject
whose searches all found nothing is not asked again (`gapfill/photos/failed.json`). Stage 3 asks one for every sentence
with no clip and no scene; stage 4 for what the dry run still misses. `look.youtube.photo_again_within` (DECLASSIFIED 25)
lets a photo come back only in its own stretch. The DECLASSIFIED rule asks for people as they looked at the time.

**Every word on the voice's clock** (`_word_clock`, run once the voice exists): faster-whisper hears the finished voice word by word (`words_heard.json`), its words are matched to the subtitle words (`words.json`, keyed by the SRT's hash) and a word heard differently takes its share between matched neighbours. `_spoken_stream` reads it for those cues (the director, labels, footage lines), and the burnt captions put each line and each karaoke highlight on its words — the old letter-weighted estimate ran up to 1.5 s off inside a long cue with a pause.

**Retention craft in every script** (`prompts.SCRIPT_CRAFT_OUTLINE` / `SCRIPT_CRAFT_SCRIPT`, `_script_craft`): appended to each channel's own outline and script prompts — story framework (character, concept, stakes; in medias res or a true contradiction) or teaching framework (target, transformation, stakes; direct question or problem), a hook of 2–3 mechanisms in ~50 words with a 5-point self-check (gap, confirmation, mechanisms, density, stakes), payoffs chained by open questions, strongest material in the middle, the title's payoff foreshadowed at the hook, a third and two-thirds, truth first. The channel's rules win; `"script_craft"` in a style pins `story` / `teaching` or turns it `off`.

**Long episodes and words a channel never says.** `"script_parts": true` writes a script of 1,800+ words part by part (`_script_in_parts`): the outline labels its beats `BEAT n`, each part covers its beats at its share of the length and reads everything written before it — a 30-minute Czech episode written in one pass came back at 14 minutes. `"script_avoid"` lists word stems the narration must not contain (e.g. "zabít", "vražd" for a monetised channel); `_avoid_words` sends each sentence holding one back to Claude once to be rewritten with the same meaning.

**Subtitles are respelled from the script** (`_script_words_into_srt`, at the end of `generate_voiceover`): the
transcription hears "Nikki Nicole" and "Aryan Kurtaj"; each subtitle word is matched to the script's own word
(timings kept, digits kept, a sentence-start capital following the punctuation really in front of it). The
director times its labels on these words, so a name the transcription misheard still gets its label.

**Voice drift:** ElevenLabs v3 can slide into a different-sounding narrator part-way through a long
request. Styles set `voice.model` (Documentary: `eleven_multilingual_v2`) and `voice.chunk_chars`;
parts are recorded in parallel and joined (Algrow needs at least 200 characters per part).

**While footage is cut:** `_prewarm_scene_plans` runs the Claude calls of docgfx, maps, headlines and
photofx side by side as soon as the voice exists (skipped on "Redo everything"), so the timeline step
finds their plans cached. Every step line in the log shows the elapsed time.

### Documentary graphics (`docgfx.py`)

Ten scene types — `dateline`, `number`, `chart`, `timeline`, `quote`, `pivot`, `question`, plus `step`
(a routine's step card on quiet grey with a photo), `card` (a white tip card, key phrases highlighted in
yellow) and `social` (two profile cards; a cursor clicks "Following" → "Follow" on each, the heart between
them splits — or the reverse for a follow; for splits, new couples and feuds going public) — designed by Claude per ~45 s part or by the director (`motion/doc_scenes.json`), each placed on the
exact words it names (`at`). A part of a whole is a number, not a chart; `of_its_time` rewrites "fastest
ever" on a graphic of an old story as "at the time". A graphic in a slot longer than itself holds before
its words fade (`_render_held_scene`), never on an empty frame.
Text must add a fact the voice doesn't say; pivots and questions are rare; "none" is allowed. Grounds
are this video's own footage, blurred (`_pictures`); charts sit on paper. Fonts are bundled
(EB Garamond, Roboto Condensed, OFL). Each scene writes `doc_NN_type.sfx.json` so the sound lands on
its animation. The page follows the same rule as every Frontier scene: everything computed from `t`.

### Sound design (`sfx.py`)

`cues(plan)` turns the finished timeline into sound events; every effect is synthesised with numpy
(band-moving noise, pitch-dropping sines, a small FFT room). `mix()` streams the voice in 5-second
chunks, adds the effects and the music bed from `assets/music/<style>/` (or a named track anywhere under
`assets/music/`: `look.sound.track` / `FRONTIER_MUSIC`), levels the bed against the voice
(`music_rel_db`, quiet passages lifted up to +6 dB), ducks it under the voice, and `master()` brings the
whole soundtrack to -14 LUFS (two-pass loudnorm, linear) in `_voice_sound.wav`, which `_final_mux` takes in
place of the narration. `look.sound.intro_s` lets the opening carry the music: `intro_db` over the first `intro_s` seconds, then `after_db` (or "off") for the rest, crossing over in `intro_fade_s`.

### Vox style scenes inside a video (`vox.add_to_timeline`)

Claude picks a few 7–14 s moments (one per ~2.5 minutes) best told as collage; each gets its own
little script and subtitles, `plan_beats` directs its shots, `make_assets` draws cutouts with a real
Wikipedia photo as reference (one stage shared by all moments), and the rendered beats are joined
into `motion/vox_NN.mp4`. The look comes from `assets/vox/defaults.json` unless the style has `look.vox`.
Real people keep their faces (no eye bars unless an element asks `redact` for an anonymous stand-in);
image prompts never carry hex codes (`_nohex`/`colour_name` — models print them); cutouts are only the
subject; filler words never become a card; words sit above the pictures; a card is centred on its x,y like
every other element (`place` measures it once it has its words); the camera never goes closer than 2x (1.6x
over a photograph — the stage and pictures are printed at screen size); `keepInView` keeps every card
readable from the moment it lands. `_draw` uses Algrow's image model first when there is a key
(`VOX_IMAGES=wavespeed` to keep WaveSpeed), accepting its transparent PNGs directly.

### Providers

`_voice_provider(style)`: the style's `voice.provider`, then `VOICE_PROVIDER`, each only if its key
exists, then the first of Algrow → WaveSpeed → ai33 with a key. WaveSpeed voice =
`wavespeed.voiceover()` (ElevenLabs v3 with timings, subtitles from the alignment).
**Voice picks and your own voiceover** (`voices.py`). The app's Voice step lists each service's voices with samples
(`voices.library`: ai33 `GET /v3/voices?provider=elevenlabs|minimax|clone` — every page repeats ElevenLabs' 21 presets,
dropped after page 1; Algrow `/api/voices`; WaveSpeed = `assets/voices/elevenlabs_presets.json`). A voice picked for a
channel lives in `voice_picks.json` and `styles.load_all()` lays it over the style's `voice` block in memory
(`voices.overlay`; variants take their channel's pick) — never edit a style file to change a user's voice, and never ship
`voice_picks.json` or `uploads/` (both in `.shipignore`). An uploaded recording is kept in `uploads/voiceovers/` at -16
LUFS; `run_pipeline(byo_audio=…)` → `voices.use_own` copies it to `audio.mp3`, writes `voice.own`, transcribes it with
whisper (a pasted script keeps its spelling) and the normal channel pipeline runs on it; `generate_voiceover` hands back
the recording whenever `voice.own` is there. A job switched between a recording and an AI voice is made again from scratch.
`_image_provider()`: `IMAGE_PROVIDER` if its key exists, else Algrow → WaveSpeed (Seedream 4,
`_wavespeed_image_gen`) → kie.

---

## Making it yours — the loop

Every change, however small, goes: **change → check → preview → look.**

```bash
python check_templates.py               # did anything break? (seconds)
python preview.py <name> --no-open      # render only that animation (~10 s)
python preview.py --all --no-open       # every animation, in this channel's look
```

`preview.py` writes `preview/<name>.mp4` and `preview/<name>.png` (a late frame).
**Open the PNG with your Read tool and look at it before telling the user it's
done** — you can see what you built. To judge motion rather than layout, pull a
few more frames: `ffmpeg -ss 0.8 -i preview/<name>.mp4 -frames:v 1 a.png`.
`--all` also writes `preview/_all.png`: every animation on one labelled image.

### Adding an animation

An animation is a template: a JavaScript function named `T.<name>` inside the
page template in `motion.py`. **All four steps are required:**

1. **Write it** next to the others. Build elements with `mk(tag, className, html)`,
   then give each one its behaviour over time with `add(node, t => { ... })`.
   Start by copying the closest existing one — `T.quotemark` is a compact example.
2. **Register it in `TEMPLATES`** (motion.py). An unregistered name does not
   error: the engine silently swaps in a different animation
   (`TEMPLATES[index % len(TEMPLATES)]`), so a forgotten step looks like "my
   animation never shows up".
3. **If it shows a list** (`SCENE.items`), add it to `_NEEDS_ITEMS`, so a scene
   that arrives without items falls back instead of drawing an empty layout.
4. **Describe it in `prompts.MOTION_MINUTES_PROMPT`** — one line like the others:
   name, when to use it, its fields. That is how the scene designer learns it
   exists. Skip this and it works in `preview.py` but never appears in a video.

**The rule that breaks most new animations:** every frame is a screenshot taken
at time `t`, in any order. Everything on screen must be computed from `t` alone.

- No CSS `transition` or `@keyframes`, no `requestAnimationFrame`, no
  `setTimeout`, no `Date.now()`.
- No `Math.random()` — use `rnd()`, which is seeded, so a scene draws the same
  way every time it renders.

| helper | what it does |
|---|---|
| `seg(t, start, dur)` | 0 → 1 across a window — `seg(t, .4, .6)` rises from 0.4 s to 1.0 s |
| eOut(p), eBack(p), eInOut(p) | easing curves for that 0 → 1 |
| `lerp(a, b, p)` · `cl(x, a, b)` | interpolate · clamp |
| `headline()` · `sub()` · `hand()` · `fit()` | title, subtitle, handwritten note, auto-size text |
| `SCENE.title` · `SCENE.subtitle` · `SCENE.items[{label, text, icon}]` | the content |
| `SK.ink` · `SK.ac[0..4]` · `SK.tf` · `W` · `H` | channel ink, accents, title font, frame size |

### Adding a look

A *look* is a skin — a ground plus palette — in `SKINS` in motion.py. Copy an
existing entry, keep every key it has, change the values, then name it in a
channel's `look.skins`. A channel's font and accents come from its style file,
not the skin, so the same skin reads as a different channel in each.
Check it with `python preview.py --all --style <channel>`.

The sticker library (`assets/cutouts/`) includes a few faith-specific pieces —
a Bible, drawings of Jesus, a church (`NICHE_CUTOUTS` in motion.py). They are
never used to fill a gap: a scene only gets one by naming it. So a faith
channel's prompts can ask for them, and no other channel ever sees them. Keep
any sticker you add for one niche in that set too.

### Changing something

Say what's wrong in plain words and point at it ("the yellow bar is too thick on
the highlight"). Find it, change it, run the loop. One trap: a finished video's
graphics are cached. To see a change in an existing video, tick **Redo
everything** in the app, or delete `output/<channel>/_work/<slug>/motion/*.mp4`.

### Fixing ONE video: the timeline editor (`timeline.py`, `editor.html`)

When the user wants to change a finished video (not the style), point them at **✂ Edit timeline** on the video's
card in the library (`/editor/<slug>`). It shows the video as tracks: picture (every slot of `plan.json`, with a
frame), text labels (`overlays.json`), captions (`subs.srt`), the voice's waveform, the chapters. They can drag a
cut, delete or swap shots, edit a label or a caption, pick another shot from the footage this video's watcher
already logged (Replace…), or tell the **AI editor** beside it what is wrong ("this shot doesn't fit, show the
control room", "the date on this graphic is 1970"). Claude turns that into operations; the slow ones (cutting a
new shot, a new YouTube search, drawing a picture, redrawing a graphic's words) go into a queue with a time
estimate, each changed slot is rendered on its own so the preview plays it, and **Render video** assembles the
video again with the engine's own assembly — untouched segments come from `segments/`, nothing is paid twice.

How it works, when you need to change it:
- Every change keeps the narration's clock: a slot only gives its time to a neighbour, so the length and every
  untouched slot stay put. Ops address slots by the moment they cover, not by index (`run_ops`).
- `_timeline/base.json` = the plan the finished video shows (what "changed" is measured against);
  `_timeline/segs.json` = the plan the files in `segments/` match. At render `_reconcile_segments` moves each cached
  `seg_NNN.mp4` to its new slot number and deletes the rest. A segment of the wrong length is rendered again.
- Previews and redrawn graphics run in a child process (`python timeline.py previews|graphic …`) because the
  engine keeps per-video settings in module globals and the app may be rendering another video meanwhile.
- The render goes through the app's own queue (`_run_spec`, `spec["timeline"]`), so it never runs beside another
  render of the same video. `run_spec.json` (written for every new job) gives it the job's Options switches; the
  presenter is laid in again from its cached clips. The previous video is kept as `_timeline/before_last_render.mp4`.
- Graphics whose words can be redrawn: docgfx graphics (`doc_*`), chapter cards (not kit chapters) and plain maps
  (not satellite zooms). The rest can be replaced, deleted or retimed.
- A video rendered on the farm comes back without its pieces: the render refuses rather than fill slots with black.
- The queue: every slow change (a new shot, a picture, a redrawn graphic, previews) waits in the editor's Queue panel
  with its place and time left; Claude reading a message is in it too. Anything sent while the video renders is kept
  (`defer`) and runs when the render ends (`release_deferred`). "Render automatically when the queue is done"
  (`set_auto_render`, one shot) starts the render by itself once the queue is empty.
- Where a new shot comes from: first the clips already downloaded for this video that it does not show
  (`local_clips` — instant, no YouTube), then the shots its watcher logged (cut from YouTube, ~30–60 s), then a new
  search (~2–3 min). When YouTube refuses the computer ("Sign in to confirm you're not a bot") the task stops at once
  with that reason — before the watcher is paid for anything.
- Measured times: a cut, delete, swap, label or caption is instant (+ ~3 s preview); Claude reads a message in
  6–8 s; a downloaded clip ~10 s; a logged shot ~60 s; a new search 2–3 min; an AI picture ~40 s; a graphic redrawn
  ~80 s; the render ≈ 60 s + 1.3× the video's length (a 3.5-min video took 3–6 min).
- A render stopped from outside (memguard, Ctrl+C, closing Frontier) puts the library video back; one killed hard
  leaves `_timeline/rendering`, and the next time the editor opens `heal()` puts the video back.
- Keeping the computer usable (a render + Chromium + several other apps once froze a 24 GB Mac): the render, the
  previews and redrawn graphics run as child processes at low priority; each waits until `FRONTIER_MIN_FREE_MEM` %
  of memory is free (default 25), a render refuses when a disk has less than `FRONTIER_MIN_FREE_DISK_GB` free
  (default 8 — the system disk counts, macOS swaps there), and renders hold one machine-wide lock
  (`FRONTIER_RENDER_LOCK`, default `~/.frontier/render.lock`) so only one runs at a time.

## Customising further

The user owns this code. When they ask for something the style file cannot
express, change the engine — but read the file first, because most of it is
load-bearing in ways that are not obvious:

- **`make_video.py`** — the pipeline: script → voice → pictures and footage → graphics →
  scenes on the words → timeline → sound → mux. Also the three text treatments of the classic look
  (`_render_cardtext_segment`, `_render_slit_segment`, `_render_highlight_segment`).
- **`features.py`** — the Options switches and the key each needs.
- **`youtube.py`**, **`docgfx.py`**, **`sfx.py`** — YouTube footage, the Documentary graphics, sound design.
- **`maps.py`**, **`headlines.py`**, **`photofx.py`**, **`vox.py`** — scenes placed on the words.
- **`motion.py`** — the classic Chromium scene engine: ~27 animated templates, Font Awesome icons,
  the skins. Every scene must set `window.__ready` and answer `window.renderFrame(t)` deterministically.
- **`prompts.py`** — engine prompts only. Channel voice is in `styles/`.
- **`app.py`** + **`ui.html`** — the local web UI. **`styles.py`** loads `styles/*.json` into the engine.

### Two verification tools — use them, don't skip them

```bash
python check_templates.py     # renders every motion template, reports real JS errors
python check_video.py <slug>  # checks a finished video: cadence, clip repetition, language, levels
```

`check_templates.py` catches a broken scene in seconds. Without it, a one-line
mistake in a template shows up as "the browser didn't start" after a four-minute
timeout, four retries deep.

### Things that will bite you

These are all real, all found the hard way, all still true:

- **`drawbox` does not animate.** Its geometry is evaluated once at init. To
  move a rectangle over time, use `overlay` — its `x`/`y` *are* re-evaluated per
  frame. Also `drawbox h=0` means *full height*, not zero.
- **ffmpeg colour sources drop alpha.** `color=0xF2D027@0.8` produces `yuv420p`,
  which has no alpha plane, so the `@0.8` is silently discarded and you get a
  solid block. `format=yuva420p` must be inside the `-i` string; adding it later
  in the filter graph is too late.
- **Don't animate a CSS transform on a text layer.** A fifth of a pixel per
  frame makes Chromium re-rasterise the glyphs, and the type crawls. Move the
  background and the decoration; leave the type pixel-locked.
- **A slow `crop` offset judders** because crop takes an integer, and `zoompan` shakes on slow
  zooms too (it snaps its crop to whole pixels). For a smooth push use `perspective` with
  `eval=frame` — see `_zoom_vf` and `_render_footage_segment`.
- **Ask video models for times as `"MM:SS.s"` strings.** Asked for seconds, Gemini returns
  numbers that drift by minutes on long videos.
- **Black bars hide cuts.** Pixels that never change make two different shots correlate; `_cuts`
  ignores them. Detect cuts on the section itself, not on a frame grab.
- **yt-dlp without a JavaScript runtime** silently gets fewer formats. `youtube.ytdlp()` adds
  `--js-runtimes node` when Deno is missing — keep that.
- **macOS and Windows folder names are case-insensitive, Linux's are not.** `assets/music` and
  `assets/Music` are the same folder on a Mac and two folders on a server — keep names lower case.
- **Size text by measuring it,** not by counting characters. `_fit_one_line()`
  asks the real font. A 21-character line at 168px is 2124px wide — it wraps,
  and whatever you sized to hold one line now has two.
- **Stock footage is matched per ~15-second window, on purpose.** One search
  per minute let the first thing a minute mentioned fill all sixty seconds —
  a script that opened in a parked car showed nothing but cars. Keep
  `BROLL_WINDOW_S` small, and when a window's clip is spent let the slot
  take an atmospheric shot rather than the NEXT window's clip, or the whole
  video runs one window ahead of the voice.
- **Always give text I/O an explicit `encoding="utf-8"`.** Windows defaults to
  cp1252: a subtitle file written without it is read back by libass as UTF-8
  and every curly quote and dash turns to garbage, and one character outside
  cp1252 crashes the write. Every `read_text`, `write_text`, `open` and
  `subprocess.run(text=True)` in the engine already passes it — keep new code
  the same. Same for `Path.replace()` over `rename()`: rename refuses to
  overwrite on Windows.
- **Caching hides fixes.** Rendered mp4s, `scenes.json`, the Pexels ID registry
  and the browser all cache. Confirm a change against an extracted frame or a
  measured number, never by re-reading the code.

---

---

## Writing a style file

`look.accent` wants at least four colours: the engine reads the third and fourth
as "good" and "warn" in graphics scenes. Fewer than four now wraps round instead
of crashing, but give it four — the shipped channels carry five.

A story channel adds these to `look`: `character` (the cast, copied word for word
into every image prompt), `character_image` (a picture under `assets/`, sent as the
reference image on every still — see "The main character's picture"),
`placement: "story"` (every still sits on the words it was drawn for, in order, once),
`scene_prompt` (the channel's own storyboard prompt; tokens `[INSERT CHANNEL HERE]`,
`[INSERT COUNT HERE]`, `[INSERT SCRIPT HERE]`), `captions` (`size`, `upper`,
`outline`, `line_chars` — the caption is half the frame in a story video),
`zoom: "alternate"` (one still pushes in, the next pulls out), `dust: false` /
`vignette: false` for a clean drawn look, and `encode` (`{"preset": "slow", "tune":
"animation", "crf": 18}`) — a fast encoder makes flat drawn colour swim during a slow
zoom, so a drawn channel pays roughly three times the final encode time for a steady
picture. Every still zooms through `perspective`, not `zoompan`: zoompan snaps its crop
to whole pixels and visibly shook (see `_zoom_vf`). In `pacing`: `graphics: false` (never a
graphics scene — the mix is locked to pictures by `_lock_mix`) and `photo_every_s`
(one new still per that many seconds of narration). `pacing.mix` ships the channel's
own slider positions; the UI shows those the moment the channel is picked, and hides
the sliders altogether for a `graphics: false` channel.

`look.reference` points at an image under `assets/` — the card in the UI shows it,
so a channel looks like what it makes.
`look.sample` points at a video under `assets/` (the three shipped channels' samples are in `assets/brand/`) —
the card plays it muted instead of the picture, and **Watch sample** opens it with sound (`/sample/<style>`
in app.py, sent with range support). A 10-second clip or a full one-minute video both work. When a
buyer's own channel renders a video they like, offer to make it that channel's sample.

## Styles with their own visuals engine

`look.visuals` names the engine. "scenes" and "quotes" are built in; any other name is a
module in this folder — `"visuals": "vox"` runs `vox.py` for a whole video in paper collage. The hook is
`_visuals_plugin()` in make_video.py, and a module provides:

- `prepare(engine, script, job, style, force)` — runs beside the voiceover (pictures);
- `assemble(engine, job, mp3, srt, style, force, burn_subs)` — builds `video.mp4`;
- optionally `voiceover(engine, script, job, style, force) -> (mp3, srt)` — its own voice.

`engine` is make_video itself, handed in (an import would load a second copy when it runs
as `python make_video.py`). A pasted script is marked with `script.pasted`, so the length
check never swaps a 20-second script for a freshly written one.

## Scenes on the words: maps, real headlines, real photos, collage

These modules put their own scenes into a video exactly where the narration calls for them:
**MAPS** (`maps.py`) — a map whenever a place that matters is named — and **HEADLINES**
(`headlines.py`) — the real article behind a claim, on screen, the line highlighted.
`_with_scene_dlcs()` in make_video.py runs every module in `SCENE_DLCS` that is present,
right after the opening caption is placed, each handing the graphics timeline back with its
scenes added (maps first, then pages). A regular graphic in the way gives way; the opening
caption and a scene another DLC placed never do. Options has one switch per DLC
(`set_scene_dlcs`). A failure inside one is logged and never costs the video. `vox` runs only when Options → Vox style
scenes is ticked (`_FEATURES`).

`README-MAPS.md` and `README-HEADLINES.md` explain each — what Claude picks, the looks, the
per-channel `look.maps` / `look.headlines` settings. `python maps.py check` and
`python headlines.py check` report errors in seconds; open `preview/_maps_check.png` /
`preview/_headlines_check.png` to see the result.

**PHOTO FX** (`photofx.py`, third in `SCENE_DLCS`) adds real pictures, and has three switches in
Options. *Photo spotlight*: a real photo of a named person, place or moment — the camera pushes in
on the cut-out subject while the rest darkens and blurs (`spot_NN.mp4`). *Real objects*: real things
cut out of their photos, flying in over a blurred ground in their own colours with a drop shadow —
solo, a crown dropping onto the winner, a pair, a row (`objects_NN.mp4`). Both are scenes like maps
and pages, but `_mutes_captions()` keeps the captions and the dust on them: they are pictures, not
graphics. *Depth pop* is not a scene: `_render_astro_segments` asks `_depth_dlc()` which photo slots
get it (every third AI still of a person or a vehicle — `photofx.depth_subjects` has Claude look at the
stills first, because a lifted steering wheel, phone or plate looks wrong), and `_depth_segment()` renders
the subject lifted off with a keyline, slowly growing while the background pulls back (eased in and out,
never quicker than over 4 s) — falling back to the plain zoom whenever it cannot. Cutouts
come from WaveSpeed's background remover ($0.004, `WAVESPEED_API_KEY`) — or kie.ai's Recraft remover when WaveSpeed is below its reserve or `PHOTOFX_REMOVER=kie` (`removebg.py`, which also hosts reference pictures on kie.ai when WaveSpeed cannot), photos from Algrow's free
image search and Wikimedia Commons, and Claude chooses by eye — never by recognising a face; who is
in a photo comes from its caption. `README-PHOTO-FX.md` has the per-channel `look.photofx` settings;
`python photofx.py check` tests layers, ffmpeg and both scenes offline (`preview/_photofx_check.png`).

## The main character's picture

Algrow takes a reference image only as a public http(s) link — its docs say so, a
base64 data URI comes back HTTP 400, and there is no upload endpoint. So:

- `character_image_path(style)` — the picture picked in Options for this job
  (`set_character_image`, reset every run), else the channel's `look.character_image`.
- `host_image(path)` — uploads to catbox.moe, falling back to uguu.se (files expire
  after a few hours), and caches the link by the picture's sha256 in
  `assets/characters/hosted.json`; it re-uploads only when the link stops answering.
  catbox drops connections that use python-requests' default User-Agent, which is
  why every call sends `_HOST_HEADERS`.
- `_character_refs(style)` is resolved once per job in `generate_astrology_visuals`
  and passed as `ref_urls` to every still. gpt-image-2 was tested against
  nano-banana-2 with the same reference: it keeps the character and follows the
  composition (a window over the sink, a figure on a phone) better, at a third of the price.
- Options lists `assets/characters/*` (`GET /api/characters`). An upload
  (`POST /api/characters`) is saved as PNG, at most 1600 px, and
  `describe_character()` writes `<name>.txt` beside it with Claude vision and
  `prompts.CHARACTER_DESC_PROMPT` — the words the storyboard repeats in every prompt.

The storyboard (`_storyboard`) is drawn in parts of `STORY_CHUNK_FRAMES` frames
(36) so a long video never asks for more JSON than a model returns intact, and it is
never padded with repeats. `_build_story_plan` times each still with `_story_times`:
the subtitle words get times by sliding through their cue, the frames' words are
aligned against them with difflib, and each still starts where its words are spoken.
`story_times.json` beside `plan.json` lists every still's start and its narration, to
check the timing by eye.

## The mix and the description

`set_mix(ai, stock, gfx)` in make_video.py holds one job's visual mix as three
percentages. The UI no longer shows sliders: `_features_mix()` derives the mix from the Options
switches (a switched-off source gives its share to the rest; YouTube and stock share the footage share). `MIX_DEFAULT = (26, 42, 32)` is what the tool did before the sliders
existed, measured off a finished video, and while the mix equals the default every
derived value falls back to the channel's own settings — so a default run is
byte-for-byte the old behaviour. From the mix come: `_mix_stills_per_min()` (how many
AI stills to generate), `_mix_pexels_pool()` (how much stock to fetch),
`_mix_seg_dur()` and `_mix_every_min()` (how long a graphics scene runs and how often),
and `_mix_punch_every_s()` (the card/slit/highlight treatments). Both plan builders
then fill each slot with whichever kind is furthest behind its share, so the numbers
hold for the finished timeline, not just for the pools.

If someone asks for more than 60 % graphics: a scene is capped at ten seconds
(`MOTION_MAX_DUR`), so that is the ceiling the engine can honestly reach.

`generate_youtube_meta()` writes `youtube.txt` + `youtube.json` after the video.
Chapter timestamps are found by matching Claude's "first_line" against the SRT
(`_line_at`, then `_sentence_start` snaps to where the sentence begins) — never ask a
model for timestamps directly, it invents them. Source links are checked with
`_live_url()` and dropped when dead. The description and the chapter titles follow
the video's language, not the interface's.

## When they ask about rendering in the cloud (`farm/`)

Frontier can rent machines and render on them instead of the buyer's computer —
one pod per video, each switching itself off when done. It is part of the core;
the full guide is `README-RENDER-FARM.md` and the settings are in `.env.example`.

**Say the honest thing first.** People expect the cloud to be faster and it is
not: a rented core is slower than a recent laptop's, so one video takes *longer*
on a pod. What the farm buys is their computer back, five videos at once, and a
datacentre's connection for the footage downloads. Someone making one video a
week should stay local — tell them so.

**Warn them about the Claude bill.** At home the scripts and edit decisions go
through their signed-in Claude Code, free. A pod has no login, so they become
paid Anthropic API calls. `farm/` writes the script on their own machine for
exactly this reason (`write_script_here`), but the director, footage picking and
graphics still cost. Point them at their Anthropic dashboard after video one,
and at `CLAUDE_PROVIDER=kie` if it hurts.

**Setting it up**: a Cloudflare R2 bucket and its S3 token, a RunPod API key, and
`ANTHROPIC_API_KEY`. Then `python -m farm.farm check` — it round-trips the bucket
and tests the RunPod key and rents nothing. Never let them skip it.

How it fits together, if you are asked to change something:

| | |
|---|---|
| `farm/farm.py` | On their Mac: `check`, `queue`, `run`, `status`, `pull`, `kill`. `run_queue()` is shared with the app's buttons — change it once, both follow. |
| `farm/boot.py` | The first thing a pod runs, handed over base64 so no shell quoting can mangle it. Standard library only: nothing is installed yet. |
| `farm/provision.sh` | Installs ffmpeg, node, Chromium and the packages. Skips itself on a pod built from `farm/Dockerfile`. |
| `farm/runner.py` | The render itself, then upload, then switch off — the last one in a `finally`, plus a watchdog thread. |
| `farm/s3.py` | R2/S3, signed by hand so nobody has to install boto3. **Run `python tools/check_sigv4.py` if you touch it** — it checks the signing against botocore's, on keys with spaces and Czech characters, which is what breaks first. |
| `farm/state.py` | `youtube_used.json` across pods: master in the bucket, each pod writes only its own additions, the Mac folds them in. |

Traps, all real:

- **The pod has no Claude Code.** `farm/config.py POD_FORCED` pins
  `CLAUDE_PROVIDER=anthropic`; without it every call waits to discover the CLI is
  missing before falling back.
- **Slugs must match the engine exactly.** The Mac names the bucket key, the pod
  names the folder. `farm/spec.py slugify` uses `make_video.slugify` and copies it
  faithfully — digest included — when it cannot import it. Drift means the Mac
  fetches a video that is filed under another name.
- **Never let the code bundle carry `.env`.** `BUNDLE_SKIP` in `farm/farm.py` keeps
  it, and the used-footage files, out. Keys reach a pod through RunPod's encrypted
  environment, never the bucket.
- **Bring-your-own voiceover cannot work on a pod** — it names a local file.
  `spec.problems()` refuses it rather than failing an hour in.

---

## When they ask about updates

New versions ship at **https://whop.com/frontierhq/frontier-access/** — that is
the only place. They arrive as an update pack: a folder holding `update.json`,
a `files/` tree and its own copy of `update.py`.

Install one by running it FROM the pack, pointed at this folder:

    python <pack>/update.py <pack> --into <this folder>

Never copy the files over by hand. The pack knows what each file looked like in
the version they are on, so `update.py` can tell "they never touched this,
replace it" from "they edited this, leave it alone". An edited file is never
overwritten: the new version lands beside it as `<name>.new` and is reported as
a conflict. Everything replaced is copied into `.frontier/backup/<timestamp>/`
first, and `.frontier/version` records what they are on.

When it reports conflicts, that is the job to do next: open each `.new` beside
the user's file and merge THEIR changes with the new ones — their customisation
is the reason they bought this, so it wins any tie. Delete the `.new` file once
it is merged.

`.env`, `styles/` and `output/` belong to the user and are never in a pack, so
their keys, their channels and their videos are untouched either way.

---

---

## Tone

Answer in the user's language (English unless they write in another). Be brief. When they ask for
a change, make it and show them the result — don't explain the architecture unless they ask. Never
show or repeat API keys.

### LOOK KITS — eight more complete styles (`kits.py`, `frames.py`, `legend.py`; 2026-09-20, reworked 2026-09-21)

Eight channel styles that look nothing like each other, each a whole design system: `dossier` (true crime — typed
alerts, red crosshairs, gold serif names, typewriter captions at the bottom, footage as EVIDENCE-stamped prints on a
chart under a torch beam), `kinetic` (essays — pop captions in Kode Mono, clips pinned to a chalkboard with the line
in chalk, chalk icons that draw themselves (`doodle`), white line-drawn stills that sketch on (`look.reveal:
"sketch"`), phone cards, comments), `atlas` (cartoon history — TIME MACHINE bar, flipchart, wristwatch, paint wipes,
a sunburst title card, every other still set in motion by Seedance via `animate.py` (`look.animate`), comic
captions), `deep` (military mysteries — stencil dates, sonar, cutaways, the map room, footage inside a teal monitor
with black bars cropped away, small caps captions), `frontline` (a kit with no shipped style since NEWS was retired on
2026-10-10 — heat maps, arrows, boxed labels, broadcast lower thirds, tickers, a dated timeline, footage in a navy
news band), `legend` (the story in the star's
OWN cloned voice: a real interview clip opens the film with its own subtitles, `legend.py` clones it on Algrow and the
script continues in the first person), `hustle` (make-money — one 2D character in every drawn picture, footage on a
blue grid stage, real 3D props, real objects on a cork board, real platform pages as headlines, big pop captions)
and `tape` (NOT shipped — `.shipignore` keeps `styles/tape.json` and `assets/kits/tape.js` here; a dark studio: clips in a player window with the channel plate, subscriber counters
with a curve, posts as cards, upload timelines, quotes, versus, pill captions with the spoken word in red).

How a kit style is wired: `look.graphics: "kit"` + `look.kit: "<name>"` routes the graphics step to `kits.py`
(scene JS in `assets/kits/<kit>.js`, fonts embedded from `assets/fonts/`, generated grounds attached as data URIs by
`_with_props`); the director offers that kit's scene types (`director._graphic_tool`); `look.captions.mode` picks a
caption mode (`cluster | typewriter | shout | pop | comic | pill | stack`, or `captions.off`) in `_build_burn_ass_kit`
(`stack` = kinetic typography: one event per spoken word holding the whole block, words to come transparent);
`look.labels` (a dict) skins the director's text labels per kit in `_overlay_ass_kit` (corner, fonts, box/rule,
entry) so no two styles share a corner; `look.cinema.frame` picks the footage treatment in `frames.py` (`blurfill |
print | page | stage | crt | monitor | news | paper | player | board`, every `frame_every`-th shot; `cinema.ground`
swaps the generated ground under `stage`); grounds are drawn once by gpt-image-2 into `assets/kits/frames/gen_*.jpg`
(chart, stage, monitor, wall, cork, grid, sketchboard, newsdesk, studio, titlewall); `look.photofx.ground` lays real
objects on one of them; `look.avatar` gives the channel its own presenter (`avatar.py`; HeyGen by default, see
below); `look.style_image` rides along as a STYLE reference on every still; `look.footage_taste` steers the
stock searches; `captions.mute_under_frames` keeps captions off the news band (cinema writes `frame_mutes.json`);
`_denoise_voice` cleans a hissy read (floor above -55 dBFS) with anlmdn; `look.maps.skin` may be `chart | twotone | heat | cartoon` (maps.py SKINS + `deco` in
map.js); new sounds in `sfx.py` (`typekey`, `boing`, `ping`, `sting`, `cash`, `pop`, `hum`).

Traps: a JPEG ground is full-range — `frames.GROUND_IN` converts it before anything is laid on it, or the final
subtitles pass dies with "Invalid argument"; drawtext text goes through `frames._dt()`; an ASS time is `h:mm:ss.cc`
(`frames._ass_t`); a scene whose `frame(0)` throws must still set `__ready` (kits.py catches it); replacing a function
by slicing between two `def`s deletes everything between them — `grep ^def` after; kit fonts are loaded before
`build()` (a lazily loaded face makes `fit()` measure in the fallback font); a flex container eats the spaces
between text runs (type into one inner span); `_clip_is_black` drops stock clips that are black throughout.

Check them: `python kits.py check` (one frame of every scene type), `python kits.py preview <kit>` (mp4 + png per
scene in `preview/kits/`), `python frames.py <kind> <clip.mp4>`, `python maps.py show "Ukraine" --skin heat`.

### HeyGen presenter (heygen.py) — the default for every style
HeyGen Avatar IV draws the presenter through HeyGen's MCP server (`heygen.py`: OAuth 2.1 + PKCE back to
`/api/studio/heygen/callback`, tokens in `~/.frontier/heygen.json`, MCP over streamable HTTP,
`create_video_from_image` + `get_video`). Routes: `GET /api/studio/heygen`, `POST …/connect`, `GET …/callback`,
`POST …/disconnect`. Measured 0.40 credits/s at 1080p; runs append to `~/.frontier/heygen_usage.jsonl`.

- **Who draws it:** `avatar.DEFAULT_PROVIDER = "heygen"`; `avatar.resolve_provider(asked, env=None, connected=None)`
  → `(provider, why)`. A style's own non-HeyGen `look.avatar.provider` is kept; otherwise HeyGen when connected, else
  Pruna (`WAVESPEED_API_KEY`), else Kling (`KIE_API_KEY`), else `""` (features shows "Connect HeyGen in Models & Keys
  (or add WAVESPEED_API_KEY for Pruna)" and the presenter is off). `make_video._maybe_presenter` resolves once per video
  and logs the line. The farm passes `connected=False` (a pod never holds the sign-in).
- **Fallback per clip:** `render_window` falls back to Pruna, then Kling, when HeyGen fails; its meta keeps
  `asked_provider` beside `provider` and the cache matches either (`_same_service`), so a fallback clip is reused on a
  re-render instead of bought twice. The default chain (HeyGen, Pruna, Kling) counts as one service for the cache: a
  clip Pruna drew while HeyGen was not connected is still reused once it is (timeline edits promise "nothing is paid
  again"); the log names who drew it — delete the clip to redraw it on HeyGen.
- **Hosting:** `avatar._host` = WaveSpeed upload → kie upload → keyless `_host_public` (farm bucket, litterbox, uguu,
  catbox; cached in `<job>/_hosted_public.json`), so HeyGen alone is enough. `make_video.host_image` is image-only.
- **Prices and estimates:** `avatar.usd_per_second(p)` (HeyGen = measured credits/s × $0.048),
  `avatar.presenter_plan(minutes, intro_s, count, per_min, window_s)` — per_min styles (WORKSHOP 18 s/min, 11 s
  windows) are priced on their pace, not the intro; `studio/js/draft.js avPlan` and `pages/avatars.js presenterPlan`
  are the same arithmetic. `avatar.presenter_info(style)` is what `/api/avatars` returns.
- `angles()` locks the shared set-up folder with `avatar._FileLock` (fcntl on macOS/Linux, msvcrt on Windows).

---

## Short-form studio (`shorts*.py`, `#/shorts`)

AI-presenter shorts, 9:16, for any niche: the character first, then a niche's topic (value videos, no product) or a
product, N videos out (Robin 2026-10-22: "short form by neměl začínat produktem, ale charakterem"). The user guide is
README-SHORTS.md (steps, tiers, costs, keys, compliance). A batch is set up on the page, and each video then runs
through app.py's normal queue as a spec with `kind: "shorts"`, one job at a time like every other video.

- **Topic batches** (no product): `new_batch(mode="topic")` → `set_character` (kept, not drawn) → `set_topic` +
  `topic()` = `shorts_brief.analyse_topic` writes a TOPIC CARD into `product/product.json` with `kind: "topic"`
  (same shape as a product card, + `niche`, `niche_name`, `topic`, `notes`, `guardrails`), then `cast()` draws the
  kept character in the card's first `usage_scene`. Every later step reads the card like a product card;
  `shorts_brief.is_topic(p)` switches the product wording off (`TOPIC_SWAPS` + `_topical()` on the concept, judge,
  script and lint prompts — `tests/test_shorts_topic.py` fails when a swapped line of those prompts changes), forces
  every video to the reach track at the length asked, `product: "none"` in every shot, the call to action the batch
  chose (follow / comment keyword → the reach CTA / link in bio / url / custom; "shop" → follow) and no "#ad"
  (`normalise_settings` derives `ad_label` from the card; the page never sends it).
- **Product batches**: `new_batch(files, …)` as before, or `add_product` on a batch that started with its character
  (earlier inputs move to `product/_previous/<time>/`, never deleted) → `analyse()`, which ends by drawing the kept
  character in the product's scene (`_cast_stored`).

**Where things are**

| File | One line |
|---|---|
| `shorts_common.py` | What every part agrees on: paths (`batch_dir`, `work_dir`), `dry()`, the word clock (`words_from_srt`, `load_words`), the shot record (`new_shot`), `Ledger` (costs.json + the budget guard), DRY stand-ins |
| `shorts_brief.py` | Claude: product card (`analyse_product`), characters (`suggest_personas`), concepts (`plan_concepts`: the creative director), script.json (`write_script` + `motion_craft`), the claims linter (`lint_script`), the reach / sell mix (`batch_tracks`, `track_seconds`), fingerprints (`remember_concepts`, `load_fingerprints`, `ban_reason`, `fingerprint_similarity`), helpers (`strip_tags`, `tts_text`, `typical_mix`, `formats_menu`) |
| `shorts/library.json` | v11: 31 formats (each with `track` reach/sell/both and `angles`) with beat plans for 20/30/45/60 s (beats name their motion `patterns`), shot grammar, 96 hooks (H51-H97 from the 95-reel study), personas, CTAs (`cta_patterns.reach` in 6 languages), disclosure strings, word budgets, `tracks`, `angles`, `vehicles`, `motion_patterns` (18 talk + 35 b-roll, prompt rules, split rule), `series_templates`, `ai_tells`, `director` (similarity weights, bans), `plan_30` |
| `shorts/niches.json` | 16 niches of value videos (health, inspiration, travel, relationships, money, food, fitness, beauty, parenting, productivity, home, tech, pets, mindset, career, facts): `formats` (best first, all from `shorts_brief.topic_formats()`), `regulated` (none / wellness = the health rules / finance), `scenes`, `demos` (frame-0 actions), `guardrails` (go into every prompt), `examples` (the page's placeholders) |
| `shorts/claims_rules.json` | The linter: 14 text rules × en/de/cs/es/fr/pl, 6 visual rules for prompts, structural checks, EU-authorised claims for 22 nutrients |
| `shorts/PLAYBOOK.md` | The craft the prompts follow (human-readable twin of library.json) |
| `shorts_shots.py` | `ENGINES` registry + `TIERS`; `plan_shots`, `make_persona_master`, `render_keyframes`, `render_clips`, `estimate_mix`, `estimate_script`, `shot_price`, `price`; smart routing (`smart_route`, `LIQUID_STEMS`, `SMART_LOSS`, `target_usd`); QA (face, label, black clip) |
| `heygen.py` | MCP client. Shorts call `talking_clip(..., aspect="9:16", expressiveness="high")`, `lipsync`, `upload_asset`; long form keeps the 16:9 default |
| `shorts_edit.py` | `assemble` → master + ad cut + teaser + poster + post.txt: timeline, punch-ins, ASS captions, music/SFX mix, −14 LUFS. `python shorts_edit.py <job> [--dry]` re-cuts one short |
| `shorts_voice.py` | The voice: `cast(persona, language, taken)` matches a library voice to the character (sex, age band, accent from the face, vibe; UGC/conversational over narrators) from ElevenLabs `/v1/shared-voices` (needs voices_read) → ai33's mirror → `assets/voices/shorts_voices.json` (shelf + `faces` pins, auditioned per face: priya → Arvy Grace, Aakancha, SaRa, Surabhi) → presets; searches cached 7 days in `~/.frontier/voice_library/`, 3 calls at once. `v4_settings`, `tidy_tags`, `extra_body`: what `_voice` sends |
| `shorts_room.py` | "Room sound": `voice_room(x, 48000, "off"\|"light"\|"more")`, pure numpy (no ffmpeg/scipy), same length + loudness, no delay. Only `shorts_edit._voice_track` calls it |
| `shorts_fire.py` + `assets/shorts/fire/` | The FIRE look (settings `look: "fire"`, 2026-10-14): split blocks — the shot shifted into the top half (`shift_tail`, face-aware), a white paper panel in the bottom half with a wine seam + sparkle, captions in a hand-drawn ellipse, ONE graphic per block (`objects`, `list`, `recipe`, `number`, `swap`, `product`, `comment`). `plan` = Claude director → `edit/fire_plan.json` (`normalize`: packaging → `@product`, clear liquids out, a comment keyword must be spoken, ≤ 65 % split, `"manual": true` plans are kept), `objects_for` = real objects (kie Nano Banana 2.1 on white + removebg, shelf `~/.frontier/shorts_objects/`), `render_overlay` = ONE 1080x1200 RGBA qtrle overlay at y=720 drawn by `overlay.html`/`overlay.js` (Instrument Serif/Sans woff2 + OFL in `fonts/`), `mark_bright` = a full-frame caption over a bright picture turns dark. Sounds: `assets/sfx/shorts/fire/` (Epidemic, from Frontier's packs). shorts_edit: `_fire_prepare`, `_fire_sfx`, `_fire_burn` (concat + overlay in one pass, then any ASS left single-input) |
| `shorts_ref.py` | "Copy a video" (settings `reference` {url, file "refs/…", changes}, 2026-10-14): `fetch` (yt-dlp, Apify fallback for FB/IG via APIFY_TOKEN or ~/ai-avatar-library/.env.local; local files copied), `analyse` (faster-whisper words + language, `scene_cuts` ≤ 4 s, `scene_frames` ≤ 18 pictures, Claude vision ANALYSE → `refs/<hash>/analysis.json`), `remake` (REMAKE prompt: same hook pattern/beats/scenes/pacing, our persona + language + CTA, claims rewritten, length capped at batch seconds + 5; `_ensure_cta` makes the last beat the chosen CTA), `plan_remake` → `shorts._plan_remake` writes the scripts through `shorts.write` (validated + linted). Upload: `POST /api/shorts/<id>/reference`. DM-only CTA: settings `cta.product: "dm"` → `shorts_brief.dm_only`, all tracks reach, `cta_patterns.dm` (6 languages) |
| `shorts_flow.py` | The Flow presenter (settings `talk_engine: "flow"`, 2026-10-14, the partner's Google Flow way; bake-off `~/.frontier-learn/shorts/flow/RESULTS.md`): every speaking shot = Veo 3.1 Lite takes on kie, ONE PER SENTENCE (`split_units`), each from another camera (`_angle_plan`: own keyframe, then close / side / wide via `angle_keyframe` = NB 2.1 edit → `shots/NN_<angle>.jpg`, the action + held props named), a camera never under ~2 s (`MIN_UNIT_S` 2.4 by `spoken_s` = words / `WPS`: short pieces join a neighbour ≤ 18 words; `MIN_SHOWN_S` 2.0: a piece still short keeps the camera before it, a take still short is said again with its neighbour as one take `talk_NN_<k1><k2>`), a shot's `payoff` {seconds, action} (remakes: `shorts_ref.silent_moments` → REMAKE prompt → `sc.clean_payoff`) asked after the line and kept whole after the last word in Veo's own sound, the line in the prompt (`enable_translation: false`), whisper WER check (re-roll once > 0.2 or > 2 st pitch off), ElevenLabs speech-to-speech onto the studio voice (`voice.json` voice_id; timing kept; OpenRouter has no STS — tested 10-14: re-timing Veo's picture to an OpenRouter voice-over needs 1.5–2× speed-ups, unusable; a failure raises FlowError — never a take left in Veo's voice — and a cached "native" take only redoes the voice; the take key includes the prompt text), cut by the voice's energy (`speech_spans`: pad 0.04/0.07, pauses > 0.18 → 0.08) → `flow/talk_NN[_K].mov` + `.json`, units joined into `talk_NN.mov`. `rebuild` lays the short on the new clock (`flow/voice.mp3`, `flow/words.json`, `flow/shots.json`; non-speaking shots keep their studio-voice piece) and `shorts._run` hands THOSE to the edit — the job's own voice.mp3/shots.json stay, their caches key on them |
| `shorts.py` | The engine room: `new_batch`, `set_character`, `set_topic` / `topic`, `add_product`, `analyse`, `suggest_personas` (product batches from before), `cast` (no choice = the kept character), `has_character`, `batch_mode`, `plan`, `write`, `enqueue`, `run` (the queue runner), `estimate`, `preflight` (+ `_picture_wallets_empty`: kie.ai and WaveSpeed both out of credit → refused before the voice is paid), `view`. `_voice`: Eleven v4 from ElevenLabs; through OpenRouter (`_voice_openrouter`, engine `openrouter:eleven-v4`, the same voice by its ElevenLabs ID, one srt cue per whisper word) when ElevenLabs refuses for credits/plan/key (`_eleven_refused`) or with `FRONTIER_SHORTS_VOICE_VIA=openrouter`; a voice made by either route counts as cached for the other |
| `voices_openrouter.py` (shared) | `voice_name` passes any ElevenLabs voice ID through (OpenRouter speaks library voices by ID, verified 10-14 on Jim + Piet against their ElevenLabs recordings); an ID OpenRouter does not know ("Unknown voice" on a 3-character probe) reads in `callum` with a warning |
| `shorts_api.py` | Flask blueprint `/api/shorts/*` (batches, niches, batch, character, topic, product, analyse, personas, cast, plan, script/<n>, estimate, run, media), registered in app.py after studio_api; `_same_origin()` on every mutating route |
| `studio/js/pages/shorts.js` + `studio/css/shorts.css` | The 4-step page — Character → Niche & topic (value videos, or "Promote a product") → Scripts (settings + the scripts) → Video (budget + Make) — and the batch view; `SA` holds every server call. A batch from before opens on the same steps (its product, its drawn character) |
| app.py · studio_api.py · `progress/stages.js` | `RUNNERS = {"shorts": …}` in `_run_spec` and the JOBS `shorts` flag · library rows `kind`/`aspect`, `_Pricing` reads costs.json · `STAGES_SHORTS` |

**Data contracts** (all JSON written atomically with `sc.write_json`, utf-8)

- `OUTPUT_ROOT/shorts/_batches/<id>/batch.json`:
  - `mode` topic|product (`shorts.batch_mode`: the card's kind decides once there is one), `character` {source
    library|upload, avatar_id | upload_sig (photo in `persona/upload.jpg`), name, gender, archetype, setting, voice}
    (the Character step's kept choice; a new face drops `persona`), `topic` {niche, topic, notes, at}.
  - `input` {text, url, offer}, `product` (= `product/product.json`; a topic card when `kind` is "topic").
  - `personas` (the suggestions) and `persona` {source library|generated|upload, avatar_id, image "persona/master.jpg", voice {provider, voice_id, name, preview, auto?}, voice_cast {reason, alternates[≤3], source, searched, wants, lang, at}, voice_hint, accent, setting, gender, look}. `voice.auto: true` = Frontier matched it (re-matched for a new face or a new language); no `auto` = the user's pick, which every re-cast keeps. `shorts.recast_voice(batch)` matches one again on request.
  - `settings` {count, seconds, language, formats ["auto"|ids], cta {kind bio|shop|comment|url|custom, text, product show|dm}, caption_style, look classic|fire, talk_engine standard|flow, reference {url, file, changes}, voice_room off|light|more (default light), music, ai_label, budget {tier lean|standard|smart|pro|premium (new batch: `sc.DEFAULT_TIER` = smart; the page carries the last batch's cap over but not its tier), usd_per_video (0 = tier estimate × 1.5)}, exports, mix "auto"|"reach"|"sell"|{reach, sell}}.
  - `concepts[]` {index, uid, track reach|sell, seconds, format_id, angle (the idea), angle_id, vehicle, vehicle_item, hook, hook_id, title, fingerprint, alt_heads[2], script "scripts/NN.json", slug, state writing|draft|queued|rendering|done|error, error}.
  - `~/.frontier/shorts/fingerprints/<product_key>.jsonl` (`FRONTIER_SHORTS_FINGERPRINTS` overrides the folder): one line per planned video (format, track, angle, vehicle item, hook object/action/line family, opening words, setting, props, batch, uid, ts). `shorts.plan` writes it after the uids exist; a new plan of the same batch replaces that batch's lines.
  - `tasks` {analyse|personas|cast|plan|script:N: {status, line, error}} (the background steps the page polls) and batch-level `costs`.
- `script.json` (the contract between the writer, the camera department and the editor; `shorts_brief.validate_script`):
  - {format_id, title, language, seconds_target, hook {visual, verbal, on_screen}, voice {speed, stability, style_note},
    `beats[]` {i, role, line, on_screen, emphasis[], shot {type, grammar, framing, setting, action, product, props, camera,
    keyframe_prompt, motion_prompt}, sfx}, cta {spoken, on_screen}, post {caption, hashtags, disclosure},
    linter {flags, rewritten, remaining}, meta}.
  - Every beat is whole sentences and has a spoken line. `hook.verbal` / `cta.spoken` mirror beat 1 / the last beat.
  - At most 3 v4 audio tags; no emoji. Captions use `shorts_brief.strip_tags(line)`.
- `shots.json`: the beats cut on the word clock.
  - Each shot: `new_shot` fields (n, beat, role, type, t0/t1 on the voice, line, framing … on_screen, sfx) plus `engine` {id, chain, talk, lipsync, best_of, keyframe, used, why (the routing reason, " · budget → …" when downgraded), kept (a re-plan kept a paid clip's engines)}, `keyframe` `shots/NN.jpg`, `clip` `shots/NN.mp4`, `audio` `shots/NN.mp3` (speaking shots), `speaking`, `timing` voice|estimated, `notes`.
  - The shots tile the voice (shot[i].t1 == shot[i+1].t0); no cut lands inside a word.
  - `shots/NN.json` records what was ASKED for each keyframe and clip. That record is the cache key.
- `costs.json` (Ledger):
  - {currency, budget_usd, usd_total, heygen_credits, items[{at, step keyframe|talk|i2v|lipsync|voice|music, engine, units, unit s|image|chars, usd, measured, credits?, shot?, note?}]}.
  - `usd_total` includes HeyGen credits at $0.048. `measured` = the wallet read before/after (WaveSpeed, only when one call ran alone), kie's `creditsConsumed`, or HeyGen credits read around the call.
  - A call that failed after being charged still gets a line.
- Also in `_work/<slug>/`: `run_spec.json` (kind, batch, index, budget, settings snapshot, persona), `voice.json` (key; `sent` = the settings / dropped tags / seed really sent),
  `_core.json` (`shots_key`, `edit_key`), `qa.json` (face/label per keyframe and clip), `edit/` (step caches `*.sig`).

**DRY mode and the tests**

- `FRONTIER_SHORTS_DRY=1` (or `dry=True`) swaps every paid call for a labelled local stand-in of the right size and
  length. The voice becomes a quiet sine with even word times. costs.json gets $0 lines that say "dry run — would cost ≈ $x".
- Claude still runs in DRY. `SHORTS_NO_LLM=1` uses offline fixtures instead.
- `FRONTIER_SHORTS_OFFLINE=1` sends no price quotes. `SHORTS_MODEL` overrides the writer's model.
- Tests: `python3 tests/test_shorts_core.py [--siblings]`, `tests/test_shorts_brief.py`, `tests/test_shorts_creative.py`,
  `tests/test_shorts_shots.py [fast]`, `tests/test_shorts_edit.py [fast]`, `tests/test_shorts_voice.py`,
  `tests/test_shorts_smart.py [fast]`, `tests/test_shorts_regress_1011.py`, `tests/test_shorts_topic.py` (the
  character-first flow, topic cards, prompt swaps, a topic video made end to end). They are
  offline and block every network call (DRY casting uses the shelf, never the library search).
- A test server must patch `make_video.OUTPUT_ROOT` after importing make_video and before importing app. `.env`'s
  `FRONTIER_OUTPUT` is loaded with override=True and beats the command line, so test batches would land in the real
  library.

**Traps**

- **HeyGen lip-sync needs the clip's own sound.**
  - `create_lipsync` refuses a clip without an audio track. A clip whose track already is the new voice comes back unchanged.
  - Only an engine that keeps its own sound can be re-voiced on HeyGen. `_lipsync_call` raises before paying for a silent one, and `_lipsync` tries the next engine of the tier's `lipsync` chain. That is why the defaults put Sync on WaveSpeed before HeyGen.
- **HeyGen lead-in second.**
  - Avatar IV starts mid-movement and settles into the photo's pose over ~0.6–1 s (stretched arm, tilting bottle).
  - Every take gets `HEYGEN_LEAD_S` (1 s) of silence first, and `_trim_head` cuts it off.
  - It is billed (1 credit per started 3 s, lead included) and `price()` counts it. Do not remove it to save a credit.
  - Neighbouring talk shots on one keyframe are drawn as one take (`GROUP_MAX_S`) so fewer clips round up. HeyGen delivers 25 fps; the editor conforms to 30.
- **WaveSpeed price quotes.**
  - `POST /api/v3/model/pricing {"model_id", "inputs"}` → `data.unit_price` is the price of THAT request: duration and resolution are in the inputs. Never multiply it by seconds again.
  - It is free and creates no job. It is cached 24 h in `~/.frontier/cache/shorts_prices.json`, and a failure stops quotes for 10 min.
  - A model page's base_price has no fixed unit: quote it, don't read it.
- **kie credits.**
  - kie bills credits at $0.005 (`KIE_USD_CREDIT`), and `creditsConsumed` from recordInfo is the measured cost.
  - Refusals come back as HTTP 200 with the error code in the body. A 402 or "insufficient" raises `_Broke`, and that provider is skipped for the rest of the run.
  - Prices come from kie's public table matched on `kie_row`, kie's own `modelDescription` text, typos included ("Avtar", "secondss"). Fix one and the price silently falls back to the registry rate.
  - Grok Imagine always returns sound (stripped) and is black about 1 clip in 3 (`BLACK_PRONE`, `_is_black`, one re-roll).
- **The edit cache and `VERSION`.** `shorts_edit.VERSION` is part of every edit signature and of `shorts._edit_key`.
  Bump it when the editor's output changes, or finished shorts are never re-cut. A change to the SOUND only bumps
  `AUDIO_VERSION` (in the mix signature and `_edit_key`): it re-mixes without re-rendering a segment.
- **The voice (10-12, measured on eleven_v4).** v4 takes only stability + similarity (speed and style are accepted
  and ignored; stability 1.0 flattens the read): `_voice` sends {stability ≤ 0.5, similarity 0.75}. `[warmly]` read
  ~12 % faster and brighter, `[softly]` breathy: `tidy_tags` drops them and keeps one sigh/laugh at most. The voice
  cache key is still the script's own text + settings, so changing how the text is prepared never re-buys a recorded
  voice (and its lip-synced clips). Library voices speak by bare id with a key that cannot list them (no
  voices_read) and take no voice slot. Voice Design is not used (flatter on v4, costs a slot).
- **Room sound is the final mix only.** `shorts_room` runs in `shorts_edit._voice_track` on the voice bus (master,
  ad cut, teaser). Never on `voice.mp3` or a slice: a reverb tail in the lip-sync input keeps mouths moving in the
  pauses, and a changed voice.mp3 re-buys every talking clip.
- **A re-voice re-buys only what speaks.** `_clip_key` has the voice only for speaking shots. A talk_action drawn
  silent + lip-synced keeps its action clip in `shots/act_NN.mp4` (`shots/NN.json` "base"), so a new voice pays the
  lip-sync only. `render_keyframes` copies a keyframe whose ask (key) another shot number already holds, so a re-plan
  that renumbers the shots (a slower voice splits a hands beat at 6.0 s) does not buy its pictures again. To re-voice
  a finished job: set the voice in the batch AND its `run_spec.json` persona (or re-queue with `POST /run`).
- **Smart routes per shot (10-12, the default tier).** `TIERS["smart"]` has `per_shot`, `liquid`, `hook` ("pro") and
  `target_usd_per_s` (0.075). `_assign` asks `smart_route`: the hook = every shot of beat 1 (`in_hook`, `_is_hook`) →
  the hook tier's chain (pro's product chain with a label in frame); talk_action → Kling 3.0 std + lip-sync-2-pro; a
  moving shot with `product` in_hand/on_table/hero → Grok first (label; a liquid one pro's product chain); a moving shot
  naming a `LIQUID_STEMS` word in action/motion with `PHYSICS_BOILERPLATE` removed (or `STEAM_STEMS` in props;
  `names_stem` negates only what a negation governs) → Seedance 2.0 Fast; product → Grok; others → H3. A talking hook
  whose action names a `HAND_MOVE_STEMS` word becomes a talk_action. `plan_shots` fits the plan to `target_usd`, then
  to the user's cap if still above it: `_smart_pick` takes the most $ per `SMART_LOSS` point (hook ×10; liquids graded
  steam > pour > drip; lipsync-2-pro → lipsync-2 is a rung, smart only), chained sub-shots move together
  (`_chain_groups`), under its own target never the hook, never a camera move, never < $0.05/point; money left over
  buys rungs back. `shorts._one_tier` prices smart
  with a script by `estimate_script` (the real plan), so the cap (× 1.5) and the guard follow it; other tiers keep the
  mix estimate. Tests: `tests/test_shorts_smart.py`.
- **A tier change never re-buys a clip.** `_clip_key` holds the engine chain, so a re-plan at another tier would buy
  every changed shot again. `plan_shots(job=…)` → `_keep_paid_clips` reads `shots.prev.json` (the studio moves
  shots.json there before re-planning) and gives each same-ask shot whose PAID clip is done its old engine record
  (`kept: true`, priced $0) — only when this run will reuse it: the clip record's key must equal `_clip_key` with the
  run's dry flag, the keyframe `_KfPredict` says render_keyframes keeps (`_kf_key`, shared), the voice, and a kept
  predecessor for a chain shot (the studio passes product/packshot/persona_master/voice_mp3 by name); anything else is
  planned and priced at the new tier. Free camera moves follow the new tier. `clean_settings` keeps an old batch's tier, also
  through an unknown one.
- **CORE calls SHOTS and EDIT by parameter name** (`shorts._call_named`): job, script, words, tier, budget_usd, log, dry,
  ledger, persona, product, settings, persona_master, packshot, voice_mp3, shots, kinds, beat_times. A required
  parameter outside that pool raises TypeError, so renaming one breaks the run.
- **Short captions sit mid-frame** (safe zone y 560–1500) on purpose: the platform buttons cover the bottom of a 9:16
  frame. The long-form "captions at the bottom" rule does not apply here.
- **Audio tags** (`[excited]`) are kept only for Eleven v3+/v4. They are stripped for every fallback voice and never
  reach words.json.
- **Scripts need the cast character.** `POST /api/shorts/<id>/plan` answers 409 "Pick a character first."
  (`shorts.NEED_CHARACTER`) until `persona/master.jpg` exists (`shorts.has_character`), before any thread or Claude call;
  `plan()` and `enqueue()` raise the same. On that 409 the page opens the Character step.
- **Deterministic linter rules run without Claude** in `scan_script`: `unit_drift` flags a per-serving amount moved onto
  one unit ("in every capsule"), but only when `_card_basis` finds the card's own per-serving basis; its `fix` quotes
  the card's sentence so the rewrite pass can repair it.
- **On-screen numbers are digits, spoken numbers are words.** `on_screen_digits` rewrites beat, hook and CTA
  `on_screen` in `normalise_script` and again in `_refresh_after_edit` (rewrites and saved edits). Never apply it to
  `line`: the voice reads that.
- `lint_script` defaults to `llm=False` (the keyword pass, instant), which is what a Save inside a request uses.
  `write_script` runs the Claude pass in a background task. Never call `llm=True` inside an HTTP request.
- Shorts are local only. `/api/shorts/<id>/run` refuses the farm, because the HeyGen sign-in and the character stay on
  this computer.
- Never run a short's slug from the CLI while the queue has it (one job, one runner).
- **The reach / sell mix.** `settings.mix` "auto" = 2 reach : 1 sell from three videos up (R-R-S), sell only below
  three (the old behaviour). A reach video is written for 30-45 s whatever the batch length (`track_seconds`), so
  `enqueue` takes a video's length (and its budget cap) from `script.seconds_target`, not from the settings.
  `beat_plan(..., track=)` drops product beats for reach and adds one to a v2 format's sell plan that has none; a
  concept without `track` is written exactly as before.
- **The creative director costs two Claude calls a batch:** one returns three candidates per video, one judges them.
  The old "new openings" redo call only runs when a video came back with a single candidate whose opening looks like
  another's. `_select` applies the hard bans (`ban_reason`, LIBRARY_V2 G4) before the scores.
- **`motion_craft` runs on NEW scripts only** (write_script): it splits a lean/standard talk_action beat that moves an
  object or a liquid into talk + a silent hands insert (hands first in the hook), adds the motion-prompt rules and
  steam, and keeps a reach video's product to one silent shot. Never run it on a saved script: its prompts are the
  shots' cache keys, and a changed prompt re-buys the clips.

---

## Ideation (`ideation.py`, `ideation_api.py`, `#/ideation`)

Channels the user follows are read once a day through Algrow, and Claude writes finished titles the channel has not
made yet, in the channel's own language; one click sends a title to the render farm (or the local queue). The user
guide is the "Ideation" section of README.md.

**NexLev instead of Algrow (10-22):** a scan asks `ideation.Research` — Algrow, then NexLev's MCP (`ideation_nexlev.py`
→ `nexlev.py`; `YT_DATA_PROVIDER=nexlev` turns the order round). A source with a dead key, no credit, a used-up day or
an outage drops out for the rest of the scan (`stats.dropped`) and the other answers the same call; `stats.source`
says who answered. NexLev has no FORMATS/SUBJECTS rows and no ingest (`Research.run` → `SourceError("not_enough")`);
its niche and other-niche rows come from `search_youtube_suggested_videos` (+ `faceless_outliers_videos`), filtered
again here. `ideation_nexlev.Source` takes the RUNNING ideation module (a scan is `__main__`).

**Where things are**

| File | One line |
|---|---|
| `ideation.py` | The engine and its CLI (`scan <channel>`, `due`, `make <ticket>`, `list`): the Algrow REST client, the channel's own read (`own_read`), the prompt (`IDEA_METHOD`, `build_prompt`), the checks (`finish`), the daily `due()` rule, `make()` (one idea → the farm) |
| `ideation_api.py` | The routes under `/api/ideation`, the daily timer thread, child processes (`_spawn`) |
| `ideation_nexlev.py` | NexLev's MCP as a research source (about, uploads, the English niche, other niches) in ideation's shapes |
| `studio/js/pages/ideation.js`, `studio/css/ideation.css` | The page: connect Algrow (key or affiliate link) or NexLev (Connect NexLev), channels, ideas, the "Make this video" popup |
| `tests/test_ideation.py` | Offline: `python3 tests/test_ideation.py` (add `--app` for the `/api/run` language path) |
| `~/.frontier/ideation/` | The data, outside the Frontier folder: `channels.json` (app-owned), `<UC id>/meta.json`, `days/<date>.json`, `scan.json/.log`, `marks.json`, `data/` (the last pulls and the prompt), `runs/` (cloud renders), `_other_niches/` (one read a day for all channels) |

**How it works**
- Algrow REST with the user's `ALGROW_API_KEY` (MCP and API subscribers both have one): `/api/channels/resolve`,
  `/api/channels/<UC>/about`, `/api/channels/<UC>/videos?limit=2000`, `/api/viral-videos/channel-ideas?kind=formats|subjects`
  (the REST twin of the MCP tools `find_channel_title_formats` / `find_channel_subjects`), `/api/viral-videos/search`
  (the niche now: `q=<UC>`; other niches: filtered browse by outlier score), `/api/process-channel` (once, for a
  channel Algrow barely knows). Research is part of the subscription: no credits, ~6 requests per channel per day.
- When channel-ideas answers 422 `not_enough` ("no channels close enough"), the closest channels from the niche search
  stand in (`proxy_channels`) — often the same niche in English for a channel in another language; the day's stats
  say `learned_from`.
- One Claude call per channel per day (`mv.claude`, the scripts' provider and model; `IDEATION_MODEL` /
  `IDEATION_PROVIDER` override), in the scan's own process. The prompt asks for n + 3 ideas; `finish` keeps the best n.
- The method (the creator's own): own hits and flops first; only untried formats and subjects (the channel's own hit
  shape may carry a new subject — `OWN: <template>`, measured by `own_series` on its own videos); judge pairs on median
  and hit channels, never best; a format row and a subject row with the same example video are one video (dropped);
  many attempts with a median under 1 = swing. `finish` copies every number from the rows, works out the pairing and
  bet/swing itself, and takes a format off a title that does not really follow it (`fits_format`; a template in
  another language than the channel's titles is trusted).
- Language: what the user set, else what the last scan read from the titles, else YouTube's default, else English.
  A video made from an idea runs with `FRONTIER_LANGUAGE` (make_video's `STYLE_LANGUAGE` reads it first): `/api/run`
  takes `language` and `_run_spec` exports it for that one job; on the farm it rides in `spec["env"]`.
- The daily timer runs only in `python app.py` (not in scripts or tests that import app), scans one channel at a time
  (`~/.frontier/ideation/.scan.lock`, shared by every Frontier on the computer), from `IDEATION_HOUR` (default 6) or
  at once for a channel never scanned; a failed scan waits an hour (a dead key or a used-up Algrow day: six).
  `IDEATION_DAILY=0` switches it off.

**Rules learned building it**
- Never call `mv.claude` or import the engine's state into the app process for a scan: the scan is `python ideation.py
  scan <UC>` (a child in its own session — it outlives a restart). A render's engine globals are shared by the app.
- `assets.prepare` passes every spec key to `run_custom`, which has no `env` — `make()` adds `spec["env"]` only after
  `write_script_here`.
- A cloud render from an idea runs only its own spec (`farm.run_queue(cfg, [spec], 1)`); it never starts whatever else
  sits in `farm_queue/`.
- macOS with the Desktop in iCloud: a nearly full disk evicts Frontier's own files ("dataless"), and reading them one
  by one takes hours. `make()` asks for every evicted file at once first (`_rehydrate`, `brctl download`).
- Duplicates are judged on the words that are left after the channel's recurring words (`_common`, `same_video`), and
  only near-copies count: "…about Japan" after "…about America" is the next episode, not a repeat.

**Ideation v2 (2026-10-12, after the creator tried it on his channel):** the first version drifted off the niche (a
North Korea channel got Turkmenistan and Eritrea) because of a rule against "a new angle on a topic it already made".
Now: `niche_brief` reads the core niche, its share and five ENGLISH searches from the channel's own titles (any
language; kept a week, `meta.niche`); `english_niche` + `niche_outliers` search the niche on English YouTube (ASCII
titles only); formats and subjects come from the English channels closest to it (`proxy_channels`; an English channel
keeps its own Algrow peers); `own_read` finds the channel's OUTLIERS (≥ 2× its median) and ~35 % of the ideas double
down on them; LINKED CHANNELS (`links`, both ways) bring another language's outliers here; the creator's `brief` is
read first; every idea has an English `why` and `group`; `_untag` turns the prompt's tags (O2, N15) into names.

## Workflows (`workflows.py`, `workflows_api.py`, `#/workflows`)

A canvas of blocks that run by themselves. `workflows.py` is the registry (`register_node`, `register_template`), the
store (`~/.frontier/workflows/<id>.json`, `runs/`, `fired.json`), the checks (`clean`: known blocks, links from a right
dot to a left dot, one link into each block, no loops; stale links go quietly), the schedule (`due`: once a day at its
time or later with catch-up, but never for a day that was already past its time when the workflow was made, switched
on or re-timed — `armed`; `claim` under a file lock so several Frontiers fire it once) and the runner (`start` →
a thread; each block gets what the one before it returned; a `StepError` fails its step and skips the rest).
`workflows_api.py` has the routes, the four built-in blocks and the clock (30 s, only in `python app.py`;
`WORKFLOWS_CLOCK=0` off). Blocks reuse the app's routes through a Flask test client (`/api/run`,
`/api/ideation/make`, `/api/ideation/channels/<id>/scan|mark`), so they queue exactly what the pages do.
`ideation.pick` "smart" runs `python ideation.py pick <UC>` (Claude reads the latest uploads; never in the app
process). Other parts of Frontier add blocks at import (`channels_api.py`: `channel.plan_next`). Tests:
`python3 tests/test_workflows.py`. The page is `studio/js/pages/workflows.js` (+ `css/workflows.css`).

### Upload desk, A/B, custom steps (`updesk.py`, `updesk_api.py`, `updesk/worker.js`, `abthumbs.py`, `workflow_custom.py`)

**Frontier never uploads to YouTube by itself** (Robin 2026-10-15, after a creator's whole Google account was
terminated for automation). The Multilogin/AdsPower "Upload to YouTube" block (`ytupload.py`) was removed that day
(archived in `~/frontier-archive/*.removed-1015`); a person uploads. Never add an upload step back.

**Upload desk** (`#/desk`, `desk.send` after "Make the video", template `daily-video-desk`): a page for the person
who uploads the videos (a VA), in the USER's own Cloudflare account — a Worker (`updesk/worker.js`) + an R2 bucket,
both named `frontier-upload-desk`, at `https://frontier-upload-desk.<the account's workers.dev subdomain>.workers.dev`.
`updesk.connect(token)` builds it all from ONE API token (Workers Scripts: Edit, Workers R2 Storage: Edit, Account
Settings: Read — `TOKEN_URL` opens Cloudflare with them filled in): verify → the account (several → the page lets you
pick) → bucket (code 10042 = R2 not switched on: the error says how) → workers.dev subdomain (made when missing) →
the Worker uploaded as a module with bindings DESK (bucket), VA_KEY + OWNER_KEY (secrets), DESK_VERSION, ACCOUNT_ID,
SCRIPT_NAME → saved at once → its workers.dev route on → cron `17 * * * *` (no cron left — Free has 5 per account →
`cron: false`, Frontier POSTs `/api/owner/sweep` hourly while open). Config + token in `~/.frontier/updesk/config.json`
(0600 from creation, folder 0700, `FRONTIER_UPDESK_DIR` moves it).
- **Keys (review 10-16):** the uploader's key lives in the desk's R2 `config.json` (`va_key`; the VA_KEY secret is only
  the first one) — "New link" is one owner PUT, reaches every computer (each `online()` ping adopts it) and no later
  deploy can bring an old link back. The owner key is shared: a second computer connecting to the same account JOINS
  (`_desk_exists` → the Worker's `POST /api/claim {token}` returns the keys to a token that can WRITE the Worker —
  checked with an idempotent `POST …/subdomain`); a failed join STOPS with `need: "join"` (the page offers "Make a new
  desk" = `connect(fresh=True)`); `redeploy`/reconnect first ping with the local owner key and claim on 401/403, so a
  stale computer never deploys its old keys. The workers.dev subdomain is PUT only when Cloudflare answers 404/10007
  (a PUT renames it for every Worker of the account). At start a newer `worker.js` is deployed by itself
  (`auto_update`).
- **The queue** (`~/.frontier/updesk/queue/<id>.json`, the id is also the desk item's id): waiting (render not
  finished — same `ready()` rule as the old upload: published title-named file, newer than the entry, size steady a
  minute) → sending (64 MB parts through the Worker — Workers take ≤100 MB a request; each part's etag is saved, so a
  dropped line / sleeping Mac / restart goes on from the next part; R2 keeps an unfinished upload a week) → on_desk →
  uploaded (the VA's tick, read back every 90 s from `/api/owner/states` — every line's state rides in R2
  customMetadata, so neither that nor the sweep parses the lines: Workers Free = 10 ms CPU) → cleared (files deleted)
  → gone (pruned after 14 days); error (Retry). A part upload R2 forgot (a week) comes back 404 → started over once;
  `video_sent` marks a video that is up whole (a later failure never re-sends it); every loop re-reads an entry before
  acting, and `removed.json` keeps a taken-off video from being written back by a send or sync still holding it. A
  thread of `python app.py` works it every minute (`UPDESK_WORKER=0` off; `kick()` after a send); one sender per
  computer (file lock `send.lock`). Channel pictures from this computer: only from Translate / AI-avatar channel
  folders, opened with PIL and re-drawn as a JPEG (a workflow block naming another file uploads nothing). `tell_run` writes "On the upload desk…" / "Uploaded by your uploader: <link>" into the
  workflow run's step. CLI: `python updesk.py status|connect|link|sync|work|queue|send <slug|folder|mp4>`.
- **What the uploader gets per video** (`kit()`): the video, up to 3 thumbnails (an abthumbs A/B set → title +
  thumbnail pairs, `ab: "pairs"`; else the job's thumbnail_N.png → `ab: "thumbs"`; >2 MB → 1280×720 JPEG), title
  (≤100 chars, no <>), description from youtube.txt (TAGS and PINNED COMMENT cut off, ≤5,000 bytes, SOURCES dropped
  first), tags (youtube.json first, ≤500 chars), the pinned comment, the channel (Ideation meta: name, handle, UC id
  → Studio link, avatar URL; Translate: name + its profile.jpg put on the desk once; or the name typed in the block),
  language (the run's, else the style's `language`), altered-content answer, notes, and `publish`: schedule at `at`
  (this computer's time, the day the video is finished — Robin's 10-13 rule) / now / unlisted / private, with the IANA
  time zone. The page turns a schedule under 15 minutes away (or past) into "Publish now".
- **The Worker** (one file, no build): the VA's page (step-by-step card per video: download, Studio link, Copy
  buttons, Test & compare, details, monetization "only if shown", visibility in the owner's time + the VA's own,
  pinned comment, owner notes; ticks per step in localStorage; "Mark as uploaded" + optional link, normalized to
  youtu.be; Undo while the files exist; refresh every minute without wiping a playing preview or a typed link),
  `?k=<key>` → HttpOnly cookie → redirect to `/`; owner API under `/api/owner/*` (X-Desk-Key); files streamed with
  Range; the sweep deletes a ticked video's files after `keep_hours` (config.json, 1–720, default 24) and forgets its
  line a week later. All in R2: `items/<id>.json`, `files/<id>/<name>`, `c/<picture>`, `config.json`.
- **Migration:** `migrate_workflows()` (at every start) turns a saved `youtube.upload` node into `desk.send` (when,
  at, AI label, A/B carried; collaborators → a note for the uploader). `video.make` now hands on `channel`,
  `channel_title`, `channel_picture`, `ab` and `language` (`CARRY`) so the desk knows the channel.
- **Studio:** `#/desk` (connect in 3 steps → the uploader's link, a ready job post, "YouTube Studio → Settings →
  Permissions → Editor" so no password is shared, the queue + videos another computer sent, settings: keep 6 h / 1 day
  / 3 days / 1 week, desk name, notes). `openSendModal(job)` from All Projects (card menu + sheet button) and ⌘K.
  Translate a channel → Launch → "Send each video to my upload desk" (autopilot `desk=True` adds n4 `desk.send`).
- Tests: `python3 tests/test_updesk.py` (106, a stand-in Cloudflare API + the REAL worker.js in node via
  `updesk/dev.mjs` over `updesk/fake_r2.mjs`; the review's 15 findings each have a check), `node
  tests/test_updesk_worker.mjs` (103). Look at the VA page locally:
  `node updesk/dev.mjs --seed <folder with video.mp4, thumb-1.jpg, thumb-2.jpg>` → `http://127.0.0.1:8791/?k=va-demo-key`.

**Titles & thumbnails (A/B)** (`ab.titles_thumbs`, `abthumbs.py`): title A + Claude's alternatives in the same
language, one thumbnail per title with gpt-image-2 image-to-image on kie from the references the user pastes
(YouTube links or images), prompt editable (default Robin's "Generate thumbnails in this style, 1:1 same, just for
this new title…"). Saved by the slug of title A; the upload desk finds it and gives the uploader the title +
thumbnail pairs for Studio's Test & compare. Inputs pass through, so it sits between "Pick one title" and "Make the video".

**Custom step (Claude Code)** (`custom.claude`, `workflow_custom.py`): the prompt + what the block before handed on
go to `claude -p --output-format json` in the Frontier folder (Claude may: work = Bash/edits without asking, read,
answer); the last `RESULT {...}` line is merged into what goes on, `{"stop": "why"}` ends the run. Answers kept in
`~/.frontier/workflows/custom/`. Tests: `python3 tests/test_workflow_custom.py`.

## AI-avatar channels (`channels.py`, `channels_api.py`, `#/avatars` → Channels / Library)

A channel that already works, rebuilt in another language — or a new channel built from the ones that win — step by
step: Source → Host → Photo → Style → Voice → Writing → First videos → Product → Launch. User guide: README-CHANNELS.md.

- **Data:** `~/.frontier/channels/<id>/channel.json` (one file per channel, atomic writes; `FRONTIER_CHANNELS_DIR`
  moves it). Steps run as threads of the app (`channels.start`), their state is in `tasks` and the page polls it.
- **The library:** avatarchannels.com's public export (`/api/v1/export.json`, cached 12 h in `~/.frontier/cache`) —
  identity, analysis, offers, funnels; no YouTube statistics. Views and dates are read here: Algrow REST when
  `ALGROW_API_KEY` is set, else yt-dlp (flat channel list + each video's info file, 3 at once); transcripts through
  `youtube.transcript`.
- **What it writes outside its folder:** the picked host → `assets/avatars/mine/<id>.png` + `mine/avatars.json`
  (`avatar.library()` reads it after the shipped presets); the approved style → `styles/ch-<name>.json` (a WORKSHOP
  copy with the host as `look.avatar.id`, the language, the voice, our prompts, the stills prompt rewritten for this
  host, the craft notes inside the script prompt). Both are in `.shipignore`. A later change to the host, photo,
  voice or writing rewrites the style at once (`_sync_style`).
- **Making a video:** `GET /api/avatar-channels/<id>/plan/<key>/run` gives the `/api/run` body (style, language,
  minutes, the plan as `extra`, their thumbnail as `thumb_ref`, the built product as `offer`); the page posts it.
- **The daily video:** the Workflows block `channel.plan_next` (registered when channels_api loads) → `video.make`;
  `POST …/autopilot` builds that workflow. It plans five more videos when the plan runs out.
- **The product in the channel's language:** `/api/products/build` takes `language` → `offer.json["language"]`;
  `offer.ask()` then writes every reader-facing word in it, and `offer.localize_html()` translates the template's own
  labels (book + site pages, cached in `ui_words`).
- **Tests:** `python3 tests/test_channels.py` (offline, 105 checks).
- When a creator asks in Claude Code to "copy/translate a channel", use these steps (`python channels.py new …`,
  then each step) rather than inventing a new flow; with the avatarchannels.com MCP (`search_channels`, `get_channel`,
  `find_offers`) you can compare their plan with similar channels that sell.

## Translate a channel (`chtranslate.py`, `chtranslate_api.py`, `ytdata.py`, `#/translate`)

Any YouTube channel that works, rebuilt in another language on Frontier's own looks — the AI-avatar launcher above is
for channels with a person on camera; this one is for everything else. User guide: README-TRANSLATE.md.

- **Flow:** `POST /api/translate {link, language}` → the `setup` task runs four stages (research → analyze + titles +
  craft → style + identity → voice + picture + banner, each stage's steps in parallel; ~4–7 min). Each step is a task
  of its own (`parent: "setup"`) and can be run again from its pane; the page polls `GET /api/translate/<id>`.
- **YouTube data (`ytdata.py`):** Algrow REST (`ALGROW_API_KEY`, ideation.py's client; transcripts
  `/api/videos/<id>/transcript`) → **NexLev's MCP straight from Frontier** (`nexlev.py`, kind `nexlev_direct`: the
  `NEXLEV_API_KEY` as `Bearer nlv_…` or the NexLev sign-in from Models & Keys → Connect NexLev, OAuth + PKCE kept in
  `~/.frontier/nexlev.json`; tools `youtube_channel_about/videos/outliers`, `get_(bulk_)video_transcript(s)`,
  `watch_youtube_video_and_ask`, `search_youtube_suggested_videos`; live schema cached a day, arguments renamed to it;
  a used-up daily allowance rests the tool 3 h) → NexLev REST (`prod.dashboard.nexlev.io/api/external/…`, 1 quota a
  call, Pro has 200 a month) → Wagami → an MCP in the user's Claude Code (`claude -p` with `--allowedTools
  mcp__<server>`, `--permission-mode dontAsk`, answering JSON) → yt-dlp. `YT_DATA_PROVIDER=nexlev|algrow` (Models &
  Keys → YouTube data) puts one first. `ytdata.status()` feeds the page's chip; `claude mcp list` is slow (~30–90 s) so
  it runs in the background, cached an hour in `~/.frontier/cache/mcp_servers.json`. The watch step is Gemini/OpenLux
  (free) → NexLev's MCP watch tool → Algrow analyze-video (credits, only without a free watcher). Ideation, Channels
  and the Style Copier use the same sources (README-PROVIDERS.md → YouTube data; tests `tests/test_nexlev.py`).
- **The style:** `bases()` = every English style here minus the AI-avatar ones, tests, variants, copies and channel
  styles; Claude picks one for their kind of video. `build_style()` deep-copies it as `styles/ch-<their-slug>-<lang>.json`
  (`channel_translator` marks it; never shipped): language, the channel block + learned craft PREPENDED to the outline
  and script prompts (the base's own output rules stay last), the picked narrator, switches only inside the base's
  `features.offered`, `look.music.shelf` = the base's shelf, the thumbnail recipe. A Documentary copy carries
  `"doc_craft": true` — make_video's DOC_CRAFT and director's EDIT_CRAFT check it beside `style == "documentary"`
  (two one-line hooks, backups `.bak-translate-1015`). Name, voice and writing changes rewrite the file (`_sync_style`).
- **Identity rules:** never their name or logo — names with a word of theirs are dropped in code (`_their_name`), the
  profile picture is drawn "in the spirit of theirs, never a copy of their mark" and only carries OUR name
  (`_pic_text`), every picture with words is read back by Claude. Banner plates that come back split in two are drawn
  again (`_has_seam`).
- **Making a video:** `GET …/videos/<key>/run?where=local|cloud` → the body for `/api/run` (their thumbnail as
  `thumb_ref`) or `/api/ideation/make` (the cloud); the page posts it, then `…/made`. The writer gets "the German
  version of their proven video … researched afresh, never a translation of their script" + the beats + the hook.
- **Their own look (10-16):** the view's `copies` = Style Copier jobs whose source is one of their videos (or their channel) — running with progress, ready/draft with fidelity; **Use their style** (`POST …/style/copied {slug}` → `use_copied`, also `style(base=<copy>)`) builds the channel's style ON the copy without the art director (`copied`/`draft` popped, `channel_translator.copied_from`); the page polls every 10 s while a copy runs.
- **Daily:** Workflows block `translate.next` (registered when chtranslate_api loads) → `video.make` (→ `desk.send` when
  Launch's "Send each video to my upload desk" is on) — never an upload block (Robin 2026-10-15: a person uploads); when the plan runs out it reads their channel again (once a day) and translates the next five —
  recent outliers (≥ 2× their recent median, last 180 days) first. `POST …/ideation {link}` follows the new channel in
  Ideation and links it to theirs through Ideation's own routes.
- **Data:** `~/.frontier/translate/<id>/project.json` (`FRONTIER_TRANSLATE_DIR` moves it). Tests:
  `python3 tests/test_chtranslate.py` (103 offline checks, NexLev against a local stand-in).

