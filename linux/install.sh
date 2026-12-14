#!/usr/bin/env bash
# linux/install.sh — Frontier on your own Ubuntu 24.04 server, making videos around the clock.
#
#   sudo bash Frontier/linux/install.sh        run it from the unzipped Frontier folder (README-LINUX.md)
#
# Safe to run again from that folder: every step looks before it changes anything, so a second run repairs what the
# first one could not finish. Everything it prints also goes to /var/log/frontier-install.log.
#
# Root runs code only from copies root controls — the unzipped ZIP, /opt/frontier-tools — never from what the frontier
# user can write (/home/frontier): anything running as that user, Frontier and its Claude Code included, could
# otherwise leave code there for root to run. That is why it refuses to start from /home/frontier/Frontier itself,
# and why `frontier update` runs the new version's installer from the ZIP.
#
# What it does, in order:
#   1. checks the machine: Ubuntu 24.04 on x86-64, memory, free disk
#   2. system packages: Python 3, fonts (Noto, colour emoji, Chinese/Japanese/Korean), ffmpeg 8.1 (the pinned,
#      checksum-checked build the render farm uses, the same version the Mac renders with; Ubuntu's own ffmpeg
#      only if that fails), Deno (YouTube's JavaScript check), firewall tools
#   3. a user of its own, "frontier", with Frontier in /home/frontier/Frontier
#   4. Python packages (/home/frontier/.venv), Chromium for the motion graphics, the subtitle model
#   5. Claude Code, through Anthropic's own installer, as the frontier user
#   6. services: Frontier starts with the server and comes back by itself after a crash; a nightly clean-up of
#      finished videos' working files; a disk alarm every 10 minutes
#   7. firewall: only SSH comes in. Frontier's page listens on 127.0.0.1 only — you open it through an SSH tunnel
#      (`frontier tunnel` prints the command)
#
# Options:
#   --lanes 1|2       videos made at once (default 1; 2 wants 28 GB of memory or more)
#   --port N          the page's port on the server (default 7860; a second lane uses 7897)
#   --no-firewall     leave the firewall alone
#   --harden-ssh      also turn off SSH password logins (only when an SSH key is already set up)
#   --skip-claude     do not install Claude Code (you use an API key instead)
#   --force           go on although the system is not Ubuntu 24.04 / the machine is below the minimum
#   --update          (frontier update) the new files are already in place: everything but the copy
set -Eeuo pipefail
umask 022

FRONTIER_USER=frontier
FRONTIER_HOME=/home/$FRONTIER_USER
TARGET=$FRONTIER_HOME/Frontier
VENV=$FRONTIER_HOME/.venv
CONF_DIR=$FRONTIER_HOME/.config/frontier
PORT=7860
WORKER_PORT=7897
LANES=1
FIREWALL=1
HARDEN_SSH=0
CLAUDE=1
FORCE=0
UPDATE=0
TOOLS=/opt/frontier-tools          # root's own Playwright, for the system libraries Chromium needs
# yt-dlp solves YouTube's JavaScript check with Deno (2.3.0 or newer; Ubuntu's Node.js 18 is too old for it)
DENO_VERSION=2.9.7
# the Mac's Playwright: the same Chromium draws the same pixels on both machines (farm/Dockerfile pins it too)
PLAYWRIGHT_VERSION=1.58.0
LOG=/var/log/frontier-install.log
SRC=$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)
WARNINGS=()

say()  { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
ok()   { printf '    ok  %s\n' "$*"; }
warn() { printf '    !!  %s\n' "$*"; WARNINGS+=("$*"); }
die()  { printf '\n\033[1;31mSTOPPED: %s\033[0m\n' "$*" >&2; printf '(the whole log: %s)\n' "$LOG" >&2; exit 1; }
trap 'die "line $LINENO failed: $BASH_COMMAND"' ERR

while [ $# -gt 0 ]; do
    case "$1" in
        --lanes) LANES=${2:-}; shift ;;
        --port) PORT=${2:-}; shift ;;
        --no-firewall) FIREWALL=0 ;;
        --harden-ssh) HARDEN_SSH=1 ;;
        --skip-claude) CLAUDE=0 ;;
        --force) FORCE=1 ;;
        --update) UPDATE=1 ;;
        -h|--help) sed -n '2,35p' "$0"; exit 0 ;;
        *) die "unknown option $1 (see: bash linux/install.sh --help)" ;;
    esac
    shift
