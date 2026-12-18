#!/usr/bin/env python3
"""Check a TWRP vendor_boot image against Samsung's original.

    tools/verify.py STOCK_VENDOR_BOOT IMAGE [--modules FOLDER]

Two questions are answered: is everything that Android uses still byte-identical
to the original, and does the recovery contain what TWRP needs on this phone?

With --modules the image may carry other kernel modules than Samsung's: exactly the
.ko files of FOLDER, each in the place of Samsung's module of the same name. Everything
else in the dlkm ramdisk still has to be Samsung's. If FOLDER has a SHA256SUMS file,
the modules have to be the files it lists. Whether such modules fit the kernel is not
checked here.
"""
import argparse
import hashlib
import os
import re
import stat
import struct
import sys

import imagelib
from imagelib import DLKM, PLATFORM, RECOVERY, ImageError

STOCK_SHA256 = "ebabf015c20462cc0dcaa3b304a176ecabea7709e4c85421bc0fa20a8dd3fc9b"  # A556BXXSABYI1
PARTITION_SIZE = 64 * 1024 * 1024

# What has to be in the recovery, and what it is good for.
NEEDED = {
    "start": "init system/bin/init system/bin/ueventd system/bin/recovery system/bin/sh sbin/sh system/bin/linker64 "
             "sepolicy plat_file_contexts prop.default system/etc/init/hw/init.rc system/etc/ueventd.rc "
             "init.recovery.service.rc init.recovery.s5e8845.rc system/bin/watchdogd",
    "screen": "twres/splash.xml twres/ui.xml twres/portrait.xml twres/languages/en.xml",
    "USB": "init.recovery.usb.rc system/bin/adbd system/bin/minadbd system/lib64/libtwrpmtp-ffs.so",
    "storage": "system/etc/recovery.fstab system/etc/twrp.flags system/bin/make_f2fs system/bin/sload_f2fs "
               "system/bin/fsck.f2fs system/bin/mke2fs system/bin/e2fsdroid system/bin/e2fsck system/bin/mkfs.fat "
               "system/bin/fsck.fat system/bin/mkexfatfs system/bin/fsck.exfat",
}
# Commands that install zips for this phone call from a shell script.
ZIP_COMMANDS = ("basename blockdev cat chmod cut dd echo expr getprop grep head kill mkdir mount od readlink rm sed "
                "sha256sum sleep sync tail test tr umount unzip wc").split()
# They read vendor_boot with "dd iflag=skip_bytes,count_bytes". An older dd does not know these.
ZIP_DD_OPTIONS = (b"skip_bytes", b"count_bytes")
# Programs that could write to slot B or select it.
SLOT_PROGRAMS = "bootctl fastbootd lptools update_engine update_engine_sideload update_verifier".split()
# Android's libraries for talking to a boot control service. TWRP is linked to them, but they can
# do nothing without the service, which would be another file with "android.hardware.boot" in its name.
BOOT_CONTROL_LIBRARY = re.compile(r"system/lib64/android\.hardware\.boot@1\.\d\.so")
# TWRP always lists these services, even if it was built without their programs. Init skips them.
OPTIONAL_SERVICES = {"charger", "fastbootd"}
# TWRP always copies this tool, but its libraries only for decryption. Nothing calls it.
UNUSED_PROGRAMS = {"system/bin/keystore_cli_v2"}


class Report:
    def __init__(self):
        self.lines = []
        self.ok = True

    def check(self, name, problems, detail, notes=()):
        """One line per check: what is fine, or every problem below it."""
        self.ok = self.ok and not problems
        self.lines.append("FAIL  %s" % name if problems else "PASS  %-17s %s" % (name, detail))
        self.lines += ["        - " + p for p in problems] or ["          " + n for n in notes]

    def text(self):
        return "\n".join(self.lines + ["", "All checks passed." if self.ok else "At least one check FAILED."])


# ---------------------------------------------------------------- the image

def listed_sums(text):
    """{file name: sha256} of a SHA256SUMS file, read the way "sha256sum -c" reads it."""
    listed = {}
    for line in text.splitlines():
        words = line.split(None, 1)
        if len(words) == 2:
            name = words[1].strip().lstrip("*")
            listed[name[2:] if name.startswith("./") else name] = words[0].lower()
    return listed


