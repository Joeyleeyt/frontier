# Short-form studio — shorts with an AI presenter, any niche

Your character first, then a niche and a topic — or a product: 1–20 vertical videos out (9:16, 20–60 s). An AI
character talks to camera, AI shots show what it says, and every video comes with captions, music, an ad cut, a
teaser and a ready caption. Value videos need no product at all (health, inspiration, travel tips, relationships …);
a product is one of the two choices of step 2.

**Open it:** sidebar → **Short-form**, or Home → *Short-form videos*, or ⌘K / Ctrl+K → *Make short-form videos*.

## What a video has

- A 1080x1920 master, 30 fps, −14 LUFS: ready for TikTok, Reels and Shorts.
- A talking presenter with real lip-sync (HeyGen Avatar III, or Avatar IV).
- Action shots: hands using the product, b-roll, the product up close.
- Captions, music, whooshes and pops. A hook card over the first words is off by default.
- An ad cut (≤ 30 s), a teaser (≤ 15 s), a poster and the post text.
- No AI label burned into the picture by default: tick "AI-generated" when you post (the switch is in the Videos step).

## The 4 steps

| # | Step | You | Frontier |
|---|---|---|---|
| 1 | **Character** | A presenter from the library or your own photo (consent box); optional: who they are ("a calm travel blogger") and where they film; the voice | Keeps your pick — nothing is drawn yet — and matches a voice to the face unless you pick one (see below) |
| 2 | **Niche & topic** | **Value videos · no product**: a niche (16 to pick from, or your own), a topic (optional), notes, the videos' language. Or **Promote a product**: 1–6 photos, a link and/or one line, or one of your Products | Writes the topic card (what viewers get, who it's for, key points, what never to say) — or reads the product and cuts it out — then draws your character once, 9:16, in a place that fits the topic or the product. Every line of the card can be edited in place |
| 3 | **Scripts** | How many (1–20), length (20/30/45/60 s), language, formats, call to action, Copy a video, look, presenter, caption style, room sound, music, AI label (a product adds the reach / sell mix); then **Write N scripts** and read, edit, regenerate or remove each one | N different scripts, each one claims-checked |
| 4 | **Video** | Lean / Standard / **Smart** (a new batch starts here) / Pro / Premium, an optional $ cap per video, then **Make N videos** | ≈ $ a video, $ in total, HeyGen credits |

Then the batch view: 9:16 players (Master / Ad cut / Teaser), **Download**, **Copy caption** and the cost of each video.
Finished shorts are also in **All Projects** as 9:16 cards with a "Short" badge.

- Writing the topic card (or reading the product) and drawing the character take about a minute. Writing the scripts
  takes a few minutes.
- Rendering takes about 10 minutes for a 30 s short. Videos render one at a time in the queue.
- Shorts render on this computer only (the render farm has no HeyGen sign-in).
- A new face for the same batch is drawn again in the same scene (step 2 does it); the scripts are marked to rewrite.
- Batches made before 22 Oct 2026 open on the same four steps with their product and their character.

## Value videos (no product)

Step 2 → **Value videos · no product**. Pick a niche — Health & wellness, Inspiration & motivation, Travel tips,
Relationships, Money & finance, Food & recipes, Fitness, Beauty & self-care, Parenting, Productivity & study, Home &
cleaning hacks, Tech tips, Pets, Mindset & spirituality, Career & business, Facts & curiosities — or **Your own…**.