done
[[ "$LANES" =~ ^[12]$ ]] || die "--lanes takes 1 or 2"
[[ "$PORT" =~ ^[0-9]+$ ]] && [ "$PORT" -ge 1024 ] && [ "$PORT" -le 65535 ] || die "--port takes a number from 1024 to 65535"
[ "$PORT" != "$WORKER_PORT" ] || die "port $WORKER_PORT is the second lane's — pick another"

[ "$(id -u)" = 0 ] || { echo "Run it with sudo:  sudo bash $0"; exit 1; }
if [[ "$SRC/" == "$FRONTIER_HOME/"* ]] || [ "$(stat -c %U "$SRC" 2>/dev/null)" = "$FRONTIER_USER" ]; then
    echo "This copy of Frontier ($SRC) belongs to the $FRONTIER_USER user, and root never runs an installer from it."
    echo "Run it from the unzipped Frontier ZIP instead:  sudo bash Frontier/linux/install.sh"
    echo "or install a ZIP over this one:                sudo frontier update Frontier-x.y-FULL.zip"
    exit 1
fi
touch "$LOG" && chmod 600 "$LOG"
exec > >(tee -a "$LOG") 2>&1
echo "--- frontier install $(date -u '+%Y-%m-%d %H:%M:%S UTC') from $SRC ---"

# a command as the frontier user, with a clean environment (root's own variables never reach Frontier)
as_user() {
    runuser -u "$FRONTIER_USER" -- env -i HOME="$FRONTIER_HOME" USER="$FRONTIER_USER" LOGNAME="$FRONTIER_USER" \
        LANG=C.UTF-8 SHELL=/bin/bash PATH="$VENV/bin:$FRONTIER_HOME/.local/bin:/usr/local/bin:/usr/bin:/bin" "$@"
}
version_ge() { [ "$(printf '%s\n%s\n' "$2" "$1" | sort -V | sed -n 1p)" = "$2" ]; }    # $1 >= $2
# root's Python never leaves root-owned __pycache__ folders in what the frontier user owns
export PYTHONDONTWRITEBYTECODE=1

# ── 1. the machine ──────────────────────────────────────────────────────────────────────────────────────────
say "1/7 checking this server"
[ -f "$SRC/app.py" ] && [ -f "$SRC/make_video.py" ] && [ -f "$SRC/requirements.txt" ] \
    || die "run this from the unzipped Frontier folder: sudo bash Frontier/linux/install.sh"
. /etc/os-release
if [ "${ID:-}" = ubuntu ] && [ "${VERSION_ID:-}" = 24.04 ]; then
    ok "Ubuntu 24.04"
elif [ "$FORCE" = 1 ] && [[ " ${ID:-} ${ID_LIKE:-} " == *" debian "* || "${ID:-}" == ubuntu ]]; then
    warn "${PRETTY_NAME:-this system} is not Ubuntu 24.04 — going on because of --force (not tested)"
else
    die "${PRETTY_NAME:-this system} is not Ubuntu 24.04. Reinstall the server with Ubuntu 24.04 in your provider's panel (or add --force on another Debian/Ubuntu, untested)"
fi
ARCH=$(uname -m)
case "$ARCH" in
    x86_64) ok "x86-64 processor" ;;
    aarch64) warn "an ARM processor: not tested yet (ffmpeg comes from Ubuntu, 6.1 instead of 8.1)" ;;
    *) die "processor $ARCH is not supported (x86-64 or ARM64 only)" ;;
esac
mem_gb=$(awk '/^MemTotal:/ {printf "%d", $2 / 1048576 + 0.5}' /proc/meminfo)
if [ -r /sys/fs/cgroup/memory.max ] && [ "$(cat /sys/fs/cgroup/memory.max)" != max ]; then
    cg=$(( $(cat /sys/fs/cgroup/memory.max) / 1073741824 ))      # a container's own limit, not the host's
    [ "$cg" -lt "$mem_gb" ] && mem_gb=$cg
