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
exec setpriv --reuid=frontier --regid=frontier --init-groups \
    env HOME="$HOME" USER=frontier LOGNAME=frontier PATH="/usr/local/bin:/usr/bin:/bin" \
    python -u fly/serve.py
