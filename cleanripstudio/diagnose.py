"""Find where a dump is damaged.

A Wii disc carries its own checksums. Every partition is made of sectors of 32 KB:
1 KB of SHA-1 hashes, then 31 KB of data. The hashes of a sector are covered by those
of its group, up to a table in front of the partition (H3), and that table by the TMD.
So each KB of a partition can be checked without knowing what the disc should contain.

The sectors are encrypted. nodtool writes a decrypted copy to check, and the copy is
deleted afterwards. GameCube discs have no such checksums.

Layout: https://wiibrew.org/wiki/Wii_disc
"""

from __future__ import annotations

import re
import struct
from dataclasses import dataclass, field
from hashlib import sha1
from pathlib import Path
from threading import Event
from typing import BinaryIO

from . import export
from .dump import Dump, DumpError, plural
from .merge import Cancelled, Progress, check_folder

######################################################################
# Layout of a Wii partition                                          #
# A group is 64 sectors. A sector is 32 blocks of 1 KB; the first    #
# block holds the hashes: H0 of its data, H1 of 8 sectors, H2 of 64. #
######################################################################

BLOCK, SECTOR = 0x400, 0x8000
GROUP = 64 * SECTOR
HASH = 20
H0, H1, H2 = slice(0, 31 * HASH), slice(0x280, 0x280 + 8 * HASH), slice(0x340, 0x340 + 8 * HASH)
H3_SIZE = 0x18000
SHOWN = 10
NEAR = 0x100000  # damage closer than this is shown as one place


###########
# Results #
###########

@dataclass
class Place:
    """Damaged data. What is close together counts as one place."""
    start: int  # in the whole disc
    end: int
    bad: int  # bytes that fail their checksum
    files: list[str] = field(default_factory=list)  # the parts it is in
    offset: int = 0  # in the first of them


@dataclass
class Diagnosis:
    size: int
    checked: int  # bytes that have checksums on the disc
    places: list[Place] = field(default_factory=list)

    @property
    def bad(self) -> int:
        return sum(place.bad for place in self.places)

    @property
    def coverage(self) -> float:
        return self.checked / self.size


@dataclass
class Partition:
    start: int
    data: int
    size: int
    h3: bytes  # b"" if the table itself is damaged
    h3_at: int


########################
# What can be examined #
########################

def why_not(dump: Dump) -> str:
    """Why this dump cannot be examined, or ""."""
    if dump.kind != "ISO":
        return "Only an ISO can be examined. Restore the ISO of this game first."
    if dump.header.system == "gc":
        return "GameCube discs have no checksums inside, so the damage cannot be located."
    if dump.header.system != "wii":
        return "The start of the first file is damaged, or this is not a Wii disc."
    if dump.parts_deleted:
        return "The parts of this dump were deleted."
    if errors := dump.problems()[0]:
        return " ".join(errors)
    if len(dump.parts) > 1:
        # nodtool finds the other parts by name.
        base = re.sub(r"\.part0\.iso$", "", dump.parts[0].name, flags=re.I)
        extension = dump.parts[0].suffix
        if [p.name for p in dump.parts[1:]] != [f"{base}.part{n}{extension}"
                                                for n in range(1, len(dump.parts))]:
            return "The parts need their original names: GAME.part0.iso, GAME.part1.iso..."
        if len({p.parent for p in dump.parts}) > 1:
            return "The parts must be in the same folder."
    elif name := export.stray_part(dump.parts[0]):
        return export.stray_message(name)
    return ""


#######################
# Checking the hashes #
#######################

def _read(image: BinaryIO, offset: int, size: int) -> bytes:
    image.seek(offset)
    return image.read(size)


def _partitions(image: BinaryIO, size: int) -> tuple[list[Partition], list[tuple[int, int]]]:
    """The partitions, and the damage found in their tables."""
    found, bad = [], []
    for count, table in struct.iter_unpack(">II", _read(image, 0x40000, 32)):
        if count > 64:
            raise DumpError("The list of partitions is damaged. It is at the start of the disc.")
        for start, _kind in struct.iter_unpack(">II", _read(image, table * 4, count * 8)):
            start *= 4
            head = _read(image, start + 0x2A4, 0x1C)
            if len(head) < 0x1C:
                raise DumpError("A partition starts after the end of the files. "
                                "The last part is missing or incomplete.")
            _tmd_size, tmd, _, _, h3, data, data_size = struct.unpack(">7I", head)
            table_at = start + h3 * 4
            h3_data = _read(image, table_at, H3_SIZE)
            # The TMD holds the hash of the whole table.
            if sha1(h3_data).digest() != _read(image, start + tmd * 4 + 0x1F4, HASH):
                bad.append((table_at, table_at + H3_SIZE))
                h3_data = b""
            data = start + data * 4
            found.append(Partition(start, data, min(data_size * 4, size - data), h3_data,
                                   table_at))
    return found, bad


