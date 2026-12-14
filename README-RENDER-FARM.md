# THE RENDER FARM

Frontier normally renders on your own computer, and for one video at a time that
is the right place: it is free, and your machine is almost certainly faster per
core than anything you can rent. The farm is for when that stops being the
problem — when you want five videos while you sleep and your laptop back.

It splits each video in half. The waiting happens here; the computing is rented.

Most of a render is not your processor working — it is waiting on somebody's API.
Claude writing the script and directing the edit, ElevenLabs speaking it, an image
model drawing the stills: measured across real jobs, **70–85% of the clock is
waiting**, and on a bad day far more (a stalled image step once waited 77 minutes,
a stalled director 50). Renting a machine to do that is paying by the hour to sit
still.

So all of it is done here, where waiting is free and the Claude calls go through
the Claude Code you are already signed into. What comes out — the voice, the
stills, the plan of the edit — is a **median of 2.5 MB**, seconds to send. Only
then is a machine rented, and it starts at the part that is genuinely processor
work: the footage, the graphics, the encode.

One machine per video. Each renders, uploads, and switches itself off.

---

## Be clear about what this buys you

It is worth saying plainly, because the obvious assumption is wrong.

**It does not make one video render faster.** A rented machine has more cores
than your laptop but slower ones. A single video will usually take *longer* on
a pod than on a recent Mac.

**What it buys is three things:**

1. **Your computer back.** Rendering pins every core for hours. On the farm you
   close the lid.
2. **Five at once instead of one.** This is the whole point. Five machines
   finish five videos in about the time one machine finishes one.
3. **A datacentre's connection.** Downloading the YouTube footage is a real
   slice of the clock, and a pod does it on a line hundreds of times faster
   than a flat's.

If you make one video a week, stay local. If you are running a channel that
posts every day, the farm is the difference between a machine you cannot use
and a machine you barely touch.

---

## What it costs, honestly

Three separate bills, and the machine is the smallest of them.

| | Roughly | Notes |
|---|---|---|
| **The machine** | **$0.10–0.30 a video** | An RTX A4000 on RunPod's community cloud is about **$0.17/hr**. You are renting it for its processors — Frontier never touches the graphics card — and on RunPod a cheap GPU pod is usually the least expensive way to get eight-plus cores. It is only up for the computing half, which is why this is low. |
| **The usual API calls** | **unchanged** | Voice, pictures, footage. About $0.50 per minute of finished Documentary, exactly as when you render at home. |
| **Claude** | **new — watch this one** | ⚠️ At home, Frontier writes scripts and directs edits through the **Claude Code you are already signed into: free**. A rented machine has no such login, so every one of those calls becomes a paid Anthropic API call. |

That last row is the one that surprises people, so the farm is built around it.
**The script, the voiceover, the stills and the director's plan of the edit are
all made on your computer before any machine is rented.** Those are the calls
that would otherwise be bought twice over — and the script is the one you want to
read before paying to have it spoken, filmed and cut anyway.

What still costs Anthropic money on the pod is the smaller stuff: choosing the
YouTube shots, and the labels and graphics as they are built. Frontier uses
Claude Sonnet 5 throughout ($2 per million tokens in, $10 out). Look at your
Anthropic dashboard after the first video rather than trusting an estimate here.

The one thing deliberately left on the pod is **downloading the YouTube footage**.
It is 26–778 MB of raw clips: pulled here it would come down your line from
YouTube and then go straight back up to the pod — the same bytes twice — where
the pod fetches them on a datacentre connection straight into the render.

There are two ways to bring it down: set `KIE_API_KEY` and
`CLAUDE_PROVIDER=kie` in your `.env` (kie.ai resells Claude for roughly 40% of
the price), or `CLAUDE_UTILITY_MODEL=claude-haiku-4-5` for the small calls.

---

## Setting it up — about fifteen minutes

Tick **CLOUD RENDER** in the app and it lists these four as you connect them, so
you can follow along there instead of here if you prefer.

