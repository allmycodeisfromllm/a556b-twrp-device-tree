"""Read and write vendor_boot images (header version 4) and the ramdisks inside.

Layout, every part starts on a page boundary:

    header | all ramdisk fragments back to back | dtb | fragment table | bootconfig

Samsung's signature and the AVB footer behind the bootconfig are not part of the
image. An unlocked bootloader needs neither of them.
"""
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


def decompress(data):
    """Samsung and TWRP both use the legacy LZ4 format for ramdisks."""
    if data[:4] != b"\x02\x21\x4c\x18":
        raise ImageError("the ramdisk is not legacy LZ4 (%s)" % data[:4].hex())
    run = subprocess.run(["lz4", "-dc"], input=data, capture_output=True, check=False)
    if run.returncode or not run.stdout:
        raise ImageError("lz4 cannot unpack the ramdisk: %s" % run.stderr.decode(errors="replace").strip())
    return run.stdout


def read_cpio(archive):
    """All entries of a newc archive as {path: Node}, without a leading slash."""
    nodes, pos = {}, 0
    while True:
        if archive[pos:pos + 6] not in (b"070701", b"070702"):
            raise ImageError("damaged cpio archive at offset %d" % pos)
        field = [int(archive[pos + 6 + 8 * i:pos + 14 + 8 * i], 16) for i in range(13)]
        _ino, mode, uid, gid, _links, _time, size = field[:7]
        name_size = field[11]
        name = archive[pos + 110:pos + 110 + name_size - 1].decode()
        start = _round_up(pos + 110 + name_size, 4)
        if name == "TRAILER!!!":
            return nodes
        path = "/".join(p for p in name.split("/") if p not in ("", "."))
        if path:
            nodes[path] = Node(mode, uid, gid, archive[start:start + size])
        pos = _round_up(start + size, 4)


def load_ramdisk(data):
    return read_cpio(decompress(data))
