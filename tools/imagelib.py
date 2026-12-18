"""Read and write vendor_boot images (header version 4) and the ramdisks inside.

Layout, every part starts on a page boundary:

    header | all ramdisk fragments back to back | dtb | fragment table | bootconfig

Samsung's signature and the AVB footer behind the bootconfig are not part of the
image. An unlocked bootloader needs neither of them.
"""
import re
import stat
import struct
import subprocess
from dataclasses import dataclass

MAGIC = b"VNDRBOOT"
HEADER_SIZE = 2128
ENTRY_SIZE = 108
PLATFORM, RECOVERY, DLKM = 1, 2, 3
TYPE_NAMES = {PLATFORM: "platform", RECOVERY: "recovery", DLKM: "dlkm"}


class ImageError(Exception):
    """The file is not what it should be."""


@dataclass
class Fragment:
    type: int
    entry: bytes        # the table entry as stored, 108 bytes
    data: bytes         # the compressed ramdisk as stored

    @property
    def label(self):
        return TYPE_NAMES.get(self.type, "type %d" % self.type)


@dataclass
class VendorBoot:
    header: bytes       # 2128 bytes as stored
    page: int
    fragments: list
    dtb: bytes
    bootconfig: bytes
    content_size: int   # up to the end of the last page that is in use

    def fragment(self, kind):
        found = [f for f in self.fragments if f.type == kind]
        if len(found) != 1:
            raise ImageError("expected one %s ramdisk, found %d" % (TYPE_NAMES[kind], len(found)))
        return found[0]


def _round_up(size, page):
    return (size + page - 1) // page * page


def parse(image):
    if image[:8] != MAGIC or len(image) < HEADER_SIZE:
        raise ImageError("not a vendor_boot image")
    version, page = struct.unpack_from("<II", image, 8)
    ramdisk_size, = struct.unpack_from("<I", image, 24)
    header_size, dtb_size = struct.unpack_from("<II", image, 2096)
    table_size, entries, entry_size, bootconfig_size = struct.unpack_from("<IIII", image, 2112)
    if version != 4 or header_size != HEADER_SIZE or entry_size != ENTRY_SIZE:
        raise ImageError("unsupported vendor_boot header (version %d)" % version)
    if page not in (2048, 4096, 16384) or table_size != entries * ENTRY_SIZE:
        raise ImageError("damaged vendor_boot header")

    starts, pos = [], _round_up(HEADER_SIZE, page)
    for size in (ramdisk_size, dtb_size, table_size, bootconfig_size):
        starts.append(pos)
        pos += _round_up(size, page)
    ramdisk, dtb, table, bootconfig = starts
    if bootconfig + bootconfig_size > len(image):
        raise ImageError("the image is cut off")

    fragments, expected = [], 0
    for i in range(entries):
        entry = image[table + i * ENTRY_SIZE:table + (i + 1) * ENTRY_SIZE]
        size, offset, kind = struct.unpack_from("<III", entry)
        if offset != expected:
            raise ImageError("ramdisk fragment %d does not follow the one before" % i)
        expected += size
        fragments.append(Fragment(kind, entry, image[ramdisk + offset:ramdisk + offset + size]))
    if expected != ramdisk_size:
        raise ImageError("the fragment table does not cover the ramdisk section")
    return VendorBoot(image[:HEADER_SIZE], page, fragments, image[dtb:dtb + dtb_size],
                      image[bootconfig:bootconfig + bootconfig_size], pos)


def with_recovery(stock, recovery):
    """The stock image with another recovery ramdisk. Returns the bytes of the new image.

    Only numbers that depend on the size of the recovery ramdisk are changed. Everything
    else is copied from the stock image.
    """
    stock.fragment(RECOVERY)
    ramdisks, table = b"", b""
    for f in stock.fragments:
        data = recovery if f.type == RECOVERY else f.data
        table += struct.pack("<II", len(data), len(ramdisks)) + f.entry[8:]
        ramdisks += data
    header = bytearray(stock.header)
    struct.pack_into("<I", header, 24, len(ramdisks))
    parts = (bytes(header), ramdisks, stock.dtb, table, stock.bootconfig)
    return b"".join(p + bytes(_round_up(len(p), stock.page) - len(p)) for p in parts)


# ---------------------------------------------------------------- ramdisks

