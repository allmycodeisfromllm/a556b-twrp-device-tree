"""Tests for pack.py and verify.py with small made-up images. Needs only Python and lz4.

    python3 -m unittest discover tests
"""
import hashlib
import os
import struct
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import imagelib  # noqa: E402
import verify  # noqa: E402
from imagelib import DLKM, PLATFORM, RECOVERY  # noqa: E402

PAGE = 2048
TOUCH = "vendor/firmware/tsp/gt9895_a55x.bin"


# ---------------------------------------------------------------- builders

def cpio(tree):
    """A newc archive. Values: bytes = file, str = link target, None = folder."""
    folders = {"/".join(p.split("/")[:i]) for p in tree for i in range(1, p.count("/") + 1)}
    out = b""
    for path, value in sorted({**dict.fromkeys(folders), **tree}.items()) + [("TRAILER!!!", b"")]:
        mode = 0o40755 if value is None else 0o120777 if isinstance(value, str) else 0o100755
        data = b"" if value is None else value.encode() if isinstance(value, str) else value
        name = path.encode() + b"\0"
        fields = (1, mode, 0, 0, 1, 0, len(data), 0, 0, 0, 0, len(name), 0)
        out += b"070701" + b"".join(b"%08X" % f for f in fields) + name
        out += bytes(-len(out) % 4) + data
        out += bytes(-len(out) % 4)
    return out


def ramdisk(tree):
    return subprocess.run(["lz4", "-l", "-c"], input=cpio(tree), stdout=subprocess.PIPE, check=True).stdout


def vendor_boot(fragments, dtb=b"D" * 3000, bootconfig=b"buildtime_bootconfig=enable\n"):
    """fragments: list of (type, name, data)"""
    ramdisks, table = b"", b""
    for kind, name, data in fragments:
        table += struct.pack("<III32s16I", len(data), len(ramdisks), kind, name, *[0] * 16)
        ramdisks += data
    header = struct.pack("<8sIIIII2048sI16sIIQIIII", b"VNDRBOOT", 4, PAGE, 0x10008000, 0x10000000, len(ramdisks),
                         b"bootconfig loop.max_part=7", 0x10000000, b"SRPWJ07A010", 2128, len(dtb), 0x11F00000,
                         len(table), len(fragments), 108, len(bootconfig))
    return b"".join(p + bytes(-len(p) % PAGE) for p in (header, ramdisks, dtb, table, bootconfig))


def elf(*libraries, extra=b""):
    """The smallest 64-bit ELF file that needs these libraries."""
    strings = b"\0" + b"".join(n.encode() + b"\0" for n in libraries)
    start = 64 + 2 * 56
    tags, at = [], 1
    for name in libraries:
        tags.append((1, at))
        at += len(name) + 1
    dynamic_size = 16 * (len(tags) + 2)
    dynamic = b"".join(struct.pack("<QQ", *t) for t in tags + [(5, start + dynamic_size), (0, 0)])
    size = start + dynamic_size + len(strings)
    header = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 3, 183, 1, 0, 64, 0, 0, 64, 56, 2, 0, 0, 0)
    load = struct.pack("<IIQQQQQQ", 1, 5, 0, 0, 0, size, size, 4096)
    dyn = struct.pack("<IIQQQQQQ", 2, 6, start, start, start, dynamic_size, dynamic_size, 8)
    return header + load + dyn + dynamic + strings + extra


def good_recovery():
    tree = {p: b"x" for paths in verify.NEEDED.values() for p in paths.split()}
    tree.update({"system/bin/" + c: "toybox" for c in verify.ZIP_COMMANDS})
    tree.update({
        "init": "/system/bin/init",
        "sbin/sh": "/system/bin/sh",
        "system/bin/toybox": elf("libc.so"),
        "system/bin/recovery": elf("libc.so", "libtwrpmtp-ffs.so", 
                                    extra=b"This TWRP only uses slot A, ignoring slot\0keynav_hold\0"),
        "system/lib64/libc.so": elf(),
        "system/lib64/libtwrpmtp-ffs.so": elf("libc.so"),
        "system/etc/ueventd.rc": b"firmware_directories /etc/firmware/ /vendor/firmware/\n",
        "system/etc/init/hw/init.rc": b"service adbd /system/bin/adbd --root_seclabel=x\n"
                                      b"service fastbootd /system/bin/fastbootd\n",
        "init.recovery.service.rc": b"service recovery /system/bin/recovery\n",
        "init.recovery.s5e8845.rc": b"on init\n    start watchdogd\nservice watchdogd /system/bin/watchdogd 10 20\n"
                                    b"on boot\n    write /sys/class/usb_notify/usb_control/usb_sl 0\n",
        "system/bin/postscreenblank.sh": b"echo 1,0 > /sys/class/sec/tsp/enabled\n",
        "system/bin/postscreenunblank.sh": b"echo 2,1 > /sys/class/sec/tsp/enabled\n",
        "init.recovery.usb.rc": b"setprop sys.usb.controller 13200000.dwc3\nmkdir /config/functions/ffs.mtp\n"
                                b"on property:sys.usb.config=mtp,adb\n    start adbd\n",
        "prop.default": b"ro.debuggable=1\nexternal_storage.casefold.enabled=1\nexternal_storage.projid.enabled=1\n",
        "lib": None,
        "vendor": None,
        "system/etc/recovery.fstab": b"# five columns\n" + b"".join(
            b"/dev/block/by-name/x %s ext4 defaults defaults\n" % m
            for m in (b"/misc", b"/data", b"/metadata", b"/cache", b"/system", b"/vendor")),
        "system/etc/twrp.flags": b"".join(
            b"%s emmc /dev/block/by-name%s_a flags=backup=1\n" % (m, m)
            for m in (b"/boot", b"/init_boot", b"/vendor_boot", b"/dtbo")) + b"/external_sd auto /dev/block/mmcblk0p1\n",
    })
    return tree