### 1. Cloudflare R2 — where the finished videos land

A pod cannot hand a file to your laptop, so it puts it somewhere you can fetch
it from. R2 is the recommendation for one reason: **downloading your own files
costs nothing.** Ten videos come to about two cents a month to keep.

1. Make a free account at [dash.cloudflare.com](https://dash.cloudflare.com).
   A card is needed to switch R2 on; at this volume nothing is charged.
2. Left menu → **R2 Object Storage** → **Create bucket**.
3. Name it `frontier-farm`. **Leave Location on Automatic.**

   > Do not pick *Specify jurisdiction*. That changes your endpoint to
   > `…eu.r2.cloudflarestorage.com` and you would have to correct it by hand.
4. Back on the R2 page, find **Account details** → next to **API Tokens** press
   **Manage**.
5. **Create API token** → **Account API token** → permission **Object Read &
   Write** → limit it to that one bucket.
6. It now shows three things. **The Secret Access Key is shown once and never
   again** — copy all three before you close it:

   | | looks like |
   |---|---|
   | Access Key ID | `a1b2c3…` |
   | Secret Access Key | a long string |
   | S3 endpoint | `https://<account id>.r2.cloudflarestorage.com` |

Backblaze B2, Wasabi and AWS S3 speak the same protocol; put their endpoint in
instead if you already have one.

### 2. RunPod — the machines

**There is nothing to choose and nothing to deploy.** Community Cloud is not a
product you buy, it is where RunPod looks for a free machine, and it is already
the default. Frontier orders the machine over the API and it deletes itself
afterwards. You only ever visit RunPod for these two things:

1. Make an account at [runpod.io](https://runpod.io).
2. **Billing** → add **$10**. At about eight cents a video that lasts a long time.
3. **Settings** → **API Keys** → **Create API Key**, permission **All**.

   > Not Read Only. The key has to be able to *delete* a pod, or nothing ever
   > switches itself off and your credit drains.
4. Copy it. RunPod does not store it and will not show it again.

### 3. A Claude key for the machine

At home Frontier writes scripts through the Claude Code you are already signed
into. A rented machine has no such login, so those calls have to be bought.

[console.anthropic.com](https://console.anthropic.com) → **API Keys** → create
one → put a few dollars on it.

### 4. Put them in `.env`

```bash
RUNPOD_API_KEY=the key from runpod

FARM_BUCKET_ENDPOINT=https://YOUR_ACCOUNT_ID.r2.cloudflarestorage.com
FARM_BUCKET=frontier-farm
FARM_BUCKET_KEY_ID=the access key id from r2
FARM_BUCKET_SECRET=the secret access key from r2

ANTHROPIC_API_KEY=the key from anthropic
```

That is all of it. Which card to rent, how many machines at once, the watchdog
and the budget cap all have sensible defaults.

### 5. Check before you spend anything

```bash
python -m farm.farm check
```

It writes a test file to your bucket, reads it back, lists it, deletes it, and
asks RunPod whether your key works. **It rents nothing.** Do not go further
until every line is a tick — otherwise you find out an hour into a render.

---

## Using it

### From the app

Run `python app.py` as usual. Under the Create button there is now **CLOUD
RENDER**. Until the four things above are connected it is greyed out and lists
what is still missing; once they are, tick it and the button becomes *"Prepare
it here, then render on the cloud"*.

Pressing it does the waiting half on your computer — script, voice, thumbnail
and the director's plan — and adds the job to the queue. **This takes a few
minutes and rents nothing.** Queue as many as you like, read the scripts, then
press **Start the farm**. Underneath, **Finished on the farm** lists everything
in the bucket with a Download button. Do that for as many videos as you want, read the scripts,
then press **Start the farm**.

### From the command line

```bash
python -m farm.farm queue "New Coke: The 79-Day Disaster That Saved Coca-Cola" --style documentary
python -m farm.farm queue --titles-file titles.txt --style documentary --minutes 18
python -m farm.farm list                 # read the scripts in farm_queue/ first
python -m farm.farm run --pods 5
python -m farm.farm pull                 # into output/, same as a local render
```

While it runs, `python -m farm.farm status` says what every machine is doing,
and the log of each video is in your bucket under `logs/` as it happens.

### Collecting them

**Finished on the farm**, under the farm panel in the app, lists everything in
the bucket — read from the bucket itself, because a pod uploads its video and
then deletes itself, so that is the only place that knows what exists. Each one
has three buttons:

- **Download** — straight from the bucket to your browser on a signed link. It
  does not travel through Frontier on the way, so it comes down at whatever
  speed your connection manages, and on R2 it costs nothing.
- **Save to output/** — puts the whole job on disk where a local render would
  have put it.
- **Delete** — removes it from the bucket. Nothing on your computer is touched.

`python -m farm.farm library` is the same list in the terminal, and `pull`
fetches everything at once.

### What one actually looks like

A 10-minute Documentary, measured end to end on 2026-09-20:

```
  machine time     27.1 min
  machine cost     $0.077   (RTX A4000, 14 vCPU / 62 GB, at $0.170/hr)
  Algrow           3.50 credits
  WaveSpeed        $0.030
  delivered        321 MB — 8:00 of 1080p30
  uploaded from this computer      7.2 MB
```

`python -m farm.farm report` prints that for any video, read back off the log the
pod left in your bucket. It includes what Claude cost, counted from the token
usage every reply carries.

Where the time went: about sixteen minutes drawing graphics and researching
footage (Gemini watched 80 videos and logged 863 usable shots), four minutes
encoding 87 segments across 6 workers, five minutes on sound and the final mux.

### If you want everything off, right now

```bash
python -m farm.farm kill
```

Or the red button in the app. This is the one command worth remembering.

---

## How your money is protected

A pod that finishes its video and stays switched on is the only way this becomes
expensive, so it is guarded four times over:

1. **The pod switches itself off** when the render ends — after success, and
   inside a `finally` after a crash.
2. **A watchdog inside the pod** kills it at `FARM_MAX_MINUTES` (240 by default)
   no matter what the render is doing, even if it is wedged inside ffmpeg.
3. **Your computer watches too**, and terminates anything that overruns.
4. **`farm.farm kill`** switches off everything with one command, and tells you
   plainly if one refused so you can go and do it by hand.

On top of that, `FARM_BUDGET_USD` (default 10) stops a batch that has spent more
than you meant to, and `FARM_MAX_PODS` (default 5) caps how many exist at once.

If a terminate ever fails, every layer says the same sentence: *switch it off at
runpod.io*. Believe it and go and look.

---

## Settings

| | Default | |
|---|---|---|
| `FARM_GPU` | `NVIDIA RTX A4000` | The card you rent for its processors. `python -m farm.farm machines` lists what is available and what it costs. May list several, comma-separated (`NVIDIA RTX A4000, NVIDIA RTX A5000`): they are tried in order when RunPod has none of the first. |
| `FARM_VCPU` / `FARM_MIN_RAM` | `8` / `24` | The floor. Fewer than 8 cores and a render crawls. |
| `FARM_CLOUD` | `COMMUNITY` | `SECURE` costs more and is more reliably available. `COMMUNITY, SECURE` tries every card on community first, then on secure. |
| `FARM_CPU_FALLBACK` | *(unset)* | A CPU flavour tried only after every card in `FARM_GPU` (the other way round from `FARM_CPU`). |
| `FARM_MAX_PRICE_HR` | *(unset)* | A machine that comes back dearer than this per hour is given back at once and the next one tried. |
| `FARM_DISK_GB` | `150` | A render's working files — raw footage, frame sequences — are far bigger than the video. |
| `FARM_MAX_PODS` | `5` | How many at once. |
| `FARM_MAX_MINUTES` | `240` | The watchdog. |
| `FARM_BUDGET_USD` | `10` | A batch that costs more than this is stopped. |
| `FARM_IMAGE` | `python:3.11-slim-bookworm` | See below. |
| `FARM_CPU` | *(unset)* | Set to a CPU flavour (`cpu3g`, `cpu5c`) to rent a CPU-only pod instead. They top out at 8 cores and usually cost more per core than a cheap GPU pod. With `FARM_GPU` set as well, the cards are the fallback. |

### Making pods start faster

A fresh pod installs ffmpeg, Chromium and the Python packages before it can
render — two to eight minutes, about two cents. If you render every week, build
the prebuilt image once (`farm/Dockerfile`: Debian + Python 3.11, node, fonts,
the pinned static ffmpeg 8.1, Playwright 1.58.0 with its Chromium, the subtitle
model). The build reads three files only, so give it a folder with just those —
neither your `.env` nor gigabytes of assets go to the builder:

```bash
mkdir -p /tmp/frontier-image/farm
cp farm/Dockerfile farm/ffmpeg_static.py /tmp/frontier-image/farm/
cp requirements.txt /tmp/frontier-image/
docker buildx build --platform linux/amd64 -f /tmp/frontier-image/farm/Dockerfile \
  -t <you>/frontier-render:6.0 --push /tmp/frontier-image
# then in .env:
FARM_IMAGE=<you>/frontier-render:6.0
```

No Docker on your Mac? Install Docker Desktop or OrbStack for the one build, or
let GitHub Actions build it (`docker/setup-buildx-action`, `docker/login-action`
with a Docker Hub token, then the same `buildx` line), or run `docker build` on any
x86-64 Linux machine. The comments at the top of `farm/Dockerfile` have all three.

`--platform linux/amd64` matters: RunPod machines are x86, and an image built on
an Apple Silicon Mac without it will start and then fail. Frontier's own code,
your keys and your music are **not** in the image — the code arrives from your
bucket each time, so editing a style file never means rebuilding, and the image
can sit in a public registry. The pod log tells you it worked:
`provision: prebuilt image (frontier-image 6.0) — nothing to install` and
`machine: image frontier-image 6.0`. Rebuild (with a new tag) only when
`requirements.txt`, the pinned ffmpeg or the Playwright version change.

---

## Frontier 6: faster to start, harder to knock over

What changed in the farm, and the switch that puts each piece back the way it was.
Every switch is read from `.env` on your computer and travels to the pod with the
job, so it means the same in both places.

**The job's files go up once, file by file.** Instead of one big zip sent again on
every machine RunPod turned down (on one real job the same 690 MB went up five
times), each file is stored in the bucket under its own fingerprint
(`ship/<job>/…`). A file that is already there is never sent again — not on the next
rent attempt, not after a fix, not after the connection dropped halfway. The pod
fetches them eight at a time, checks every one, and if a footage job is missing
files it stops with a clear error instead of rendering a film with holes.
`FRONTIER_FAST_FARM_BLOBS=0` goes back to the single zip (which is then still sent
only once: `FRONTIER_FAST_FARM_ONCE=0` undoes that too).

**Less goes up.** Clips the judge rejected (`youtube/rejected/`), its contact sheets
(`footjudge/`), backup folders at the top of a job (`_old_…`, `_v1_short/`, …) and
frame scratch stay on your computer: 26–37 % of a footage job. A job with
finishing passes keeps the judge's files, since a pass may judge again.
`FRONTIER_FAST_FARM_TRIM=0` sends everything as before.

**Sending while the footage is still being cut.** Run this beside a long footage
stage and the finished files go up as they appear, at most 4 MB/s so the
downloads are not slowed:

```bash
python -m farm.farm prestage --job <job folder> --title "<the title you will queue>"
```

When you then press run, only what is left goes up. `FRONTIER_FARM_PRESTAGE_MBPS`
sets the ceiling; `FRONTIER_FAST_FARM_PRESTAGE=0` turns it off.

**A network blip no longer ends the batch.** "No route to host" while your Mac
watches is retried, then waited out with one line in the log; the pod renders
and uploads on its own regardless (`FRONTIER_FAST_FARM_NETRETRY=0` for the old
behaviour).

**Finished videos come down by themselves.**

```bash
python -m farm.farm watch                 # looks every 5 minutes; Ctrl-C to stop
python -m farm.farm watch --launchagent   # macOS: writes a LaunchAgent into ~/.frontier/farm_ship and prints how to install it
```

`watch` fetches every video the farm has finished that this computer has not
fetched yet — and the same title again when it is rendered again (a fix, a
remake) — leaves 8 GB of disk free (`FARM_WATCH_MIN_FREE_GB`), and says so with a
macOS notification — and on Telegram if `FARM_NOTIFY_TELEGRAM_TOKEN` and
`FARM_NOTIFY_TELEGRAM_CHAT` are in `.env`. The first time it runs it only notes
videos older than two days (`FARM_WATCH_MAX_AGE_H`) instead of downloading a whole
library. The LaunchAgent is never installed for you; `--launchagent` prints the two
commands that do it, and the two that undo it. With it installed, a video that
finished while the Mac slept arrives within five minutes of waking.

**The bucket does not fill up.** Each job's files under `ship/` (1-2 GB for a
footage channel) are removed a day after the farm finished it
(`FARM_SHIP_KEEP_H`, so a re-render after a fix the same day sends nothing again),
or after a week untouched (`FARM_SHIP_ABANDONED_D`); code zips older than two days
go too, except the current one. `run` and `watch` do this by themselves
(`FRONTIER_FAST_FARM_TIDY=0` keeps everything); finished videos under `out/` are
never touched. To see it, or do it now:

```bash
python -m farm.farm tidy          # shows what it would remove
python -m farm.farm tidy --yes    # removes it
```

If you delete files from the bucket by hand anyway, nothing breaks: before
sending a job, your computer asks the bucket what it really holds and sends again
whatever is missing.

**The pod knows how big it is.** A rented machine reports the host's 112 CPUs
while it may use about 11. The pod now logs what it really has (CPUs, memory,
ffmpeg, graphics card, driver) at the top of its log and sizes the render to it;
anything you set yourself (`RENDER_WORKERS`, `MOTION_WORKERS`) still wins.
`FRONTIER_FAST_POD_SIZING=0` keeps the engine's defaults; `FRONTIER_FAST_POD_FACTS=0`
skips the lines.

**The same ffmpeg as your Mac.** A fresh pod installs one pinned build of ffmpeg
8.1 (BtbN's static Linux build, checked against its published checksum) instead
of Debian's 5.1, which drops the last frame of short clips. If the download or the
check fails it falls back to Debian's. `FRONTIER_FAST_STATIC_FFMPEG=0` keeps
Debian's; `FRONTIER_FFMPEG_URL` + `FRONTIER_FFMPEG_SHA256` point at your own copy.

**The graphics card can encode — off until checked.** Every GPU pod tries a
two-second test encode on its card and logs the result next to the processor's
speed. Only with `FRONTIER_FAST_NVENC=1` does the final pass then encode on the
card (`h264_nvenc`, constant quality ~ crf 21); segments always stay on the
processor, so one video never mixes encoders. Leave it off until you have
compared a finished video both ways. `FRONTIER_NVENC_ARGS` changes the encoder
settings for that comparison; `FRONTIER_FAST_NVENC_PROBE=0` skips the test.

**The pod only computes; your computer does the asking.** Before a job is
rented, `run` finishes every API stage it still owes on your computer, in the
engine's order: the voice pass (chapter pauses, interview soundbites), the
director's plan, the director's re-plan once the footage is known, and — when the
photo module offers it — the photo searches. The job's spec then says what is
done (`prepared`), and the pod does not pay for any of it again: soundbites cut
into the voice are not searched for a second time, a re-plan made at home is not
re-drafted, and the engine is told which stages arrived finished
(`FRONTIER_POD_SHIPPED`). The files also keep the times they had on your
computer, also in the old single zip — the engine decides "already done" by them,
and on one real pod a lost time cost 36 minutes of soundbite search.
`FRONTIER_FAST_POD_PREP=0` prepares nothing here; `FRONTIER_FAST_POD_GUARD=0`
lets the pod redo what it likes; `FRONTIER_FAST_FARM_MTIMES=0` drops the times
from the zip.

**What is left for Claude on the pod is answered by your computer.** Some
questions can only be asked once the picture exists — whether a name label fits
the shot under it, the description at the end. While `run` is watching, the pod
hands each of them back through the bucket and your computer answers with its
own Claude (Claude Code when you are signed in: no API bill), usually within a
few seconds. The pod only does this after your computer has answered a hello, and
it stops waiting the moment your computer goes quiet: no heartbeat for 150 s
(`FRONTIER_POD_RELAY_STALE_S`), no answer in 10 minutes
(`FRONTIER_POD_RELAY_WAIT_S`) or an answer that failed, and it asks Claude through
its own key for the rest of the run — exactly what it did before, at the same
price. Each question carries the model the job asked for (and, for the script and
description, that it wants your script provider), so your computer answers it the
way it would have written it itself. The pod log ends with how many questions each
side answered — and, in the rare case that neither could answer one, how many went
on without an answer. Your computer answers only questions signed with that job's own key, which reaches the pod in
its RunPod settings and never sits in the bucket — so the bucket alone cannot
make your computer's Claude do anything.
`FRONTIER_FAST_POD_RELAY=0` turns the hand-back off. Keep the Mac awake while a
pod runs if you want the free answers (with the lid closed: a charger and a
keep-awake tool such as Insomnia); asleep, the pod simply pays.

**Frontier itself goes up in two parts.** The code is a small zip of the
source files, named by what is in them — touching a file, or a sync that rewrites
times, no longer makes a new 1.2 GB bundle, and editing a style sends a few
megabytes. The sound effects, music, map tiles and fonts (~1.5 GB) go up once,
each under its own fingerprint (`code/a/…`), and are never sent again while
their bytes are the same; the pod fetches them in parallel and checks every one
before the render starts (a file that does not arrive stops the pod with a clear
error rather than a video with silent gaps). The first run after updating hashes
those files once; later runs only look at what changed.
`FRONTIER_FAST_FARM_CODESPLIT=0` goes back to the single zip.

---

## Things worth knowing

**Your footage memory follows you.** `youtube_used.json` is how Frontier never
uses the same clip twice. The bucket holds the master copy; each pod reads it at
the start and writes back only what it added, under its own name, so five
machines finishing at once cannot overwrite each other. `pull` folds it all back
into your own copy. The honest limit: pods running *at the same time* cannot see
each other's choices, so two videos rendered side by side could pick the same
clip. Across batches — where repetition actually shows — it holds.

**Algrow allows 30 requests a minute.** The voiceover uses most of that on its
own while it is recording, which is another reason it happens here, one job at a
time, instead of on five pods at once.

**Queueing is not instant any more, and that is the point.** `queue` records the
voice and draws the stills before it returns, so a job takes a few minutes to
prepare. That is the work you are choosing not to rent. Queue a batch, go away,
come back and read the scripts, then `run`.

**Bring-your-own voiceover does not work on the farm.** It names a file on your
computer that the pod cannot see. Render those at home.

**Your keys never touch the bucket.** RunPod is given them directly, encrypted
on their side, and the code bundle uploaded to your bucket has your `.env`
excluded. `python -m farm.farm check` will not proceed without the keys a render
needs, so you find out here rather than an hour into a pod.

**"No availability."** Community cloud runs on other people's machines and some
cards come and go. Try `FARM_CLOUD=SECURE`, or another card from
`python -m farm.farm machines`.

**A pod died and I do not know why.** Its log is in your bucket at
`logs/<slug>.log`, and it was uploaded before the machine was switched off —
including the traceback, if it crashed.
