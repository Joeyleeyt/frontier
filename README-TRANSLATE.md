# Translate a channel — any channel that works, in your language

**Studio → Translate a channel.** Paste a YouTube channel that works (`youtube.com/@name`, or one of its videos), pick
the language of your channel, press **Start**. In about four minutes Frontier has:

| | What you get | Cost |
|---|---|---|
| **Their channel** | Every long video with its views, the most popular and the newest, their thumbnails, what is said in their top five — and the analysis: what the channel is about, who watches it, **what footage it uses** (archive, stock, maps, 3D, motion graphics… with their share), the narrator, the pace, the thumbnail recipe, why it works and where it looks cheap. A video model watches their most popular video for this. | free (Gemini free tier) |
| **Your style** | **✨ AI Style** by default: no fixed look — every video gets a new look of its own, designed for its title by Frontier's look engine (autostyle) on Documentary's real footage. Or one fixed Frontier look made for **their kind of video** (one click: **Use this look**) — Documentary for real-footage stories, TERRA for map explainers, HISTORY for empires, DOSSIER for true crime … — or **Copy their style** 1:1 with the Style Copier. Either way it is set up for your channel: your language, a narrator who fits theirs, how their scripts are written (learned from their transcripts), their thumbnail recipe, the switches (real footage instead of stock, maps where places matter). It is in your **Styles** library at once; **Design again** with a note, or **Use this look** on one of the other looks that fit. 3D looks are offered beside it, never picked for you (they render slowly, and only on a computer with a graphics card) — unless your note asks for 3D. **Copy their style** rebuilds their own look 1:1 with the Style Copier; while it works its progress shows right there, and once it is done it appears under *Their own look, copied 1:1* — **Use their style** makes it your channel's look (with your language, narrator and writing). | one Claude call |
| **Name & picture** | Three names that work as a brand in your language (handle, banner line, About text, keywords), a **new profile picture in the spirit of theirs** — the same kind of picture and colour mood, never a copy of their mark (a copied logo gets a channel reported for impersonation) — and the **2560 × 1440 banner** with the name where desktop, TV and phone all show it. | ≈ $0.10 in pictures |
| **First videos** | **Their five most popular videos with the titles in your language** — written the way a native creator writes them, with what each video covers (from their transcript) and the opening lines. **Make the first video**: pick the length (theirs by default, up to 30 minutes — a 90-minute compilation of theirs starts as 30), this computer or the cloud, a thumbnail modelled on theirs. | the video as any video |
| **Launch** | What to paste into YouTube, the pictures to download, **one new video every day** (a Workflow: the next planned video each morning; when the plan runs out Frontier reads their channel again and translates the next five — what took off there lately first) and **Ideation** for your new channel, linked to theirs. **You upload** (or the person you hire for it) — every finished video waits in All Projects with its title, description and thumbnails, and with an **Upload desk** (README-UPDESK.md) it also lands on your uploader's page by itself; Frontier never uploads by itself, because Google closes whole accounts for automated uploads. | |

Every step can be run again from its panel, every result can be edited. A person talking to camera in their videos?
The page says so and opens it in **AI Avatars → Channels**, which rebuilds those with an AI host.

## Where Frontier reads YouTube from

YouTube often refuses a computer like yours ("Sign in to confirm you're not a bot"), so connect **one** of these
(the **YouTube data** chip on the page opens the window):

- **NexLev** — its MCP in Claude Code is free on every NexLev account:
  `claude mcp add -s user --transport http nexlev https://prod.dashboard.nexlev.io/api/claude-mcp`, then run `claude`,
  type `/mcp`, pick **nexlev** → Authenticate. Or its API key (`NEXLEV_API_KEY`, Models & Keys) — 1 quota per call,
  about 10 per channel read.
- **Algrow** — the same API key Ideation uses (`ALGROW_API_KEY`): every video with its views and the transcripts, part
  of the subscription.
- Without either, Frontier reads YouTube itself (yt-dlp) — free, but often refused, and then there are no transcripts.

The video model that watches their top video is Gemini (free tier, `GEMINI_API_KEY`) or OpenLux; without them NexLev's
MCP watch tool, then Algrow's video analysis (a few credits). Thumbnails, titles and transcripts still decide without.

## Good to know

- Everything is kept in `~/.frontier/translate/<id>/` (`project.json`, their pictures and transcripts in `source/`,
  yours in `brand/`). The style is `styles/ch-<their-name>-<language>.json` — it never ships with a Frontier update.
- Your videos are **your own**: the writer is told to research each subject afresh and write it in its own words —
  never a translation of their script — and the pictures, name and banner are new.
- From Claude Code: `python chtranslate.py new youtube.com/@name --language German` (then every step), `list`,
  `show <id>`, or one step: `research | analyze | style | craft | voice | identity | picture | banner | titles <id>`.
  `python ytdata.py <link>` shows what the connected source reads; `python ytdata.py status --fresh` what is connected.
