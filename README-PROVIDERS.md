# Your own providers — every AI service in Frontier can be swapped

Frontier comes set up with services that work well together (Claude Code for the writing, ElevenLabs voices, Algrow
pictures, HeyGen for the AI presenter, Gemini for watching footage). You don't have to use them. In **Models & Keys →
Under the hood**, every group has a **"Your own …"** choice: pick it, fill in the few fields that appear, add the key
under **API keys**, press **Test**, then **Restart now**.

| What | Where | Your own can be |
|---|---|---|
| **Writing** — scripts, the edit, the checks | Claude → Script writer / Everything else → *Your own provider*; then the **Your own provider** group | Any **OpenAI-compatible** API (OpenAI, OpenRouter, Groq, Together, a Hermes model, LM Studio / Ollama / vLLM on this computer) or any **Anthropic-compatible** relay |
| **Voice** | Voice → Voice service → *Your own voice API* | Any **ElevenLabs-compatible** API (ElevenLabs at another address, a reseller that speaks its API) or any **OpenAI-compatible** speech API (OpenAI TTS, Kokoro, Orpheus, XTTS, a voice server on this computer) |
| **Pictures** | Pictures → Picture service → *Your own picture API* | Any **OpenAI-compatible** image API, or **any image model on fal.ai, WaveSpeed or Replicate** by its model id (Flux, Seedream, Imagen, …) |
| **AI presenter** | Presenter → Who draws the presenter → *Your own presenter model* | **Any talking-avatar model on WaveSpeed, kie.ai, fal.ai or Replicate** by its model id (InfiniteTalk, OmniHuman, Kling Avatar, Hedra, …), or **your own server** |
| **Footage watching** | Footage watcher → Watcher → *Your own* | Any **Gemini-compatible** API at your own address (a Gemini relay) |

You can also simply pick another of the built-in services in each group (HeyGen, Pruna on WaveSpeed or Kling on kie.ai
for the presenter; ElevenLabs, Algrow, WaveSpeed, ai33, ai84 or OpenRouter for the voice; Algrow, Siray, WaveSpeed or kie for
pictures).

## How each one works

**Writing.** Frontier sends every script and every check to your model and reads its answer. The steps that run Claude
Code as an agent — 3D, FOLIO, the Style Copier, Special instructions and the fact-check's web search — still need Claude
Code; without it they are skipped or check without the web.

**Voice.** Frontier reads the narration with your API piece by piece, joins the pieces and times every word itself
(the way it does for your own recorded voiceover), so the captions and the edit follow the voice exactly. With an
ElevenLabs-compatible API a channel's own ElevenLabs voice id is used when it has one; otherwise the voice you put in
**Your own: voice**.

**Footage watching.** Your own watcher watches first for every channel; the others take over for what it can't take
(it watches YouTube links — only a service that passes the request to Google's Gemini can).

**Pictures.** Every AI picture — the stills, the presenter's camera set-ups, collage scenes, thumbnails — is drawn by
your choice, cropped to the video's shape. When a reference picture rides along (the same presenter in the stills),
the **edit model** is used if you set one (on fal.ai / WaveSpeed / Replicate, name its reference input if it is not the
usual one). If your API fails on a picture, a service this computer has a key for draws it instead; a refused prompt is
reworded, as with every service.

**AI presenter.** Frontier puts the presenter's portrait and that stretch of the voice online (as it does for HeyGen and
the others) and asks your model for a talking clip: `image` + `audio` in, a video out. Different models name their
inputs differently — put the names in **Image input** / **Audio input** (the defaults fit most models on each service),
and anything else the model takes as **Extra inputs**, written `name=value; name=value`, e.g.
`resolution=720p; prompt=a calm person talking to camera; seed=7`. If the model takes a text prompt, name that input in
**Prompt input** and every appearance sends its own motion line. **Price a second** is only for the estimates — the
provider's own dashboard has the real bill. *Your own server*: put its full address as the model; Frontier POSTs
`{"image_url", "audio_url", …your extra inputs}` and accepts either the video's address in the answer or a status
address (`status_url`, `polling_url`, `urls.get`) on the same server that it asks until the video appears. Every clip
is checked before it is used (a picture, and as long as the voice); when your model fails on a clip, HeyGen, Pruna or
Kling stand in so the video keeps its presenter. The Short-form studio uses the same choice for its talking shots.

## YouTube data: Algrow or NexLev