fi
cpus=$(nproc)
free_gb=$(df -Pk "$(dirname "$FRONTIER_HOME")" | awk 'NR == 2 {printf "%d", $4 / 1048576}')
if [ "$mem_gb" -lt 7 ] && [ "$FORCE" != 1 ]; then
    die "only ${mem_gb} GB of memory — one video needs 16 GB (8 GB works for short ones). Pick a bigger plan"
elif [ "$mem_gb" -lt 15 ]; then
    warn "${mem_gb} GB of memory: enough for short videos; 16 GB is the floor for long ones"
else
    ok "${mem_gb} GB of memory"
fi
[ "$cpus" -lt 4 ] && warn "$cpus processor cores — videos will be slow (8 is the floor for one video at a time)"
[ "$cpus" -ge 4 ] && ok "$cpus processor cores"
if [ "$free_gb" -lt 25 ] && [ "$FORCE" != 1 ]; then
    die "only ${free_gb} GB free on the disk — Frontier and one video need 25 GB, comfortable is 150 GB"
elif [ "$free_gb" -lt 80 ]; then
    warn "${free_gb} GB free on the disk: about 5 long videos' working files — the nightly clean-up keeps it in check"
else
    ok "${free_gb} GB free on the disk"
fi
if [ "$LANES" = 2 ] && [ "$mem_gb" -lt 28 ]; then
    warn "two lanes on ${mem_gb} GB of memory would run out of memory — installing one lane"
    LANES=1
fi
HAS_SYSTEMD=0
[ -d /run/systemd/system ] && HAS_SYSTEMD=1
[ "$HAS_SYSTEMD" = 1 ] && ok "systemd (services start by themselves)" \
    || warn "no systemd here (a container?) — the services are written but not started; start Frontier by hand"

# ── 2. system packages ─────────────────────────────────────────────────────────────────────────────────────
say "2/7 system packages (a few minutes the first time)"
export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=a
apt-get update -q >/dev/null
# fonts: Chromium draws every graphic and needs these to fall back on for anything Frontier does not bundle —
# accents and other alphabets (Noto), emoji (colour), Chinese/Japanese/Korean titles (CJK). Liberation/DejaVu are
# the fallbacks the render farm's pods have always had.
apt-get install -y -q --no-install-recommends \
    ca-certificates curl unzip xz-utils rsync jq zstd procps lsof sudo iproute2 \
    python3 python3-venv python3-pip \
    fontconfig fonts-noto-core fonts-noto-color-emoji fonts-noto-cjk fonts-liberation fonts-dejavu-core \
    ufw fail2ban unattended-upgrades >/dev/null
fc-cache -f >/dev/null 2>&1 || true
ok "packages, fonts ($(fc-list | wc -l) font files)"

PYV=$(python3 -c 'import sys; print("%d.%d" % sys.version_info[:2])')
version_ge "$PYV" 3.10 || die "Python $PYV is too old (3.10 or newer: Ubuntu 24.04 has 3.12)"
ok "Python $PYV"

# (each output is read whole first: `ffmpeg | grep -q` can end in SIGPIPE, which pipefail counts as a failure)
ffv() { ffmpeg -version 2>/dev/null | sed -n 1p; }
ffmpeg_good() {
    command -v ffmpeg >/dev/null 2>&1 || return 1
    local enc fil
    enc=$(ffmpeg -hide_banner -encoders 2>/dev/null) || return 1
    fil=$(ffmpeg -hide_banner -filters 2>/dev/null) || return 1
    [[ "$enc" == *" libx264 "* && "$fil" == *" subtitles "* && "$fil" == *" drawtext "* ]]
}
if ffmpeg_good && [[ "$(ffv)" =~ version\ n?(8|9|[1-9][0-9])\. ]]; then
    ok "$(ffv | cut -c1-60)"
