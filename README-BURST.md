# FRONTIER BURST — the final render on fifty machines at once (Modal)

When the footage is found, the voice is spoken and the graphics are drawn, what is left of
a video is pure processor work: ~160 segments to encode, the footage treatments, and the
final pass that lays the dust, the captions and the labels over the whole film. On a Mac
that is 20–45 minutes; on a slow laptop, an hour or more. Burst cuts that work into small,
separate pieces and hands them to up to 50 cloud machines at once (Modal), so it takes
minutes.

**In the app:** on the create page, click the **Local / Cloud** pill under the title and
pick **Local + Modal finish**. The video is made on your computer as always — script,
voice, footage, graphics — and its final render runs on Modal. The finished video comes
back into the same folder. If Modal cannot make it (not set up, a look it cannot make,
the spend cap, a failed run), the video simply finishes on your computer.

**From a terminal** (a job whose plan is made — a finished one, for a test):

```bash
python -m burst run --job "<job folder>" --backend modal --dry-run   # what it would do and cost
python -m burst run --job "<job folder>" --backend modal             # do it
python -m burst status --job "<job folder>"                          # where it is
python -m burst pull --job "<job folder>" --install                  # fetch the finished video
```

`--backend local` runs exactly the same pieces on your own computer. It needs no
account and is how a cloud result is compared with a local one.

---

## Be clear about what this buys you

- **It speeds up the picture work**: drawing the graphics (every XEDIT composition, kit
  graphic, documentary graphic and photo scene is drawn on its own machine, all at once)
  and the final render (segments, footage treatments, the final pass). Finding and
  judging the footage stays on your computer — YouTube refuses cloud machines — and that
  is most of a render (about 70 % of the time on our Macs), as do the Claude calls that
  plan the graphics.
- **What it buys:** the 20–45 minutes of the final render become a few minutes, and the
  slower your computer, the more it saves (a final pass that takes an hour on a 16 GB
  laptop is the same few minutes on Modal).
- **The finished film comes back over your internet line:** a 20-minute film is ~1.8 GB.
  Its chunks come down while the cloud still makes the last ones; on a free 100 Mbit/s
  line that is ~2.5 minutes, on a slow or busy line (other downloads running) 5–10
  minutes, which eats most of the gain. The slower your computer and the faster your
  line, the more Burst saves.
- **Keep Frontier open** until the video is back: your computer sends the inputs and
  waits for the result (it does no heavy work meanwhile — it can start finding footage
  for the next video).

---

## What Modal is

[Modal](https://modal.com) rents computers by the second. You do not choose or start a
machine: you hand Modal a function and a list of inputs, and it starts as many small
containers as the list needs — in about a second each — runs them, and stops them. You pay
only while a container runs.

Burst uses Modal because it fits this job: containers start in seconds, a free account may
run 100 at once, the software image is built in Modal's own cloud (nothing big is uploaded
from your computer), and a run started with `--detach` keeps going if your computer loses
Wi-Fi.

**Prices (modal.com/pricing, read 21 October 2026):** the free **Starter** plan is $0 a
month with **$30 of free compute every month** and up to 100 containers at once. CPU costs
$0.0000131 per physical core per second, memory $0.00000222 per GiB per second. Above the
free $30 you are billed; on the pricing page you can set a **workspace budget / spend
limit** so that can never surprise you.

## Setting it up (once, ~10 minutes)

1. **Create the account.** Go to [modal.com](https://modal.com) and sign up (GitHub or
   Google). The free Starter plan is enough, but **add a payment method** (Settings →
   Usage & Billing): without one, Modal stopped our test account after $1.00 of credit.
   Sensible: set a monthly workspace budget there too (e.g. $10).
2. **Install the Modal client** — in the Frontier folder:
   ```bash
   python -m burst setup
   ```
   It makes a small Python environment of its own in `~/.frontier/modal` (Modal's client
   needs Python 3.10 or newer; Frontier itself keeps running as it is) and installs Modal
   into it. Nothing in Frontier's folder changes.
3. **Connect this computer to your account** — this opens the browser once, where you
   sign in to Modal:
   ```bash
   ~/.frontier/modal/bin/modal token new
   ```
   (Windows: `%USERPROFILE%\.frontier\modal\Scripts\modal.exe token new`.)
   The token is saved in `~/.modal.toml` on your computer. It never goes into Frontier's
   files.
4. **A bucket.** Burst passes files through the same bucket the render farm uses
   (Cloudflare R2 — downloading your own video back is free there). If the farm is set up,
   you are done. If not, follow *1. Cloudflare R2* and *4. Put them in `.env`* in
   [README-RENDER-FARM.md](README-RENDER-FARM.md): `FARM_BUCKET_ENDPOINT`, `FARM_BUCKET`,
   `FARM_BUCKET_KEY_ID`, `FARM_BUCKET_SECRET` in `.env`.
