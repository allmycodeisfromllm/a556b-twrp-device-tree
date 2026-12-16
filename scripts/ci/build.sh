#!/bin/bash
# Build the recovery ramdisk in $ANDROID and put it into result/.
set -euo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
ramdisk=out/target/product/a55x/obj/PACKAGING/vendor_ramdisk_fragments_intermediates/recovery.cpio.lz4

cd "$ANDROID"
mkdir -p "$repo/result"
~/bin/repo manifest -r -o "$repo/result/manifest.xml"       # the exact source versions

# Without the patches this TWRP could write to slot B, so a patch that does not fit stops the build.
for patch in "$repo"/patches/bootable/recovery/*.patch; do
    git -C bootable/recovery apply --verbose "$patch"
done
if grep -rn '"_b"' bootable/recovery --include='*.cpp' --include='*.hpp' --include='*.h' --exclude-dir=tests; then
    echo "error: TWRP's own code still mentions slot B, the patches need an update" >&2
    exit 1
fi
mkdir -p device/samsung
cp -r "$repo/device/samsung/a55x" device/samsung/

export ALLOW_MISSING_DEPENDENCIES=true
set +euo pipefail           # Android's scripts do not work with these options
source build/envsetup.sh
lunch twrp_a55x-eng || exit 1
# Not the whole vendor_boot: that would need a dtb, and Samsung's files are not part of this project.
m "$ramdisk" || exit 1
set -euo pipefail

cp "$ramdisk" "$repo/result/"
cd "$repo/result"
lz4 -dc recovery.cpio.lz4 | cpio -itv --quiet > files.txt
sha256sum recovery.cpio.lz4 | tee SHA256SUMS