def check_modules(report, stock, new, modules, sums):
    """The dlkm ramdisk may differ from Samsung's in the given modules and in nothing else."""
    old = imagelib.read_archive(imagelib.decompress(stock.fragment(DLKM).data))
    cur = imagelib.read_archive(imagelib.decompress(new.fragment(DLKM).data))
    problems, notes, seen = [], [], dict.fromkeys(modules, 0)
    if sums is not None:
        listed = listed_sums(sums)
        problems += ["%s is not the file that SHA256SUMS lists" % name for name, data in sorted(modules.items())
                     if listed.get(name) != hashlib.sha256(data).hexdigest()]
        problems += ["SHA256SUMS lists %s, which is not in the folder" % name for name in sorted(listed)
                     if name.endswith(".ko") and name not in modules]
    if not modules:
        problems.append("no modules given")
    if [e.name for e in old] != [e.name for e in cur]:
        problems.append("other files or another order than in stock")
    for a, b in zip(old, cur) if not problems else ():
        name = a.path[len("lib/modules/"):]
        if not a.path.startswith("lib/modules/") or name not in modules or not stat.S_ISREG(a.fields[1]):
            if a.raw != b.raw:
                problems.append("/%s differs from stock" % a.path)
            continue
        seen[name] += 1
        # The entry as it has to be stored: Samsung's own header and name with another size, then
        # the module. Compared as bytes, because the kernel reads a header more strictly than Python.
        module = modules[name]
        head = len(a.raw) - (len(a.data) + 3) // 4 * 4
        wanted = [a.raw[:54] + size % len(module) + a.raw[62:head] + module + bytes(-len(module) % 4)
                  for size in (b"%08x", b"%08X")]
        if a.fields[:6] + a.fields[7:] != b.fields[:6] + b.fields[7:]:
            problems.append("/%s: mode, owner or time differ from stock" % a.path)
        elif b.data != module:
            problems.append("/%s is not the given module" % a.path)
        elif b.raw not in wanted:
            problems.append("/%s is stored in another way than Samsung's module" % a.path)
        elif a.data == b.data:
            problems.append("/%s is Samsung's module, nothing was replaced" % a.path)
        notes.append("%-22s sha256 %s, Samsung's was %s" % (name, hashlib.sha256(b.data).hexdigest()[:16],
                                                            hashlib.sha256(a.data).hexdigest()[:16]))
    if not problems:
        problems += ["/lib/modules/%s is in Samsung's dlkm ramdisk %d times, expected once" % (name, count)
                     for name, count in sorted(seen.items()) if count != 1]
    report.check("dlkm ramdisk", problems, "Samsung's archive of %d entries with %d other modules" % (len(old) - 1, len(notes)),
                 notes)


def check_image(report, stock, new, image_size, modules=None, sums=None):
    old_header, new_header = bytearray(stock.header), bytearray(new.header)
    old_header[24:28] = new_header[24:28] = b"\0\0\0\0"     # size of all ramdisks together
    report.check("header", [] if old_header == new_header and stock.page == new.page else ["differs from stock"],
                 "same as stock except for the ramdisk size")

    order = [f.entry[8:] for f in stock.fragments] == [f.entry[8:] for f in new.fragments]
    report.check("fragment table", [] if order else ["names, types or order differ from stock"],
                 ", ".join(f.label for f in new.fragments))
    for kind in (PLATFORM, DLKM):
        a, b = stock.fragment(kind).data, new.fragment(kind).data
        if kind == DLKM and modules is not None:
            check_modules(report, stock, new, modules, sums)
            continue
        report.check(imagelib.TYPE_NAMES[kind] + " ramdisk", [] if a == b else ["differs from stock"],
                     "%d bytes, identical to stock (sha256 %s)" % (len(a), hashlib.sha256(a).hexdigest()[:16]))
    for name, a, b in (("dtb", stock.dtb, new.dtb), ("bootconfig", stock.bootconfig, new.bootconfig)):
        report.check(name, [] if a == b else ["differs from stock"],
                     "%d bytes, identical to stock (sha256 %s)" % (len(a), hashlib.sha256(a).hexdigest()[:16]))

    problems = []
    if image_size > PARTITION_SIZE:
        problems.append("%d bytes are too many for the partition" % image_size)
    report.check("size", problems, "%.1f MiB used of 64 MiB" % (new.content_size / 1048576))


# ---------------------------------------------------------------- the recovery