5. **Check it:**
   ```bash
   python -m burst setup        # says "Everything is set" or what is still missing
   python -m burst run --job "<any job folder with a plan.json>" --backend modal --dry-run
   ```

The first real run takes 3–5 minutes longer: Modal builds the software image (Debian +
Python + Chromium + ffmpeg 8.1) in its own cloud. After that it is cached.

## What a run does

**While the video is being made** (script, voice, footage): its finished footage clips,
pictures and scenes are already sent to your bucket in the background, while your
computer waits on the AI services anyway — so little is left to send at the end.

**The graphics** (stage 3): every page the render draws in Chromium is built on your
computer exactly as it would be drawn here — pictures and fonts inside it — and drawn by
the same code on its own Modal machine; all pages of a batch at once. A page that does
not come back is drawn here.

**The final render** (stage 4):

1. **On your computer**, in the order the normal render does it: the preparations the
   whole render makes before its segments (animated stills, the choice of stills for the
   depth pop, the effects plan); the few segments that need your keys or your eyes — the
   depth-pop stills (they need your WaveSpeed key) and the slots under name/place labels
   (the label check looks at them, with your Claude); the sound design (it needs your music
   library); the captions and the final spec. Then every input the cloud needs is sent to
   your bucket (`burst/<slug>/in/`). Each file is named by its content, so a file is never
   sent twice; big files go up in parts and an interrupted upload carries on where it
   stopped.
2. **In the cloud** (`modal run --detach`): a coordinator plans the pieces and runs them —
   - **B** one piece per segment (~160 for a 30-minute video), on up to 50 machines;
   - **W** what the normal render does between its segments and its join: the coordinator
     walks the whole film and decides every footage treatment (dust on archive shots,
     frames…) exactly as the normal render does; each treatment is then drawn on a worker of
     its own (138 of them on a 20-minute film), and the coordinator runs the XEDIT stutter
     gate on the joined cut;
   - **C** the final pass in ~60-second chunks, cut exactly where segments meet;
   - **D** joins the chunks without re-encoding, adds the one sound track, checks that the
     frame count is exactly right, and uploads `out/final.mp4` and `out/status.json`.
3. **Back home:** each ~60-second chunk is downloaded the moment it is done (while the
   others are still being made), joined here with the sound, its frames counted again,
   and the film takes the place of the job's `video.mp4` — the rest of the render
   (thumbnails, description, the copy in your output folder) goes on as always.

   In the app, step 1 is split so nothing waits: the cloud starts on the segments as soon
   as the depth-pop stills are made, and your computer makes the sound, the label check
   and the captions meanwhile; the cloud waits for them (`in/finish.json`) only before the
   final pass.

Every piece is named by a hash of everything that goes into it. A piece that is already
finished is never done again: a crashed run, a retried machine or a re-run after a small
edit only redoes what changed.

## What it costs and what it saves (measured)

A real 32.9-minute documentary (159 slots, an XEDIT look), stage 4 on Modal on 22 October 2026, an M4 Pro Mac on a
home line (~100 Mbit/s), the queue's own steps:

| | time |
|---|---|
| your computer: the preparations, the sound, the label check, the captions (beside the cloud) | 2 min |
| the inputs to the bucket (1 GB) — done while the footage and graphics are made (presend) | (3.2 min) |
| the cloud: segments (B) / whole-film steps and the XEDIT stutter gate (W) / the final pass (C) | 1.1 / 5.8 / 1.7 min |
| the chunks (738 MB) come down as they finish; the last one 7 s after the cloud | — |
| **stage 4 in all, from the start to the film on your computer** | **~10 min** |
| the same film on the Mac with today's code, from its pieces measured on that Mac while other renders ran (segments 5.3, stutter gate 2.6, final pass 7.4–9.9 min) | **15–18 min** |
| the same on an idle Mac, ESTIMATE from the encoders' idle speeds | ~10–11 min |

Money, from Modal's own billing report: **$0.55 for this 33-minute film** (CPU $0.34, network $0.11, memory $0.09) —
about $0.50 for 20–35 minutes. Three films at once: each took as long as one alone ($0.55 each).

| | per film |
|---|---|
| Modal (CPU + memory + network) | **~$0.55** for 33 minutes |
| Bucket (R2) | under $0.05; downloading your film is free |
| Free Starter credit | $30 / month on modal.com's pricing page. In our test a new account **without a card stopped after $1.00** ("exceeded its spend limit"): add a payment method in Modal's settings before the first video |

What this means: on a fast Mac (M4 Pro) that also works on other videos, the cloud saves 5–8 minutes per film; on
an idle one, about nothing — but the Mac is free meanwhile for the next video's footage. With several films at once,
or on a slower computer, it saves far more (the Mac makes one film's stage 4 at a time, the cloud makes them side by
side: three such films ~45–50 min here, ~12–15 min on Modal for ~$1.65).