def _check_group(group: memoryview, h3: bytes) -> list[tuple[int, int]]:
    """The damaged ranges in up to 64 sectors."""
    bad = []
    for n in range(len(group) // SECTOR):
        at = n * SECTOR
        head = group[at:at + BLOCK]
        h0, h1, h2 = head[H0], head[H1], head[H2]
        row, column = divmod(n, 8)
        if sha1(h0).digest() != h1[column * HASH:(column + 1) * HASH]:
            bad.append((at, at + SECTOR))  # these hashes prove nothing about the data
            continue
        if (sha1(h1).digest() != h2[row * HASH:(row + 1) * HASH]
                or (h3 and sha1(h2).digest() != h3)):
            bad.append((at, at + BLOCK))
        data = range(at + BLOCK, at + SECTOR, BLOCK)
        hashes = [sha1(group[o:o + BLOCK]).digest() for o in data]
        if b"".join(hashes) != h0:
            bad += [(o, o + BLOCK) for i, o in enumerate(data)
                    if hashes[i] != h0[i * HASH:(i + 1) * HASH]]
    return bad


@dataclass
class Examined:
    """Places in the disc as (start, end)."""
    covered: list[tuple[int, int]]  # they have checksums
    bad: list[tuple[int, int]]  # their checksums are wrong


def _examine(path: Path, progress: Progress, cancel: Event) -> Examined:
    """Check the partitions of a decrypted ISO that still has its hashes."""
    size = path.stat().st_size
    with open(path, "rb") as image:
        partitions, bad = _partitions(image, size)
        total = sum(p.size for p in partitions)
        if not total:
            raise DumpError("No partitions were found. The start of the disc is damaged.")
        done = 0
        for part in partitions:
            for number, start in enumerate(range(0, part.size, GROUP)):
                if cancel.is_set():
                    raise Cancelled
                group = _read(image, part.data + start, min(GROUP, part.size - start))
                bad += [(part.data + start + a, part.data + start + b) for a, b in _check_group(
                    memoryview(group), part.h3[number * HASH:(number + 1) * HASH])]
                done += len(group)
                progress("diagnose", done / total)
    covered = [(p.h3_at, p.h3_at + H3_SIZE) for p in partitions]
    covered += [(p.data, p.data + p.size) for p in partitions]
    return Examined(covered, sorted(bad))


def check_image(path: Path, progress: Progress, cancel: Event) -> Diagnosis:
    """The damaged places of a decrypted ISO."""
    return _places(path.stat().st_size, _examine(path, progress, cancel))


def _places(size: int, found: Examined) -> Diagnosis:
    result = Diagnosis(size, sum(end - start for start, end in found.covered))
    for start, end in found.bad:
        if result.places and start - result.places[-1].end <= NEAR:
            result.places[-1].end = end
            result.places[-1].bad += end - start
        else:
            result.places.append(Place(start, end, end - start))
    return result


#################
# The whole job #
#################

def examine(dump: Dump, folder: Path, progress: Progress, cancel: Event) -> Examined:
    """Check every checksum in a Wii dump. The folder holds the decrypted copy for a while."""
    if reason := why_not(dump):
        raise DumpError(reason)
    if not export.tool_ready():
        raise DumpError("nodtool is missing. Download it first.")
    check_folder(folder, dump.size)
    temp = Path(folder) / f".{dump.header.game_id}-diagnosis.partial.iso"
    try:
        try:
            export.run_tool(["convert", "--decrypt", str(dump.parts[0].resolve()),
                             str(temp.resolve())], "decrypt", dump.size, progress, cancel)
        except export.ToolError as error:
            raise DumpError("The disc could not be decrypted, so its start is probably damaged. "
                            f"({error})") from error
        return _examine(temp, progress, cancel)
    finally:
        temp.unlink(missing_ok=True)


def diagnose(dump: Dump, folder: Path, progress: Progress = lambda stage, value: None,
             cancel: Event | None = None) -> Diagnosis:
    """Find the damage in a Wii dump and the files it is in."""
    try:
        result = _places(dump.size, examine(dump, folder, progress, cancel or Event()))
    except OSError as error:
        raise DumpError(f"Read or write error: {error.strerror or error}") from error
    for place in result.places:
        before = 0
        for path, size in zip(dump.parts, dump.part_sizes):
            if place.start < before + size and place.end > before:
                if not place.files:
                    place.offset = place.start - before
                place.files.append(path.name)
            before += size
    return result


####################
# Results in words #
####################

def data_size(value: int) -> str:
    return f"{value / 1024**2:,.1f} MB" if value >= 1024**2 else f"{value / 1024:.0f} KB"


def describe(result: Diagnosis) -> tuple[str, list[str], str]:
    """A headline, one line for each damaged place, and what to do."""
    places = result.places
    if not places:
        rest = result.size - result.checked
        return ("The Game Data Is Intact", [],
                f"Everything that has checksums on the disc is correct: {result.coverage:.1%} of "
                f"it. The difference is in the other {data_size(rest)}, which are mostly unused "
                "space and headers. Dump the disc again to get a perfect copy.")
    lines = [f"{p.files[0]}, at {p.offset / 1024**2:,.1f} MB: {data_size(p.bad)} damaged"
             for p in places[:SHOWN]]
    if len(places) > SHOWN:
        lines.append(f"... and {len(places) - SHOWN} more places")
    if result.bad > result.checked / 2:
        return ("Most of the Disc Fails Its Checksums", lines[:1],
                "A few scratches cannot cause this. Some data is missing, or the files are from "
                "different dumps or in the wrong order. Copy all of them from the SD card "
                "again, or dump the disc again.")
    files = list(dict.fromkeys(name for p in places for name in p.files))
    return (f"{plural(len(places), 'Damaged Place')}, {data_size(result.bad)} in Total", lines,
            f"If this is a copy from the SD card, copy {', '.join(files)} again and try once "
            "more. If the damage remains, clean the disc and dump it again.")