STOCK = vendor_boot([
    (PLATFORM, b"", ramdisk({TOUCH: b"touch firmware", "first_stage_ramdisk/fstab.s5e8845": b"fstab"})),
    (DLKM, b"dlkm", ramdisk({"lib/modules/ufs.ko": b"module"})),
    (RECOVERY, b"recovery", ramdisk({"init": b"Samsung's recovery"})),
])


def build(changes=None, stock=STOCK):
    """The finished image with a good recovery tree. None in changes removes a file."""
    tree = good_recovery()
    for path, value in (changes or {}).items():
        if value is None:
            del tree[path]
        else:
            tree[path] = value
    return imagelib.with_recovery(imagelib.parse(stock), ramdisk(tree))


# ---------------------------------------------------------------- tests

class Pack(unittest.TestCase):
    def test_same_recovery_gives_the_same_image(self):
        stock = imagelib.parse(STOCK)
        self.assertEqual(imagelib.with_recovery(stock, stock.fragment(RECOVERY).data), STOCK)

    def test_only_the_recovery_changes(self):
        old, new = imagelib.parse(STOCK), imagelib.parse(build())
        changed = [i for i in range(imagelib.HEADER_SIZE) if old.header[i] != new.header[i]]
        self.assertTrue(changed and set(changed) <= set(range(24, 28)))
        self.assertEqual((old.dtb, old.bootconfig), (new.dtb, new.bootconfig))
        for kind in (PLATFORM, DLKM):
            self.assertEqual(old.fragment(kind), new.fragment(kind))

    def test_recovery_may_stand_in_the_middle(self):
        stock = vendor_boot([(PLATFORM, b"", b"P" * 99), (RECOVERY, b"recovery", b"R" * 50), (DLKM, b"dlkm", b"M" * 77)])
        new = imagelib.parse(imagelib.with_recovery(imagelib.parse(stock), b"N" * 5000))
        self.assertEqual([f.data for f in new.fragments], [b"P" * 99, b"N" * 5000, b"M" * 77])

    def test_damaged_images_are_refused(self):
        wrong_version = bytearray(STOCK)
        wrong_version[8] = 3
        for image in (b"", b"ANDROID!" + STOCK[8:], STOCK[:len(STOCK) // 2], bytes(wrong_version)):
            with self.assertRaises(imagelib.ImageError):
                imagelib.parse(image)
        with self.assertRaises(imagelib.ImageError):
            imagelib.with_recovery(imagelib.parse(vendor_boot([(PLATFORM, b"", b"P")])), b"N")


class Verify(unittest.TestCase):
    def report(self, image, stock=STOCK):
        return verify.run(stock, image, hashlib.sha256(stock).hexdigest())

    def assertFails(self, image, *expected):
        """The check has to fail, and only for the expected reasons."""
        report = self.report(image)
        self.assertFalse(report.ok)
        problems = [line for line in report.lines if line.startswith("        - ")]
        self.assertEqual(len(problems), len(expected), report.text())
        for text, line in zip(expected, problems):
            self.assertIn(text, line)

    def test_good_image(self):
        report = self.report(build())
        self.assertTrue(report.ok, report.text())

    def test_unknown_original(self):
        self.assertFalse(verify.run(STOCK, build()).ok)

    def test_changed_parts_for_android(self):
        good = imagelib.parse(build())
        recovery = (RECOVERY, b"recovery", good.fragment(RECOVERY).data)
        platform = (PLATFORM, b"", good.fragment(PLATFORM).data)
        dlkm = (DLKM, b"dlkm", good.fragment(DLKM).data)
        other = ramdisk({"lib/modules/ufs.ko": b"another module"})
        self.assertFails(vendor_boot([platform, (DLKM, b"dlkm", other), recovery]), "differs from stock")
        self.assertFails(vendor_boot([platform, dlkm, recovery], dtb=b"d" * 3000), "differs from stock")
        self.assertFails(vendor_boot([platform, dlkm, recovery], bootconfig=b"x" * 28), "differs from stock")
        self.assertFails(vendor_boot([platform, recovery, dlkm]), "names, types or order")
        header = bytearray(build())
        header[40] ^= 1                                         # command line
        self.assertFails(bytes(header), "differs from stock")

    def test_too_large(self):
        image = build()
        self.assertFails(image + bytes(verify.PARTITION_SIZE + 1 - len(image)), "too many for the partition")

    def test_collisions(self):
        self.assertFails(build({TOUCH: b"other firmware"}), "with other content")
        self.assertTrue(self.report(build({TOUCH: b"touch firmware"})).ok)
        self.assertFails(build({"lib": "/system/lib"}), "/lib must be a folder")

    def test_missing_files(self):
        self.assertFails(build({"system/bin/make_f2fs": None}), "/system/bin/make_f2fs is missing")
        self.assertFails(build({"system/bin/unzip": None}), "unzip is missing")
        self.assertFails(build({"system/bin/unzip": "nowhere"}), "unzip is missing")
        self.assertFails(build({"system/lib64/libextra.so": elf("libgone.so")}), "needs libgone.so")

    def test_slot_b(self):
        fstab = good_recovery()["system/etc/recovery.fstab"]
        line = b"/dev/block/by-name/%s /extra emmc defaults %s\n"
        self.assertFails(build({"system/etc/recovery.fstab": fstab + line % (b"boot_b", b"defaults")}), "slot B")
        self.assertFails(build({"system/etc/recovery.fstab": fstab + line % (b"boot", b"slotselect")}), "slot B")
        self.assertFails(build({"system/etc/recovery.fstab": fstab + line % (b"vbmeta_a", b"defaults")}), "vbmeta")
        self.assertFails(build({"system/bin/recovery": elf("libc.so", extra=b"keynav_hold")}), "without the slot A patch")

    def test_programs_that_could_use_slot_b(self):
        for name in verify.SLOT_PROGRAMS:
            self.assertFails(build({"system/bin/" + name: b"x"}), "/system/bin/%s could use slot B" % name)
        self.assertTrue(self.report(build({"system/lib64/android.hardware.boot@1.2.so": elf()})).ok)
        for path in ("system/bin/android.hardware.boot@1.2-service", "vendor/etc/vintf/android.hardware.boot@1.2.xml",
                     "system/lib64/hw/android.hardware.boot@1.0-impl-1.2.so"):
            self.assertFails(build({path: b"x"}), "/%s could change the slot" % path)

    def test_partition_lines(self):
        fstab = good_recovery()["system/etc/recovery.fstab"]
        self.assertFails(build({"system/etc/recovery.fstab": fstab + b"/dev/x /x emmc defaults\n"}), "five columns")
        self.assertFails(build({"system/etc/recovery.fstab": fstab.replace(b"/misc", b"/other")}), "no line for /misc")
        flags = good_recovery()["system/etc/twrp.flags"]
        self.assertFails(build({"system/etc/twrp.flags": flags + b"/usb auto /dev/block/sde1\n"}), "fixed sd device")

    def test_init_files(self):
        self.assertFails(build({"init.recovery.service.rc": b"service recovery /system/bin/other\n"}), "does not exist")
        self.assertFails(build({"init.recovery.service.rc": b"on init\n    start nobody\n"}), "unknown service nobody")

    def test_usb_and_properties(self):
        usb = good_recovery()["init.recovery.usb.rc"]
        self.assertFails(build({"init.recovery.usb.rc": usb.replace(b"13200000", b"1")}), "13200000.dwc3 is missing")
        prop = good_recovery()["prop.default"]
        self.assertFails(build({"prop.default": prop.replace(b"debuggable=1", b"debuggable=0")}), "ro.debuggable")
        self.assertFails(build({"prop.default": prop.replace(b"casefold.enabled=1", b"")}), "casefold")

    def test_touch_firmware_folder(self):
        self.assertFails(build({"system/etc/ueventd.rc": b"firmware_directories /etc/firmware/\n"}), "ueventd")

    def test_use_without_touch(self):
        program = elf("libc.so", extra=b"This TWRP only uses slot A")
        self.assertFails(build({"system/bin/recovery": program}), "without the patch for the keys")
        rules = good_recovery()["init.recovery.s5e8845.rc"]
        self.assertFails(build({"init.recovery.s5e8845.rc": rules.replace(b"usb_sl 0", b"usb_sl 1")}), "USB keyboards")
        self.assertFails(build({"system/bin/postscreenblank.sh": None}), "does not stop the touch chip")
        self.assertFails(build({"system/bin/postscreenunblank.sh": b"echo 1,0 > x\n"}), "does not start the touch chip")


if __name__ == "__main__":
    unittest.main()