**Translate a channel, Ideation, Channels and the Style Copier** read YouTube channels, their videos, transcripts and
outliers through a research service, because YouTube often refuses a computer like yours ("Sign in to confirm you're
not a bot"). Two services can do it, and one is enough:

- **Algrow** — the `ALGROW_API_KEY`. Ideation's **title-format and subject rows** come only from Algrow.
- **NexLev** — Frontier talks to **NexLev's MCP server** itself (no Claude Code needed). In **Models & Keys → API keys →
  YouTube data** press **Connect NexLev** and sign in on nexlev.io: it works on every NexLev plan, Free included. Or
  paste NexLev's **API key** (NexLev Pro, `dashboard.nexlev.io/nexlev-api/create-api-key`) — it wins when both are
  there. **Test** checks the connection without using any of the day's allowance.

**Which one first.** *Models & Keys → Under the hood → YouTube data → Read through*: **Automatic** asks Algrow first and
NexLev second; **NexLev MCP first** turns it round. Whichever is first, the other one **takes over by itself** when the
first has no key, is **out of credit**, has used up its **day**, or is down — a scan that started on Algrow carries on
on NexLev, and the day's ideas say so ("A source took over").

**What NexLev answers** (its MCP tools): the channel (`youtube_channel_about`), its uploads with views, dates and lengths
(`youtube_channel_videos`), its outliers (`youtube_channel_outliers`), transcripts (`get_video_transcript`, ten at once
with `get_bulk_video_transcripts`), a video model that watches a video (`watch_youtube_video_and_ask` — after Gemini /
OpenLux) and the niche's outliers with outlier scores (`search_youtube_suggested_videos`, `faceless_outliers_videos`).

**Daily allowances.** NexLev counts each tool per day on your plan (Free / Lite / Pro: channel pages 50 / 100 / 300,
transcripts 5 / 150 / 300, outlier searches 5 / 150 / 300, watching 1 / 5 / 15). A tool whose allowance is used up
rests on this computer for 3 hours and the other sources answer meanwhile; Models & Keys shows today's calls and what
rests.

**What NexLev does not replace.** Algrow is also a voice, picture and footage-watching service. Those stay with the
other services you have (ElevenLabs / OpenRouter / WaveSpeed for the voice, kie / WaveSpeed / Siray for pictures,
Gemini / OpenLux for watching footage) — NexLev's MCP has no voice tools and draws no pictures for a video. (Its
Thumbnail Lab makes thumbnails — sign-in only, Lite 3 a day — and is not used by Frontier.)

## When a service fails: the backup voice

One voice service being down never stops a video (Frontier 6.1 — ai33 hung for three days, 19–21 October 2026). Every part of
the narration is read by the channel's own voice service first. When that one is **stuck**, **down**, **out of credit**
or **refuses** the text, the next voice service you have a key for reads it instead:

- **The same voice.** ElevenLabs, OpenRouter, Algrow, ai33 and WaveSpeed all read ElevenLabs voices, so the backup reads
  the voice the channel picked. A voice only ai33 has (a cloned voice, a MiniMax voice) can't be read elsewhere: the
  narrator of the video's language reads instead (Jon, Piotr, Zazy, Noah; Matilda for an English woman's voice), and the
  log says so.
- **The order.** Models & Keys → **Voice → Backup voice**. *Automatic* tries every other service with a key, the
  cheapest first (ai33 → Algrow → OpenRouter → your own → ElevenLabs → WaveSpeed); a channel on Eleven v4 (ElevenLabs or
  OpenRouter) goes to the other v4 service first. Pick one service to use only that one, or *Off* to wait for the
  channel's service. In `.env`: `VOICE_FALLBACK=` (empty), a name, a comma list (`openrouter,algrow`) or `off`.
- **Stuck = nothing moves.** ai33 reports its job's status, progress and last change. A job where none of that has
  changed for **Stuck after** (`VOICE_STALL_S`, 240 s) is given up — a normal job moves every few seconds (on 21 October
  2,243 characters took ai33 13.5 s to the audio and 29 s with the captions). After a minute without movement In Progress
  already says so, and while the backup reads it says why.
- **Skipped for a while.** The stuck service is then skipped by every Frontier on this computer for 30 minutes
  (`VOICE_OUTAGE_MIN`; doubled each time it is still stuck, at most 6 hours — `~/.frontier/voice_outages.json`), so the
  next video doesn't wait the four minutes again. It is asked again after that; a part it reads clears the skip.
