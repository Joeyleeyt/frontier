# FRONTIER 6.0

A faceless-video studio that runs on your own computer. You type a title — or paste your own
script — and Frontier writes the narration, records the voice, finds real footage, draws the
graphics, animates maps on a real satellite floor, pins real newspaper pages, adds sound design,
can open the video with an AI presenter, cuts it all together and hands you a finished 1080p video
with a thumbnail and a YouTube description.

Nothing is uploaded anywhere except the API calls it makes for you.

**The easiest way in: the Frontier app** (Mac with macOS 13 Ventura or newer, Apple silicon or Intel; Windows 10/11,
beta). Install it, paste your licence key, and it downloads and sets up Frontier by itself (Python, packages,
Chromium). Updates then arrive in the app — only the changed files — and never overwrite your own changes. Already on
Frontier 5? [UPDATING.md](UPDATING.md). What changed in each version: [CHANGELOG.md](CHANGELOG.md).

*Made by [Primal Robin](https://x.com/primalrobin).*

---

## Before you start: your API keys

Frontier only uses the services you give it a key for. Put the keys in `.env` (copy `.env.example` to `.env` and fill
it in — Claude Code will do it with you). A missing key never breaks anything: that feature is simply shown in red in
the app and the rest still works. **Two keys make the biggest difference to how your videos look and sound:**

- **🎵 Epidemic Sound — please give Frontier your Epidemic Sound API key.** With it, every video gets its own music,
  a track per chapter chosen by the chapter's mood and cut to its exact length, plus a full recorded sound-effects kit.
  It is **on by default** for every style once the key is in `.env`; untick *Sound design* in a video's options (or set
  `EPIDEMIC=0`) when you don't want it. What it downloads is licensed to your own account for your own videos.
- **🎙 ElevenLabs v4 — the most natural narrator we have heard.** With `ELEVENLABS_API_KEY`, Frontier reads every
  channel whose voice is an ElevenLabs voice with ElevenLabs' newest model, Eleven v4, straight from ElevenLabs, with
  exact word timings for the captions.

