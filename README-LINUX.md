# Frontier on a Linux server — videos around the clock

Your computer does not have to stay on for Frontier to work. Rent a server, install Frontier on it once, and it makes
videos day and night — you open its page from your own computer, phone or iPad, queue titles, and download the
finished videos. It is the same Frontier: the same styles, keys, queue, workflows and Upload desk. Only the place
it runs is different.

You need about **an hour** the first time (most of it waiting for the provider and the installer), a **Frontier
licence**, and **Claude**: a Claude Pro or Max plan (you will make a token on your own computer), or an API key.
No Linux knowledge needed — you copy and paste a handful of commands, each one is below.

> The server has no screen and no Frontier app: Frontier runs there as a service and you use its page in your
> browser. The page has no password, so it is never put on the internet — you reach it through an SSH tunnel
> (step 8). It takes one command.

---

## 1. Pick a server

What one video at a time needs: **8 processor cores, 16 GB of memory (24 is better), 150 GB of disk, Ubuntu 24.04**
on an ordinary Intel/AMD (x86-64) processor. More memory and cores let you make two or three videos at once.

| You want | Server | What you get | About (Oct 2026, without VAT) |
|---|---|---|---|
| **1 video at a time — best value** | [OVHcloud VPS-4](https://www.ovhcloud.com/en/vps/) | 8 cores, 24 GB, 200 GB NVMe, unlimited traffic | ~€20 a month paid for 12 months, ~€23.50 month to month |
| 1 video at a time — cheapest | [Contabo Cloud VPS 8](https://contabo.com/en/vps/) | 8 cores, 24 GB, 300 GB SSD | ~€11–14 a month; slower cores (about half), fine for a video a day |
| **2–3 videos at once** | [Hetzner dedicated EX44](https://www.hetzner.com/dedicated-rootserver/ex44/) | 14 cores (Intel i5-13500), 64 GB, 2 × 512 GB NVMe | ~€59 a month, billed by the hour, no minimum term |
| No Linux at all | [Scaleway Mac mini M4](https://www.scaleway.com/en/pricing/apple-silicon/) | a whole Mac in Paris, 32 GB, 1 TB | ~€199 a month (24-hour minimum) — run the normal Mac app there |

Prices change often (several providers raised theirs in 2026), so treat them as "about" and check the link when you
order. **Not recommended:** Hetzner *Cloud* (2–2.7× dearer since June 2026 and often "currently unavailable") and
Oracle's free tier (far too small, and idle servers are taken back).

How fast? Most of a video's time is waiting — for Claude, the voice, the footage — and that is the same on any
machine. Estimated from benchmarks: a good plan makes roughly 75–90 % as many videos a day as Robin's Mac mini M4 Pro
(Hetzner EX44 at the top, OVH VPS-4 a little lower), a Contabo VPS about half. `sudo frontier doctor` (step 7)
measures *your* server and tells you.

## 2. Make an SSH key (before you order)

An SSH key is how your computer proves it is you, instead of a password. You make it once and paste its public half
into the order form.

**Mac** — open *Terminal* (Applications → Utilities) and run:

```bash
ssh-keygen -t ed25519
```

Press Enter at every question. Then show the public half and copy the whole line it prints (`ssh-ed25519 AAAA…`):

```bash
cat ~/.ssh/id_ed25519.pub
```

**Windows 10/11** — open *PowerShell* and run the same `ssh-keygen -t ed25519`, Enter at every question, then:

```powershell
type $env:USERPROFILE\.ssh\id_ed25519.pub
```

## 3. Order it

- **Operating system: Ubuntu 24.04** (not 26.04, not 22.04 — the installer is made for 24.04).
- **SSH key:** paste the line from step 2 where the form asks for one.
- **Location:** Europe or the US (Claude must be available in the server's country).
- **Billing:** month by month for the first month. Switch to a longer term once `sudo frontier doctor` is happy.
- **Use your real name and address, the same as on your card, and no VPN.** OVH, Hetzner and Netcup check new
  customers: you may be asked for a photo of your ID or to pay in advance, and an order can take 0–3 days. That is
  normal, not a problem with Frontier.

The provider then emails you the server's **IP address** (four numbers like `51.68.12.34`) and the user to log in
as — usually `root`, `ubuntu` on OVH.

## 4. Log in to the server

On your computer (Terminal on a Mac, PowerShell on Windows), with your server's address:

```bash
ssh root@51.68.12.34
```

The first time it asks whether to trust the server: type `yes`. You are now on the server; every command until
step 8 runs there. (OVH: `ssh ubuntu@51.68.12.34`.)

## 5. Put Frontier on the server

**The fast way: download it on the server with your licence key** (the server's internet is faster than yours).
Paste these lines, then your licence key when it asks (it stays hidden):

```bash
sudo apt-get update -q && sudo apt-get install -y -q unzip curl python3
read -rsp "Licence key: " KEY; echo
R=$(curl -sS -X POST https://frontier-dl.frontier-hq.workers.dev/check -H 'content-type: application/json' -d "{\"key\":\"$KEY\"}")
U=$(echo "$R" | python3 -c 'import json,sys; print(json.load(sys.stdin).get("url",""))')
if [ -n "$U" ]; then curl -fL -o Frontier.zip "https://frontier-dl.frontier-hq.workers.dev$U" && unzip -q Frontier.zip; else echo "$R"; fi
```

(A wrong key prints the reason instead, for example that the licence is not active. The download link works for
30 minutes; run the lines again for a new one.)

**Or copy the ZIP you already downloaded** — on *your computer*, in a new Terminal/PowerShell window:

```bash
scp ~/Downloads/Frontier-6.0.1-FULL.zip root@51.68.12.34:
```

(Windows: `scp $env:USERPROFILE\Downloads\Frontier-6.0.1-FULL.zip root@51.68.12.34:`), then back on the server:
`sudo apt-get install -y unzip && unzip -q Frontier-*.zip`.

## 6. Install

```bash
sudo bash Frontier/linux/install.sh
```

It takes 5–15 minutes and says what it does. In short: Python, fonts (with colour emoji and Chinese/Japanese/Korean),
ffmpeg 8.1, Chromium for the graphics, Deno for YouTube, Claude Code; a user of its own called `frontier`, with
Frontier in `/home/frontier/Frontier`; Frontier as a service that starts with the server and restarts itself after a
crash; a nightly clean-up and a disk alarm; and a firewall that only lets SSH in. Keep the unzipped `Frontier`
folder: running the same command again is safe and repairs whatever did not finish.

## 7. Connect Claude, then check the server

Frontier writes, directs and checks with Claude. The steadiest way on a server is a **one-year token from your Claude
subscription** (Pro, Max, Team or Enterprise):

1. On **your own computer**, where Claude Code is installed, run `claude setup-token`. Your browser opens; approve.
   The terminal prints a long token that starts with `sk-ant-`. Copy all of it.
2. On the **server**:

   ```bash
   sudo frontier claude-token
   ```

   Paste the token (it stays hidden) and press Enter. Frontier tests it with one tiny request and restarts.

The token lasts a year. Frontier shows its end date under Claude Code in **Models & Keys** and warns 30 days before;
then make a new one the same way. Your plan's limits (the 5-hour window and the weekly one) are shared by all your
devices — the server uses the same subscription as your computer.

*Other ways:* `sudo frontier claude-login` signs Claude Code in on the server (it shows a link you open on your
computer, then you paste a code back), or skip Claude Code and add an Anthropic or OpenLux key — or your own
provider — in **Models & Keys**.

Then check everything:

```bash
sudo frontier doctor
```

It measures the processor against Robin's Mac mini, memory, disk, whether YouTube talks to your server, whether
Chromium draws Frontier's graphics, and whether Claude answers — and ends with a verdict such as *Ready: 1 video at a
time*. Do this **within your provider's money-back window**: a server that fails here is the one to cancel.
A line with `!!` is worth a look, `XX` must be fixed first. Want to see a real video come out?
`sudo frontier test-render` makes a 10-second one (no paid service used).

## 8. Open Frontier on your computer

```bash
sudo frontier tunnel
```

prints one command for **your own computer**, like:

```bash
ssh -N -L 7860:127.0.0.1:7860 root@51.68.12.34
```

Run it in a new Terminal/PowerShell window on your computer and leave that window open (it looks like nothing
happens — that is right). Now open **http://127.0.0.1:7860** in your browser: that is Frontier on your server. Close
the window and the page goes away; the server keeps working.

- **Frontier also runs on your computer?** Use another number on the left: `ssh -N -L 7861:127.0.0.1:7860 root@…`
  and open http://127.0.0.1:7861.
- **iPad or iPhone:** an SSH app with port forwarding (Termius, Blink Shell): forward local port 7860 to
  `127.0.0.1:7860` on the server, then open http://127.0.0.1:7860 in Safari.

Then set Frontier up exactly as on a Mac: **Models & Keys** for your keys (voice, pictures, Wagami…), your styles,
your queue. Finished videos download from the page as usual.

## YouTube on a server

YouTube often refuses servers in data centres: *"Sign in to confirm you're not a bot"*. `sudo frontier doctor` tells
you whether yours is refused. What helps, best first:

1. **A Wagami key** (Models & Keys): Wagami fetches the footage for you, so YouTube never sees your server.
2. **A residential proxy** for the moments YouTube blocks: Models & Keys → Under the hood → YouTube proxy → *Only
   when YouTube blocks this computer* → Test the proxy.
3. A new IP address or another location from your provider sometimes helps.

Never put the cookies of the Google account your channel lives on onto a server.

## Day to day

| Command (on the server) | What it does |
|---|---|
| `sudo frontier status` | Running? The queue, free disk, Claude and until when |
| `sudo frontier logs` | Frontier's live log (Ctrl+C leaves it) |
| `sudo frontier restart` | Start Frontier again — it refuses while a video renders or waits (the queue is not kept), `--force` overrides |
| `sudo frontier doctor` | The full check again (`--quick` for the fast part) |
| `sudo frontier tunnel` | The command that opens the page on your computer |
| `sudo frontier cleanup` | What the nightly clean-up would delete now (`--apply` deletes it) |
| `sudo frontier lanes 2` | Two videos at once (28 GB of memory or more); `lanes 1` goes back |
| `sudo frontier shell` | A shell as the `frontier` user in the Frontier folder — run `claude` there and ask Claude Code anything about Frontier, as on a Mac |
| `sudo frontier harden-ssh` | Turn off SSH password logins (only once your key works) |

**Disk.** A long video leaves 3–15 GB of working files. Every night at about 04:30 Frontier deletes them for videos
finished more than 3 days ago — footage, rendered graphics, sound stems. The finished video, its thumbnails and
description, the voice, the AI pictures and the presenter clips stay; the timeline editor can still open the video.
Every 10 minutes a disk alarm checks the space: below 30 GB free it cleans up at once and, if that is not enough,
tells you — in `sudo frontier status`, and on Telegram if you put `TELEGRAM_BOT_TOKEN` and `TELEGRAM_CHAT_ID` in
Frontier's `.env`. Settings in `.env`: `FRONTIER_CLEANUP_DAYS=3` (0 = never), `FRONTIER_DISK_WARN_GB=30`.

**Two videos at once.** `sudo frontier lanes 2` starts a second Frontier with its own page and queue on port 7897
(`sudo frontier tunnel` then prints both). Workflows and the Upload desk run in the first one only.

**Security.** Only SSH is open (firewall `ufw`), password guessing is blocked (`fail2ban`), security updates install
themselves. The page listens on 127.0.0.1 only. Your keys stay in `/home/frontier/Frontier/.env` and the Claude token
in `/home/frontier/.config/frontier/claude.env` — files only the `frontier` user can read.

## Updating Frontier

```bash
sudo frontier update Frontier-6.1-FULL.zip
```

Get the new ZIP the same way as in step 5 (the licence download gives you the latest one). The update keeps
everything that is yours: keys, your own styles, videos, the footage memory — and a Frontier file you changed yourself
is kept as it is, with the new version saved beside it as `<file>.new` (open `sudo frontier shell`, run `claude` and
say *merge the .new files from this update into my versions*). Every file it replaces is copied to
`/home/frontier/Frontier/.frontier/backup/` first. It waits for an empty queue and restarts Frontier at the end.

## When something is wrong

- `sudo frontier doctor` first: it names the problem in plain words.
- `sudo frontier logs` shows what Frontier is doing right now.
- `sudo frontier shell`, then `claude`: Claude Code on the server can read the logs and fix most technical problems,
  exactly as on your computer.
- Ask in Frontier's Discord with the output of `sudo frontier doctor --json`.

To remove Frontier: `sudo systemctl disable --now frontier frontier-worker frontier-cleanup.timer
frontier-diskwatch.timer`, then `sudo userdel -r frontier` deletes the user with everything in it, videos included.

---

<details>
<summary>For the technically minded</summary>

- Installer: `linux/install.sh` (Ubuntu 24.04 x86-64; `--force` tries other Debian/Ubuntu, ARM is untested). Log:
  `/var/log/frontier-install.log`. Options: `--lanes 1|2`, `--port N`, `--no-firewall`, `--harden-ssh`,
  `--skip-claude`.
- ffmpeg: the render farm's pinned static 8.1.3 build, sha256-checked (`farm/ffmpeg_static.py`), into
  `/opt/ffmpeg-static`; Ubuntu's 6.1 only if that fails. Deno 2.9.7 into `/usr/local/bin` (yt-dlp's YouTube
  challenge solver; Ubuntu's Node.js 18 is below yt-dlp's minimum of 22). Python venv `/home/frontier/.venv` with
  `requirements.txt`, Playwright pinned to the Mac's 1.58.0 and `yt-dlp[default]` (the EJS solver scripts).
- Services (systemd): `frontier` (app.py on 127.0.0.1:7860), `frontier-worker` (second lane on 7897,
  `WORKFLOWS_CLOCK=0`, `UPDESK_WORKER=0`), `frontier-cleanup.timer` (`linux/cleanup.py --apply`, nightly),
  `frontier-diskwatch.timer` (`linux/diskwatch.py`, every 10 min). `Restart=always`, `OOMScoreAdjust=300` so the
  kernel kills a render before sshd, `ProtectSystem=full`, `PrivateTmp`, `NoNewPrivileges`.
- Claude: Claude Code's native installer as the `frontier` user (`~/.local/bin/claude`, updates itself).
  `CLAUDE_CODE_OAUTH_TOKEN` in `~/.config/frontier/claude.env` (0600) is loaded by the services and the user's shell;
  `claude-token.json` beside it records the day it was saved (`linux/claudetoken.py`). An `ANTHROPIC_API_KEY` in
  `.env` still serves the API provider; Frontier's `claude -p` calls never see it.
- Root never runs code the `frontier` user can write: `/usr/local/bin/frontier` is a root-owned copy of
  `linux/frontier` and runs Frontier's Python only as `frontier`; Chromium's system libraries come from root's own
  Playwright in `/opt/frontier-tools`; the installer refuses to start from `/home/frontier/Frontier`, and
  `frontier update` runs the new version's installer from the ZIP (extracted to a root-only folder).
- Golden frames (Linux vs Mac pixels): `python linux/golden.py render DIR` on each machine, then
  `python linux/golden.py compare MAC LINUX OUT`.

</details>