API costs (Claude, voice, images) are not affected — those happen on your computer, as
always.

**The spend cap.** Every run has a cap, `FRONTIER_BURST_MAX_USD` (default **$2.00**).
Before anything is made, uploaded or started, the estimate is checked against the cap (a run
over it is refused, and the video finishes on your computer); while running, the coordinator
does not start a piece that would pass it, counting every attempt Modal may make of a piece,
failed and cancelled attempts and each machine's idle window, and stops with
`state: "stopped"` instead. `--max-usd 2` raises it for one terminal run. The count is
Burst's own reckoning from Modal's list prices, not Modal's bill: the bill can differ by a
few cents (container start-up, the coordinator's own minutes), so treat the cap as a brake,
not an exact limit — and set a budget in Modal too.

## Limits and honest caveats

- **Looks Modal cannot make the same way** finish on your computer, with one line in the
  log saying why: a look whose footage treatment lifts people off frames of the footage
  (cinema "pops" — they need the Mac's face tracker and your WaveSpeed key), and a look that
  shows archive shots in an old TV whose picture is not drawn yet. The default Documentary
  ✨ looks have neither.
- **3D scenes** are made on your computer, as today; they travel to the cloud as finished
  inputs. Graphics pages drawn in Chromium go to Modal (above); a page drawn there can differ
  from your Mac's by a pixel of font smoothing (Linux Chromium).
- **The footage** is found on your computer, as always: YouTube blocks cloud machines.
- **Your keys:** only the bucket's four values go to Modal (as a Modal secret made for the
  run, or one you name in `FRONTIER_BURST_MODAL_SECRET`). `.env` itself is never uploaded,
  nor your music library, samples or reference videos. Your Claude, voice and image keys
  stay on your computer — that is why the label check, the depth pop and the sound design
  are made there.
- **Starter plan:** 100 containers at once. Burst uses at most 50
  (`FRONTIER_BURST_MAX_WORKERS`); more would not be faster.
- **Retries:** a failed piece is retried twice on a fresh machine (`FRONTIER_BURST_RETRIES`);
  the slowest ~5 % get a second copy at the end and the first to finish wins
  (`FRONTIER_BURST_SPECULATE`). Idle machines stop after 10 s (`FRONTIER_BURST_SCALEDOWN_S`),
  so you do not pay for them waiting.
- **A machine can be taken back.** Modal may stop any running machine (it calls this
  preemption; rare) and starts the work again on a new one; finished pieces are kept. Once
  (21 October) the restarted coordinator then waited 15 minutes for a machine. So the
  coordinator reports every 30 s, and when your computer hears nothing for 5 minutes
  (`FRONTIER_BURST_STALL_S`) it stops the run and makes the video itself.
- **Long films need a bigger coordinator:** the XEDIT stutter gate holds the whole film in
  memory (~10 GB for 20 minutes, ~22 GB for 45), so the coordinator is sized to the film
  (16 GB up to ~25 minutes, ~31 GB for 45).
- **Windows:** the client and the local backend work the same (`python -m burst setup`
  finds Python 3.10+ through the `py` launcher). A job made on Windows or in a folder with
  accents bursts in the cloud too: the paths inside its files are pointed at the worker's
  copy, and a piece whose input is still missing on the worker stops the run instead of
  rendering a black stand-in.

## Every switch

`python -m burst flags` prints this list with its defaults.

| switch | default | what it does |
|---|---|---|
| `FRONTIER_FAST_BURST` | 1 | 0 = Burst is off; `python -m burst run` refuses to start, the app's Modal choice renders here |
| `FRONTIER_BURST_MAX_USD` | 2.00 | spend cap per video (Modal compute; a 20-minute film ~$0.50, 45 minutes ~$1.30) |
| `FRONTIER_BURST_MAX_WORKERS` | 50 | most workers at once |
| `FRONTIER_BURST_CAP_A` / `_B` / `_C` | 50 / 50 / 32 | most pieces in flight per phase |
| `FRONTIER_BURST_CHUNK_S` | 60 | length of one final-pass chunk (cut on a segment edge) |
| `FRONTIER_BURST_SCENE_CHUNK_S` | 10 | frame range of one scene piece (renderers that allow it) |
| `FRONTIER_BURST_SPECULATE` | 0.05 | share of slowest pieces that get a second copy |
| `FRONTIER_BURST_RETRIES` | 2 | retries of a failed piece |
| `FRONTIER_BURST_PREFIX` | burst | bucket folder: `<prefix>/<slug>/in` and `/out` (the render farm uses `jobs/`) |
| `FRONTIER_BURST_SHIP_ALL` | 0 | 1 = upload every job file, not only what the pieces read |
| `FRONTIER_BURST_PART_MB` | 32 | upload part size; big files go up in resumable parts |
| `FRONTIER_BURST_UPLOAD_THREADS` | 4 | parallel uploads from your computer |
| `FRONTIER_BURST_LOCAL_MODE` | thread | local backend pool: thread / process (scene pieces only, never on Windows) / inline |
| `FRONTIER_BURST_LOCAL_BATCH` | 1 | local segments in one Frontier segment pass (0 = one piece at a time, like the cloud) |
| `FRONTIER_BURST_WORKER_CPU` | 2 | cores per Modal worker |
| `FRONTIER_BURST_WORKER_MEM_MB` | 4096 | memory per Modal worker |
| `FRONTIER_BURST_SCALEDOWN_S` | 10 | seconds an idle worker stays up |
| `FRONTIER_BURST_COORD_CPU` | 16 | coordinator cores (phase W: the stutter gate decodes the whole film and re-times shots) |
| `FRONTIER_BURST_W_FANOUT` | 48 | phase W's footage treatments drawn on workers at once (the rest wait) |
| `FRONTIER_BURST_COORD_MEM_MB` | 16384 | coordinator memory (the stutter gate reads the whole film) |
| `FRONTIER_BURST_MODAL_APP` | frontier-burst | Modal app name |
| `FRONTIER_BURST_START_TIMEOUT_S` | 1200 | most seconds `modal run` may take to start a run (the first builds the image); then the video finishes here |
| `FRONTIER_BURST_SCENES` | 1 | 0 = a cloud video's graphics pages are drawn on your computer |
| `FRONTIER_BURST_PAGES_TIMEOUT_S` | 1200 | most seconds a batch of graphics pages may take on Modal (then they are drawn here) |
| `FRONTIER_BURST_FINISH_WAIT_S` | 1800 | most seconds the cloud waits for the sound and captions your computer makes |
| `FRONTIER_BURST_STALL_S` | 300 | a cloud run that has said nothing this long is stopped and the video renders on your computer |
| `FRONTIER_BURST_PROGRESS_S` | 900 | a cloud run that is alive but has not moved on for this long (not while it waits for your sound and captions) is stopped and the video renders on your computer |
| `FRONTIER_BURST_IO_STALL_S` | 60 | a transfer to or from the bucket that moves nothing this long is dropped and tried again (a download goes on where it stopped) |
| `FRONTIER_BURST_MODAL_SECRET` | (empty) | a Modal secret with the `FARM_BUCKET_*` keys, instead of sending them per run |
| `FRONTIER_BURST_FFMPEG_URL` / `_SHA256` | pinned ffmpeg 8.1.3 | the static ffmpeg in the image |
| `FRONTIER_BURST_PLAYWRIGHT` | playwright==1.58.0 | Playwright (and so Chromium) in the image |
| `FRONTIER_BURST_USD_CORE_S` / `_GIB_S` | 0.0000131 / 0.00000222 | Modal prices used by the spend cap |
| `FRONTIER_MODAL_HOME` | ~/.frontier/modal | where `python -m burst setup` installs the Modal client |
| `FRONTIER_MODAL_BIN` | (empty) | path of the `modal` command if it is somewhere else |
| `FRONTIER_KEEP_SEGMENTS` | 0 | 1 = keep Burst's mux chunks after a verified final (a re-run then skips them) |

## Troubleshooting

- **"the Modal client is not installed"** — run `python -m burst setup`.
- **"no Modal token on this computer"** — run `~/.frontier/modal/bin/modal token new`.
- **"make_video.render_segments() is missing"** — this Frontier predates the Frontier 6
  assembly API; update Frontier.
- **"this look lifts people off frames of the footage…"** — see Limits; that video
  finishes on your computer (`--backend local` works too).
- **"slot N: its picture … is not on this worker"** (cloud) — a path in the job's files
  was not pointed at the worker's copy; the run stops rather than render a black stand-in.
  Report it with the job's `plan.json`.
- **`state: "stopped"`** — the spend cap was reached and nothing more was started. Raise
  `--max-usd` and run again: finished pieces are kept and not paid for twice.
- **`state: "failed"`** — `error` in `status.json` says which piece and why. Run the same
  command again; it resumes.
- Everything Burst did is in `<job>/_burst/` (local runs: `ledger.json`, `status.json`;
  cloud runs: `cloud.json`, upload resume files). After a verified local result the mux
  chunks are deleted (`FRONTIER_KEEP_SEGMENTS=1` keeps them).
- **The bucket fills up slowly** (~2 GB of pieces per video under `burst/`). In the
  Cloudflare dashboard, add a lifecycle rule on the bucket: delete objects with the prefix
  `burst/` after 7 days (not `jobs/` — that is the render farm's).