- **No backup key?** A stuck job is given up once and ai33 is asked again with a new job; after that Frontier waits for
  it (at most 30 minutes, as before) and In Progress says that a second voice key would have saved the wait.
- **Nothing paid twice.** A job ai33 already took for the same text (a render that was stopped while it waited) is asked
  for again before a new one is paid for (`<job>/.voice_tasks.json`), and every finished piece of a long voice is kept.
  If every service fails, the render stops with what to add — press Retry: the script and everything before the voice
  are kept. `<job>/voice_notice.json` keeps what happened.

## Stock footage: Pexels, Pixabay, Openverse

Pexels stopped giving out API keys in October 2026, so the **Stock footage** switch takes three libraries, asked in this
order (Models & Keys → **Stock footage → Library asked first**, `STOCK_PROVIDER`; *Off* turns stock off). Each one takes
over when the one before has no key, finds nothing or is down:

| Library | Key | Gives | Licence |
|---|---|---|---|
| **Pexels** | `PEXELS_API_KEY` (only if you already have one) | video + photos | Pexels License: free, commercial use, no credit needed |
| **Pixabay** | `PIXABAY_API_KEY` — free at [pixabay.com/api/docs](https://pixabay.com/api/docs/) (sign in, the key is on that page) | video + photos | Pixabay Content License: free, commercial use, no credit needed |
| **Openverse** | none (`OPENVERSE_CLIENT_ID` + `OPENVERSE_CLIENT_SECRET` raise the limit) | photos only | CC0, public domain and CC BY |

- **Pixabay** asks for at most 100 requests a minute per key and for every answer to be kept 24 hours: Frontier does
  both (`~/.frontier/cache/stock/`). Files are downloaded, never linked from Pixabay. Without full API access its photos
  are at most 1280 pixels wide; its videos come in 1920 × 1080, which is what Frontier picks.
- **Openverse** searches millions of openly licensed photos (Flickr, Wikimedia Commons, museums) with no key. Only
  **CC0**, the **public domain mark** and **CC BY** are used — never share-alike, non-commercial or no-derivatives
  licences, because a monetised video changes what it shows and earns from it. CC BY asks for a credit: every CC BY photo
  the finished video shows is named in the description's FOOTAGE list (title, author, licence, where it is from), and
  `<job>/stock_credits.json` keeps the licence link of each. *Openverse licences → CC0 and public domain only* leaves out
  everything that needs a credit. Openverse has no video, so the documentary styles' stock clips need Pexels or Pixabay.
- **Getting the Pixabay key:** sign up, then open [pixabay.com/api/docs](https://pixabay.com/api/docs/) — the key is on
  that page, there is no form to fill in. The separate "Request full API access" form (bigger photos) is optional:
  Frontier works without it.
- A library that refuses the key, says "too many requests", errors three times in a row or times out is skipped for 15
  minutes (`STOCK_SKIP_MIN`) and the next one answers; stock never stops a video.
- The clips keep their place in `pexels_used.json`, so a clip used in one video is not picked again for the next one,
  whichever library it came from.

## Safety

These rules hold for every "Your own" provider, whatever is typed in:

- **https only.** Plain `http://` only for a service on this computer itself (localhost / 127.0.0.1).
- **Never an address inside your network** — no 192.168.x, 10.x, 172.16-31.x, link-local or cloud-metadata addresses —
  checked again before every request, so a name that is later pointed inside your network is refused then.
- **No redirects** for API calls (a redirect could carry your key to another server); result files may redirect at
  most 5 times, each hop checked, and **your key is never sent to any host but the provider's own**.
- **Size limits** on every answer and download.
- **Keys are write-only**: once saved, the Studio never shows them again, and they are blanked out of every error and
  log. Only the Studio itself can change these settings or run a test — a web page you visit can't.
- What a provider answers is read as data (text, a picture, audio, a video). Nothing it says is executed.

## From Claude Code

Everything above is in `.env` and can be set by asking Claude Code: *"set up my own voice API: ElevenLabs-compatible
at https://…, voice id …"*. The names are `CUSTOM_LLM_*`, `CUSTOM_TTS_*`, `CUSTOM_IMAGE_*`, `CUSTOM_AVATAR_*`,
`CUSTOM_WATCH_*` and `PRESENTER_PROVIDER` — the comments at the top of `llm_custom.py` and `custom_api.py` list every one.