else
    installed=0
    if [ "$ARCH" = x86_64 ]; then
        # the render farm's own installer: one pinned static 8.1 build, its sha256 checked before it is unpacked
        (cd "$SRC" && python3 -m farm.ffmpeg_static install) && installed=1 || warn "the static ffmpeg 8.1 did not install"
    fi
    hash -r
    if [ "$installed" != 1 ] || ! ffmpeg_good; then
        apt-get install -y -q --no-install-recommends ffmpeg >/dev/null
        hash -r
        warn "using Ubuntu's ffmpeg ($(ffv | cut -d' ' -f3)) instead of 8.1"
    fi
    ffmpeg_good || die "ffmpeg is missing libx264, the subtitles filter or drawtext"
    ok "$(ffv | cut -c1-60)"
fi

deno_ver() { deno --version 2>/dev/null | awk 'NR == 1 {print $2}'; }
if command -v deno >/dev/null 2>&1 && version_ge "$(deno_ver)" 2.3.0; then
    ok "Deno $(deno_ver)"
else
    case "$ARCH" in x86_64) t=x86_64-unknown-linux-gnu ;; *) t=aarch64-unknown-linux-gnu ;; esac
    tmp=$(mktemp -d)
    url="https://github.com/denoland/deno/releases/download/v$DENO_VERSION/deno-$t.zip"
    curl -fsSL --retry 3 -o "$tmp/deno-$t.zip" "$url"
    curl -fsSL --retry 3 -o "$tmp/deno-$t.zip.sha256sum" "$url.sha256sum"
    (cd "$tmp" && sha256sum -c --quiet "deno-$t.zip.sha256sum") || die "the Deno download does not match its checksum"
    unzip -o -q "$tmp/deno-$t.zip" -d /usr/local/bin
    chmod 755 /usr/local/bin/deno
    rm -rf "$tmp"
    ok "Deno $(deno_ver) (YouTube's JavaScript check)"
fi

# ── 3. the frontier user and the folder ────────────────────────────────────────────────────────────────────
say "3/7 the frontier user and $TARGET"
if ! id "$FRONTIER_USER" >/dev/null 2>&1; then
    useradd --create-home --home-dir "$FRONTIER_HOME" --shell /bin/bash --comment "Frontier" "$FRONTIER_USER"
    ok "made the user $FRONTIER_USER (no password: you reach it with  sudo frontier shell)"
else
    ok "user $FRONTIER_USER is there"
fi
chmod 750 "$FRONTIER_HOME"
fingerprint() { cat "$1/.frontier/version" 2>/dev/null || sha256sum "$1/make_video.py" | cut -c1-16; }
if [ "$UPDATE" = 1 ]; then
    [ -f "$TARGET/app.py" ] || die "--update: there is no Frontier in $TARGET to update"
    ok "the new files are in place (frontier update)"
else
    if [ -f "$TARGET/app.py" ] && [ "$(fingerprint "$TARGET")" != "$(fingerprint "$SRC")" ]; then
        die "another Frontier is already in $TARGET ($(fingerprint "$TARGET")). Put this one over it with  sudo frontier update <the ZIP>  (README-LINUX.md → Updating)"
    fi
    mkdir -p "$TARGET"
    # --ignore-existing: a second run never writes over what is already there (keys, footage memory, edits);
    # videos stay where they are (a folder brought from another computer may hold hundreds of GB of them)
    rsync -a --ignore-existing --exclude /.venv/ --exclude /venv/ --exclude __pycache__ --exclude /output/ \
        "$SRC"/ "$TARGET"/
    ok "copied Frontier to $TARGET (keep $SRC: its installer, run again, repairs this install)"
    # what was installed, file by file: `frontier update` tells your own changes from Frontier's by it
    if [ ! -f "$TARGET/.frontier/base.json" ]; then
        python3 "$SRC/linux/update_zip.py" --record-base "$SRC" "$TARGET"
    fi
fi
mkdir -p "$TARGET/output" "$FRONTIER_HOME/.frontier" "$CONF_DIR" "$FRONTIER_HOME/Desktop"
# a few tools still look for Frontier at ~/Desktop/Frontier (the Mac's place for it)
ln -sfn "$TARGET" "$FRONTIER_HOME/Desktop/Frontier"
[ -f "$CONF_DIR/claude.env" ] || : > "$CONF_DIR/claude.env"
chmod 700 "$CONF_DIR" && chmod 600 "$CONF_DIR/claude.env"
if [ -f "$TARGET/.env" ]; then chmod 600 "$TARGET/.env"; fi
chown -R "$FRONTIER_USER:$FRONTIER_USER" "$FRONTIER_HOME"
ok "folders ready"