| Key in `.env` | What it does in Frontier | Needed? | Cost (approximate) | Where to get it |
|---|---|---|---|---|
| — (Claude Code) | Writes the scripts, directs every edit, the 3D shots and the checks. `CLAUDE_PROVIDER=claudecode` uses the Claude Code you already have — no key | **Required** (Claude Code installed and signed in) | your Claude plan | claude.com/claude-code |
| `EPIDEMIC_API_KEY` | Music per chapter + a recorded sound-effects kit for every video, from your account; on by default | **Recommended** | your Epidemic Sound subscription | epidemicsound.com → your account → API |
| `ELEVENLABS_API_KEY` | The narration with ElevenLabs Eleven v4 (`ELEVENLABS_MODEL` to pick another model) | **Recommended** (best voice) | about $0.07 a minute of narration at ElevenLabs' API list price (depends on your plan; the free plan can't use library voices through the API) | elevenlabs.io → Developers → API keys |
| `ALGROW_API_KEY` | AI pictures, voices (ElevenLabs through Algrow), subtitles, niche research | **Recommended** (or ElevenLabs / ai33 for the voice) | a picture about 1 cent; voice about $0.01 a minute | go.algrow.online/tool |
| `GEMINI_API_KEY` | Watches YouTube footage to find the right shots | Recommended | **free** (about a video a day on the free tier) | aistudio.google.com/apikey |
| `OPENLUX_API_KEY` | The same footage watching when Gemini's free quota is used up | Optional | a fraction of Google's price | openlux.ai |
| `WAGAMI_API_KEY` | YouTube search, video details, captions and the clip downloads without YouTube's bot check or a proxy — used first when set; also the first search for real photos of the people and things your script names | Recommended (faster footage, cheaper photos) | see wagami.fun; a photo search $2 per 1,000 | wagami.fun |
| — (HeyGen) | Draws the AI presenter with HeyGen Avatar III (or Avatar IV: Models & Keys → Presenter → HeyGen engine) — the default for every style — on your own HeyGen plan. Models & Keys → **Connect HeyGen**; no key | **For the AI presenter** | your plan's credits: Avatar III measured 0.14 a second (about $0.007) + 1 credit once per new photograph; Avatar IV 0.40 a second (about $0.019) | heygen.com |
| `WAVESPEED_API_KEY` | Photo spotlight, real objects, depth pop; the AI presenter when HeyGen is not connected (Pruna); backup voice and pictures | Recommended | pay per run, from a prepaid balance | wavespeed.ai → Access Keys |
| `KIE_API_KEY` | The AI presenter's second fallback (Kling Avatar); backup pictures, background remover | Optional | pay per run | kie.ai → API Key |
| `PIXABAY_API_KEY` | Stock footage and photos (Pexels gives out no new keys since October 2026) | Optional | **free** | pixabay.com/api/docs (the key is on that page once you are signed in) |
| `PEXELS_API_KEY` | Stock footage — only if you already have a key | Optional | **free** | pexels.com/api |
| `BRAVE_API_KEY` | Finds real photos of the people and things your script names (with a Wagami key: only when Wagami finds too few) | Optional | $5 per 1,000 searches, $5 free every month | brave.com/search/api |
| `AI33_API_KEY` | Voices, if you already use ai33. Keep a second voice key (ElevenLabs, OpenRouter or Algrow): when one voice service is stuck or down, the other reads the video ([README-PROVIDERS.md](README-PROVIDERS.md#when-a-service-fails-the-backup-voice)) | Optional | about $0.01 a minute | ai33.pro |
| `SIRAY_API_KEY` | Another image service for the AI presenter's pictures | Optional | pay per picture | siray.ai |
| `ANTHROPIC_API_KEY` | Only if you set `CLAUDE_PROVIDER=anthropic` (the API instead of Claude Code) | Optional | Anthropic API prices | console.anthropic.com |
| `RUNPOD_API_KEY` + `FARM_BUCKET_*` | The render farm: render on rented machines instead of your computer | Optional | about $0.10–0.30 of machine time a video | runpod.io + a Cloudflare R2 bucket — see [README-RENDER-FARM.md](README-RENDER-FARM.md) |

**Three setups that work well:**
- **Cheapest:** Claude Code + Gemini (free) + Algrow. Pictures, voice, footage and captions for a few cents a minute.
- **Best quality:** Claude Code + **Epidemic Sound** + **ElevenLabs** + Gemini + Algrow — the voice and the sound
  design are what viewers notice first.
- **Everything:** all of the above + HeyGen (the AI presenter), WaveSpeed and kie (photo effects, and the presenter
  when HeyGen is not connected), Brave (real photos), Pexels, and the render
  farm for overnight batches.

## What's new in Frontier 6.0

The biggest update since Frontier 5: a new studio, a desktop app, and an editor that cuts every video with
After-Effects-grade motion graphics.

### New
- **Frontier Desktop app (Mac, Windows beta).** Install it, paste your licence key and it downloads and sets up
  Frontier by itself (Python, packages, Chromium). Updates arrive in the app — only the changed files — and never
  overwrite your own changes. Connects your own Claude Code subscription. (6.0 had "Special instructions", a Claude
  chat inside the app; since 6.1 Claude works in Claude Code in your Frontier folder, which the app opens.)
- **The new Studio.** One home for everything: make a video, channels, ideation, shorts, translate, styles, models
  & keys.
- **XEDIT edit library — the motion-graphics editor.** 253 replicated edits in 14 families (ROSTER, PAGES, META,
  EMBER, GAMBIT, DOSSIER, CASEFILE, GALLERY, INTEL, COBRA…). Every video gets one brand (fonts + colours) and many
  devices: person files, red-string boards, versus splits, counters, page highlights, ink epitaphs — chosen for the
  emotion of each chapter, with 2-3 signature moments, plus custom compositions designed for your script.
- **8 new styles** built from the replicated edits: Roster, Pages, Meta, Ember, Gambit, Dossier, Casefile, Gallery.
- **Modern topics** (YouTubers, streamers, celebrities, brands, tech) get the modern page / phone look and real
  posts, pages and articles captured from the web — never invented.
- **Translate a channel** — any channel into another language in a Frontier look.
- **Channels, Ideation & Workflows** — find outlier ideas in a niche, plan a channel, schedule scan → pick → make.
- **Shorts studio** — AI-presenter sales shorts and the FIRE look.
- **Style Copier** — copy any channel's style 1:1 from a YouTube link, a channel, an X post or an upload.
- **Offer generator** — a lesson-book PDF + checkout page + QR call to action for your videos.
- **AI presenter (WORKSHOP)** with HeyGen.
- **Upload desk** — finished videos go to a page your VA uploads from (your own Cloudflare, one token).
- **References in Extra instructions** — tag styles with @, paste YouTube links or photos ("intro like this video").
- **One language per video, from the title** (41 languages), the narrator, captions and on-screen text in it.

### Faster
- **Wagami** (Models & Keys): YouTube search, video details, captions and clip downloads without YouTube's bot
  check or a proxy — used first when you add the key.
- Footage cut while it is still being picked, more parallel cutting, caches for searches and clips, a re-run reuses
  the approved footage instead of picking it again.

### Better videos, first time
- A timeline audit before every render: designed animations play whole (never cut up), no frozen frames, no photo
  twice, no stock-library watermark previews, no thumbnails in white borders, no overlong stills.
- On-screen words are always the narrator's own words in the video's language; name labels use the narrator's
  spelling and end with their picture; no sound effect without its picture.
- Corner logos in footage are cropped out at once.

### Removed
- The avatar styles other than WORKSHOP (Avatar, Avatar Premium, Pitmaster, Mentor, News, Pulse).

## What's new in Frontier 5.3

- **NEW: a lighter load on your Claude plan.** Frontier asks Claude a lot of small questions; this release stops the
  waste in them (thinking nobody reads, caches paid for and never read, the same prompt sent twice), shows what every
  video used (All Projects → the video → *Claude*), and waits for your plan's limit to reset instead of failing. On a
  Pro plan an automatic token saver leaves out a few optional extras (shown in the video's report, one switch turns it
  off); everything else a viewer could notice stays off until you try it. [README-TOKENS.md](README-TOKENS.md)
- **NEW: Short-form studio** (sidebar → *Short-form*). Drop a product's photos and get 1–20 vertical 9:16 sales videos (20–60 s): an AI presenter on HeyGen sells it to camera, AI action shots show it in use, with captions, music, an ad cut, a teaser, the post text and a claims check. Measured $1.33–1.41 a video, HeyGen credits included. [README-SHORTS.md](README-SHORTS.md)
- **NEW: NOCTURNE — 3D + archive.** True stories of war, spies and assassinations. The moments nobody filmed are
  rebuilt in real-time 3D at night — moonlight, haze and silhouettes, FPV drone one-takes through the clouds and into
  the scene — and cut against real black-and-white newsreel on the people and events the narration names, with a
  negative flash at every switch. Real photographs lie on a dossier desk under a lamp, typed date strips open the
  scenes, and a red slit of light marks the menace. Before each film Claude writes its own treatment (concept, motifs,
  set pieces, where the archive and the dossier go), then directs and checks every shot. Renders on your graphics
  card. [README-NOCTURNE.md](README-NOCTURNE.md), sample `samples/nocturne.mp4`.
- **The 3D engine, rebuilt.** Real FPV camera work (banked chases, free-fall follows, proximity passes, flights through
  enterable clouds, whip pans and crash zooms — all smooth), real archival photos and film INSIDE the 3D world (a
  dossier desk, a projector, a red-string wall), film looks (blue night, sepia dossier, the red-slit void, grain, gate
  weave, halation), light with cookies and beams, and new worlds and machines: a Halifax bomber with its hold,
  paratroopers and canopies, a 1940s Bohemian village, Prague 1942 with Prague Castle and a tram, a Mercedes staff car,
  the USS Hornet with its B-25s, a 1941 battleship that burns, real radar scopes, smoke columns.
- **NEW: QUEST — history played as a 3D video game.** "Level one. You're a recruit…": the viewer's chibi hero levels
  up through every rank of the story in a bright low-poly toy world, with a full game HUD — level badge, rank and XP,
  stat bars, quests that count up, an item hotbar, level-up cards, item pickups, a boss bar and achievements.
  [README-QUEST.md](README-QUEST.md), sample `samples/quest.mp4`.
- **NEW: HACKER — the cyber-war documentary.** True stories of hackers, ransomware and online wars told almost entirely
  in motion graphics on black: neon line characters coloured by side, a dark globe that whip-spins to every named
  country, every date and figure decoding in pixel digits, rebuilt posts and taped case files; real footage only inside
  a tilted monitor. [README-HACKER.md](README-HACKER.md), sample `samples/hacker.mp4`.
- **NEW: HISTORY — the story of a place, in paintings.** Long-form history told calmly and in order: every picture a
  sepia oil painting that moves and dissolves into the next, embossed parchment maps where realms spread and armies
  march. [README-HISTORY.md](README-HISTORY.md), sample `samples/history.mp4`.
- **NEW: WORKSHOP — the AI Avatar style.** The man who has done the job for forty years shows you how, on screen
  about 18 seconds of every minute, while what he explains is drawn as hand-tinted engravings on aged paper. Sell your
  own book from it: the lesson book, its landing page and a QR code with `offer.py` ([README-OFFER.md](README-OFFER.md)).
  **HeyGen Avatar III is the default presenter for every style** (Models & Keys → Connect HeyGen; Avatar IV under
  Presenter → HeyGen engine); without it, Pruna
  (WaveSpeed) and then Kling (kie.ai) stand in. Sample `samples/workshop.mp4`.
- **✨ AI Style, rebuilt.** Every video gets its own look, learned from a viral video in your niche (or from your extra
  instructions, which now work like a prompt); it picks light leaks, old TVs, maps and archive treatments where they
  fit; real footage is matched to each sentence and never repeats; captions stay at the bottom; sharper scripts (v3 +
  a script doctor that never invents). Off-switches: `AUTO_STYLE=0`, `AUTOSTYLE_LEARN=0`, `YT_LITERAL=0`,
  `YT_REPICK_DL=0`, `DIRECTOR_LIT=0`, `REAL_ONLY_FALLBACK=0`, `FOOTJUDGE=0`, `SCRIPT_DOCTOR=0`.
- **ElevenLabs v4 voice.** With `ELEVENLABS_API_KEY`, the narration comes straight from ElevenLabs' newest model —
  the most natural voice yet — with exact word timings for the captions.
- **Sound design with Epidemic Sound, on by default.** With your Epidemic Sound key every style now gets a track per
  chapter and a recorded effects kit from your account; untick *Sound design* when you don't want it.
- **💰 Offer generator** (AI AVATAR → *Your product*). Describe your channel and get three product ideas held against
  140+ real AI-avatar offers, channel names, available .com domains with a Buy-on-Vercel link, the description line
  and the pinned comment; *Build* writes the whole product PDF and a ready landing page (preview inside Frontier) plus a
  prompt that builds and publishes the page in Claude Code (Vercel + Stripe). [README-OFFER.md](README-OFFER.md)
- **A style library.** Step 1 shows the style you picked; ✨ AI Style and every other style live in an openable library
  with categories and search.
- **Voices and your own voiceover.** The Voice step has a library of voices with samples, a pick per style, and *My own
  voiceover* takes a recording you made.
- **✂ Edit timeline.** Ask for changes in plain words; Frontier previews the changed shots and re-renders only those.

## What's new in Frontier 5.1

- **NEW: 3D — history rebuilt in 3D.** A documentary rebuilt almost entirely in real-time 3D on your own graphics
  card: drone and FPV shots, close-up details, ships, oceans, planets, towns and crowds — directed, checked and
  repaired by Claude before it renders. Sample: `samples/3d.mp4`.
- **NEW: FOLIO — the illustrated explainer.** A moving picture book: every shot is an illustration Claude draws in
  code — the same characters all film, places and years in quiet serif labels on the spoken word, cream-paper
  diagrams for every "how", camera-driven transitions and a score written to the edit. No footage, no stock, no AI
  pictures — [README-FOLIO.md](README-FOLIO.md), sample `samples/folio.mp4`.
- **Two new channels.** **HORIZON** — data documentaries: real news footage, and between it the numbers drawn
  from World Bank and UN data (a line chart the camera follows as it is drawn, population pyramids turning over to
  2100, generations shrinking row by row, real documents with their translation, quotes typed as they are read) —
  [README-HORIZON.md](README-HORIZON.md). **ALMANAC** — the history of people and things: archive
  film printed in three inks, collector's cards, press proofs — [README-ALMANAC.md](README-ALMANAC.md).
- **The graphics are fact-checked too**: the words a look kit prints on screen are checked like the script, before
  they are rendered.
- **Your own Epidemic Sound account, per video** (`EPIDEMIC_API_KEY`, optional): a track per chapter chosen by its
  mood and cut to its exact length, and a fresh effects kit per channel.
- The presenter can appear up to 24 times; smooth newspaper moves for modern channels; the first chapter's pause no
  longer splits the video's first words; a clear message when YouTube refuses downloads.

## What's new in Frontier 5

- **AI presenter.** A real-looking person opens the video and speaks your first lines straight to
  camera, then it cuts to the pictures — and the same person turns up in the AI pictures afterwards.
  Nineteen presenters ship (nine women, ten men, from a kitchen to a trading floor, a clinic, a gym and a
  stream setup), you pick one, how many seconds (1–15) and how many times it appears (1–6): after the
  intro it can come back during the video, and while it talks nothing else is on screen. About $0.15 per
  8-second appearance on HeyGen.
- **The cloud farm.** Rent one machine per video, render five overnight, get your computer back.
  About $0.10–0.30 of machine time per video. A step-by-step setup is [below](#cloud-rendering--the-walkthrough).
- **Footage watching for free.** Frontier now asks the Google Gemini free tier first, so finding real
  YouTube footage costs nothing for about a video a day — then the cheapest backup takes over.
  The Internet Archive is a second free footage source (public-domain and CC films, credited in the
  description).
- **Six look kits** — complete channel designs: **DOSSIER** (true crime), **KINETIC** (essays with
  kinetic captions), **ATLAS** (cartoon history), **DEEP** (military mysteries), **LEGEND** (a star's story in
  their own cloned voice) and **HUSTLE** (make-money). [README-STYLES.md](README-STYLES.md) has the table.
- **Maps on a real satellite floor.** The ground is a photograph of the Earth (Natural Earth,
  public domain), the table tilts in 3D, borders are white hairlines, the country the story is
  about is washed in your channel's colour, names sit on black chips — and a missile launch or a
  flight is drawn as an **arc that climbs off the map with a red arrow on its head**, over a dashed
  ground track. Whole-globe shots fly over the pole with no seams.
- **A fact check before the voice.** The finished script is cut into parts and every part is checked at
  the same time by Claude with web search — dates, numbers, names, places, quotes, "the first" and "the only" —
  and the fixes go in before a word is recorded. A 35-minute script takes about three minutes; the report is
  `factcheck.json` in the video's folder, the original `script.before-factcheck.txt`. A channel can switch it
  off with `"look": {"factcheck": false}`.
- **Real clips with their own sound.** Where the script marks a moment (`[[clip: …]]`), Frontier finds it on
  YouTube — a TV announcement, a speech, an interview — lets a video model point at the exact seconds where the
  person is heard with nobody talking over them, crops away other channels' subtitles and black bars, and
  quotes what is said under the picture in your channel's language. A clip where nobody speaks (an anthem,
  applause) gets no quote, so no one ever has words put in their mouth.
- **Newspapers in the opening**, **name labels that follow the person's face** smoothly, **music that
  changes from video to video** by itself, kinetic captions, style-reference drawings, stills that
  move, automatic voice clean-up, and one finished sample video per channel in `samples/`.
- **Two studios in the app.** FRONTIER PRODUCTION holds every documentary and edited channel; AI AVATAR
  holds the presenter style (WORKSHOP) with the whole presenter library on one screen. Channel cards are smaller, each plays its sample, and the picker folds away once you've chosen.
- **You see what Claude cost.** Every render ends with a line saying how many Claude calls it made.

---

## Start here — the two-minute version

1. **Open this folder in Claude Code and say hello.** Claude reads `CLAUDE.md`, explains everything
   below in plain words, installs what's missing, and asks you for your API keys one at a time.
2. **Describe your channel** — the niche, the tone, a few videos you love, colours you like.
   Claude builds you your own style from the one closest to it, and shows you samples before you
   spend anything.
3. **Run `python app.py`**, choose a studio — **FRONTIER PRODUCTION** (documentaries and edited videos) or
   **AI AVATAR** (a presenter speaks to camera — HeyGen by default) — pick a channel, type a title, press
   **Create video**.

**Stuck on anything? Ask Claude Code first.** Open this folder in Claude Code and describe what happened —
it knows the whole tool, reads the log and fixes technical problems for you.

You don't need to read the rest of this file. It's here so you know what's in the box.

---

## API providers — what to use

You do **not** need every service. This is the setup we recommend, cheapest first:

| For | Use | Why | Get it |
|---|---|---|---|
| **Watching footage** *(the default)* | **Google Gemini API — free tier** | Finds your YouTube footage for **free**, up to 8 hours of watched video a day — about one new video a day. This is what keeps a video at a couple of dollars. | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) → `GEMINI_API_KEY` |
| **Backup when the free tier runs out** | **OpenLux** | The cheapest way to keep watching: the same Gemini models at a fraction of Google's price. | [openlux.ai](https://openlux.ai) → `OPENLUX_API_KEY` |
| **Pictures, voices, subtitles** | **Algrow** | gpt-image-2 pictures for about a cent each (top-up credits), ElevenLabs voices, subtitles. Also one of the best **niche-research tools** for YouTube — outlier videos, channel research, finding a niche before you spend a month on it. | [go.algrow.online/tool](https://go.algrow.online/tool)* → `ALGROW_API_KEY` |
| **The AI presenter** | **HeyGen** | HeyGen draws the presenter of every style on your own HeyGen plan — no key: Models & Keys → **Connect HeyGen**. Avatar III by default: measured 0.14 credits a second (about $0.007) plus 1 credit once per new photograph; Avatar IV (Presenter → HeyGen engine, `HEYGEN_AVATAR_ENGINE=iv`): 0.40 credits a second, about $0.019, more expressive, takes motion prompts. Without HeyGen, Pruna on WaveSpeed ($0.025 a second) and then Kling on kie.ai stand in; the portrait and the voice are put online for them automatically. | [heygen.com](https://www.heygen.com) · fallbacks [wavespeed.ai](https://wavespeed.ai) → `WAVESPEED_API_KEY`, [kie.ai](https://kie.ai) → `KIE_API_KEY` |
| **Scripts, editing, the fact check** | **Claude Code** | The script, the edit decisions and the fact check go through the Claude Code you're signed into — no extra key. | [claude.com/claude-code](https://claude.com/claude-code) |

\* *The Algrow link is an affiliate link. It costs you nothing extra and supports Frontier.*

**Already have keys somewhere else? Use them.** Frontier isn't tied to any of these. Send Claude Code
the link to your provider's API page (the documentation page with its endpoints) and say *"wire this
in for pictures"* — or voice, or footage watching. Claude reads it and adds it.

### Every provider Frontier knows

| Provider | What Frontier uses it for | What it costs | `.env` key |
|---|---|---|---|
| **Google Gemini API** | watching footage (first choice) | free up to 8 h of YouTube a day, then cents | `GEMINI_API_KEY` |
| **OpenLux** | watching footage (backup) — a Gemini relay | a fraction of Google's price | `OPENLUX_API_KEY` |
| **Algrow** | pictures (gpt-image-2), voice (ElevenLabs), subtitles, niche research; watching footage as a last resort | top-up credits $0.031–0.033; a picture ≈ $0.011 | `ALGROW_API_KEY` |
| **HeyGen** | the AI presenter (Avatar III by default, Avatar IV as an option), the default for every style | your HeyGen plan's credits (about $0.048 each; Avatar III 0.14 a second, Avatar IV 0.40, measured) | — (Models & Keys → Connect HeyGen) |
| **WaveSpeed** | AI presenter when HeyGen is not connected (Pruna), photo spotlight, real objects, depth pop, collage cutouts; backup pictures (Seedream) and voice | pay as you go from a prepaid balance | `WAVESPEED_API_KEY` |
| **kie.ai** | AI presenter as the last fallback (Kling Avatar 2.0), backup pictures, background remover, a Claude relay | credits | `KIE_API_KEY` |
| **ai33** | voice, if you already use it | per character | `AI33_API_KEY` |
| **Claude Code** | scripts, direction, footage picking, the fact check, descriptions | your Claude plan | — |
| **Anthropic API** | the same as Claude Code — needed on the cloud farm, optional at home | Sonnet 5: $2 in / $10 out per million tokens | `ANTHROPIC_API_KEY` |
| **Pexels** | stock footage (no new keys since October 2026) | free | `PEXELS_API_KEY` |
| **Pixabay** | stock footage and photos | free | `PIXABAY_API_KEY` |
| **Openverse** | free CC0 / CC BY photos when no stock key finds any (CC BY credited in the description) | free | — (optional `OPENVERSE_CLIENT_ID` + `_SECRET`) |
| **Wagami image search** | photos of the named people and things, asked first: the picture's own address, its page and size; Frontier downloads it from that page | $2 per 1,000 searches (nothing when none is found) | `WAGAMI_API_KEY` |
| **Brave Search** (optional) | photos of the named people and things, with the caption that says who they are — after Wagami, when it finds too few | $5 per 1,000 searches, $5 free credit a month | `BRAVE_API_KEY` |
| **YouTube** (yt-dlp) | real footage | free | — |
| **Internet Archive** | free public-domain and CC footage | free | — |
| **RunPod** + **Cloudflare R2** | the cloud farm | about $0.17 an hour per machine; R2 free tier | `RUNPOD_API_KEY`, `FARM_BUCKET_*` |

If a service is missing, everything that doesn't need it still works — Options shows the feature in
red with the exact key that would unlock it.

---

## The channels that come with it

| Channel | What it looks like | Per minute, with the Gemini free tier |
|---|---|---|
| **Documentary** *(the default)* | Streaming-documentary look: real YouTube footage of the real events, maps, real newspaper pages, real photos and objects, paper-collage scenes, quiet premium graphics, sound design. | about $0.08 |
| **3D** | History rebuilt in real-time 3D on your graphics card: drone and FPV shots, ships, oceans, planets, crowds — directed and checked by Claude. | about $0.05 (the voice) + Claude on your plan |
| **NOCTURNE** | 3D + archive: wars, spies and assassinations — the moments nobody filmed rebuilt in 3D at night (FPV drone moves, silhouettes, moonlight), cut against real black-and-white newsreel, real photographs on a dossier desk, negative-flash cuts — directed and checked by Claude. | about $0.05 (the voice) + Claude on your plan |
| **QUEST** | History played as a 3D video game: "Level one. You're a recruit…" — a chibi hero with a face levels up through every rank in a bright low-poly toy world, with a full game HUD (level badge, rank, XP, stat bars, quests, item hotbar, level-up cards, boss bar). | about $0.05 (the voice) + Claude on your plan |
| **FOLIO** | A moving picture book: every shot an illustration Claude draws in code, the same characters all film, paper diagrams, a written score. | about $0.05 (the voice) + Claude on your plan |
| **Sports documentary** (COURTSIDE) | Archive-film sports stories: VHS texture, Kodak strips, film maps, old newspapers, interview soundbites. | about $0.04 |
| **DOSSIER · DEEP · LEGEND** | Look kits for true crime, military mysteries, and a star's story in their own cloned voice. | about $0.03–0.04 |
| **KINETIC · ATLAS · HUSTLE** | Look kits for essays, cartoon history and make-money videos — more drawn pictures. | about $0.10–0.15 (ATLAS + about $0.50 once for four animated clips) |
| **Modern Homes** | Practical home advice — products, cleaning, repairs — framed in a rounded card over warm paper, with big serif titles that land one line at a time. | about $0.09–0.11 |
| **WORKSHOP** *(AI Avatar)* | The man who has done the job for forty years shows you how, on paper: he is on screen ~18 s a minute at the bench, the fire or the yard, and what he explains is drawn as hand-tinted engravings on aged sheets over his own place, with his rules on torn paper strips. Sells your own book if you build one with `offer.py` ([README-OFFER.md](README-OFFER.md)). | about $0.70 all in — the presenter is about $0.35 of it on HeyGen, $0.45 when Pruna stands in |
| **HORIZON** | Data documentaries: real news footage full frame, and the numbers drawn from World Bank and UN data — charts, population pyramids, documents, quotes. | about $0.05 |
| **HACKER** | Cyber-war documentaries: neon line characters on black, coloured by side (green hackers, red enemy, blue institutions), a dark globe that whip-spins to every named country, pixel decodes of every date and number, rebuilt posts and case files; footage only inside a tilted monitor. | about $0.05 |
| **HISTORY** | The story of a city, an empire or a dynasty in sepia oil paintings that drift and dissolve into each other, the longest-held ones brought to life; a parchment map where realms spread, armies march and battles are marked; Roman-capital titles with the year, a gold medallion for every ruler, paper burning at the turning points. No footage, no captions. | about $0.10 + $1.50–3 a video for the moving paintings |
| **ALMANAC** | The history of people and things: archive film printed in three inks, collector's cards, press proofs. | about $0.05 |
| **2D Stories** | A POV money story in flat 2D pictures with one consistent main character. | about $0.15 |
| **Carl Jung — dark psychology** | Dark psychology narration over stock footage and AI images. | about $0.05 |

Those are the recommended setup's prices: footage watched free on Gemini, pictures on Algrow top-up credits.
A 30-minute documentary comes to about $1–2 plus voice credits (a 37-minute one measured about $1.30 in
pictures). **Watching footage on paid credits instead adds about $0.25 a minute** — that is where the older
"$0.50 a minute" for a documentary came from.

A style is one file in `styles/`. Your own channels live there too — Claude writes them for you.

**See before you spend.** One finished video per channel sits in `samples/` — open them before
installing anything. Inside the app each channel card plays its sample, and **Watch sample** shows it
big with sound.

**A channel adapts to the title.** Documentary has variants in `styles/variants/` that it switches to by itself when a title calls for them: a video-game story gets the gaming explainer, a grooming or style how-to gets the how-to look. The log says which look was chosen. Add your own variant by copying one and changing `match` — the sentence that describes the titles it is for.

Every channel writes in its own voice, and Frontier adds the same retention craft on top of its prompts: a hook that confirms the video in the first seconds, opens one specific question and stacks two or three hard specifics; a chain of payoffs that always opens the next question; the title's big payoff foreshadowed and then delivered; no invented facts. Set `"script_craft": "story"`, `"teaching"` or `"off"` in the style file. A script you paste yourself is never rewritten.

**How a documentary is edited.** One director reads your narration and decides, sentence by sentence,
what the viewer sees on top of the real footage. The opening is the hook and gets the most: newspaper
pages on the first reported facts, a map of the first place, a real photo of the first person,
labels for every name and number. After that the video breathes — real footage carries it, with maps
whenever the story moves, graphics on the numbers that matter and real photos often. Then a second
pass checks every real shot against the words over it and swaps the misleading ones.

### ✨ Let AI create the style for you

The default style: pick the **✨ AI Style** card (step 1 → Change style → the style library; the plain Documentary
tile switches it off). Claude reads each title and designs that video's
own look from the styles that come with Frontier: a base look (the documentary graphics or a look kit such as
DOSSIER, COURTSIDE, HORIZON, DEEP, HACKER or HISTORY), a few settings borrowed from a second one, and the film's own
palette, title font, captions, footage grade, map skin, music mood and pace, plus notes that steer the script and
the edit for that title. Your Documentary voice stays. No 3D, no presenter. The look is saved with the video
(`auto_style.json`), so a re-render keeps it, and the run shows its name. Details and switches: README-STYLES.md.

---

## Translate a channel — any channel that works, in your language

Open **Translate a channel**, paste a YouTube channel that works (`youtube.com/@name`) and pick your language. In
about four minutes Frontier reads it (every video and its views, what is said in their best ones), studies **how its
videos are made** — a video model watches their most popular one — and builds your version on Frontier's own engine:
**your style** (the Frontier look made for their kind of video, with a narrator in your language and their writing
craft), **three names**, a **new profile picture** in the spirit of theirs and the **banner**, and **their five most
popular videos with the titles in your language**. Then **Make the first video** — on this computer or in the cloud —
and switch on **one new video every day**. It reads channels through **NexLev** (its MCP is free on every NexLev
account) or **Algrow**; see `README-TRANSLATE.md`.

---

## Upload desk — a person uploads your videos, never a bot

Google closes whole accounts for automated uploads, so Frontier never uploads by itself. Connect your Cloudflare once
(free, two minutes) and every finished video lands on an **upload desk** — a page for the person who uploads your
videos, with the video, its thumbnails, the title, the description with chapters, the tags and every setting to pick,
step by step. They upload it by hand in YouTube Studio and tick it off; you see the link in Frontier and the files
delete themselves a day later. Send videos from All Projects, or let a workflow do it every morning (**Send to the
upload desk** after **Make the video**). The page has a ready job post for hiring an uploader; see `README-UPDESK.md`.

---

## Ideation — new titles for your channel every morning

Open **Ideation** in the sidebar and paste your channel's link (`youtube.com/@yourchannel`, or any of its videos).
Every morning (from 6:00, or as soon as Frontier is running again) Frontier reads the channel and writes about ten
finished titles it hasn't made yet — **in the channel's own language**, each with **why it will work** in English:

- **Your channel first.** Its core niche is read from its own titles, and most ideas stay inside it. Your
  **outliers** (2× your median or more) are doubled down on: the next episode of a series that took off, the same
  promise about a new person or place.
- **The niche on English YouTube** — whatever language you publish in, the niche's outliers are searched in English,
  and the title formats and subjects come from the English channels closest to yours. Ranked on the *median* of every
  attempt, never on one lucky video; a format where most attempts sink is marked **Swing**, a proven one **Bet**.
- **Linked channels.** Run the same niche in several languages? Link the channels: when a video blows up on one,
  the idea comes to the others, rewritten for their audience.
- **Your instructions** for the ideas ("only North Korea", "more escape stories") are read first, like a prompt.
- Similar ideas sit together in groups; nothing is ever suggested twice.

The numbers beside an idea come straight from the data, not from the AI. Click a title: pick the style, length,
language and any extra instructions, then **Render in the cloud** (the script and voice are written on your computer,
a rented machine renders it — see Cloud rendering) or **This computer**.

Ideation runs on **Algrow** — its channel research is part of the subscription (no credits per idea) — plus a call
or two to your Claude Code a day per channel. Already on Algrow (API or MCP)? Paste your API key on the Ideation page
(Algrow → Settings → API keys). No Algrow yet: [go.algrow.online/tool](https://go.algrow.online/tool)*.

\* *The Algrow link is an affiliate link. It costs you nothing extra and supports Frontier.*

---

## Workflows — let Frontier make a video every morning

**Workflows** is a canvas of blocks you connect: a start block (*every day at 08:00 — or as soon as the computer is
on after that*), **Scan a channel** (Ideation), **Pick one title** (the smartest pick reads your latest videos first,
or the top bet, an outlier to double down on, what blew up on a linked channel), and **Make the video** with your
defaults — style, length, language, your standing instructions for the script, cloud or this computer. Start from the
template *Every morning: a new video*, change what you like, switch it on. **Run now** runs it at once; every run
shows each block's result and why one stopped. Frontier has to be running (or start later that day) for it to fire.

---

## Sell your own book from your channel

Your presenter channel teaches something — `offer.py` turns it into a product: a 60-lesson illustrated PDF book
(fact-checked, with a problem index and a cheat sheet), the landing page that sells it, a Stripe checkout on Vercel,
a launch guide, and a QR code + short link in every video so Stripe shows which video sold each copy. Open Claude
Code here and say **"build a product for my channel"**, or read `README-OFFER.md`. The bar it is held to is
`offer/PLAYBOOK.md`.

---

## Options — everything a video can be built from

When you pick a style, **Options** shows every feature it offers, all ticked. Untick anything you
don't want in *this* video. A feature whose API key is missing is shown **in red** with the exact
key to add — so you see it before you press Create, not halfway through a render.

Every switch shows roughly what it costs per minute with the services in your `.env`, and next to
**Length** you see the estimate for this video — how long it takes to render and what it costs.

| Switch | What it does | Needs |
|---|---|---|
| **YouTube footage** | Real footage of the real events, people and places. Claude writes a search for every ~30 seconds of narration, a video model watches the results and logs every shot, Claude picks the shots that show what's being said, and only those seconds are downloaded — trimmed, cropped clear of logos and black bars. Official uploads come first. Long videos are only watched where they talk about your story. | yt-dlp + **one** of: Gemini (free) · OpenLux · Algrow · WaveSpeed · kie.ai |
| **Stock footage** | Stock b-roll searched from the narration. | Pixabay or Pexels (free) — [README-PROVIDERS.md](README-PROVIDERS.md#stock-footage-pexels-pixabay-openverse) |
| **AI images** | Pictures drawn for the exact words they sit on. | Algrow · WaveSpeed · kie.ai |
| &nbsp;&nbsp;↳ **Depth pop** | A person or a car in a picture slowly lifts off it while the background pulls back. | WaveSpeed · kie.ai |
| **Motion graphics** | Animated scenes for the numbers, dates, names and turning points — plus text labels on the footage, and name labels that follow a person's face. | nothing extra |
| **Vox style scenes** | A few moments told as hand-cut paper collage — real people as halftone cutouts, pins, red string, typewriter labels. | WaveSpeed · kie.ai |
| **Map animations** | Whenever the narrator names a place that matters: a real satellite floor tilted in 3D (or your channel's own map look), the place lit up, pins, routes — and missiles or flights as arcs climbing off the map with an arrow. Timed to the word. | nothing extra |
| **Photo spotlight** | A real photo of who or what is being named; the rest darkens as the camera pushes in. | WaveSpeed · kie.ai |
| **Real objects** | The things the narrator names, cut out of real photos and flying in. | WaveSpeed · kie.ai |
| **Newspaper animations** | The real article behind a claim — or the printed page of the day for older stories — the line highlighted. | nothing extra |
| **Sound design** | Whooshes, hits, risers, taps — all synthesised — plus your own music bed, dipping under the voice and changing from video to video. | nothing extra |
| **AI presenter** | A real-looking person speaks to camera. Pick the face (filtered to your narrator's sex) and the intro, 1–30 seconds. An intro-led style lets you choose how many times it appears (1–6): later appearances are spread through the video, each from the start of a sentence to its end, at least 10 seconds apart and never in the last 20 seconds — a short video fits fewer, and only the ones that fit are made and paid for. A presenter-led style (WORKSHOP) sets its own pace — about 18 seconds of every minute — and Options shows how many appearances that makes. **HeyGen Avatar III draws it by default**, on your HeyGen plan's credits (0.14 a second measured, about $0.007, plus 1 credit once per new photograph; Avatar IV — 0.40 a second, about $0.019 — under Models & Keys → Presenter → HeyGen engine); without HeyGen, Pruna on WaveSpeed ($0.025 a second), then Kling on kie.ai. A clip HeyGen cannot draw (out of credits) is drawn by the fallback, and a re-render reuses it instead of paying twice. | HeyGen (Connect in Models & Keys) · or WaveSpeed · or kie.ai |

Also in Options:

- **Use your own script** *(optional)* — paste a finished script and Frontier narrates exactly that.
- **Extra instructions** *(optional)* — anything for this one video: "focus on the engineers",
  "no graphics in the first minute", "UK spelling". Paste YouTube links too — a video on the same
  story, or a whole channel: the script builds on their facts, in its own words.
- **Output** — burnt-in subtitles, thumbnails, a YouTube description with chapters and sources.

**Your title matters most.** A specific title ("New Coke: The 79-Day Disaster That Saved Coca-Cola")
makes a far better video than a vague one ("Coca-Cola history").

---

## Cloud rendering — the walkthrough

Rendering pins every core on your computer for hours. The farm rents one Linux machine per video:
each renders, uploads the finished video to your own storage and **switches itself off**. Queue five
titles in the evening, collect five videos in the morning.

**Be clear about what it buys you.** It will not make one video faster — a rented core is slower
than a modern laptop's. It buys your computer back, five videos at once, and a datacentre's
connection for downloading footage.

**What it costs:** about **$0.10–0.30 of machine time per video**, your usual API calls unchanged,
and one new bill: a rented machine isn't signed into your Claude Code, so the smaller Claude calls
made there (picking shots, building labels) become paid Anthropic API calls. The big ones — the
script, the voice, the stills and the edit plan — are made on **your** computer before anything is
rented, so you read the script before paying to have it filmed.

Setup takes about fifteen minutes and rents nothing:

**1. Cloudflare R2 — where the finished videos land** (free tier)
1. Make a free account at [dash.cloudflare.com](https://dash.cloudflare.com).
2. Left menu → **R2 Object Storage** → **Create bucket** → name it `frontier-farm`, location **Automatic**.
3. On the R2 page → **Account details** → **API Tokens** → **Manage** → **Create API token** →
   **Account API token**, permission **Object Read & Write**, limited to `frontier-farm`.
4. It shows an **Access Key ID**, a **Secret Access Key** and an endpoint
   `https://<account id>.r2.cloudflarestorage.com`. **The secret is shown once** — copy all three now.

**2. RunPod — the machines**
1. Make an account at [runpod.io](https://runpod.io).
2. **Billing** → add **$10**. At a few cents to thirty cents a video it lasts a long time.
3. **Settings** → **API Keys** → **Create API Key**, permission **All**. Copy it — RunPod won't show it again.

**3. A Claude key for the machine**
[console.anthropic.com](https://console.anthropic.com) → **API Keys** → create one → put a few
dollars on it.

**4. Put them in `.env`**
```
RUNPOD_API_KEY=the key from runpod
FARM_BUCKET_ENDPOINT=https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com
FARM_BUCKET=frontier-farm
FARM_BUCKET_KEY_ID=the access key id from r2
FARM_BUCKET_SECRET=the secret access key from r2
ANTHROPIC_API_KEY=the key from anthropic
```
Your other keys (Gemini, Algrow, WaveSpeed, kie.ai) travel with each job, so the machine uses the
same providers you do at home. The AI presenter works on the farm too — but a pod has no HeyGen sign-in, so there
it is drawn by Pruna (WaveSpeed) or Kling (kie.ai).

**5. Check before you spend anything**
```bash
python -m farm.farm check
```
It writes a test file to your bucket, reads it back, deletes it, and asks RunPod whether your key
works. **It rents nothing.** Don't go further until every line is a tick.

**Using it.** In the app, tick **CLOUD RENDER** under the Create button (it stays greyed out, listing
what's missing, until the keys are in). Pressing Create now does the waiting half on your computer —
script, voice, thumbnail, the edit plan — and queues the job. Queue as many as you like, read the
scripts, then press **Start the farm**. **Finished on the farm** lists the finished videos with a
Download button. From the command line:

```bash
python -m farm.farm queue "New Coke: The 79-Day Disaster That Saved Coca-Cola" --style documentary
python -m farm.farm run --pods 5
python -m farm.farm status               # what every machine is doing
python -m farm.farm pull                 # into output/<channel>/, same as a local render
python -m farm.farm kill                 # everything off, right now
```

**Your money is protected four ways:** a pod switches itself off when its render ends; a watchdog
inside it kills it at `FARM_MAX_MINUTES` (240); your computer watches too and ends anything that
overruns; and `farm.farm kill` switches everything off with one command. `FARM_BUDGET_USD` (10) stops
a batch that spends more than you meant, `FARM_MAX_PODS` (5) caps how many run at once.

**[README-RENDER-FARM.md](README-RENDER-FARM.md)** has every setting, how to make pods start faster,
and what to do when a card isn't available.

---

## Install

**System requirements:** macOS 13 Ventura or newer (Apple silicon or Intel) or Windows 10/11, 64-bit. Frontier draws
its graphics in Chromium, and current Chromium needs macOS 13 — **macOS 12 or older is not supported**: the app does
not start there, and the Chromium it installs does not run there. The app's tools (Python, packages, Chromium) take
about 2.5 GB; videos need several GB each.

**With the app** (recommended): https://frontier-dl.frontier-hq.workers.dev/app — install it like any app and paste
your licence key. Keep the app and your Frontier folder apart: never install the app *into* your Frontier folder.

**Uninstall:** in the app, **Help → Uninstall Frontier…**. It lists every path: the app's own tools go to the Trash,
and your Frontier folder (styles, keys, videos) and your videos folder stay exactly where they are. Then drag the app
to the Trash (Mac); on Windows the app's uninstaller starts, and it removes only the files the app installed. Never
delete your Frontier folder to "reinstall" — Engine → **Repair the Python environment** rebuilds the tools.

**Without the app** you need **Python 3.10+** ([python.org](https://python.org)), **ffmpeg** (Mac: `brew install ffmpeg` ·
Windows: `winget install Gyan.FFmpeg`) and **Node.js** ([nodejs.org](https://nodejs.org) — YouTube needs a
JavaScript runtime to hand over the good formats). Then:

```bash
pip install -r requirements.txt
playwright install chromium
cp .env.example .env
```

Open `.env` and paste in the keys you have — start with `GEMINI_API_KEY`. **On Windows** it's the same
in PowerShell (`copy` instead of `cp`; use `py` if `python` isn't found). After installing ffmpeg or
Node, open a **new** terminal so it's found.

## Run

```bash
python app.py
```

Your browser opens. Pick a style, type a title, choose a length, look through Options, press
**Create video**. While it renders, the page shows every stage as it happens — script, voice,
footage, edit, scenes, graphics, render, sound, final — and **Details** opens the full log.
A 10-minute documentary takes roughly 40–60 minutes on a laptop.

**Stop, continue, cancel.** In Progress, and each render's own page, has **Stop**: the render ends within seconds, at
any step, and keeps everything it made. **Continue** puts it back in the queue and picks it up where it stopped — the
script, the voice, the footage and finished segments are not made again. **Cancel video** takes it out for good: it
stops, leaves In Progress, and what it made goes to the Trash (a video you finished before always stays). A video
waiting in line has **✕** to take it out of the queue, and a failed render has **Try again**. A stopped video is still
there after a restart — and so is one that was rendering when you closed Frontier.

**The voice.** Step *Voice* shows who reads the video — the channel's own narrator, with a ▶ sample. *Change voice*
opens the library of your voice service: **ai33** (ElevenLabs' public library of ~19,000 voices, MiniMax's voices and the
voices you cloned there), **Algrow** (ElevenLabs' library) or **WaveSpeed** (ElevenLabs' preset voices, or paste any
ElevenLabs voice id). Search by name, accent or mood, play the sample, press *Use this voice*: the pick is kept for that
channel (`voice_picks.json`), so every video it makes speaks with it — from the app, from Claude Code and on the render
farm — and *Reset* brings the channel's own voice back. Only services whose key is in `.env` are offered.

**Your own voiceover.** *My own voiceover* takes a recording you made (mp3, wav, m4a, flac… or a video, and its sound is
used). Frontier levels it, transcribes it for the captions and builds the whole video on it in the channel's look —
footage, graphics, maps, music, presenter. The video is as long as the recording, one recording makes one video, and it
renders on this computer (not on the farm). Paste your script in Options too and the captions spell every name your way.

---

## Make it yours

You own the code. Everything is changeable by asking Claude Code in plain words:

- *"Make a new style for my true-crime channel, based on DOSSIER, red accent."*
- *"Use a different serif for the graphics and make the numbers bigger."*
- *"Add a graphic that shows two people side by side with their dates."*
- *"Captions off by default, and the music quieter."*
- *"Add my own presenter — a woman in her forties in a navy blazer."*

**Write in someone else's voice.** Paste two or three scripts (or transcripts) from channels you admire into
Claude Code and say *"write our script prompt in this voice"* — Claude reads how they open, how they turn, how they
end, and rewrites your style's `prompts.outline` / `prompts.script` to match. Your own scripts work the same way:
paste one into Options → *Your own script* for a single video, or hand Claude ten of them to learn your voice for
every video after.

**Your own presenter.** Drop a portrait PNG into `assets/avatars/` with an entry in `avatars.json`
(`id`, `gender`, `niches`, `file`, `persona`) — or ask Claude to draw one. The persona text matters: it's
pasted into the picture prompts so the same person appears in the stills. The presenter speaks your
channel's own voiceover; if you switch the voice to the other sex, change `voice.gender` too.

The finished `video.mp4` has the presenter already in it; `video_plain.mp4` beside it is the same film
without. Turning the presenter off, picking another face or changing how many times it appears, on a
re-render of the same title, swaps only the presenter's stretches — the rest of the video is not assembled
again. If the presenter service fails on the intro, the video still ships, just without the presenter; a
later appearance that fails costs only that appearance.

Claude changes the files, renders a preview and **looks at it** before telling you it's done.

See things before you spend anything:

```bash
python docgfx.py preview          # every documentary graphic -> preview/docgfx/
python sfx.py preview             # every sound effect -> preview/sfx/
python youtube.py search "Apollo 11 launch footage"
python maps.py demo               # a map animation
python preview.py --all           # every classic motion graphic in your style's look
python check_templates.py         # did anything break?
python check_video.py <slug>      # a finished video: pacing, repetition, language, audio
```

### Map looks

A channel picks its map look in its style file: `"maps": {"skin": "terrain"}` is the satellite
war-room floor (tilted, white borders, arrows for flights), `midnight` a glowing dark globe, `paper`
an old atlas, `clean` a news explainer, `film` an archive-documentary look. `every_s` sets how often a
map may appear. Maps a director places are kept through the footage pass; one per 40 seconds is
normal for a story that moves around the world.

### Music

Frontier never ships music. Drop tracks you have the rights to into `assets/music/<style>/`
or straight into `assets/music/`. With **Sound design** on, one plays under the whole video, levelled
against the narration and mastered to YouTube's loudness (-14 LUFS). Name several tracks in
`look.sound.track` (`"track a | track b | track c"`) and `look.sound.body_tracks`, and Frontier
**changes the music from video to video** — each new video gets the track that channel has gone
without longest, so two videos in a row never sound the same. Levels live in `look.sound`:
`music_rel_db`, `duck_db`, `sfx_db`, and `intro_s` / `intro_db` / `after_db` to let the opening carry
the music.

### "Sign in to confirm you're not a bot"

The surest fix is your own proxy: **Models & Keys → Under the hood → YouTube proxy**. Paste the
address from your proxy provider (`http://USER:PASS@host:port`; put `{session}` where the provider
takes a session id and every video gets its own address), pick **Only when YouTube blocks this
computer** or **For every YouTube download**, and press **Test the proxy**: Frontier asks YouTube for
one short public video through it. A residential proxy works best. The address is write-only — it is
never shown again or written to a log.

A long documentary asks YouTube for hundreds of things in an hour, and a burst like that can get
the run blocked. Without a proxy, put these in `.env`, the first two on their own first:

```
YT_SLEEP=2                          # seconds between requests
YT_WORKERS=2                        # yt-dlp runs at once (normally 6 to 8)
YTDLP_COOKIES_FROM_BROWSER=chrome   # sign in as yourself: chrome, brave, edge, firefox, safari
```

Use a spare Google account for the cookies, never the one your channel lives on. It is slower, not
weaker. `look.youtube.sources: ["youtube", "archive"]` lets the Internet Archive answer whatever it
can — its films are free, and it asks nothing of you. A run that has already watched its videos keeps
them in `<job>/youtube/catalog`, so starting the same video again costs almost no requests.

When YouTube blocks part of the downloads the video runs short of footage. The Real footage step then
says `⚠ YouTube footage is short: … YouTube blocked N download(s)` with the fix (cookies or a proxy).
Before anything is held or shown twice, Frontier picks again from the videos it already watched
(`YT_TOPUP`), and the Internet Archive while YouTube refuses. A real shot only comes back when nothing
else is left — `<job>/footage_replays.json` lists every one. Add the cookies and run the video again
to replace them.

### Footage you didn't film

YouTube footage belongs to whoever filmed it. Documentary channels use short excerpts for
commentary and transformation, but fair use depends on your country and how you use it, and a
rights holder can still claim a video. You decide what you publish — check anything that matters.

---

## Cost

| Channel | With the Gemini free tier *(recommended)* | Footage watched on paid credits |
|---|---|---|
| Documentary | about $0.08 a minute | about $0.50 a minute |
| 3D | about $0.05 a minute (the voice) + Claude's directing on your plan | the same |
| NOCTURNE | about $0.05 a minute (the voice) + Claude's directing on your plan; the 3D renders on your graphics card — see [README-NOCTURNE.md](README-NOCTURNE.md) | add about $0.15 a minute for the archive footage |
| FOLIO | about $0.05 a minute (the voice) + Claude's drawing on your plan — see [README-FOLIO.md](README-FOLIO.md) | the same — no footage to watch |
| Sports documentary | about $0.04 a minute | about $0.60 a minute |
| DOSSIER · DEEP · LEGEND | about $0.03–0.04 a minute | about $0.30 a minute |
| KINETIC · HUSTLE | about $0.10–0.15 a minute | add about $0.25 a minute |
| ATLAS | about $0.15 a minute + about $0.50 once for four animated clips | add about $0.25 a minute |
| Modern Homes | about $0.09–0.11 a minute | the same — no footage to watch |
| WORKSHOP | about $0.70 a minute all in — the presenter (about 18 s of every minute) is about $0.35 of it on HeyGen, $0.45 when Pruna stands in | add about $0.25 a minute |
| HORIZON · ALMANAC | about $0.05 a minute | about $0.30–0.60 a minute |
| HACKER | about $0.05 a minute — the graphics are drawn on your computer | about $0.30 a minute |
| QUEST | about $0.05 a minute (the voice) + Claude on your plan; the 3D renders on your graphics card — see [README-QUEST.md](README-QUEST.md) | the same — no footage to watch |
| HISTORY | about $0.10 a minute + $1.50–3 a video for up to ten paintings set in motion (kie.ai) — see [README-HISTORY.md](README-HISTORY.md) | the same — no footage to watch |
| 2D Stories | about $0.15 a minute | the same |
| Carl Jung — dark psychology | about $0.05 a minute | the same |

**With the Gemini free tier, watching footage costs nothing** — a 30-minute documentary comes to about
**$1–2 plus voice credits** (measured: a 37-minute documentary, about $1.30 in pictures plus voice credits).
Claude Code usage comes from your own Claude plan; every render ends with a line saying how many calls it made.

### Buy Algrow credits as top-ups, not out of the plan

Algrow sells the same credit two ways:

| | Price per credit | A gpt-image-2 picture (0.35 credits) |
|---|---|---|
| **Top-up** — Boost 150/$4.99, Creator 405/$12.99, **Studio 1000/$31.49** | **$0.031–$0.033** | **about $0.011** |
| Plan allowance — Professional $45 for 300 credits | $0.15 | about $0.053 |

Top-up credits are about **4.5× cheaper** than plan credits and, per Algrow's own page, never expire.

### Footage watching — who is asked, in what order

A video model *watches* candidate videos to find the right seconds, and that is where the money
would go. Frontier tries the watchers **cheapest first** and only falls through when a key is
missing or a quota runs out:

| Order | Watcher | What it costs | Key |
|---|---|---|---|
| 1 | **Google Gemini API** *(recommended)* | **free** up to 8 hours of YouTube a day (≈ one new video a day), then cents | `GEMINI_API_KEY` |
| 2 | **OpenLux** | a fraction of Google's price — the cheapest backup | `OPENLUX_API_KEY` |
| 3 | Algrow | about 1 credit per 4 minutes watched — the dearest option here | `ALGROW_API_KEY` |
| 4 | WaveSpeed / kie.ai | Gemini through their gateways | `WAVESPEED_API_KEY` / `KIE_API_KEY` |

Google never charges a free-tier key: when the day's quota is used up it simply refuses, and Frontier
moves on to the next watcher. Free-tier daily limits reset at midnight Pacific time. A second video
on the same story in another language reuses the first one's footage and watches almost nothing.

**Running low on WaveSpeed?** Frontier keeps a reserve (`WAVESPEED_RESERVE_USD`, default $0.50):
below it, collage and object pictures are drawn on Algrow instead, cutouts are made by kie.ai's
background remover when there is a `KIE_API_KEY`, and nothing stops halfway.

---

## Files

```
app.py            the local web UI
make_video.py     the pipeline
director.py       the editor: which scene, label or graphic shows each sentence
styles/           one file per style — yours live here too
features.py       the Options switches and the keys each needs
youtube.py        YouTube footage: search, shot logging, cutting
archiveorg.py     free Internet Archive footage
docgfx.py         the documentary graphics
cinema.py         chapter cards, year cards, name labels that follow a face, footage treatments
maps.py           map animations          (README-MAPS.md)
headlines.py      newspaper animations    (README-HEADLINES.md)
photofx.py        photo spotlight, real objects, depth pop (README-PHOTO-FX.md)
vox.py            Vox style collage scenes (README-VOX-STYLE.md)
avatar.py         the AI presenter (HeyGen by default, heygen.py); faces in assets/avatars/
kits.py           the look kits            (README-STYLES.md)
sfx.py            sound design and the music bed
farm/             the cloud farm           (README-RENDER-FARM.md)
motion.py         the classic motion graphics
samples/          one finished video per channel
assets/           fonts, maps and the satellite floor, textures, presenters, reference pictures
output/           your finished videos, one folder per channel
```

**Where a video lands.** Every channel has its own folder in `output/`. In it, every video has a folder named after
its title that holds only what goes to YouTube — the video once, its description (`<title> - description.txt`) and
its thumbnails. Everything else the render made — the voice, the footage, the segments, the plans — is in the
channel's `_work/` folder, so a re-render of the same title still reuses all of it.

```
output/documentary/
    Why Airplane Windows Are Round/
        Why Airplane Windows Are Round.mp4
        Why Airplane Windows Are Round - description.txt
        thumbnail_1.png
    _work/
        why-airplane-windows-are-round/
```

Videos made with an older Frontier sit straight in `output/` with the video twice. `python tidy_output.py`
shows how it would sort them into this layout; `python tidy_output.py --apply` does it and removes the
second copy of each video (nothing is re-rendered). On Windows, keep the output folder's own path short
(`FRONTIER_OUTPUT=D:\Frontier`, say): the working folders sit two levels deeper than they used to.

Every finished video is also in **Your videos** at the bottom of the app — **Open in Finder** (or
**Open in File Explorer** on Windows) opens its folder with the video selected, named after its title.

## Updates

**Moving to a new full version** (for example from Frontier 5 to 6.0): the Frontier app does it for you (Settings → Updates). Or unzip it next to your old folder and follow `UPDATING.md` — one prompt for Claude Code moves your keys, channels and music over.

Updates come from the Whop as a small pack. Unzip it anywhere and tell Claude Code
*"install the update in ~/Downloads/Frontier-5-UPDATE"*, or run it yourself:

    python Frontier-5-UPDATE/update.py Frontier-5-UPDATE --into ~/Desktop/Frontier

Files you never touched are replaced; files you changed are left alone, with the new version beside
them as `.new` for Claude to merge. Everything replaced is backed up first. Your `.env`, your styles
and your `output/` are never touched.

## Licence

You bought this. Use it, change it, run as many channels on it as you like. Don't resell the tool
itself. The satellite floor under the maps is Natural Earth (public domain); fonts are under their
own open licences in `assets/fonts/`.
