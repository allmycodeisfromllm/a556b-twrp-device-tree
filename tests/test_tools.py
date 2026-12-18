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


def pack(archive):
    return subprocess.run(["lz4", "-l", "-c"], input=archive, stdout=subprocess.PIPE, check=True).stdout


def ramdisk(tree):
    return pack(cpio(tree))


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


PROGRAM_TEXTS = (b"This TWRP only uses slot A, ignoring slot\0keynav_hold\0Display power off and on once, the touch"
                 b"\0Touchscreen off by default, \"Use the touchscreen\"\0")


def good_recovery():
    tree = {p: b"x" for paths in verify.NEEDED.values() for p in paths.split()}
    tree.update({"system/bin/" + c: "toybox" for c in verify.ZIP_COMMANDS})
    tree.update({
        "init": "/system/bin/init",
        "sbin/sh": "/system/bin/sh",
        "system/bin/toybox": elf("libc.so", extra=b"iflag\0skip_bytes\0count_bytes\0"),
        "system/bin/recovery": elf("libc.so", "libtwrpmtp-ffs.so", extra=PROGRAM_TEXTS),
        "system/lib64/libc.so": elf(),
        "system/lib64/libtwrpmtp-ffs.so": elf("libc.so"),
        "system/lib64/libminuitwrp.so": elf("libc.so", extra=b"Found touchscreen '%s'\n\0"),
        "system/etc/ueventd.rc": b"firmware_directories /etc/firmware/ /vendor/firmware/\n",
        "system/etc/init/hw/init.rc": b"service adbd /system/bin/adbd --root_seclabel=x\n"
                                      b"service fastbootd /system/bin/fastbootd\n",
        "init.recovery.service.rc": b"service recovery /system/bin/recovery\n",
        "init.recovery.s5e8845.rc": b"on init\n    start watchdogd\nservice watchdogd /system/bin/watchdogd 10 20\n"
                                    b"on boot\n    write /sys/class/usb_notify/usb_control/usb_sl 0\n",
        "system/bin/postscreenblank.sh": b"echo 0 2>/dev/null > /sys/devices/platform/goodix_ts.0/esd_info\n",
        "system/bin/postscreenunblank.sh": b"echo 1 2>/dev/null > /sys/devices/platform/goodix_ts.0/esd_info\n",
        "twres/portrait.xml": b'<listitem name="x"><data variable="tw_use_touch"/></listitem>',
        "twres/languages/en.xml": b'<string name="use_touch_chk">Use the touchscreen</string>',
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
        self.assertFails(build({"system/bin/od": None}), "od is missing")
        # The zips of the super kitchen read parts of vendor_boot with these options of dd
        self.assertFails(build({"system/bin/toybox": elf("libc.so", extra=b"skip_bytes\0")}), "dd does not know iflag=count_bytes")
        self.assertFails(build({"system/bin/toybox": elf("libc.so")}),
                         "dd does not know iflag=skip_bytes", "dd does not know iflag=count_bytes")
        own = build({"system/bin/dd": elf("libc.so", extra=b"count_bytes\0")})         # a dd of its own, not toybox's
        self.assertFails(own, "dd does not know iflag=skip_bytes")
        self.assertFails(build({"system/lib64/libextra.so": elf("libgone.so")}), "needs libgone.so")

    def test_slot_b(self):
        fstab = good_recovery()["system/etc/recovery.fstab"]
        line = b"/dev/block/by-name/%s /extra emmc defaults %s\n"
        self.assertFails(build({"system/etc/recovery.fstab": fstab + line % (b"boot_b", b"defaults")}), "slot B")
        self.assertFails(build({"system/etc/recovery.fstab": fstab + line % (b"boot", b"slotselect")}), "slot B")
        self.assertFails(build({"system/etc/recovery.fstab": fstab + line % (b"vbmeta_a", b"defaults")}), "vbmeta")
        program = elf("libc.so", extra=PROGRAM_TEXTS.replace(b"only uses slot A", b""))
        self.assertFails(build({"system/bin/recovery": program}), "without the slot A patch")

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
        program = elf("libc.so", extra=PROGRAM_TEXTS.replace(b"keynav_hold", b""))
        self.assertFails(build({"system/bin/recovery": program}), "without the patch for the keys")
        rules = good_recovery()["init.recovery.s5e8845.rc"]
        self.assertFails(build({"init.recovery.s5e8845.rc": rules.replace(b"usb_sl 0", b"usb_sl 1")}), "USB keyboards")

    def test_touch(self):
        for text, problem in ((b"Display power off and on once", "without the patch for touch from the start"),
                              (b"Touchscreen off by default", "with touch on from the start")):
            program = elf("libc.so", extra=PROGRAM_TEXTS.replace(text, b""))
            self.assertFails(build({"system/bin/recovery": program}), problem)
        self.assertFails(build({"system/lib64/libminuitwrp.so": elf("libc.so")}), "cannot tell the touchscreen")
        self.assertFails(build({"twres/portrait.xml": b"<pages/>"}), "no box for the touchscreen")
        self.assertFails(build({"twres/languages/en.xml": b"<strings/>"}), "no text for the box")
        self.assertFails(build({"system/bin/postscreenblank.sh": None}), "does not pause the check")
        resume = good_recovery()["system/bin/postscreenunblank.sh"]
        self.assertFails(build({"system/bin/postscreenblank.sh": resume}), "does not pause the check")
        self.assertFails(build({"system/bin/postscreenunblank.sh": b"exit 0\n"}), "does not resume the check")
        # what builds 4 and 5 did: after that the chip sent nothing until the display power was off and on
        old = b"echo 2,1 > /sys/class/sec/tsp/enabled\n"
        self.assertFails(build({"system/bin/postscreenunblank.sh": resume + old}), "switches the touch chip off")

    def test_unreadable_images(self):
        image = build()
        self.assertFails(image[:len(image) // 2], "cut off")
        fstab = good_recovery()["system/etc/recovery.fstab"]
        self.assertFails(build({"system/etc/recovery.fstab": fstab + b"\xff\xfe\n"}), "a file in the image is damaged")
        self.assertFails(build({"system/lib64/libc.so": elf()[:20]}), "a file in the image is damaged")
        vb = imagelib.parse(image)
        parts = [(f.type, b"", b"not a ramdisk" if f.type == RECOVERY else f.data) for f in vb.fragments]
        self.assertFails(vendor_boot(parts), "names, types or order", "not legacy LZ4")


# ---------------------------------------------------------------- other kernel modules

DLKM_TREE = {"lib/modules/ufs.ko": b"Samsung's ufs", "lib/modules/usb_notifier.ko": b"Samsung's notifier",
             "lib/modules/pdic.ko": b"Samsung's pdic!", "lib/modules/modules.dep": b"usb_notifier.ko: pdic.ko\n",
             "lib/modules/modules.load": b"ufs.ko\npdic.ko\nusb_notifier.ko\n"}
STOCK_M = vendor_boot([
    (PLATFORM, b"", ramdisk({TOUCH: b"touch firmware", "first_stage_ramdisk/fstab.s5e8845": b"fstab"})),
    (DLKM, b"dlkm", ramdisk(DLKM_TREE)),
    (RECOVERY, b"recovery", ramdisk({"init": b"Samsung's recovery"})),
])
NEW = {"usb_notifier.ko": b"a notifier that leaves USB alone...", "pdic.ko": b"another pdic"}


def sums(modules):
    return "".join("%s  %s\n" % (hashlib.sha256(data).hexdigest(), name) for name, data in sorted(modules.items()))


def swapped(changes=None, modules=NEW):
    """The dlkm archive with the new modules, and with other changes. None removes a file."""
    tree = dict(DLKM_TREE, **{"lib/modules/" + name: data for name, data in modules.items()})
    for path, value in (changes or {}).items():
        if value is None:
            del tree[path]
        else:
            tree[path] = value
    return cpio(tree)


def with_dlkm(archive):
    """A finished image whose dlkm ramdisk is this archive."""
    vb = imagelib.parse(build(stock=STOCK_M))
    return vendor_boot([(f.type, f.entry[12:44].rstrip(b"\0"), pack(archive) if f.type == DLKM else f.data)
                        for f in vb.fragments])


def patched(archive, path, offset, new):
    """The archive with other bytes in the entry of path: offset counts from the start of its header,
    a negative one from the end of its data."""
    entries, _ = imagelib.cpio_entries(archive)
    start = 0
    for entry in entries:
        if entry.path == path:
            name_end = 110 + entry.fields[11]
            at = start + (offset if offset >= 0 else name_end + (-name_end % 4) + len(entry.data) + offset + 1)
            return archive[:at] + new + archive[at + len(new):]
        start += len(entry.raw)
    raise KeyError(path)


class Modules(unittest.TestCase):
    def report(self, archive, modules=NEW, listed=None):
        return verify.run(STOCK_M, with_dlkm(archive), hashlib.sha256(STOCK_M).hexdigest(), modules, listed)

    def assertFails(self, report, *expected):
        self.assertFalse(report.ok)
        problems = [line for line in report.lines if line.startswith("        - ")]
        self.assertEqual(len(problems), len(expected), report.text())
        for text, line in zip(expected, problems):
            self.assertIn(text, line)

    def test_swapped_modules(self):
        report = self.report(swapped(), listed=sums(NEW))
        self.assertTrue(report.ok, report.text())
        self.assertIn("Samsung's archive of 7 entries with 2 other modules", report.text())
        for name, data in NEW.items():
            self.assertIn("          %-22s sha256 %s" % (name, hashlib.sha256(data).hexdigest()[:16]), report.text())
        self.assertTrue(self.report(swapped()).ok)                              # no SHA256SUMS is fine too
        self.assertTrue(self.report(swapped() + bytes(300)).ok)                 # zeros behind the archive
        lower = patched(swapped(), "lib/modules/pdic.ko", 6 + 48, b"%08x" % len(NEW["pdic.ko"]))
        self.assertNotEqual(lower, swapped())                                   # the size in small letters
        self.assertTrue(self.report(lower).ok)

    def test_without_the_option_only_stock_passes(self):
        report = verify.run(STOCK_M, with_dlkm(swapped()), hashlib.sha256(STOCK_M).hexdigest())
        self.assertFails(report, "differs from stock")
        self.assertTrue(verify.run(STOCK_M, build(stock=STOCK_M), hashlib.sha256(STOCK_M).hexdigest()).ok)

    def test_modules_that_are_not_in_the_image(self):
        self.assertFails(self.report(cpio(DLKM_TREE)), "/lib/modules/pdic.ko is not the given module",
                         "/lib/modules/usb_notifier.ko is not the given module")
        self.assertFails(self.report(swapped(modules={"pdic.ko": NEW["pdic.ko"]})),
                         "/lib/modules/usb_notifier.ko is not the given module")
        same = dict(NEW, **{"pdic.ko": DLKM_TREE["lib/modules/pdic.ko"]})
        self.assertFails(self.report(swapped(modules=same), same), "/lib/modules/pdic.ko is Samsung's module")
        more = dict(NEW, **{"new.ko": b"a module that Samsung does not have"})
        self.assertFails(self.report(swapped(), more), "/lib/modules/new.ko is in Samsung's dlkm ramdisk 0 times")
        self.assertFails(self.report(swapped(), {}), "no modules given")

    def test_anything_else_changed(self):
        self.assertFails(self.report(swapped({"lib/modules/modules.dep": b"usb_notifier.ko:\n"})),
                         "/lib/modules/modules.dep differs from stock")
        self.assertFails(self.report(swapped({"lib/modules/ufs.ko": b"another ufs"})), "/lib/modules/ufs.ko differs")
        self.assertFails(self.report(swapped({"lib/modules/extra.ko": b"one more"})), "other files or another order")
        self.assertFails(self.report(swapped({"lib/modules/modules.load": None})), "other files or another order")
        self.assertFails(self.report(swapped() + b"more"), "other data behind the end")
        # The kernel wants the next ramdisk to start at a multiple of 4
        for extra in (1, 2, 3, 301):
            self.assertFails(self.report(swapped() + bytes(extra)), "no multiple of 4")

    def test_changed_entry_of_a_module(self):
        archive = swapped()
        mode = patched(archive, "lib/modules/pdic.ko", 6 + 8, b"000081A4")          # 0644 instead of 0755
        self.assertFails(self.report(mode), "/lib/modules/pdic.ko: mode, owner or time differ")
        owner = patched(archive, "lib/modules/pdic.ko", 6 + 16, b"000003E8")
        self.assertFails(self.report(owner), "/lib/modules/pdic.ko: mode, owner or time differ")
        self.assertEqual(len(NEW["usb_notifier.ko"]) % 4, 3)                         # so one byte of padding follows
        hidden = patched(archive, "lib/modules/usb_notifier.ko", -1, b"!")
        self.assertNotEqual(hidden, archive)
        self.assertEqual(imagelib.read_cpio(hidden), imagelib.read_cpio(archive))
        self.assertFails(self.report(hidden), "/lib/modules/usb_notifier.ko is stored in another way")
        mode = patched(archive, "lib/modules/ufs.ko", 6 + 8, b"000081A4")
        self.assertFails(self.report(mode), "/lib/modules/ufs.ko differs from stock")
        # The same number in small letters: nothing that this tool or the kernel would read differently,
        # but only the size of a module may be written anew
        small = patched(archive, "lib/modules/pdic.ko", 6 + 8, b"000081ed")
        self.assertEqual(imagelib.read_cpio(small), imagelib.read_cpio(archive))
        self.assertFails(self.report(small), "/lib/modules/pdic.ko is stored in another way")

    def test_wrong_size_of_a_module(self):
        """The size in the header decides what the kernel unpacks. The rest of the bytes can look right."""
        zeros = {"usb_notifier.ko": NEW["usb_notifier.ko"], "pdic.ko": b"a pdic that ends in zeros\0\0\0"}
        self.assertEqual(len(zeros["pdic.ko"]) % 4, 0)
        archive = swapped(modules=zeros)
        self.assertTrue(self.report(archive, zeros).ok)
        short = patched(archive, "lib/modules/pdic.ko", 6 + 48, b"%08X" % (len(zeros["pdic.ko"]) - 3))
        self.assertFails(self.report(short, zeros), "/lib/modules/pdic.ko is not the given module")
        long = patched(swapped(), "lib/modules/usb_notifier.ko", 6 + 48, b"%08X" % (len(NEW["usb_notifier.ko"]) + 1))
        self.assertFails(self.report(long), "/lib/modules/usb_notifier.ko is not the given module")

    def test_headers_that_the_kernel_reads_differently(self):
        archive = swapped()
        self.assertFails(self.report(patched(archive, "lib/modules/pdic.ko", 0, b"070702")), "damaged cpio archive")
        self.assertFails(self.report(patched(archive, "lib/modules/pdic.ko", 6 + 8, b" 00081ED")), "damaged cpio archive")
        self.assertFails(self.report(patched(archive, "lib/modules/pdic.ko", 6 + 8, b"0x0081ED")), "damaged cpio archive")

    def test_more_than_the_blocks_of_one_ramdisk(self):
        """The lz4 command skips or unpacks these, the kernel stops at them."""
        vb = imagelib.parse(build(stock=STOCK_M))
        for extra in (b"\x50\x2a\x4d\x18" + struct.pack("<I", 8) + b"12345678",
                      subprocess.run(["lz4", "-c"], input=b"", stdout=subprocess.PIPE, check=True).stdout,
                      pack(bytes(8))):
            image = vendor_boot([(f.type, f.entry[12:44].rstrip(b"\0"), pack(swapped()) + extra if f.type == DLKM else f.data)
                                 for f in vb.fragments])
            report = verify.run(STOCK_M, image, hashlib.sha256(STOCK_M).hexdigest(), NEW, None)
            self.assertFails(report, "something else than blocks")

    def test_sha256sums(self):
        wrong = sums(dict(NEW, **{"pdic.ko": b"what was built"}))
        self.assertFails(self.report(swapped(), listed=wrong), "pdic.ko is not the file that SHA256SUMS lists")
        self.assertFails(self.report(swapped(), listed=sums({"pdic.ko": NEW["pdic.ko"]})), "usb_notifier.ko is not the file")
        binary = sums(NEW).replace("  ", " *")
        self.assertTrue(self.report(swapped(), listed=binary).ok)
        other = "".join("%s  ./%s\n" % (line.split()[0].upper(), line.split()[1]) for line in sums(NEW).splitlines())
        self.assertTrue(self.report(swapped(), listed=other + "0123  README.txt\n").ok)
        # A folder that lacks a listed module: the image would pass with fewer modules than were built
        one = {"pdic.ko": NEW["pdic.ko"]}
        self.assertFails(self.report(swapped(modules=one), one, sums(NEW)), "SHA256SUMS lists usb_notifier.ko")

    def test_folder(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            for name, data in NEW.items():
                with open(os.path.join(folder, name), "wb") as f:
                    f.write(data)
            with open(os.path.join(folder, "README.txt"), "w") as f:
                f.write("not a module\n")
            self.assertEqual(verify.read_modules(folder), (NEW, None))
            with open(os.path.join(folder, "SHA256SUMS"), "w") as f:
                f.write(sums(NEW))
            self.assertEqual(verify.read_modules(folder), (NEW, sums(NEW)))
        tool = os.path.join(os.path.dirname(__file__), "..", "tools", "verify.py")
        for folder in ("", "/nonexistent/folder"):          # an empty variable in a script must not mean "no modules"
            run = subprocess.run([sys.executable, tool, "stock.img", "image.img", "--modules", folder],
                                 capture_output=True, check=False)
            self.assertEqual(run.returncode, 2)
            self.assertIn(b"is not a folder", run.stderr)


class Archive(unittest.TestCase):
    def test_entries_keep_their_order(self):
        archive = cpio({"b": b"12345", "a/c": "b", "a/d": None})
        entries, rest = imagelib.cpio_entries(archive + bytes(8))
        self.assertEqual([e.name for e in entries], ["a", "a/c", "a/d", "b", "TRAILER!!!"])
        self.assertEqual(b"".join(e.raw for e in entries), archive)
        self.assertEqual((entries[3].data, entries[3].fields[6], rest), (b"12345", 5, bytes(8)))
        self.assertEqual(sorted(imagelib.read_cpio(archive)), ["a", "a/c", "a/d", "b"])

    def test_damaged_archives(self):
        archive = cpio({"file": b"content"})
        for bad in (b"", b"07070X" + archive[6:], archive[:6] + b"zzzzzzzz" + archive[14:], archive[:-130],
                    archive[:110] + b"\xff" + archive[111:], b"070702" + archive[6:],
                    archive[:54] + b"-0000070" + archive[62:],             # a negative size once made this loop forever
                    archive[:94] + b"-0000001" + archive[102:], archive[:14] + b"+00081ED" + archive[22:],
                    archive[:112] + b"\0" + archive[113:],                  # the name ends early
                    archive[:114] + b"e" + archive[115:]):                  # the name does not end
            with self.assertRaises(imagelib.ImageError):
                imagelib.cpio_entries(bad)
        self.assertEqual(sorted(imagelib.read_cpio(archive + bytes(8))), ["file"])
        for bad in (archive + b"junk", archive + bytes(2), archive + archive):
            with self.assertRaises(imagelib.ImageError):
                imagelib.read_cpio(bad)

    def test_ramdisk_blocks(self):
        big = os.urandom(1 << 20) * 9 + b"the end"                         # more than one block of 8 MiB
        packed = pack(big)
        self.assertLess(struct.unpack_from("<I", packed, 4)[0] + 8, len(packed))     # so a second block follows
        self.assertEqual(imagelib.decompress(packed), big)
        self.assertEqual(imagelib.decompress(pack(b"x")), b"x")
        modern = subprocess.run(["lz4", "-c"], input=b"x", stdout=subprocess.PIPE, check=True).stdout
        for bad in (b"", modern, packed[:-1], packed[:4], packed + b"\0", packed + bytes(4), packed + modern,
                    packed + pack(b"x"), packed[:4] + struct.pack("<I", 5) + b"12345"):
            with self.assertRaises(imagelib.ImageError):
                imagelib.decompress(bad)


if __name__ == "__main__":
    unittest.main()
