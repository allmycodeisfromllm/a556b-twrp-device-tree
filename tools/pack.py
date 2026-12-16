#!/usr/bin/env python3
"""Put a TWRP ramdisk into Samsung's own vendor_boot image.

    tools/pack.py STOCK_VENDOR_BOOT RECOVERY_RAMDISK OUTPUT

The output has the size of the partition (64 MiB) and is checked with verify.py
before it is written. Nothing is written if a check fails.
"""
import argparse
import hashlib
import os
import sys

import imagelib
import verify


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stock", help="vendor_boot.img of the installed firmware")
    ap.add_argument("recovery", help="recovery.cpio.lz4 from the build")
    ap.add_argument("output")
    args = ap.parse_args()

    with open(args.stock, "rb") as f:
        stock = f.read()
    with open(args.recovery, "rb") as f:
        recovery = f.read()
    try:
        image = imagelib.with_recovery(imagelib.parse(stock), recovery)
    except imagelib.ImageError as e:
        sys.exit("error: %s" % e)
    if len(image) < verify.PARTITION_SIZE:
        image += bytes(verify.PARTITION_SIZE - len(image))

    report = verify.run(stock, image)
    print(report.text())
    if not report.ok:
        sys.exit("\nerror: the image did not pass, nothing was written")

    temporary = args.output + ".part"
    with open(temporary, "wb") as f:
        f.write(image)
    os.replace(temporary, args.output)
    print("\n%s  %s" % (hashlib.sha256(image).hexdigest(), args.output))


if __name__ == "__main__":
    main()