def resolve(tree, path):
    """Follow links inside the ramdisk. Returns the path of the real entry or None."""
    for _ in range(20):
        parts = path.split("/")
        for i in range(1, len(parts) + 1):
            node = tree.get("/".join(parts[:i]))
            if node is None:
                return None
            if node.is_link:
                base = [] if node.target.startswith("/") else parts[:i - 1]
                path = normalise("/".join(base + [node.target] + parts[i:]))
                break
        else:
            return path
    return None


def normalise(path):
    out = []
    for part in path.split("/"):
        if part == "..":
            out = out[:-1]
        elif part not in ("", "."):
            out.append(part)
    return "/".join(out)


def content(tree, path):
    real = resolve(tree, path)
    return tree[real].data if real and tree[real].is_file else b""


def command(tree, name):
    """Where the shell finds a command, or None."""
    return next((d + name for d in ("sbin/", "system/bin/") if resolve(tree, d + name)), None)


def check_overlap(report, recovery, others):
    """In recovery mode all ramdisks are unpacked over each other."""
    problems = []
    for label, tree in others.items():
        files = {path for path, node in tree.items() if not node.is_dir}
        folders = set(tree) - files | {path[:i] for path in tree for i, c in enumerate(path) if c == "/"}
        problems += ["/%s must be a folder, the %s ramdisk puts files there" % (path, label)
                     for path in sorted(folders & set(recovery)) if not recovery[path].is_dir]
        problems += ["/%s is also in the %s ramdisk, with other content" % (path, label)
                     for path in sorted(files & set(recovery)) if recovery[path].data != tree[path].data]
    report.check("no collisions", problems, "stock modules and firmware stay in place")


def check_needed(report, tree):
    for purpose, paths in NEEDED.items():
        missing = ["/%s is missing" % p for p in paths.split() if not resolve(tree, p)]
        report.check(purpose, missing, "%d files found" % len(paths.split()))
    missing = ["%s is missing" % c for c in ZIP_COMMANDS if not command(tree, c)]
    dd = command(tree, "dd")
    if dd:
        missing += ["dd does not know iflag=%s" % option.decode() for option in ZIP_DD_OPTIONS
                    if option not in content(tree, dd)]
    report.check("zip commands", missing, "%d commands found" % len(ZIP_COMMANDS))


def fstab_lines(text):
    return [line for line in text.decode().splitlines() if line.strip() and not line.startswith("#")]


def check_partitions(report, tree):
    problems = []
    fstab = fstab_lines(content(tree, "system/etc/recovery.fstab"))
    flags = fstab_lines(content(tree, "system/etc/twrp.flags"))
    mounts = set()
    for line in fstab:
        columns = line.split()
        if len(columns) < 5:
            problems.append("recovery.fstab: five columns expected: %s" % line)
            continue
        mounts.add(columns[1])
    for mount in ("/misc", "/data", "/metadata", "/cache", "/system", "/vendor"):
        if mount not in mounts:
            problems.append("recovery.fstab: no line for %s" % mount)
    mounts |= {line.split()[0] for line in flags}
    for mount in ("/boot", "/init_boot", "/vendor_boot", "/dtbo", "/external_sd"):
        if mount not in mounts:
            problems.append("no line for %s" % mount)
    for line in fstab + flags:
        if re.search(r"_b\b|slotselect", line):
            problems.append("could reach slot B: %s" % line)
        if "vbmeta" in line:
            problems.append("vbmeta is not for this recovery: %s" % line)
        if re.search(r"/dev/block/sd[a-z]", line):
            problems.append("fixed sd device, could be the phone's own storage: %s" % line)
    report.check("partitions", problems, "%d mount points" % len(mounts))


def check_slot(report, tree):
    problems = ["/%s could use slot B" % command(tree, p) for p in SLOT_PROGRAMS if command(tree, p)]
    problems += ["/%s could change the slot" % p for p in tree
                 if "android.hardware.boot" in p and not BOOT_CONTROL_LIBRARY.fullmatch(p)]
    # Looking for "_b" in the program would prove nothing, Android's own libraries inside it use that
    # text. scripts/ci/build.sh checks the source code of TWRP instead.
    if b"This TWRP only uses slot A" not in content(tree, "system/bin/recovery"):
        problems.append("the recovery program was built without the slot A patch")
    report.check("slot A only", problems, "no way to slot B")


