# AI-avatar channels — launch one in an afternoon

**Studio → AI Avatars → Channels.** Two ways to start:

- **Translate a channel that works.** Paste any AI-avatar channel (or pick one in the **Library** tab — 680 of
  them, with what they sell, from avatarchannels.com) and a language. Frontier rebuilds it for that market.
- **Start a new channel.** Describe your idea. Frontier finds the channels that already win in that space and
  builds yours from them.

**Do everything at once** (on by default): one click builds the whole channel — the first host (the take closest to
what works), the more natural of two photographs, the style as designed, the best-ranked voice, the writing, the
product, five videos and three thumbnails for the first one — about 15-25 minutes, with a progress bar over the steps.
It stops only when the source can't be read or no host comes back; anything else that misses (no voice service, no
transcripts) is noted with a "Go there" button and the rest goes on. Every choice stays editable in its step, and
**Continue** / **Do the rest at once** does only what is missing. "Then make the first video" queues video 1 when
everything is ready.

Or nine steps, one at a time (each can be run again, each result can be edited):

| Step | What you get | Cost |
|---|---|---|
| 1 Source | Every video with its views, the most popular and the newest, thumbnails, what is said in the top 3, and avatarchannels.com's analysis: why it works, title patterns, what it sells | free |
| 2 Host | Three new hosts native to the market: name, channel name, handle, story, YouTube About text, keywords | one Claude call |
| 3 Photo | Two photographs of the host (16:9). The one you pick becomes the presenter of every video, the **profile picture** and a **2560×1440 banner** | ≈ $0.05 a photo (GPT Image 2 on kie.ai, about 4 minutes; the same GPT Image 2 on Algrow ≈ $0.012 when kie has no credit; Seedream 5 Pro on WaveSpeed ≈ $0.08; nano-banana ≈ $0.03 last) |
| 4 Style | What THEIR videos look like (a video model watches their top video when a Gemini key is set) → YOUR style in plain words. Approve it and it is in your Styles library | one Claude call |
| 5 Voice | Voices in the language that fit the host — play them, keep one | free |
| 6 Writing | How they write — the hook, the shape, the voice, where the product comes in — learned from their transcripts. Every script follows it | one Claude call |
| 7 First videos | Five videos: their biggest hits one to one, the rest adapted — each with its hook, beats and product line. **Thumbnails**: three to pick from for every video, made automatically for video 1 and for every video you send to be made (or with **Make thumbnails**, with your own words if you like) — see below. **Make this video** sends it to the queue | ≈ $0.012-0.05 a thumbnail picture; a video as any AI-avatar video |
| 8 Product | Your version of their product (title, price in your market's currency, chapters), the lines that sell it, landing-page copy, **domains checked live** with a Buy link. **Build the book + landing page** writes it all in your language | the book: about an hour, a few dollars |
| 9 Launch | Name, handle, About text, keywords, pictures — ready to paste into YouTube. **One new video every day**: a Workflow makes the next planned video each morning and plans five more when they run out | |

## Good to know

- Everything is kept in `~/.frontier/channels/<id>/`. The host joins your presenters (`assets/avatars/mine/`), the
  style is `styles/ch-<name>.json` — neither ever ships with a Frontier update.
- The library's numbers are avatarchannels.com's research; YouTube's view counts are read on your computer
  (yt-dlp, or Algrow when its key is set). If YouTube says "confirm you're not a bot", add `YTDLP_COOKIES` in
  Models & Keys.
- Hosts are AI characters: Frontier never gives them real credentials, fake reviews or fake scarcity, and the landing
  page says the host is AI-generated.
- From Claude Code: `python channels.py list`, `python channels.py library "golf"`, `python channels.py new --link
  youtube.com/@name --language German`, then `research | personas | style | craft | plan | offer <id>`. Connect the
  library's MCP for more: `claude mcp add --transport http avatarchannels https://avatarchannels.com/mcp`.

## Thumbnails

Learned from 186 thumbnails of the library (the top three videos of 48 of the strongest English AI-avatar channels
against 14 failing ones) — the recipe is `channels_engine/THUMBS.md`: one host, big, on one side, looking into the
lens; the thing the video is about, large; 2-5 words in huge capitals, white with a black edge and one yellow accent
word, on the other side; at most one arrow; a bright real photograph. For every video:

1. Claude reads the look of the reference channels' best thumbnails once per channel, then writes three different
   concepts (recipe, words in the channel's language, the host's expression and gesture, the thing, the place).
2. One image model draws each with the host's photograph as the identity (and the reference thumbnail as the look):
   GPT Image 2 on kie.ai, else on Algrow, GPT Image 2.5 Flare on Siray, Seedream 5 Pro, nano-banana — an empty wallet
   falls through to the next one and is skipped for 15 minutes. `CHANNEL_THUMB_ENGINES=algrow_gpt2,kie_gpt2` narrows
   or reorders them.
3. Every picture is checked before you see it: the face is the host's (faceid), big and inside the frame, the words
   read back letter for letter (accents too), one person, no cut letters or extra fingers. A miss is drawn once more;
   words that still come out wrong are painted out and set by Frontier itself.
4. Claude ranks the good ones the way a viewer on a phone would; the first is picked. Click one to see it on a phone
   (feed and list size), pick another, download it.

When the video is made, the picked one goes into its folder as `thumbnail.png` and all three as `thumbnail_1-3.png`
(published with the video; the upload desk offers them for YouTube's Test & compare). `CHANNEL_AUTO_THUMBS=0` leaves
the later videos to the button.
