#!/bin/bash
# Make room on a GitHub runner and install what the Android build needs.
# Only for throwaway machines: it deletes big folders.
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] || { echo "This script is only for GitHub Actions." >&2; exit 1; }

sudo rm -rf /usr/local/lib/android /usr/share/dotnet /usr/share/swift /usr/share/miniconda /opt/hostedtoolcache \
    /opt/ghc /usr/local/.ghcup /opt/microsoft /opt/google /opt/az /usr/local/julia* /usr/local/share/powershell \
    /usr/local/share/chromium
sudo docker system prune --all --force > /dev/null

# The source goes to the disk with the most free space.
disk=$(df --output=avail,target / /mnt | tail -n +2 | sort -rn | awk 'NR == 1 {print $2}')
android=${disk%/}/android
sudo mkdir -p "$android"
sudo chown "$USER" "$android"
echo "ANDROID=$android" >> "$GITHUB_ENV"

# The build can use more than the 16 GB of memory.
sudo fallocate -l 12G "${disk%/}/extra-swap"
sudo chmod 600 "${disk%/}/extra-swap"
sudo mkswap "${disk%/}/extra-swap" > /dev/null
sudo swapon "${disk%/}/extra-swap"

# Google's list for building Android, plus lz4 for the tests
sudo apt-get update -q
sudo apt-get install -q -y --no-install-recommends git-core gnupg flex bison build-essential zip curl zlib1g-dev \
    libc6-dev-i386 x11proto-core-dev libx11-dev lib32z1-dev libgl1-mesa-dev libxml2-utils xsltproc unzip fontconfig \
    bc rsync cpio lz4

df -h / "$android"
free -h
