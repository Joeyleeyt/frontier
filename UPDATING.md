# Updating Frontier

Your own work is never lost in an update: your styles, `.env` keys, kits, voices, brands, learned styles and videos
are never touched, a checkpoint is taken first (so the update can be undone), and a Frontier file you edited stays
yours. What changed in each version is in **CHANGELOG.md** in your Frontier folder.

## Already in the Frontier app

**Settings → Updates → Update now** (or the menu item **Update Frontier to …** — in the Frontier menu on a Mac, in Help on
Windows). Only the changed files download.
If a video is rendering, the update waits until it has finished. When it is done, the app says what happened to your
files (below).

## On Frontier 5 (or older), without the app yet

1. Download the app: **https://frontier-dl.frontier-hq.workers.dev/app** — Mac with macOS 13 Ventura or newer (Apple
   silicon or Intel), or Windows 10/11 (beta). Install it like any app. **Do not** install it into your Frontier folder
   and do not delete your old folder.
2. Open it and choose **Use a Frontier folder I already have** (a small link under the licence key box), then pick
   your Frontier folder.
3. The app sees it is Frontier 5.x and offers **Update this folder to 6.x**. Paste your licence key (Whop →
   Memberships → Frontier) and press **Update now**. *(Frontier app 6.0.0 or 6.0.1: finish the setup first, then
   Settings → Updates → Update now.)*
4. The setup then installs Frontier's tools (Python, packages, Chromium — a few minutes) and connects Claude.

If the app still shows the old Frontier 5 page afterwards, the folder was not updated yet: Settings → Updates →
**Update now**.

## What happens to your files

| Your file | What the update does |
|---|---|
| a Frontier file you never changed | replaced with the new version |
| a file you made yourself (your own styles, assets, notes) | never touched |
| a Frontier file you changed, and **this update did not change it** | stays exactly as it is — nothing to do |
| a Frontier file you changed, and **this update changed it too** | yours stays; the new version is saved right beside it as `<file>.new` |
| a Frontier file this version no longer has | removed only when you never changed it |

The last-but-one row is the only one that needs you: when the update finishes, press **Merge them with Claude Code**.
The app copies the request and opens Claude Code in your Frontier folder — paste it there. Claude puts the update's
fixes into your file, keeps what you changed on purpose, and deletes the `.new` file. Until then Frontier runs your old version of those files — if
`app.py` or a `studio/` file is among them, the new Studio may not load yet.

`requirements.txt` with your own additions works the same way: your file stays and the update's is saved as
`requirements.txt.new`. The app installs the packages of **both** right away, so the new version runs; let Claude merge
the two files when it suits you.

## Something looks wrong after an update

- **The old page / old UI is still there** → the folder is still Frontier 5.x: Settings → Updates → Update now. Or an
  update kept your old `app.py` / `studio/` files: merge them (above).
- **"Frontier is running, but its Studio page did not load"** → press **Ask Claude Code to fix it** (the request is
  copied; paste it into Claude Code in your Frontier folder). The reason from the engine log is on that page.
- **A tools step fails** (Python, packages, Chromium) → **Try again**, or **Repair from scratch**. Behind a VPN, a
  company proxy or an antivirus that scans web traffic: pause it for a minute. Chromium also downloads through the
  app's own connection (your system's proxy settings and certificates) when Playwright's own download fails.
- **Undo the whole update** → Settings → Frontier engine → **Undo history** → the checkpoint "Before updating
  Frontier …" → Restore (Engine → Undo history opens it).

## Never

- Never delete your Frontier folder to "reinstall": your keys, styles and videos are in it. Use Engine → **Repair the
  Python environment** instead.
- Never install the app *into* your Frontier folder. (From app 6.1 the Windows installer has no folder choice any
  more, and its uninstaller removes only the app's own files — but keep the app and your Frontier folder apart.)
- To remove Frontier, use **Help → Uninstall Frontier…** in the app: it shows exactly what goes to the Trash (only the
  app's own tools) and what stays (your Frontier folder and your videos).

## Without the app: the ZIP and Claude Code

Already using Frontier 5 or older and want to stay without the app? Keep your old folder where it is.

1. Unzip the new Frontier (anywhere, just not over your old folder).
2. Open Claude Code the way you always do for Frontier (in your old Frontier folder).
3. Drag the new, unzipped Frontier folder into the Claude Code window, paste the prompt below and send it.

Claude moves everything that is yours into the new version: your keys, your own channels, your music, avatars and
other assets, and any changes you made. Your old folder is not touched, so it stays as your backup.

```
I just dragged in the new Frontier folder I downloaded. My old Frontier (the one I've been using) is the folder this session is open in. If this session is not open in my old Frontier folder, ask me where it is.

Update me to the new version without losing anything of mine:

1. The NEW folder becomes my Frontier. Keep all its new code, styles and features.
2. Bring over everything that is mine from the old folder into the new one:
   - my .env with all my keys (and my output folder setting, if I set one)
   - my own channels in styles/ (every style that is not one of Frontier's built-in ones)
   - any built-in style I edited: show me what I changed and apply my changes on top of the new version of that style
   - my music (assets/music/), sound effects (assets/sfx/), avatars, characters, fonts, logos and any other files I added to assets/
   - my finished videos: do not copy them. If they are inside the old folder (output/), set FRONTIER_OUTPUT in the new .env to that old output folder, so my video library still shows them
   - anything else I added or changed. Compare the two folders file by file. For code files that differ, work out whether the difference is my own customization or just the older Frontier. Keep only what is mine, and ask me when you are not sure.
3. Do not delete or change anything in my old folder. It is my backup.
4. When you are done, list what you brought over and what you left out, start the app from the new folder (python app.py) and check that it runs and that my channels and settings are there.
5. Tell me to open Claude Code in the new folder from now on.
```