def check_usb(report, tree):
    rules = content(tree, "init.recovery.usb.rc").decode()
    problems = ["init.recovery.usb.rc: %s is missing" % text for text in
                ("13200000.dwc3", "functions/ffs.mtp", "sys.usb.config=mtp,adb") if text not in rules]
    properties = content(tree, "prop.default").decode(errors="replace").splitlines()
    if "ro.debuggable=1" not in properties:
        problems.append("prop.default: ro.debuggable is not 1, adb would stay off")
    if "ro.adb.secure=1" in properties:
        problems.append("prop.default: ro.adb.secure is 1, adb would ask for a permission nobody can give")
    report.check("USB rules", problems, "adb, sideload and MTP on 13200000.dwc3")


def check_data_format(report, tree):
    properties = content(tree, "prop.default").decode(errors="replace").splitlines()
    problems = ["prop.default: %s is missing" % p for p in
                ("external_storage.casefold.enabled=1", "external_storage.projid.enabled=1") if p not in properties]
    report.check("format /data", problems, "same file system features as Samsung's")


def check_touch(report, tree, platform):
    firmware = "vendor/firmware/tsp/gt9895_a55x.bin"
    problems = [] if firmware in platform else ["/%s is not in the platform ramdisk" % firmware]
    folders = re.search(rb"^firmware_directories (.*)$", content(tree, "system/etc/ueventd.rc"), re.M)
    if not folders or b"/vendor/firmware/" not in folders.group(1).split():
        problems.append("ueventd does not look for firmware in /vendor/firmware/")
    report.check("touch firmware", problems, "/" + firmware)


def check_without_touch(report, tree):
    parts = (("system/bin/recovery", b"keynav_hold", "was built without the patch for the keys"),
             ("init.recovery.s5e8845.rc", b"/usb_control/usb_sl 0\n", "does not unlock USB keyboards"))
    problems = ["/%s %s" % (path, problem) for path, text, problem in parts if text not in content(tree, path)]
    report.check("without touch", problems, "volume keys and USB keyboard")


def check_touch_switch(report, tree):
    """The touch chip gets one supply from the display. It has to keep running while the display is
    off, and it only starts to send after the display power went off and on once."""
    check = b" 2>/dev/null > /sys/devices/platform/goodix_ts.0/esd_info\n"
    parts = (("system/bin/recovery", b"Display power off and on once", "was built without the patch for touch from the start"),
             ("system/bin/recovery", b"Touchscreen off by default", "was built with touch on from the start"),
             ("system/lib64/libminuitwrp.so", b"Found touchscreen", "cannot tell the touchscreen from the keys"),
             ("twres/portrait.xml", b'<data variable="tw_use_touch"/>', "has no box for the touchscreen in the settings"),
             ("twres/languages/en.xml", b'<string name="use_touch_chk">', "has no text for the box in the settings"),
             ("system/bin/postscreenblank.sh", b"echo 0" + check, "does not pause the check of the touch chip"),
             ("system/bin/postscreenunblank.sh", b"echo 1" + check, "does not resume the check of the touch chip"))
    problems = ["/%s %s" % (path, problem) for path, text, problem in parts if text not in content(tree, path)]
    problems += ["/%s switches the touch chip off, and after that it sends nothing" % path
                 for path in ("system/bin/postscreenblank.sh", "system/bin/postscreenunblank.sh")
                 if b"/sys/class/sec/tsp/enabled" in content(tree, path)]
    report.check("touch", problems, "off until it is switched on in the settings; the chip keeps running")


def check_services(report, tree):
    """Every program that an init file wants to run has to exist."""
    problems, services, started = [], set(), {}
    files = [p for p in tree if re.fullmatch(r"init\.recovery\..*\.rc|(system|vendor)/etc/init/(hw/)?[^/]*\.rc", p)]
    for path in files:
        for line in content(tree, path).decode(errors="replace").splitlines():
            words = line.split()
            if len(words) >= 3 and words[0] == "service":
                services.add(words[1])
                if words[1] not in OPTIONAL_SERVICES and not resolve(tree, words[2].lstrip("/")):
                    problems.append("/%s: %s does not exist (service %s)" % (path, words[2], words[1]))
            elif len(words) == 2 and words[0] in ("start", "restart"):
                started[words[1]] = path
    for name, path in started.items():
        if name not in services:
            problems.append("/%s starts the unknown service %s" % (path, name))
    report.check("init files", problems, "%d services" % len(services))


