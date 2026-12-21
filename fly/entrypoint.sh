#!/usr/bin/env bash
# fly/entrypoint.sh — the first thing the Fly machine runs (as root), then Frontier as the frontier user.
#
# The image carries the code in /opt/frontier; Frontier itself runs from /data/Frontier on the volume, because it
# writes next to its own code (.env from Models & Keys, voice picks, the footage memory, output/). Every boot the
# code is copied over again — a new deploy is a new version — while what the app wrote stays.
set -euo pipefail

SRC=/opt/frontier
DIR=/data/Frontier
export HOME=/data/home

mkdir -p "$DIR" "$HOME" "$DIR/output"

# 1. the first boot: everything, so the starting state (voice picks, footage memory) is there
rsync -a --ignore-existing --chown=frontier:frontier "$SRC"/ "$DIR"/
# 2. every boot: the code from this deploy, never what the app writes
rsync -a --chown=frontier:frontier \
    --exclude /.env --exclude /output/ --exclude /uploads/ --exclude /.frontier/ \
    --exclude /voice_picks.json --exclude /youtube_used.json \
    "$SRC"/ "$DIR"/
chown frontier:frontier /data "$DIR" "$DIR/output"
chown -R frontier:frontier "$HOME"

echo "frontier: code $(du -sh "$SRC" | cut -f1), disk free $(df -h /data | awk 'NR == 2 {print $4}')"
cd "$DIR"

# Mystery Engine (mysteryweb/): the machine that has the engine on its volume runs its director beside the app, as a user
# of its own. It gets Claude's sign-in and nothing else: no other key is in its environment, and it cannot read the
# app's home (cookies), its .env or its other files' secrets.
chmod 700 "$HOME"
if [ -f "$DIR/.env" ]; then chmod 600 "$DIR/.env"; fi
if [ -f /data/mystery/CLAUDE.md ] && id mystery >/dev/null 2>&1; then
    S=/data/mystery_site
    mkdir -p "$S/in" "$S/drop" "$S/work/_home"
    chown frontier:frontier "$S" "$S/in" "$S/drop"; chown -R mystery:mystery "$S/work/_home"; chown mystery:mystery "$S/work"
    chmod 755 "$S" "$S/in" "$S/drop" "$S/work" /data/mystery; chmod 700 "$S/work/_home"
    ( while true; do
        env -i LANG=C.UTF-8 PATH=/usr/local/bin:/usr/bin:/bin HOME="$S/work/_home" DISABLE_AUTOUPDATER=1 \
            PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-}" CLAUDE_CODE_OAUTH_TOKEN="${CLAUDE_CODE_OAUTH_TOKEN:-}" \
            MYSTERY_MODEL="${MYSTERY_MODEL:-}" \
            setpriv --reuid=mystery --regid=mystery --init-groups python -u mysteryweb/runner.py || true
        sleep 20
      done ) &
fi
exec setpriv --reuid=frontier --regid=frontier --init-groups \
    env HOME="$HOME" USER=frontier LOGNAME=frontier PATH="/usr/local/bin:/usr/bin:/bin" \
    python -u fly/serve.py
