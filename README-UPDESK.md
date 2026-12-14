# Upload desk — a person uploads your videos, never a bot

Google closes whole accounts — every channel on them — when it decides uploads are automated. So Frontier never
uploads by itself. Instead it puts every finished video on an **upload desk**: a simple page for the person who uploads
your videos (a virtual assistant, a friend, you). They open one link, download the video, upload it by hand in YouTube
Studio, paste the link back and tick it off. The files delete themselves a day later.

## What your uploader sees

One card per video, newest deadline first, with everything prepared:

1. **Download the video** (and preview it right there), the channel it goes on and a button to open YouTube Studio.
2. **Title** — a Copy button. With an A/B set ("Titles & thumbnails (A/B)" in Workflows) the other titles too.
3. **Description** with chapters — a Copy button.
4. **Thumbnails** — download each. Two or three? The card says how to add them in Studio's **Test & compare**.
5. **The rest of the details** — not made for kids, the AI label (altered content: yes/no), the video's language, tags.
6. **Monetization** (only if YouTube shows it): On, ad suitability "None of the above".
7. **Visibility** — "Schedule → Fri 16 Oct, 17:00 (Prague time) — that is 22:00 your time", or "Publish now" once the
   planned time has passed, or Private / Unlisted.
8. **Pinned comment** (when the video has one) and **your notes** for this video.

Then: paste the link from YouTube Studio (optional) → **Mark as uploaded**. The video moves to "Uploaded", you see the
tick and the link in Frontier, and the files are deleted from the desk a day later (6 hours to a week — your choice).
"Not uploaded after all" puts it back while the files are still there.

## Set it up (two minutes, free)

Upload desk (in the menu, under Library):

1. **A Cloudflare account with R2 switched on.** The desk lives in *your* Cloudflare account, so your videos never
   pass through anyone else's server. R2 storage is free up to 10 GB and downloads are free (a day's videos are well
   under that); Cloudflare asks for a card once when you switch R2 on.
2. **Create the key** — the button opens Cloudflare with the three permissions the desk needs already filled in
   (Workers Scripts: Edit, Workers R2 Storage: Edit, Account Settings: Read). Press *Continue to summary* → *Create
   Token* and copy it.
3. **Paste it** → Connect. Frontier makes one storage bucket and one small page, both called `frontier-upload-desk`,
   and touches nothing else. The key stays on this computer.

You get **your uploader's link**. Send it to them — it works on any computer. Anyone with the link can see and download
what is on the desk; **make a new link** and the old one stops working at once.

A second computer of yours (the same Cloudflare account) joins the same desk when you connect it — the link stays,
and a new link made on one computer is the link on all of them.

## Hire an uploader

- **Copy the ready job post** (on the Upload desk page), add what you pay, post it on OnlineJobs.ph, Upwork or Fiverr.
  A video takes them about ten minutes.
- **Give them access without your password:** YouTube Studio → Settings → Permissions → Invite → their Gmail →
  **Editor**. Once per channel. They upload from their own browser, as themselves — exactly what YouTube expects.
- **Send them the link.** The desk explains every step; your notes (Settings) show at the top of their page.

## Send videos to the desk

- **Every day, by itself:** in **Workflows**, put **Send to the upload desk** after **Make the video** — or start from
  the template *Every morning: a new video, ready for your uploader*. The block waits for the render (cloud renders
  too), then sends it; the run shows "On the upload desk…" and, later, "Uploaded by your uploader: <link>".
  Settings: the channel (empty = the workflow's own), publish (schedule at a time / public at once / unlisted /
  private), the AI label, the A/B test, notes.
- **Translate a channel:** Launch → *Send each video to my upload desk*.
- **Any finished video:** All Projects → a video → **Send to the upload desk** (or ⌘K → "Send a video to the upload
  desk").

Big videos go up in 64 MB parts in the background; if the connection drops or the Mac sleeps, it goes on from where it
stopped. Upload desk shows what is on its way, what waits for your uploader and what is uploaded.

## Good to know

- *"R2 is not switched on"* — Cloudflare → R2 Object Storage → switch it on, then Connect again.
- *"Not answering yet"* — a brand-new desk takes a minute or two to come online.
- *"You already have a desk … did not hand over its keys"* — press Connect again in a minute. Only if it keeps
  failing: **Make a new desk** (your uploader gets a new link; your other computers connect again).
- *"the hourly clean-up could not be scheduled"* — your Cloudflare account has no free cron trigger left (the Free
  plan has five). The desk works all the same; Frontier cleans it up every hour while it is open.
- **Disconnect** forgets the desk on this computer only; the desk and its videos stay in your Cloudflare (Workers &
  Pages → frontier-upload-desk). Connect again with a key to come back.
- When Frontier updates the desk's page, it puts the new one online by itself at the next start — the link stays.

For developers: CLAUDE.md → "Upload desk" (updesk.py, updesk_api.py, updesk/worker.js; tests/test_updesk.py).