def needed_libraries(elf):
    """DT_NEEDED of a 64-bit ELF file, empty for static programs."""
    offset, = struct.unpack_from("<Q", elf, 32)
    size, count = struct.unpack_from("<HH", elf, 54)
    headers = [struct.unpack_from("<IIQQQQQQ", elf, offset + i * size) for i in range(count)]
    loads = [(h[3], h[2], h[5]) for h in headers if h[0] == 1]          # address, offset, size in file

    def at(address):
        return next(o + address - a for a, o, s in loads if a <= address < a + s)

    names, strings = [], None
    for h in headers:
        if h[0] != 2:                                                   # PT_DYNAMIC
            continue
        for i in range(h[5] // 16):
            tag, value = struct.unpack_from("<QQ", elf, h[2] + i * 16)
            if tag == 0:
                break
            if tag == 1:
                names.append(value)
            elif tag == 5:
                strings = at(value)
    return [elf[strings + n:elf.index(b"\0", strings + n)].decode() for n in names]


def check_libraries(report, tree):
    where = ("system/lib64/", "vendor/lib64/", "sbin/")
    programs = {p for p, n in tree.items() if n.is_file and n.data[:5] == b"\x7fELF\x02"} - UNUSED_PROGRAMS
    problems = []
    for path in sorted(programs):
        for library in needed_libraries(tree[path].data):
            if not any(resolve(tree, folder + library) for folder in where):
                problems.append("/%s needs %s" % (path, library))
    report.check("libraries", problems, "complete for %d programs and libraries" % len(programs))


def check_recovery(report, new):
    packed = new.fragment(RECOVERY).data
    recovery = imagelib.load_ramdisk(packed)    # refuses what the kernel would not unpack
    report.check("recovery ramdisk", [] if recovery else ["is empty"],
                 "%d bytes, %d files and folders (sha256 %s)" % (len(packed), len(recovery), hashlib.sha256(packed).hexdigest()[:16]))
    others = {f.label: imagelib.load_ramdisk(f.data) for f in new.fragments if f.type != RECOVERY}
    check_overlap(report, recovery, others)
    check_needed(report, recovery)
    check_partitions(report, recovery)
    check_slot(report, recovery)
    check_usb(report, recovery)
    check_touch(report, recovery, others["platform"])
    check_without_touch(report, recovery)
    check_touch_switch(report, recovery)
    check_data_format(report, recovery)
    check_services(report, recovery)
    check_libraries(report, recovery)


def run(stock_image, image, stock_sha256=STOCK_SHA256, modules=None, sums=None):
    """modules: {file name: content} of kernel modules the image may carry instead of Samsung's,
    sums: the text of their SHA256SUMS file."""
    report = Report()
    found = hashlib.sha256(stock_image).hexdigest()
    report.check("original", [] if found == stock_sha256 else ["this is not the vendor_boot of A556BXXSABYI1"],
                 "vendor_boot of A556BXXSABYI1")
    try:
        stock, new = imagelib.parse(stock_image), imagelib.parse(image)
        check_image(report, stock, new, len(image), modules, sums)
        check_recovery(report, new)
    except ImageError as e:
        report.check("readable", [str(e)], "")
    except (ValueError, LookupError, OverflowError, struct.error) as e:     # also text that is not UTF-8
        report.check("readable", ["a file in the image is damaged (%r)" % e], "")
    return report


def read_modules(folder):
    """The .ko files of a folder and the text of its SHA256SUMS file, if there is one."""
    modules, sums = {}, None
    for name in sorted(os.listdir(folder)):
        if name.endswith(".ko"):
            with open(os.path.join(folder, name), "rb") as f:
                modules[name] = f.read()
    if os.path.isfile(os.path.join(folder, "SHA256SUMS")):
        with open(os.path.join(folder, "SHA256SUMS")) as f:
            sums = f.read()
    return modules, sums


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("stock", help="vendor_boot.img of the installed firmware")
    ap.add_argument("image", help="the image to check")
    ap.add_argument("--modules", metavar="FOLDER", help="kernel modules the image carries instead of Samsung's")
    args = ap.parse_args()
    if args.modules is not None and not os.path.isdir(args.modules):
        ap.error("--modules: %r is not a folder" % args.modules)
    with open(args.stock, "rb") as f:
        stock = f.read()
    with open(args.image, "rb") as f:
        image = f.read()
    report = run(stock, image, STOCK_SHA256, *(read_modules(args.modules) if args.modules is not None else ()))
    print(report.text())
    sys.exit(0 if report.ok else 1)


if __name__ == "__main__":
    main()
