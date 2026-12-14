# Frontier on Fly.io

Frontier runs online at **https://frontier-studio.fly.dev**, in the company's Fly organization. It is the same app
as on your computer: same channels, Options, library and timeline editor. Only the place it runs is different.

## Opening it

Open the address and type the Frontier password on the sign-in page. It keeps you signed in on that browser for 14
days. **Sign out** is in the top-right corner (bottom-left on a phone); clearing the browser's cookies signs out too.
Changing the password signs every browser out. Ten wrong passwords in a row lock that connection out for 15 minutes.
If the machine was asleep, the first page takes about a minute to appear.

## The one-time setup (run in PowerShell, in this folder)

1. **The password.** Until it is set, the page shows "Frontier is locked". Pick a long one:

   ```bash
   fly secrets set FRONTIER_PASSWORD=<a long password> -a frontier-studio
   ```

2. **Claude.** The boss signs Claude Code in with their own Claude plan. On the boss's computer, where Claude Code
   is installed, run `claude setup-token`. Copy the token it prints (it lasts a year), then:

   ```bash
   fly secrets set CLAUDE_CODE_OAUTH_TOKEN=<the token> -a frontier-studio
   ```

   Never paste the token in a chat or a file. That Claude account is used by the boss only.

3. **The other keys** (voice, footage, pictures): in Frontier → **Models & Keys**, same as on the computer. They are
   saved on the Fly disk.

## Day to day

- **It switches itself off.** When nobody has used the page for 10 minutes (30 until 2026-11-30) and nothing is rendering, the machine
  stops, so you don't pay for it. The next visit starts it again. A video that is rendering keeps it on, even with the
  tab closed.
- **Downloading videos:** from the library, as on the computer.
- **Disk:** 100 GB. A 30-minute video needs about 18 GB while it is being made. Delete finished videos you have
  downloaded. To grow it: `fly volumes extend <id> -s 150 -a frontier-studio` (`fly volumes list` shows the id).
- **What it prints:** `fly logs -a frontier-studio`.
- **A new version** (after a Frontier update or a change here): `fly deploy` from this folder. Keys, videos and
  settings stay; channel styles come from this folder.

## Finished videos in Cloudflare R2

Every finished video, with its description and thumbnails, is also uploaded to the R2 bucket `frontier-videos`
(`FRONTIER_ARCHIVE = "1"` in `fly.toml`, `archive.py`), under `videos/<channel>/<video title>/`. A video edited in the
timeline editor and rendered again goes up again. Once it is in R2 you can delete it from the library to free the
Fly disk; R2 keeps it (about $0.015 per GB a month, downloads free).

Once a video is safely in R2, its working folder is slimmed by itself (`FRONTIER_ARCHIVE_CLEAN = "1"`): the whole
YouTube videos the clips were cut from, rejected clips, the footage judge's frames and the layout renders go — about
7 GB of a 30-minute video's 10. The cut clips, plan and shot logs stay, so ✂ Edit timeline still works (a new shot
from YouTube downloads again). Older videos: `python3 cleanup_output.py` shows what a light clean frees, `--apply`
does it.

Three days after a video's last change (`FRONTIER_ARCHIVE_KEEP_DAYS = "3"`), the server deletes its own copy — the
library folder and the working folder — once every file is safely in R2. It runs after every finished video, never
touches a video that is rendering, queued or being re-rendered from the timeline editor, and R2 keeps the video.
`python3 archive.py prune` shows what it would delete now, `--apply` does it.

The bucket's four settings are in Frontier's `.env` on the Fly disk (`/data/Frontier/.env`, copied there from this
folder's `.env` on 2026-11-03). They can be Fly secrets instead, set once in PowerShell (the values come from
Cloudflare → R2 → Manage API tokens; the endpoint is the S3 API address, not the public r2.dev link, and never goes in
a chat):

```powershell
fly secrets set FARM_BUCKET_ENDPOINT=https://<account id>.r2.cloudflarestorage.com FARM_BUCKET=frontier-videos FARM_BUCKET_KEY_ID=<access key id> FARM_BUCKET_SECRET=<secret access key> -a frontier-studio
```

On the machine (`fly ssh console -a frontier-studio`, then `cd /data/Frontier`):

- `python3 archive.py check` — the bucket answers (writes, reads and deletes one small file).
- `python3 archive.py list` — what R2 holds, per video.
- `python3 archive.py upload --all` — videos made before the archive was on, or one whose upload failed.
- `python3 archive.py link <slug>` — seven-day download links for one video.

Don't fill in the R2 fields in Models & Keys on the server: the secrets are the bucket.

## What it costs

- Machine (16 dedicated cores, 32 GB, `performance-16x` since 2026-11-03): billed only while it runs, about $0.73 an
  hour. A 30-minute video took 2 h 50 on the old 8-core machine (~$1.05); on 16 cores we expect about 1 h 45–2 h
  (~$1.30–1.40). Back to 8 cores: `fly scale vm performance-8x --vm-memory 16384 -a frontier-studio` (and the
  `[[vm]]` block in `fly.toml`).
- To stop paying the moment the last video is done (instead of after 10 idle minutes), with nothing rendering:
  `fly machine stop 84ee49db2e6e98 -a frontier-studio`. The next visit starts it again.
- "Could not start machine due to lack of capacity" (2026-11-26): Fly's server under the disk had no memory free.
  Fix: `fly volumes fork <vol> -a frontier-studio --vm-cpu-kind performance --vm-cpus 16 --vm-memory 32768
  --require-unique-zone`, then `fly machine clone <old machine> --attach-volume <new vol>:/data`, destroy the old
  machine, and destroy the old volume once the new one stops "hydrating". Machine 84ee49db2e6e98 /
  vol_v3g62o9nq8q7k0w4 since then.
- Disk: about $15 a month.
- Voice, footage and pictures: the same as on the computer.
- Claude: on the boss's Claude plan (its 5-hour and weekly limits).

## YouTube

YouTube refuses servers in datacentres ("Sign in to confirm you're not a bot"), so on Fly every YouTube download
goes through a list of proxies, the same setup as the Discovery worker: Webshare's export (`ip:port:user:pass`, one
per line) as the `YTDLP_PROXIES` secret. In PowerShell, with the list saved as a text file:

```powershell
fly secrets set "YTDLP_PROXIES=$((Get-Content '<the list>.txt' | Where-Object { $_.Trim() }) -join ',')" -a frontier-studio
```

Each video keeps one proxy. When YouTube refuses one, it is set aside for 30 minutes and its videos move to the next.
Downloads run as many at once as the list has proxies. To change the list, run the same command again. To stop using it:
`fly secrets unset YTDLP_PROXIES -a frontier-studio`. Never put the cookies of the Google account your channel
lives on onto the server.

## How it is built (for whoever changes it)

- `Dockerfile.fly`: the machine (fonts, ffmpeg 8.1, Deno, Chromium, the subtitle model, Claude Code).
- `fly/entrypoint.sh`: copies the code onto the disk at `/data/Frontier` and starts Frontier as its own user.
- `fly/serve.py`: runs `app.py` unchanged, plus the sign-in page and Sign out button, listening on the internet, and
  the idle switch-off.
- `fly.toml`: the app, the region (Amsterdam), the disk and the machine size.
- `.dockerignore`: keeps `.env` and `output/` out of every build.