@dataclass
class Node:
    mode: int
    uid: int
    gid: int
    data: bytes         # content of a file, target of a link

    @property
    def is_dir(self):
        return stat.S_ISDIR(self.mode)

    @property
    def is_file(self):
        return stat.S_ISREG(self.mode)

    @property
    def is_link(self):
        return stat.S_ISLNK(self.mode)

    @property
    def target(self):
        return self.data.decode()


LZ4_LEGACY = b"\x02\x21\x4c\x18"
LZ4_BLOCK = 8 << 20     # what "lz4 -l" puts into one block, and all the room the kernel has for one


def decompress(data):
    """Samsung and TWRP both use the legacy LZ4 format for ramdisks.

    The kernel knows no other format. It reads block after block, a length and that many bytes,
    until the ramdisk ends. So nothing else may be in here, even if the lz4 command would skip it:
    the kernel would stop there, and the ramdisks behind this one would be lost.
    """
    if data[:4] != LZ4_LEGACY:
        raise ImageError("the ramdisk is not legacy LZ4 (%s)" % data[:4].hex())
    blocks, pos = [], 4
    while pos < len(data):
        size, = struct.unpack_from("<I", data + bytes(4), pos)
        block = data[pos + 4:pos + 4 + size]
        if size == 0 or len(block) != size:
            raise ImageError("the LZ4 ramdisk has something else than blocks at offset %d" % pos)
        run = subprocess.run(["lz4", "-dc"], input=LZ4_LEGACY + data[pos:pos + 4] + block, capture_output=True, check=False)
        if run.returncode or not run.stdout:
            raise ImageError("lz4 cannot unpack the block at offset %d of the ramdisk: %s"
                             % (pos, run.stderr.decode(errors="replace").strip()))
        if len(run.stdout) > LZ4_BLOCK:
            raise ImageError("the LZ4 block at offset %d unpacks to more than 8 MiB" % pos)
        blocks.append(run.stdout)
        pos += 4 + size
    if not blocks:
        raise ImageError("the LZ4 ramdisk is empty")
    return b"".join(blocks)


@dataclass
class Entry:
    name: str           # as stored
    fields: tuple       # the 13 numbers of the header: 1 mode, 2 uid, 3 gid, 5 time, 6 size of the data
    data: bytes
    raw: bytes          # the whole entry as stored, with its padding

    @property
    def path(self):
        """Without a leading slash or "./"."""
        return "/".join(p for p in self.name.split("/") if p not in ("", "."))


CPIO_HEADER = re.compile(rb"070701[0-9A-Fa-f]{104}")    # the kernel reads nothing else as numbers


def cpio_entries(archive):
    """The entries of a newc archive in their order, the trailer last, and the bytes behind it."""
    entries, pos = [], 0
    while True:
        header = archive[pos:pos + 110]
        if not CPIO_HEADER.fullmatch(header):
            raise ImageError("damaged cpio archive at offset %d" % pos)
        fields = tuple(int(header[6 + 8 * i:14 + 8 * i], 16) for i in range(13))
        stored = archive[pos + 110:pos + 110 + fields[11]]
        start = _round_up(pos + 110 + fields[11], 4)
        end = _round_up(start + fields[6], 4)
        if start + fields[6] > len(archive):
            raise ImageError("the cpio archive is cut off")
        try:
            if stored[-1:] != b"\0" or b"\0" in stored[:-1]:
                raise ValueError
            name = stored[:-1].decode()
        except ValueError:                      # also a name that is not UTF-8
            raise ImageError("damaged name in the cpio archive at offset %d" % pos) from None
        entries.append(Entry(name, fields, archive[start:start + fields[6]], archive[pos:end]))
        pos = end
        if name == "TRAILER!!!":
            return entries, archive[pos:]


def read_archive(archive):
    """The entries of a ramdisk as the kernel unpacks it: one archive, then nothing but zeros, and
    a length that is a multiple of 4. Otherwise the kernel refuses the ramdisk that follows."""
    entries, rest = cpio_entries(archive)
    if rest.strip(b"\0"):
        raise ImageError("other data behind the end of the cpio archive")
    if len(rest) % 4:
        raise ImageError("the length of the cpio archive is no multiple of 4")
    return entries


def read_cpio(archive):
    """All entries of a newc archive as {path: Node}, without a leading slash."""
    return {e.path: Node(e.fields[1], e.fields[2], e.fields[3], e.data) for e in read_archive(archive)[:-1] if e.path}


def load_ramdisk(data):
    return read_cpio(decompress(data))