# ── 4. Python packages, Chromium, the subtitle model ───────────────────────────────────────────────────────
say "4/7 Python packages, Chromium, the subtitle model (5-10 minutes the first time)"
[ -x "$VENV/bin/python" ] || as_user python3 -m venv "$VENV"
as_user "$VENV/bin/pip" install -q --disable-pip-version-check --upgrade pip wheel
# yt-dlp[default] brings yt-dlp-ejs, the script Deno runs for YouTube — the plain package has no solver
as_user "$VENV/bin/pip" install -q --disable-pip-version-check -r "$TARGET/requirements.txt" \
    "playwright==$PLAYWRIGHT_VERSION" "yt-dlp[default]"
ok "Python packages in $VENV"
# the ~40 system libraries Chromium needs come through apt, as root — with root's own Playwright, never the frontier
# user's venv
[ -x "$TOOLS/bin/python" ] || python3 -m venv "$TOOLS"
"$TOOLS/bin/pip" install -q --disable-pip-version-check "playwright==$PLAYWRIGHT_VERSION"
"$TOOLS/bin/python" -m playwright install-deps chromium >/dev/null
as_user "$VENV/bin/python" -m playwright install chromium >/dev/null
ok "Chromium $PLAYWRIGHT_VERSION's build for the motion graphics"
as_user "$VENV/bin/python" -c "from faster_whisper import WhisperModel; WhisperModel('base', device='cpu', compute_type='int8')" \
    >/dev/null 2>&1 && ok "subtitle model (faster-whisper base)" || warn "the subtitle model did not download — the first video fetches it"

# ── 5. Claude Code ─────────────────────────────────────────────────────────────────────────────────────────
say "5/7 Claude Code"
if [ "$CLAUDE" = 1 ]; then
    if [ ! -x "$FRONTIER_HOME/.local/bin/claude" ]; then
        # Anthropic's native installer (code.claude.com/docs/en/setup): ~/.local/bin/claude, updates itself
        as_user bash -c 'curl -fsSL https://claude.ai/install.sh | bash' >/dev/null \
            || die "Claude Code did not install (is this server in a country Anthropic supports?)"
    fi
    ok "Claude Code $(as_user "$FRONTIER_HOME/.local/bin/claude" --version 2>/dev/null | head -1)"
else
    ok "skipped (--skip-claude): add your Anthropic or OpenLux key in Frontier → Models & Keys"
fi
# a login shell as frontier finds the venv, Claude Code and its token, and starts in the Frontier folder
BRC=$FRONTIER_HOME/.bashrc
touch "$BRC"
if ! grep -q '# >>> frontier >>>' "$BRC"; then
    cat >> "$BRC" <<EOF
# >>> frontier >>> (written by linux/install.sh)
export PATH="$VENV/bin:\$HOME/.local/bin:\$PATH"
[ -s "$CONF_DIR/claude.env" ] && { set -a; . "$CONF_DIR/claude.env"; set +a; }
case \$- in *i*) cd "$TARGET" 2>/dev/null || true ;; esac
# <<< frontier <<<
EOF
fi
chown "$FRONTIER_USER:$FRONTIER_USER" "$BRC"

