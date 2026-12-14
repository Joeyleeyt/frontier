# Frontier render pod — the prebuilt image (Frontier 6, plan K3).
#
# Optional, and worth it once you render on the farm every week. A stock pod
# (FARM_IMAGE unset = python:3.11-slim-bookworm) spends two to four minutes on
# every boot installing system packages, Python packages, Chromium, ffmpeg and
# the subtitle model (farm/provision.sh). This image has all of it already, so
# farm/provision.sh sees /etc/frontier-image and skips straight to the render.
#
# What is in it: Debian bookworm + Python 3.11, node (yt-dlp), fonts, the pinned
# static ffmpeg 8.1 the Mac renders with (farm/ffmpeg_static.py, sha256-checked),
# requirements.txt with Playwright pinned to the Mac's version + its Chromium,
# and the faster-whisper subtitle model.
# What is NOT in it: Frontier itself, your keys, your music. The code still
# comes from your bucket at boot (a few MB, named by its content), the sounds,
# music and map tiles as content-addressed blobs (farm/codepack.py) — so editing
# a style never means rebuilding this, and the image holds nothing private: it
# can live in a public registry.
#
# Build it (x86-64: RunPod machines are amd64 — an arm64 image starts and then
# fails on its first binary). The build reads three files only; give it a folder
# holding just those, so neither your .env nor 1.5 GB of assets is sent to the
# builder:
#
#   mkdir -p /tmp/frontier-image/farm
#   cp ~/Desktop/Frontier/farm/Dockerfile ~/Desktop/Frontier/farm/ffmpeg_static.py /tmp/frontier-image/farm/
#   cp ~/Desktop/Frontier/requirements.txt /tmp/frontier-image/
#
# Docker is not needed on your Mac; any of these works:
#   a) Docker Desktop / OrbStack / colima on the Mac (Apple Silicon builds amd64 under emulation, ~20-40 min once):
#        docker buildx build --platform linux/amd64 -f /tmp/frontier-image/farm/Dockerfile \
#          -t <you>/frontier-render:6.0 --push /tmp/frontier-image
#   b) GitHub Actions (free for public repos): commit those three files to a repo, then a workflow on ubuntu-latest:
#        - uses: actions/checkout@v4
#        - uses: docker/setup-buildx-action@v3
#        - uses: docker/login-action@v3   (username + a Docker Hub access token, as repository secrets)
#        - run: docker buildx build --platform linux/amd64 -f farm/Dockerfile -t <you>/frontier-render:6.0 --push .
#   c) any x86-64 Linux machine with Docker: copy the folder there, then
#        docker build -f farm/Dockerfile -t <you>/frontier-render:6.0 . && docker push <you>/frontier-render:6.0
#
# Then, in Frontier's .env:   FARM_IMAGE=<you>/frontier-render:6.0
# Check: the next pod log says "provision: prebuilt image (frontier-image 6.0)" and "machine: image frontier-image 6.0";
# the time from "rented" to the runner's first line drops from minutes to the image pull (cached on most hosts).
# Rebuild only when requirements.txt, the pinned ffmpeg or the Playwright version change (bump the tag).

FROM python:3.11-slim-bookworm

ARG FRONTIER_IMAGE=6.0
# the Mac's Playwright: the same Chromium draws the same pixels on both machines
ARG PLAYWRIGHT_VERSION=1.58.0
ARG WHISPER_MODEL=base

ENV DEBIAN_FRONTEND=noninteractive \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw \
    WHISPER_MODEL=${WHISPER_MODEL}

# node is what YouTube demands before it hands yt-dlp anything better than 360p;
# the fonts are Chromium's fallback (Frontier's own type is bundled and embedded),
# fontconfig lets the static ffmpeg's subtitles filter find them.
RUN apt-get update -qq \
 && apt-get install -y -qq --no-install-recommends \
      curl unzip ca-certificates nodejs fonts-liberation fonts-dejavu-core fontconfig \
 && rm -rf /var/lib/apt/lists/*

# ffmpeg: the pinned, checksum-checked static 8.1 build (farm/ffmpeg_static.py) —
# the same one farm/provision.sh puts on a stock pod. Debian's 5.1 only if that fails.
COPY farm/ffmpeg_static.py /tmp/ffmpeg_static.py
RUN python /tmp/ffmpeg_static.py install \
 || (apt-get update -qq && apt-get install -y -qq --no-install-recommends ffmpeg \
     && rm -rf /var/lib/apt/lists/*)

# Python packages + Chromium with the ~40 shared libraries headless Chromium needs.
COPY requirements.txt /tmp/requirements.txt
RUN pip install -r /tmp/requirements.txt "playwright==${PLAYWRIGHT_VERSION}" \
 && python -m playwright install --with-deps chromium \
 && rm -rf /var/lib/apt/lists/*

# The subtitle model, downloaded now so no render pays for it.
RUN python -c "import os; from faster_whisper import WhisperModel; \
WhisperModel(os.environ['WHISPER_MODEL'], device='cpu', compute_type='int8')"

# The stamp farm/provision.sh and the runner's machine facts read.
RUN printf 'frontier-image %s\nplaywright %s\nwhisper %s\n' "${FRONTIER_IMAGE}" "${PLAYWRIGHT_VERSION}" \
      "${WHISPER_MODEL}" > /etc/frontier-image \
 && ffmpeg -version | head -1 >> /etc/frontier-image \
 && python --version >> /etc/frontier-image

WORKDIR /frontier
CMD ["python", "-u", "-m", "farm.runner"]
