#!/bin/bash
# Download the TWRP source (about 30 GB) to $ANDROID.
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)

mkdir -p ~/bin
curl -fsSL --retry 5 https://storage.googleapis.com/git-repo-downloads/repo -o ~/bin/repo
chmod +x ~/bin/repo
git config --global user.name builder
git config --global user.email builder@localhost
git config --global color.ui false

cd "$ANDROID"
~/bin/repo init --depth=1 --no-clone-bundle -b twrp-12.1 \
    -u https://github.com/minimal-manifest-twrp/platform_manifest_twrp_aosp.git
mkdir -p .repo/local_manifests
cp "$here/manifest.xml" .repo/local_manifests/a55x.xml

for try in 1 2 3; do
    ~/bin/repo sync -q -c -j8 --no-tags --no-clone-bundle --force-sync && break
    [ "$try" -lt 3 ] || exit 1
    sleep 60
done
df -h "$ANDROID"