# ── 6. services ────────────────────────────────────────────────────────────────────────────────────────────
say "6/7 services"
install -d -m 755 /etc/frontier
cat > /etc/frontier/frontier.conf <<EOF
# written by linux/install.sh — read by /usr/local/bin/frontier
FRONTIER_USER=$FRONTIER_USER
FRONTIER_HOME=$FRONTIER_HOME
FRONTIER_DIR=$TARGET
FRONTIER_VENV=$VENV
FRONTIER_CONF_DIR=$CONF_DIR
FRONTIER_PORT=$PORT
FRONTIER_WORKER_PORT=$WORKER_PORT
EOF
# the command you use day to day: a root-owned copy from this installer's own folder (the ZIP), never a link into the
# folder the frontier user can write
install -m 755 -o root -g root "$SRC/linux/frontier" /usr/local/bin/frontier
/usr/local/bin/frontier _write-units
if [ "$HAS_SYSTEMD" = 1 ]; then
    systemctl daemon-reload
    systemctl enable -q frontier.service frontier-cleanup.timer frontier-diskwatch.timer
    if [ "$LANES" = 2 ]; then systemctl enable -q frontier-worker.service; fi
    if /usr/local/bin/frontier _busy; then
        # a second run while a video renders: the new code waits for the next restart instead of killing it
        warn "a video is rendering — Frontier keeps running the old way until  sudo frontier restart"
    else
        systemctl restart frontier.service
        if [ "$LANES" = 2 ]; then systemctl restart frontier-worker.service; fi
    fi
    systemctl start frontier-cleanup.timer frontier-diskwatch.timer
    up=0
    for _ in $(seq 1 60); do
        if curl -fsS -o /dev/null --max-time 3 "http://127.0.0.1:$PORT/"; then up=1; break; fi
        sleep 2
    done
    [ "$up" = 1 ] && ok "Frontier answers on 127.0.0.1:$PORT" \
        || warn "Frontier did not answer within 2 minutes — see  sudo frontier logs"
else
    ok "units written to /etc/systemd/system (no systemd here to start them)"
fi

# ── 7. firewall and updates ────────────────────────────────────────────────────────────────────────────────
say "7/7 firewall, fail2ban, security updates"
if [ "$FIREWALL" = 1 ]; then
    # every port SSH could be on is let in before the firewall closes: the one this session came in on, the ones
    # sshd listens on, and 22 — enabling a firewall that shuts out its own SSH would lock you out of the server
    ports="22"
    [ -n "${SSH_CONNECTION:-}" ] && ports="$ports $(echo "$SSH_CONNECTION" | awk '{print $4}')"
    ports="$ports $( (sshd -T 2>/dev/null || true) | awk '$1 == "port" {print $2}')"
    fw=1
    for p in $(echo "$ports" | tr ' ' '\n' | grep -E '^[0-9]+$' | sort -un); do
        ufw allow "$p/tcp" comment 'SSH' >/dev/null 2>&1 || fw=0
    done
    if [ "$fw" = 1 ] && ufw default deny incoming >/dev/null 2>&1 && ufw default allow outgoing >/dev/null 2>&1 \
       && ufw --force enable >/dev/null 2>&1; then
        ok "firewall on: only SSH (port $(echo "$ports" | tr ' ' '\n' | grep -E '^[0-9]+$' | sort -un | paste -sd, -)) comes in"
    else
        warn "the firewall could not be switched on here (a container has no firewall of its own)"
    fi
else
    ok "firewall left as it was (--no-firewall)"
fi
if [ "$HAS_SYSTEMD" = 1 ]; then
    systemctl enable -q --now fail2ban >/dev/null 2>&1 && ok "fail2ban (blocks SSH password guessing)" \
        || warn "fail2ban did not start"
fi
cat > /etc/apt/apt.conf.d/20auto-upgrades <<'EOF'
APT::Periodic::Update-Package-Lists "1";
APT::Periodic::Unattended-Upgrade "1";
EOF
ok "security updates install themselves (unattended-upgrades)"
if [ "$HARDEN_SSH" = 1 ]; then
    /usr/local/bin/frontier harden-ssh --yes || warn "SSH password logins stay on (see the line above)"
fi

# ── done ───────────────────────────────────────────────────────────────────────────────────────────────────
say "Frontier is installed"
[ "$LANES" = 1 ] && [ "$mem_gb" -ge 28 ] && echo "    This server could make two videos at once:  sudo frontier lanes 2"
if [ ${#WARNINGS[@]} -gt 0 ]; then
    echo "    Worth a look:"
    for w in "${WARNINGS[@]}"; do echo "      - $w"; done
fi
cat <<EOF

    Next:
      1. Connect Claude (needed for scripts). On YOUR OWN computer run  claude setup-token
         then here:  sudo frontier claude-token     (or: sudo frontier claude-login)
      2. Check the server:  sudo frontier doctor
      3. Open Frontier on your computer:  sudo frontier tunnel   prints the one command to run there
EOF
