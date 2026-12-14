# Frontier 6 — faster renders

We timed a 28-minute documentary end to end on a laptop. Most of the time went to two things: **waiting** (on
YouTube, on rate-limited services, on the laptop itself once it fell asleep) and **work done twice** (up to three
final renders where one was enough). Only about a tenth of the time was actual computing. Frontier 6 goes after the
waiting first, then overlaps the work that is left. A faster encoder alone would not have changed much.

What to expect (our estimate for a fresh ~30-minute video on a laptop **plugged in and awake**): roughly half the
time it took before, and less for a second language version of a story you have already made. The footage stage
(finding, watching, cutting and judging YouTube clips) is still the longest part. It has to run on your own computer,
because YouTube refuses cloud machines.

Every change has a switch. Set `FRONTIER_FAST_<NAME>=0` in `.env` and that feature behaves as it did before
Frontier 6. Nothing else needs to change.

---

## What got faster

**Footage (the longest stage)**
- Rate limits are waited out for exactly as long as the service asks, and a service that is down is skipped for a
  while instead of being asked again and again (`BACKOFF`, `BREAKERS`, `SEARCH_WAIT`).
- The "is this video HD?" check uses the YouTube Data API when you add a key (see *Optional keys*), and otherwise a
  quick look at the video's thumbnail, so far fewer slow downloads are needed just to read a video's size
  (`YT_DATA_API`, `THUMB_HD`).
- Downloads and local cutting no longer block each other: the download slot is held only while downloading, and
  cutting runs in its own pool at lower priority (`CUT_POOL`).
- Cutting starts as soon as the first shots are picked, while the editor still looks through every watched video
  for the stretches nothing was found for (`CUT_EARLY`).
- Replacement shots for rejected clips are cut and judged in parallel rounds instead of one by one (`JUDGE_ROUNDS`).
- Searches, clips, shot logs and "nothing found" answers are remembered across videos, so a second language version
  of the same story reuses most of the footage work (`STORY_CACHE`, `STORY_AUTO`, `NEG_CACHE`).
- Soundbites are prepared beside the voice instead of after it (`SOUNDBITES_EARLY`).

**Graphics**
- Graphics are drawn while the footage is being cut (`GRAPHICS_EARLY`). Scene files are named after their content,
  so a re-plan redraws only the scenes that changed (`SCENE_KEYS`).
- Photo searches remember their answers and stop asking a service that has hit its daily limit (`SEARCH_CACHE`,
  `PEOPLE_CACHE`, `SEARCH_BREAKER`).

**Assembly**
- **One final render instead of up to three.** The finished file is checked by what ffmpeg reported, by its header
  (frame count and length) and by its last two minutes. A scene that holds still on purpose no longer triggers a
  second and third render (`STALLGUARD`).
- Sound design and the on-screen label check run while the segments render, not after them (`AHEAD`).
- Cinema treatments (dust, frames, TV looks) are kept between renders and encoded side by side; a timeline-editor
  re-render reuses them (`CINEMA_CACHE`, `CINEMA_POOL`). The longest segments start first (`SEGQUEUE`).
- ElevenLabs voices are requested in several parts at once (`ELEVEN`).

**Claude**
- One shared limit on how many Claude requests run at once on your computer, so several videos never pile up
  requests (`CLAUDE_SLOTS`). A provider that keeps failing hands its calls to the other one you configured
  (`CLAUDE_LANE`), and a reply that stops arriving is asked again (`CLAUDE_RETRY`).

**Safety for your computer** (on by default)
- A watchdog pauses a render's heavy processes when memory, swap or free disk gets dangerously low and resumes them
  when there is room again (`WATCHDOG`). Whole-film ffmpeg passes run one at a time on the computer (`HEAVYLOCK`),
  and free disk is checked before the heavy stages (`ROOMGATE`).
- **Disk space**: after a finished video has been checked, its working copies (`segments/`, `_visual.mp4`,
  `_video_tmp.mp4`, about 2.5 GB for a 28-minute film) are deleted. The timeline editor renders a missing segment
  again when an edit needs it, which is slower. Keep them with `FRONTIER_KEEP_SEGMENTS=1`.

**Cloud**
- The render farm ships only what changed, retries dropped connections, brings the video home on its own, and lets
  a pod ask your computer's Claude instead of paying for the API. See `README-RENDER-FARM.md`.
