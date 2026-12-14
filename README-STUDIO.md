# Frontier Studio — the new page

`python app.py` opens **Frontier Studio** at http://127.0.0.1:7860. It does everything the classic page did, laid out
as an app: a sidebar of pages, one composer to make a video, and your library, queue, keys and spending one click
away. Nothing leaves your computer that didn't before — the page talks only to Frontier on `127.0.0.1`.

## The pages

| Page | What it is for |
|---|---|
| **Home** | Type a title (one per line makes several videos), paste a script or leave it to Frontier, then pick the style, voice, brand, length and studio (Production, AI Avatar, 3D) on the pills under it. Quick actions: an AI presenter, **Match a thumbnail** and your own voiceover. The line under the composer is the estimate (≈ cost, ≈ render time). Below: your recent videos and the styles to explore. |
| **Ideation** | Paste your channel's link: every morning Frontier reads it through Algrow and writes finished titles you haven't made yet, in your channel's language, each with why it will work — from your outliers (doubled down on), the niche's outliers on English YouTube, and the formats and subjects of the English channels closest to yours. Groups of similar ideas, your own instructions, linked channels in other languages. Click a title → style, length, language, extra instructions → **Render in the cloud** (or here). Needs an Algrow subscription (API key). |
| **Workflows** | A canvas of blocks that run by themselves: every day at 08:00 (or as soon as the computer is on) → scan a channel → pick one title → make the video with your defaults. Start from a template, **Run now**, and see each run block by block. |
| **Styles** | Every style with its sample. Search, filter by category or studio, open one for its details, **Use this style**. |
| **Translate a channel** | Paste any YouTube channel that works and pick a language: Frontier reads it (NexLev, Algrow or YouTube), studies how its videos are made, builds your style on the closest Frontier look, names the channel, draws its profile picture and banner and translates their five most popular titles — **Make the first video**, then one a day. See `README-TRANSLATE.md`. |
| **AI Avatars** | The presenters, who draws them (HeyGen, or the fallback in use), the intro length, how often they appear and what that costs; your characters. |
| **Short-form** | Sales shorts for a product, 9:16: drop its photos, pick a character, a budget and how many, and get N videos with an AI presenter, captions, an ad cut and a teaser. See `README-SHORTS.md`. |
| **Voices** | The voice for each style (kept per style), with samples; or **My own voiceover** — upload a recording and the video is cut to it. |
| **Brand Profiles** | A channel's defaults in one pick: style, voice, presenter, product, how the script talks. See `brands/README.md`. |
| **Models & Keys** | Which services write, speak, draw and watch footage, your API keys (write-only — a key is never shown again), and the health of each. Changes go into `.env`; **Restart now** applies them. |
| **All Projects** | Every finished video: play it, download the video, thumbnails, script, captions and description, **Show in Finder / File Explorer**, **✂ Edit timeline**, **Make another like this**, **Send to the upload desk**, and a share card. Videos rendered in the cloud show here too. |
| **In Progress** | What is rendering and queued, with every step as it happens and the files as they are made. **Stop** ends a render and keeps what it made (**Continue** picks it up), **Cancel video** moves it to the Trash, ✕ takes a video out of the queue. |
| **Cloud Render** | The render farm: set it up, queue videos, start machines and switch them off. See `README-RENDER-FARM.md`. |
| **Upload desk** | A page for the person who uploads your videos, in your own Cloudflare: every video sent there waits with its thumbnails, title, description, tags and settings until they upload it by hand in YouTube Studio and tick it off (Frontier never uploads by itself). Connect in two minutes, copy their link, a ready job post. Send from **All Projects** or with the Workflows block **Send to the upload desk**. See `README-UPDESK.md`. |
| **Products** | The products your videos sell and the Offer generator. See `README-OFFER.md`. |
| **Spending** | What is left on each service, and what your videos cost — estimates from Frontier's price table, with the parts Frontier measured (the presenter, 3D direction) marked. Your providers' dashboards have the exact bill. |
| **Learn & help** | The tutorials, keyboard shortcuts and where to get updates. |

Keyboard: **⌘K / Ctrl+K** jumps anywhere, **/** goes to the composer, **⌘Enter / Ctrl+Enter** sends, **?** lists the rest.

## AI Avatars → Channels

Launch AI-avatar channels: translate one that works into another language, or start a new one from avatarchannels.com's library — host, photos, style, writing, the first videos, the product, the daily video. See README-CHANNELS.md.

## Match a thumbnail

Paste a YouTube link (or the thumbnail's own `img.youtube.com` address, a picture link, or upload a picture) of a
thumbnail that works in your niche. Frontier's thumbnails for that video are then modelled on its layout —
composition, where the headline sits, colour energy — never its people, logos or words. The picture is kept in
`uploads/thumbrefs/`. Frontier only fetches pictures from public web sites, never from your own computer or local
network. Videos rendered in the cloud make their thumbnails without it.

## The classic page

The page Frontier had before is still there at **http://127.0.0.1:7860/classic**, unchanged. To make it the start page
again, put `FRONTIER_CLASSIC=1` in `.env` and start Frontier again. The timeline editor (`/editor/<video>`) is the
same in both.

## Restarting after a settings change

Frontier reads `.env` once when it starts. After you change a model or a key on **Models & Keys**, press
**Restart now** (it waits — and says so — while a video renders or is queued), or quit Frontier and start it again.

## Changing the page

The page is plain files in `studio/` — no build step. Open the folder in Claude Code and say what you want ("make the
library cards bigger", "add a page for my upload schedule"); reload the browser to see it. `CLAUDE.md` tells Claude
where everything is.

## HeyGen presenter (Models & Keys → Connect HeyGen)

**HeyGen is the default presenter for every style, in long form and in the Short-form studio.** HeyGen Avatar III (or Avatar IV — Models & Keys → Presenter → HeyGen engine) draws the presenter on your own HeyGen plan,
through HeyGen's MCP server (`mcp.heygen.com/mcp/v1`). No API key: press **Connect HeyGen** on the API keys tab, let
Frontier in on heygen.com, and the window closes itself. The sign-in is kept in `~/.frontier/heygen.json` (outside
this folder, never packaged) and refreshes itself; **Disconnect** forgets it.

- Measured 2026-10-10: a 12.4-second clip at 1080p took **5 credits** (0.40 credits a second ≈ $0.019/s at
  HeyGen's ~$0.048 a credit). Every run logs what it really took and adds it to `~/.frontier/heygen_usage.jsonl`;
  the estimates use that measured rate.
- Not connected: Pruna on WaveSpeed draws the presenter (`WAVESPEED_API_KEY`), else Kling on kie.ai
  (`KIE_API_KEY`); Options, the AI Avatars page and Models & Keys say which one is in use. HeyGen alone is enough —
  the portrait and the voice are put online for it without any other key.
- Out of credits or down on one appearance: that appearance is drawn by the fallback, so the video keeps its
  presenter, and a re-render reuses the clip instead of paying for it again.
- The render farm has no HeyGen sign-in, so cloud renders draw the presenter with Pruna (or Kling).
- A style that wants another service names it: `"look": {"avatar": {"provider": "pruna"}}` in `styles/<name>.json`.
- WORKSHOP (the AI Avatar style) is presenter-led: about 18 seconds of every minute, so a 10-minute video has about
  16 appearances — the estimate counts all of them, not just the intro.