- **The topic card.** Claude writes it from the niche, your topic and notes: the title (in the videos' language), what
  viewers get, who it's for, 3–6 key points, facts it may state, what never to say, things the presenter can do on
  camera, where they film. Leave the topic empty and Frontier picks a strong one for the niche.
- **Every video is a value video**: no product, brand, app, shop, link or price; no shot holds a product; the length
  is the one you picked (20–60 s).
- **Formats**: only the ones that work without a product, ranked for the niche (`shorts/niches.json`): 3 Things, Stop
  Doing This, Spot the Signs, Not X Not Y, Swap Board, Day 1 → Day N, Mix Reveal (food) …
- **Call to action**: *Follow for more* (the default), *Comment keyword* ("comment STEPS and I'll send you the full
  steps" + follow — answer the comments, e.g. with ManyChat), *Link in bio*, or *Custom*. There is no shop cart.
- **No "#ad"**: the post text says "AI-generated" only (a product's video says "#ad · AI-generated").
- **Niche rules** go into every prompt. Health, fitness and beauty use the health rules (general wellness, never
  medical advice; no diagnosis, cure or symptom promises; never a doctor or an expert). Money is education only (no
  returns or income promises, no picks). Relationships never diagnose people.
- The same character can make many topics: change the topic in step 2 and write the scripts again.

## The voice

- **Matched to the character.** Unless you pick a voice, Frontier picks one that fits the character's sex, age,
  accent (from the face: a South Asian woman of 46 gets an Indian-English voice in her forties) and vibe (a tired,
  warm home cook never gets a "professional, bright" announcer). It searches ElevenLabs' voice library (your key needs
  the Voices permission; else ai33's copy of the library if `AI33_API_KEY` is set; else Frontier's bundled shelf of
  library voices), prefers conversational / social-media voices over narrators and presenters, and shows the reason
  under the voice. Two or three alternates are kept. Searches are cached a week (`~/.frontier/voice_library/`).
- **Your pick always wins.** **Change** opens the full library; a voice you picked stays for every re-cast.
- **Read like a person (Eleven v4).** Stability 0.5 and similarity 0.75 only (v4 ignores speed and style). `[warmly]`
  and `[softly]` are left out (they made the read brighter and faster, or breathy), and a script keeps at most one
  sigh or laugh. A library voice costs the same characters as a preset and takes no voice slot. Library voices are not
  available through the API on ElevenLabs' free plan.
- **Room sound** (Videos step): *A little* (the default) puts the voice in a small real room, as if filmed on a phone:
  a short kitchen-sized reflection, a phone-mic tone, a faint room tone in the pauses. *More* is a slightly bigger
  room; *Off* is the clean voice. Only the finished mix gets it (master, ad cut, teaser), never the audio the lip-sync
  is made from. Changing it re-mixes the sound; no picture is made again.

## Budget tiers

What each tier uses:

| Tier | Talking to camera | Talking while doing something | Hands, b-roll | Product close-up |
|---|---|---|---|---|
| **Lean** | HeyGen | plays as talking | camera move on a still (free) | camera move (free) |
| **Standard** | HeyGen | InfiniteTalk 720p (WaveSpeed, ~$0.06/s) | Grok Imagine or MiniMax H3 (kie) | Grok Imagine |
| **Smart** | HeyGen | as Pro: Kling 3.0 + Sync lip-sync-2-pro | pouring / steam / stirring: Seedance 2.0 Fast; anything else: MiniMax H3 ($0.04/s) | Grok Imagine |
| **Pro** | HeyGen | Kling 3.0 + Sync lip-sync-2-pro (the only real action under a talking face) | Seedance 2.0 Fast, then H3 | Grok Imagine |
| **Premium** | HeyGen | Kling 3.0 pro 1080p + lip-sync | as Pro, 2 takes of each shot, the better one kept | Grok Imagine, 2 takes |

**Smart** chooses per shot. The first beat (frame 0 decides reach) always gets Pro's engines, every part of it when
it is split; a first talking shot whose action pours or cuts something is drawn as a speaking action (an avatar never
moves the jug). A moving shot with the product in frame (in hand, on the table, the hero) gets Grok Imagine, the one
engine that kept every label line legible. A hands, b-roll or product shot whose action or motion names a liquid
(pour, steam, stir, melt, drip, foam, splash, swirl…; the "realistic liquid physics" boilerplate does not count) gets
Seedance 2.0 Fast, the only engine whose pours and steam looked real in the bake-off; every other moving shot gets
MiniMax H3. It keeps each video near **$0.075 of shots a second (≈ $2.25 for 30 s)**: past that, it gives up the
least visible upgrades first (lip-sync-2 for -2-pro; a body action like lifting a mug before an action that pours; a
drip before a pour before steam; the two halves of one split action together), never the first beat and never a real
clip for a still. Your cap wins whenever the plan is above it. The log says for every shot which engine draws it and
why (`shots.json` → `engine.why`).

Every tier: pictures with Nano Banana 2.1 on kie ($0.03 each), the voice on ElevenLabs v4 (~$0.04–0.06 a video),
music from your Epidemic Sound account or the bundled music.

What it costs per video (the $ includes the HeyGen credits at $0.048 each):

| Tier | Measured | Estimate (10-12), 30 s · 45 s |
|---|---|---|
| Lean | — | $0.64 · $0.84 |
| Standard | **$1.41** for a 46 s German short (18 HeyGen credits ≈ $0.86 of it) | $1.67 · $2.36 |
| Smart | the three Wrenhollow tea scripts, planned on their real voice (29–34 s): **$2.06 · $2.41 · $2.58** | $2.12 · $3.05 |
| Pro | **$1.33** for a 28 s short before bake-off 2; the Wrenhollow samples (Seedance + Kling lip-sync): ≈ $3.9 | $3.80 · $5.41 |
| Premium | — | $6.86 · $9.67 |

The Budget step shows today's estimate for your length and count.

**HeyGen credits:**

- Avatar III (the default) costs about 0.14 plan credits a second, plus 1 credit the first time a keyframe is spoken (it
  becomes a HeyGen photo avatar) — so a 3-5 s talk shot costs 2 credits either way; longer shots are cheaper. Measured 10-23.
- Avatar IV (`HEYGEN_AVATAR_ENGINE=iv`) in 9:16 costs 1 plan credit per started 3 s of presenter clip (≈ $0.048 a credit). Measured.
  Only Avatar IV takes the motion prompt and expressiveness.
- The motion prompt is free.
- Every take gets an extra second at the start (cut off later). Many short talking shots therefore round up: the 46 s
  short used 18 credits.

**The budget guard:**

- The cap is yours, or (none set) the tier's estimate for that script × 1.5.
- Before every paid step Frontier checks that spent + next ≤ cap × 1.25.
- Over the cap: that shot is downgraded (an action shot plays as talking, a moving shot becomes a camera move) and the
  log says so. A video never silently goes over.

## Keys and services

| Service | How to set it up | Used for | Without it |
|---|---|---|---|
| **HeyGen** | Models & Keys → **Connect HeyGen** (no key) | The talking presenter, 1080p 9:16, on your plan's credits | Pruna on WaveSpeed draws the presenter (720p), then InfiniteTalk or Kling Avatar on kie. With none of them, the video is refused before anything is paid. |
| **ElevenLabs** | `ELEVENLABS_API_KEY` | The voice: Eleven v4, exact word timings for the captions, tags such as `[excited]`; with the Voices permission also the library search that matches a voice to the character | Your other voice service in `.env` reads it, the tags are dropped, and the page says so |
| **kie.ai** | `KIE_API_KEY` | Pictures (Nano Banana 2.1), hands and b-roll (Grok Imagine) | WaveSpeed draws the pictures (about twice the price) and, on Standard, the action shots (Pruna); other action shots become camera moves. With neither key Frontier cannot draw the pictures. |
| **WaveSpeed** | `WAVESPEED_API_KEY` | Talking-while-doing shots (InfiniteTalk 720p), lip-sync, the presenter fallback (Pruna), the product cut-out, price quotes | Standard plays those shots as talking shots on HeyGen; Pro and Premium use OmniHuman on kie. Pictures and the cut-out come from kie. |
| Claude Code | — (signed in) | The brief, the characters, the scripts, the claims check, the label check | Required |
| Epidemic Sound | `EPIDEMIC_API_KEY` | A music bed cut to each video's length | The bundled music in `assets/music/` |

Change keys on **Models & Keys**, then **Restart now**.

## Reach and sell videos

One product needs many videos that do not look alike. Frontier makes two kinds:

| | Reach | Sell |
|---|---|---|
| What it is | Pure value: a recipe, a test, a ritual, a fix. No pitch: the product is never named and shows silently in one shot at most | The product video: the value first, then the product as the easier way |
| Call to action | "Comment YES and I'll send you the full steps" + follow (your keyword when your call to action is a comment keyword) | Your call to action |
| Length | 30–45 s, whatever length you picked | The length you picked |

- **Reach / sell mix** (Videos step): **Reach + sell** (default) makes 2 reach videos for every sell video from 3 videos
  up (1–2 videos are sell videos). **Sell only** and **Reach only** make one kind.
- Why: in the 95 reference reels Frontier learned from, value videos with no pitch got 1.4–12× the plays of the same
  accounts' product videos. They grow the followers that the sell videos then reach.
- Answer every keyword comment with the steps you promised: the keyword must deliver.

**No repeats.** For every video Frontier writes three different ideas (format × angle × what we make on screen), a
judge picks the strongest opening, and each picked video is remembered per product. The next batch of the same product
never reuses an opening object, the same opening words, or the same recipe in the same format.

## Formats

**Mix — recommended** picks the formats that fit your product best. You can also choose them yourself. Every format
has a beat plan for 20, 30, 45 and 60 s (`shorts/library.json`; the craft behind them is in `shorts/PLAYBOOK.md`).

| | |
|---|---|
| Free Tip -> Upgrade | POV Hands Demo (ASMR) |
| Spot the Signs (rule of three) | Unboxing / First Use |
| Not X, Not Y (myth board) | Side by Side (honest comparison) |
| Make the Invisible Visible (metaphor prop) | Result First, Then How |
| It's Not X, It's Y (hidden cause) | My Routine (product in the flow) |
| If This Is You (call-out + goal) | Old-School Way -> Modern Shortcut |
| Stop Doing This (mistakes) | How It Actually Works (board explainer) |
| 3 Things / 3 Reasons | Two-Character Skit |
| Answer the Doubt (FAQ / objection) | Green-Screen Proof (real source) |
| Who This Is For (gift / match) | Do the Math (cost per use) |
| Mix Reveal (did you know if you mix...) | Kitchen Truth Test |
| Cook-Along -> Upgrade | See-Through Demo (three fails, one pass) |
| Put X on Y and Watch | Skit Cold Open -> Value |
| Day 1 -> Day N (series) | Ingredient Spotlight |
| One Base, Three Ways | Swap Board (three swaps) |
| Ritual Clock (time-stamped routine) | |

Every video opens on hands doing something real at the first frame, with the voice from the first word. Where a talking
shot would have to pour, stir or cut, Standard and Lean show the presenter saying it, then a close-up of the hands
doing it (Pro and Premium draw the action under the talking face).

**Calls to action:** Follow for more · Link in bio · Shop cart (with a product) · Comment keyword · Custom.

## Copy a video (remake a reference)

**Videos step → Copy a video.** Paste a reel link (Instagram, TikTok, a Facebook reel's own `/reel/…` link, YouTube
Shorts) or upload the video, and say what should be different (optional). Then **Write the scripts**.

- Frontier downloads it, transcribes it, splits it into scenes (every cut, no scene over 4 s) and Claude reads every
  scene: shot type, framing, action, props, on-screen text; then the hook (and its pattern), the beats, the call to
  action and whether the product is in the video.
- The remake keeps the hook pattern, the beats, the scenes and their actions, the pacing — and changes the language,
  the presenter and setting (your character's own look and clothes), the call to action and what you asked. A 60 s
  reference becomes about your batch length (+5 s): the hook, the recipe and the call to action stay whole, the
  middle is condensed.
- Health promises are never copied ("detox", "shrinks fibroids", "blood sugar", "in 3 days"): they become mild,
  true wording, and the claims check runs on the result like on every script.
- A silent moment of the reference (no words for 1.2 s or more while the picture does the talking — a reveal, a
  transformation) is kept as a **visual payoff**: the shot before it gets `payoff` {seconds, action}; with Flow, Veo
  says the line and then plays the payoff without words, and the cut keeps it whole in Veo's own sound.
- Several videos from one reference: the first is the faithful remake, the others vary the hook object and words.
- Reading a reference takes about a minute (cached per video); each remake about 40 s.
- A Facebook page link is not a video: open the reel and copy its own link (or upload the file).

## Call to action: the product in the video or only in the DM

With **Comment keyword** as the call to action, choose **Show the product** or **Only in the DM (ManyChat)**:

- **Only in the DM:** every video is pure value (no pitch, the product never shows or is named) and ends with
  "Comment ZIMT and I'll send you the secret ingredient that makes this even better. Follow me so I can reach you." in
  the video's language — the way the big health accounts sell: your ManyChat answers the keyword with the product
  link. Make sure the keyword's automation is live before you post.
- **Show the product:** the usual reach / sell mix.

## Look: Classic or FIRE

**Videos step → Look.**

| | Classic | FIRE |
|---|---|---|
| Picture | Every shot full frame | Full-frame shots and **split blocks**: the shot moves into the top half (the face kept in frame), a white paper panel slides up into the bottom half, a thin wine line with a sparkle marks the seam |
| Captions | Your caption style | Its own: Instrument Serif, dark inside a hand-drawn loop on the panel, white over full-frame shots (dark over a bright picture) |
| Graphics | — | One per split block, chosen by an AI director from the script and timed to the words: **real objects** (cut-out photos that drop in on the word that names them, labels, a hand-drawn circle), a **numbered list** (a highlighter on the line being said), a **recipe** (A + B = C, a timer), a **big number**, a **swap** (instead of X → Y), the **product** (with hand-drawn notes), the **comment** call to action (typed, liked, a DM arrives) |
| Sound | Whooshes and pops | Each graphic has its own: paper, pen, pops, ticks, typing |

- 35–65 % of a video splits; the first 2.5 s (the hook) always stays full frame, and the call to action is kept.
- Real objects are drawn once (Nano Banana 2.1 on white + a cut-out, ≈ $0.034 each) and kept in
  `~/.frontier/shorts_objects/`: the next video with the same thing pays nothing.
- The product only ever shows as your own photo. The director never draws a package, a bottle of pills or another
  brand, and a comment block needs the keyword to be spoken.
- Change the plan of one video by hand: edit `<video>/edit/fire_plan.json`, set `"manual": true` (it is never
  replaced then) and make the video again — only the overlay is drawn again.
- Learnt from the German reference reels (picture on top, cream panel, caption in a wine loop) and Robin's brief
  (50/50, white motion graphics, a line between, real objects).

## Presenter: Studio voice or Flow

**Videos step → Presenter.**

- **Studio voice** (default): the ElevenLabs v4 voice is made first, then the tier's talking engines lip-sync the
  presenter to it (HeyGen Avatar IV …).
- **Flow (Veo)**: like making the video in Google Flow. Every line the presenter says on camera is a Veo 3.1 clip
  that speaks the line itself, so the face, the mouth and the hands move with the words. Then:
  - the voice changer (ElevenLabs speech-to-speech) turns every clip into the character's own studio voice, so the
    short has ONE voice (the timing stays, the lips stay in sync);
  - each clip is checked: whisper must hear the line (else it is drawn once more), a clip whose pitch is far off the
    others is drawn once more;
  - **one take per sentence, each from another camera** (its own picture first, then a close-up, a three-quarter
    side view or a wider shot, never the same angle twice in a row; the extra angles are Nano Banana edits of the
    shot's picture, $0.03 each, keeping what the hands hold) — the cut rhythm of the reference reels (a clip every
    2–4 s); **a camera always stays long enough to be seen**: a sentence shorter than about 2.4 s joins the one
    before it in one take, a piece that cannot join stays on the same camera, and a take that still comes out under
    2 s is said again together with its neighbour (Robin 10-14: a 1.2 s side angle "ruined the whole video");
  - the cut follows the voice itself: 40 ms before the first sound, 70 ms after the last, every pause over 0.18 s
    down to 0.08 s — inside the clips, between them and in the studio-voice pieces under the hands shots (no dead air;
    Veo's "next shot" in its last second stays out);
  - hands, b-roll and product shots keep the studio voice and the tier's engines.
- Needs `KIE_API_KEY` (Veo 3.1 Lite, $0.175 a clip) and, for the one voice, `ELEVENLABS_API_KEY` (≈ $0.016 a clip).
  When the voice changer fails (ElevenLabs out of credits: about 10 credits a second of take) the video STOPS with
  "ElevenLabs has no credits left …" instead of mixing Veo's voices in; the Veo takes are kept, so after a top-up
  **Run** again only redoes the voice.
- OpenRouter (`OPENROUTER_API_KEY`) reads the studio voice-over with the same Eleven v4 model and the character's
  own ElevenLabs voice (by its ID — measured 10-14: Jim and Piet come back as themselves) whenever ElevenLabs itself
  refuses (no credits left), or always with `FRONTIER_SHORTS_VOICE_VIA=openrouter` in `.env` (about half the price;
  the word timings come from whisper). It has no voice changer, so Flow's one voice still needs ElevenLabs credits.
- The takes are cached by their Veo prompt: changing the prompt wording in `shorts_flow.take_prompt` re-draws every
  take of an old video on its next run.
  No HeyGen credits. A 30 s short on Smart ≈ $2.2–2.6 (one take per sentence: about 6–9 takes).
- The hook: the spoken first line must open a loop — a consequence ("Das passiert, wenn du …"), a contrarian order
  ("Hör auf, … — mach lieber das"), a mistake, a call-out ("Wenn du abends …"), an insider — and name the object in
  frame 0. A line that only describes the picture is rejected by the judge (Robin 10-14: "very boring hook").
- Measured in the bake-off (2026-10-14): every German line word for word, lips on time, livelier than HeyGen
  (which kept a soft face and "presenter" hands).

## Caption styles

| Style | Look |
|---|---|
| **Editorial** (default) | White bold sans with the key words in italic serif, 1–4 words, mid-frame, the words fade in |
| **Punch** | UPPERCASE heavy type in a dark box, one cyan keyword, pops in |
| **Clean** | Sentence case, soft shadow, up to 6 words, a little lower |
| **None** | No word captions |

- Captions sit mid-frame on purpose. The bottom of a 9:16 frame is covered by the TikTok, Reels and Shorts buttons.
- The hook card (first ≤ 2.5 s, off by default) and the AI label (off by default) show in every style when switched
  on. Over a text card, the card's own words show instead of the hook card and the captions.
- On-screen text shows numbers as digits and prices with their currency ("3-step routine", "€24.90"). The spoken
  line keeps its words.
- The fonts cover German, Czech, Polish, Spanish and French. Japanese, Chinese, Korean, Hindi and Arabic use a system
  font.
- Editorial's serif is Lora Italic (bundled). Put `InstrumentSerif-Italic.ttf` and its OFL licence into
  `assets/fonts/` and it is used instead.

## Exports

| File | What it is |
|---|---|
| `<Title>.mp4` | The master: the whole short |
| `<Title> - ad cut.mp4` | ≤ 30 s: hook + best proof + product + call to action |
| `<Title> - teaser.mp4` | ≤ 15 s: hook + product + call to action |
| `<Title> - poster.jpg` | The cover frame, with the hook card |
| `<Title> - post.txt` | Caption, hashtags and the disclosure ("#ad · AI-generated", in the video's language) |

The cuts land on sentence edges. Each export gets its own music bed and is mastered to −14 LUFS.

## Compliance (on by default)

- **Claims linter.** Every script is checked in English, German, Czech, Spanish, French and Polish. It looks for:
  - cure or disease words, results "in 7 days", weight loss, hormone mechanisms, symptoms;
  - a presenter claiming a title or a result of their own ("it worked for me");
  - "the best", "100 %", invented reviews or studies, anti-doctor tropes, medical advice;
  - before/after, body shaming, income promises;
  - numbers or prices that are not on your product card;
  - an amount moved to another unit: the card says "200 mg per serving", the line says "in every capsule".
- Problems are rewritten when the script is written. Anything left shows as **N to check** on the script card and in
  the render log.
- **Supplements:** only the EU-authorised wording for the nutrient, word for word (22 nutrients built in).
- **AI disclosure:** the disclosure line ("#ad · AI-generated", localised) is in `post.txt`. The EU AI Act (Art. 50)
  and the platforms' AI-content rules expect AI content to be marked: tick the platform's "AI-generated" switch when
  you post, or switch on the AI label in the Videos step to burn "AI-generated" into the picture.
- **No AI experts for health products.** Characters are never doctors, nurses, pharmacists, nutritionists or
  scientists, and never in a white coat, a clinic or a lab. A line that gives the presenter a title or years of
  experience is flagged and rewritten.
  - Why: an AI "expert" is a fake endorsement (FTC 16 CFR 465, the EU unfair-practices rules). TikTok Shop bans AI
    experts for health products.
  - So the character shows authority by doing it on camera and never claims it.
- **Your own photo:** tick the consent box, and only upload people who agreed.
- The linter is a safety net, not legal advice. You publish the video, so read the scripts.

## Where files go

| Folder | What is in it |
|---|---|
| `<output>/shorts/<Video title>/` | The finished short, its ad cut, teaser, poster and post.txt |
| `<output>/shorts/_batches/<batch>/` | `batch.json`, your photos and the cut-out (`product/`), the character (`persona/`), the scripts (`scripts/NN.json`) |
| `<output>/shorts/_work/<video>/` | One video's parts: script, voice, word timings, `shots/` (pictures and clips), `edit/`, `costs.json`, `qa.json` |
| `~/.frontier/shorts_personas/` | Character pictures, reused across batches |
| `~/.frontier/cache/shorts_prices.json` | Today's price quotes (kept 24 h) |
| `~/.frontier/voice_library/` | Voice-library searches for matching a voice to a character (kept 7 days) |
| `~/.frontier/shorts/fingerprints/<product>.jsonl` | One line per planned video of that product: what it opened on, so no batch repeats it. Delete the file to start fresh. |
| `~/.frontier/shorts_objects/` | FIRE's real objects (cut-out PNGs + the photo they were cut from), reused by every video |
| `<output>/shorts/_work/<video>/edit/fire_plan.json` | FIRE: which shots split and what each block shows (`"manual": true` keeps your own edit) |
| `<output>/shorts/_work/<video>/flow/` | Flow: each take (`take_NN.mp4`, as paid), the cut and voice-changed `talk_NN.mov` + `.json`, and the short on its new clock (`voice.mp3`, `words.json`, `shots.json`) |

`<output>` is your `FRONTIER_OUTPUT` folder (default `Frontier/output`). `~` is your home folder (`%USERPROFILE%` on
Windows).

## Re-running and caching

- Nothing is paid twice. Every voice, picture and clip is saved with what was asked for it, and it is reused while it
  still matches.
- A video that stopped (a crash, a restart, no credit): press **Make again** on its card. It continues where it was.
- You edited a finished video's script: the card goes back to draft, and **Make N videos** redoes only what changed. A
  new voice re-plans the shots, and unchanged clips are reused: only the talking shots are made again. Hands, b-roll
  and product clips and every picture are kept (also a picture whose shot moved to another number), and a talking
  action shot keeps its action clip (`shots/act_NN.mp4`) — only its lip-sync is redone.
- Another room sound: the sound is mixed again, nothing else.
- A video made again with another caption style: only the captions are burnt again.
- Another tier for a finished video: shots whose clip is already paid keep their engines and their clips (nothing is
  bought twice); only missing shots and free camera moves follow the new tier. An old batch keeps its tier.
- To redraw one shot, delete `shots/NN.mp4` in the video's `_work` folder (also `NN.jpg` for a new picture). Then make
  the video again: **Make again** on a failed card, or **Edit → Save** on a finished one's script and **Make N videos**.

## Changing the engine defaults

Each tier is a list of engines per shot type. The first engine that is set up draws the shot, and the next ones are its
fallbacks.

- **Your computer only:** create `~/.frontier/shorts_tiers.json` (or point `FRONTIER_SHORTS_TIERS` at a file). Only
  what you name changes:

  ```json
  {
    "standard": {"talk_action": ["@talk"], "hands": ["kie_kling3_std", "local_motion"]},
    "premium": {"best_of": 3}
  }
  ```

  - Keys per tier: `persona`, `keyframe`, `holding`, `talk`, `talk_action`, `hands`, `broll`, `metaphor`, `product`,
    `card`, `lipsync` (lists of engine ids), `best_of` (1–3), `max_s` (`{"product": 6}`). Smart also has `liquid`
    (the chain of a pouring shot), `hook` (the tier whose chain the first shot gets) and `target_usd_per_s`
    (`{"smart": {"target_usd_per_s": 0.08}}` spends a little more; 0 = only your cap decides).
  - `"@talk"` means "play it as a talking shot". Unknown ids are dropped.
- **For everyone:** edit `TIERS` in `shorts_shots.py`.
- `python shorts_shots.py engines` lists every engine id with today's price.
  `python shorts_shots.py estimate 45 standard` prices a 45 s short.

## Troubleshooting

| You see | Do this |
|---|---|
| "HeyGen is not connected" and the presenter looks softer (720p) | Pruna is standing in. Models & Keys → **Connect HeyGen**. Clips Pruna already drew are kept; delete `shots/NN.mp4` to redraw them on HeyGen. |
| "No service can draw the talking presenter" | Connect HeyGen, or add `WAVESPEED_API_KEY` or `KIE_API_KEY`. Nothing was paid. |
| "No picture service has credit to draw this short (kie.ai $0.00, WaveSpeed −$0.14 left)" or "no picture service has credit left to draw the character" | Every short draws its pictures on kie.ai or WaveSpeed. Top one up (the Video step's estimate says what a short costs: Smart ≈ $2.12 for 30 s, most of it pictures and clips), then press **Make again** / **Try again**. Nothing was paid. |
| "Grok Imagine came back black" in the log | Normal (about 1 clip in 3). It is re-rolled once. If it is black again, the next engine draws it, and after that a camera move on the still. |
| The pack's words come out wrong | Claude reads the label on every picture that shows the product, and a wrong one is redrawn once (see `qa.json` → `keyframes`). Use a sharp, front-on product photo where the label is readable, then **Analyse again**. |
| No "AI-generated" label on the video | It is off by default. Tick "AI-generated" when you post, or switch on the AI label in the Videos step before you make the videos. |
| The new scripts avoid an idea you liked | Frontier remembers every planned video per product. Delete that product's file in `~/.frontier/shorts/fingerprints/` to forget them. |
| **N to check** on a script | Open the script and fix the flagged line. Saving checks it again. |
| "⚠ voice: … well over the … asked for" | The script is too long for the length. Shorten it, or pick a longer length. |
| A shot was "downgraded" | It would have gone over the budget (on Smart: over its ≈ $0.075/s target). Raise the cap in Budget, or pick Pro. |
| A video failed | Read the last log line in **In Progress**, fix it, then press **Make again**. Paid parts are reused. |