- **Frontier Burst** (new) renders the last part of a video (graphics, segments, final pass) on ~50 cloud machines at
  once through [Modal](https://modal.com): about 5–9 minutes instead of 20–45 (our estimate), with a spending
  cap you set. Setup takes
  about 10 minutes: `pip install modal`, then `modal token new`, then follow **`README-BURST.md`**. Start with
  `--dry-run`.

---

## Rendering with the lid closed (Mac)

A closed MacBook goes to sleep, and a sleeping Mac renders nothing. Only `pmset -a disablesleep 1` stops that, and it
needs your administrator password, so Frontier never does it unless you allow it once:

**One-time setup (optional).** In Terminal, paste this and type your Mac password. It lets your user run exactly two
commands without a password — "sleep off" and "sleep on" — and nothing else:

```bash
printf '%s ALL=(root) NOPASSWD: /usr/bin/pmset -a disablesleep 1, /usr/bin/pmset -a disablesleep 0\n' "$(whoami)" > /tmp/frontier-sleep && sudo visudo -c -f /tmp/frontier-sleep && sudo install -m 440 -o root -g wheel /tmp/frontier-sleep /etc/sudoers.d/frontier-sleep
```

(`visudo -c` checks the line first, so a typo can never break `sudo`.) To undo the setup:
`sudo rm /etc/sudoers.d/frontier-sleep`.

**What Frontier then does by itself:** when a render starts it turns sleep off, so you can close the lid; when the
render ends it turns sleep back on — also after a crash (a small watcher waits for the render), when several renders
share it (the last one turns it back on), and on battery at 15 % or less (`FRONTIER_LIDAWAKE_MIN_BATTERY`), because a
Mac that sleeps keeps its work while a flat one does not. If sleep was already off (Insomnia, or you by hand) Frontier
leaves it exactly as it was. Every switch is logged in `~/.frontier/lidawake.log`. `FRONTIER_FAST_LIDAWAKE=0` turns
the feature off.

Keep a closed, rendering Mac **on a desk and on the charger** — in a bag it overheats, slows down and can shut down.

Without the setup Frontier keeps the Mac from idling to sleep (`caffeinate`) and warns before a long render that would
stop (on battery, or with the lid about to close). Insomnia (https://github.com/krishhgg/Insomnia) is another way to
keep a closed Mac awake; Frontier sees it (`SleepDisabled 1`) and stops warning. Or send the video to the render farm
or Burst and let the laptop sleep. On Windows, what closing the lid does is set in Windows' power options.

---

## Optional keys (in `.env`)

| key | what it adds | without it |
|---|---|---|
| `YOUTUBE_API_KEY` | The HD check uses Google's YouTube Data API (free quota of 10,000 units a day; Frontier uses at most 9,000 a day, about 1 unit per 50 videos). | thumbnail check, then a download probe as before |
| `WAGAMI_API_KEY` | YouTube search, candidate details (heights, captions, chapters) and channel reads through Wagami (https://wagami.fun): about 1.5 s a search with no HTTP 429 waits, and no bot check on this computer's address. Algrow, then yt-dlp, answer whatever Wagami cannot. Wagami also cuts the clips by default (faster than yt-dlp; `WAGAMI_CLIPS=0` turns that off; a key without downloads falls back to yt-dlp on its first refusal). `FRONTIER_FAST_WAGAMI=0` turns it off. | Algrow search (429s on a busy day) and yt-dlp probes, as before |
| `WAGAMI_API_KEY` (photos) | Wagami's image search is the first photo source (30 pictures a search, $2 per 1,000; the pictures download from their own sites). Brave is asked only when Wagami finds fewer than 8 usable ones; a key without the images.search permission, or without credits, stops only the photo search for 6 hours — the footage keeps using Wagami. `FRONTIER_FAST_WAGAMI_IMAGES=0` leaves the photos to Brave, Algrow and Commons. | Brave, Algrow and Wikimedia Commons, as in 6.1 |
| `BRAVE_API_KEY` | Brave Image Search as an extra photo source (helps once Algrow's daily face-search limit is reached). | Algrow and Wikimedia Commons, as before |
| `YTDLP_PROXY_FALLBACK` | A residential proxy used **only while YouTube refuses your own address** ("Sign in to confirm you're not a bot"). Put `{session}` where your provider takes a session id, e.g. Evomi: `http://USER:PASS_session-{session}_lifetime-240@core-residential.evomi.com:1000`. From the first refusal on (6 hours, shared by every Frontier on the computer) every video downloads from its own address, without your cookies, 6 at a time; then your own address is tried again. | a refused address fails every download until YouTube lets it go |
| `YTDLP_PROXIES` | A list of fixed proxies, comma-separated — Webshare's `ip:port:user:pass` export, or proxy URLs (the Discovery worker's setup on Fly). **Every** YouTube call goes through them, without cookies; each video keeps one proxy (YouTube binds a video's links to the address that asked), one yt-dlp run per proxy at a time, and a proxy YouTube refuses ("not a bot") is set aside for `FRONTIER_PROXY_BENCH_S` (30 min) while its videos move to the next one. | the machine's own address |

---

## Seeing where the time goes

Every render writes two small files into its job folder:
- `_timings.jsonl`: one line per step with its duration (footage search, watching, judging, graphics, segments,
  final render, …)
- `_events.jsonl`: every wait: rate-limit back-offs, Claude queue waits, watchdog pauses, room checks.

`FRONTIER_FAST_SPEEDLOG=0` turns both off.

---

## Switches

All on by default unless marked **off**. `=0` brings back the old behaviour, `=1` turns on an "off" one.

| switch | what it does |
|---|---|
| `FRONTIER_FAST_STALLGUARD` | one final render, checked by header and tail |
| `FRONTIER_FAST_AHEAD` | sound design + label check beside the segments |
| `FRONTIER_FAST_GRAPHICS_EARLY` | graphics while the footage is cut |
| `FRONTIER_FAST_SCENE_KEYS` | scenes named by content; only changed ones redrawn |
| `FRONTIER_FAST_CINEMA_CACHE` / `_CINEMA_POOL` | cinema treatments kept / encoded side by side |
| `FRONTIER_FAST_CUT_POOL` | downloading and cutting no longer wait for each other |
| `FRONTIER_FAST_CUT_EARLY` | the first picked shots are cut while the wide pass still looks for the empty stretches |
| `FRONTIER_FAST_JUDGE_ROUNDS` | replacement shots judged in parallel rounds |
| `FRONTIER_FAST_BACKOFF` / `_BREAKERS` / `_SEARCH_WAIT` | smarter waits on busy or failing services |
| `FRONTIER_FAST_HINT_GIVEUP` | a service that says "come back in N hours" is not waited on: the next one takes the work |
| `FRONTIER_FAST_WATCH_CAP` | a busy watcher is waited on 45 s at most when another watcher could take the video |
| `FRONTIER_FAST_STRAGGLERS` | the last few videos of a round get 90 s more, then the render goes on without them; a slow Archive film keeps what came down in 150 s |
| `FRONTIER_FAST_YT_DATA_API` / `_THUMB_HD` | quick HD check |
| `FRONTIER_FAST_STORY_CACHE` / `_STORY_AUTO` / `_NEG_CACHE` | memory across videos and language versions |
| `FRONTIER_FAST_CLAUDE_SLOTS` / `_CLAUDE_LANE` / `_CLAUDE_RETRY` | Claude queue, fallback lane, stall retry |
| `FRONTIER_FAST_ELEVEN` | ElevenLabs parts in parallel |
| `FRONTIER_FAST_WATCHDOG` / `_HEAVYLOCK` / `_ROOMGATE` | protection for your computer |
| `FRONTIER_FAST_KEEPAWAKE` / `_POWERWARN` | stay awake during a render / battery and lid warning |
| `FRONTIER_FAST_CLEANUP` (or `FRONTIER_KEEP_SEGMENTS=1`) | delete working copies after a checked video |
| `FRONTIER_FAST_CHUNKMUX` — **off** | final render in 2–3 pieces side by side (turn on once it has been checked on your machine) |
| `FRONTIER_FAST_PIPELINE_QUEUE` — **off** | queued videos write their script, record their voice and gather footage in processes of their own while the current one renders; graphics and assembly stay one video at a time (each early video waits at its own first graphics/assembly step until the videos ahead are done; one that has everything ready goes next). `FRONTIER_PIPELINE_SLOTS` (1–4, default **1**) = how many queued videos may do that at once. `FRONTIER_PIPELINE_QUEUE_AT` = when the next one may begin: `assembly` (default, the running video is assembling), `graphics`, or `start` (as soon as a video renders — most of a video's time is waiting on Claude, YouTube and APIs). What keeps the computer safe: before each start the queue checks room (`FRONTIER_PIPELINE_MIN_LEVEL` 35 % free memory, `FRONTIER_PIPELINE_MIN_DISK_GB` 20 GB), never starts one on a folder another run works on, nor beside a render started outside the app; Chromium launches pass one machine-wide browser gate (free memory, swap, number of browsers); one whole-film ffmpeg pass runs at a time (heavy lock); Claude calls share `FRONTIER_CLAUDE_SLOTS`. YouTube's download limits are per video process, so 2 early videos download up to twice as much at once — keep 1 slot on small machines, 2 on a 16 GB Mac (a machine-wide YouTube limit is the next step before more). |
| `FRONTIER_FAST_FRAME_PIPE` — **off** | graphics frames streamed straight into ffmpeg instead of image files |
| `FRONTIER_FAST_CINEMA_SHADOW` — **off** | the framed look's shadow computed once per shot |
| `FRONTIER_FAST_JUDGE_SCHEMA` / `_JUDGE_WIDE` / `_WATCH_OVERFLOW` — **off** | stricter / wider footage judging, paid overflow lane for watching |
| `FRONTIER_FAST_NVENC` — **off** | NVIDIA encoder for the final render on a GPU farm pod |
| `FRONTIER_FAST_GEMINI_FREE` | a free-tier Gemini key (learned from its own 429) judges 2 footage sheets at once (`FOOTJUDGE_GEMINI_FREE_PAR`), the next eyes the rest; its first quota 429 rests it 10 min (`FOOTJUDGE_GEMINI_429_S`); a 503 is asked once more after 5 s (`FOOTJUDGE_GEMINI_503_S`); a sheet handed on comes back to Gemini when the others fail |
| `FRONTIER_FAST_WATCH_FREE_PAR` — **off** | a free-tier Gemini key watches 4 videos at once (`YT_GEMINI_FREE_PAR`), the next watcher takes the rest (paid lanes) |
| `FRONTIER_SAMEPIC_GEMM` | stage 4's same-picture check matches ORB features as one exact matrix product (`auto` = on with Apple's Accelerate, self-checked against OpenCV; `0` = OpenCV's matcher) |
| `FRONTIER_SENTCLOCK_FAST` | the sentence clock is looked up once per caption, not once per question |
| `XEDIT_CEILING` / `_CEILING_MINUTES` | XEDIT's time budget is a real ceiling: past it no new director round, top-up or Claude cover round starts (each minute still gets its spare or a code-made composition; the cold open keeps its design), past 60 % no AI cut-out completion or extra archive query |
| `XEDIT_CLOCK_CRITICAL` | with `XEDIT_CLOCK=footage`: stage 2's pass is off the clock while the footage is still cut |
| `XEDIT_CLOCK_RUN` | a clock left by another run never hurries this one |
| `XEDIT_IDLE_RENDER` | an XEDIT render with nothing new to draw does not wait for the machine |
| `XEDIT_DIRECTOR_PAR_FREE` | once the footage step is over, XEDIT's director asks all its parts (up to 6) in one wave instead of 3 at a time on Claude Code |
| `FRONTIER_FAST_WIKI_UA` | Wikimedia Commons photos are downloaded with a User-Agent that names the tool (the browser-looking one gets HTTP 429 after the first file) |
| `FRONTIER_FAST_BING_SANITY` | a Bing Images page whose results share no word with the query (Bing's answer to a suspected robot) is no answer; after 3 such pages in a row Bing rests 30 min (`FRONTIER_BING_JUNK_STREAK`, `FRONTIER_BING_JUNK_REST_S`) |

Fine-tuning values (thresholds, pool sizes, cache sizes) have sensible defaults; the most useful ones:

| value | default | meaning |
|---|---|---|
| `FRONTIER_WATCHDOG_MIN_DISK_GB` | 12 | free disk below which a render pauses (resumes at `FRONTIER_WATCHDOG_RESUME_DISK_GB`, 14) |
| `FRONTIER_CLAUDE_SLOTS_CLI` | 6 | Claude Code requests at once on this computer (HTTP providers: 16) |
| `FRONTIER_CLIP_CACHE_GB` | 3 | disk the cross-video clip cache may use |
| `FRONTIER_POOL_SEGMENTS` / `_BROWSERS` / `_CUTS` / `_ENCODE` | from your CPU count | worker counts |
| `FRONTIER_STALL_TAIL_S` | 120 | seconds at the end of the film the final check decodes |
| `FRONTIER_BREAKER_QUOTA_S` | 3600 | how long a spent daily quota keeps its service out when it gives no "come back in" (shared in `~/.frontier/breakers.json`, `FRONTIER_BREAKERS_FILE`) |
| `FRONTIER_STRAGGLER_S` / `FRONTIER_IA_COPY_S` | 90 / 150 | seconds the last videos of a round / one Archive film's copy are waited on |
| `FRONTIER_PROGRESS_EVERY_S` | 15 | how often a long step logs "YouTube: watched 86/145" for the In Progress page |
| `FRONTIER_PROXY_HOLD_S` / `_SESSIONS` / `_WORKERS` / `_SOCKET_S` | 21600 / 16 / 6 / 20 | the YouTube proxy fallback: hours on the proxy after a refusal, exit addresses, downloads at once, seconds before a quiet exit is given up |

---

## If something looks wrong

- **The render sits still and the log says it is paused**: the watchdog found too little free disk or memory.
  Free some disk space (or close other heavy apps) and it resumes by itself.
- **A feature misbehaves**: set its `FRONTIER_FAST_<NAME>=0` in `.env`, render again, and tell us which switch it was.
- **You edit finished videos in the timeline editor a lot**: set `FRONTIER_KEEP_SEGMENTS=1` so edits do not have to
  re-render every segment.
