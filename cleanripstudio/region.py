"""Write a copy of an ISO with another region code.

The console compares one number on the disc with its own region. It is outside
the encrypted partitions, so it can be changed without touching the game. Only
this lock changes: the language, the game ID and the content stay the same, so
the copy is not the other region's release and is never in Redump itself.
"""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from . import dump as dumps
from . import merge
from .dump import DiscHeader, DumpError, part_number, read_header, simple_name
from .merge import Cancelled, HashMismatch, Hasher, Progress, Result, file_stamp
from .online import RedumpResult, check_redump

#######################
# Where the region is #
#######################

OFFSETS = {"wii": 0x4E000, "gc": 0x458}
REGIONS = {
    "wii": {0: "Japan", 1: "USA", 2: "Europe", 4: "Korea"},
    "gc": {0: "Japan", 1: "USA", 2: "Europe"},
}


#####################
# Discs and results #
#####################

@dataclass
class Disc:
    path: Path
    header: DiscHeader
    size: int
    code: int

    @property
    def offset(self) -> int:
        return OFFSETS[self.header.system]

    @property
    def region(self) -> str:
        return REGIONS[self.header.system][self.code]

    @property
    def targets(self) -> dict[int, str]:
        """The regions it can be changed to."""
        return {k: v for k, v in REGIONS[self.header.system].items() if k != self.code}

    @property
    def notice(self) -> str:
        text = ("Only the region lock changes: the language and the game content stay the same. "
                "The copy is no longer an original Redump dump. It is for emulators and loaders.")
        if self.header.system == "wii":
            text += (" On a real Wii, never accept a system update from a disc converted from "
                     "another region: it can damage the console.")
        return text

    def suggested_path(self, code: int) -> Path:
        title = simple_name(self.path.stem) or self.header.game_id
        return self.path.with_name(f"{title} ({self.targets[code]} region).iso")


@dataclass
class Conversion:
    iso: Path
    hashes: dict[str, str]  # of the copy as it is
    original_hashes: dict[str, str]  # of the copy with the old region put back
    original_redump: RedumpResult
    copy_redump: RedumpResult


###################
# Reading the ISO #
###################

def read_disc(path: Path) -> Disc:
    """Read an ISO's region, or raise DumpError if it cannot be converted."""
    path = Path(path)
    try:
        size = path.stat().st_size
        header = read_header(path)
        if not header.system:
            raise DumpError("This file is not a Wii or GameCube ISO.")
        if size not in dumps.DISC_SIZES:
            raise DumpError("This is not a complete ISO. Merge split parts first; "
                            "WBFS, RVZ, and other compressed files do not work.")
        with open(path, "rb") as f:
            f.seek(OFFSETS[header.system])
            code = int.from_bytes(f.read(4), "big")
    except OSError as error:
        raise DumpError(f"Cannot read the ISO: {error.strerror or error}") from error
    if code not in REGIONS[header.system]:
        raise DumpError(f"This disc has an unknown region ({code}), so it was left alone.")
    return Disc(path, header, size, code)


########################
# Copying and checking #
########################

def _replace(block: bytes, position: int, offset: int, new: bytes) -> bytes:
    """Return the block with new bytes at a file offset, if it contains that offset."""
    start, end = max(offset, position), min(offset + len(new), position + len(block))
    if start >= end:
        return block
    changed = bytearray(block)
    changed[start - position:end - position] = new[start - offset:end - offset]
    return bytes(changed)


def _copy(disc: Disc, temp: Path, new: bytes, hasher: Hasher | None, progress: Progress,
          cancel: Event) -> None:
    done = 0
    with open(disc.path, "rb") as source, open(temp, "wb") as out, ThreadPoolExecutor(3) as pool:
        while block := source.read(merge.CHUNK):
            if cancel.is_set():
                raise Cancelled
            jobs = hasher.add(pool, block) if hasher else []
            out.write(_replace(block, done, disc.offset, new))
            for job in jobs:
                job.result()
            done += len(block)
            progress("merge", done / disc.size)
        out.flush()
        os.fsync(out.fileno())
    if done != disc.size or temp.stat().st_size != disc.size:
        raise DumpError("The copy has the wrong size.")


def _read_back(disc: Disc, temp: Path, progress: Progress,
               cancel: Event) -> tuple[dict[str, str], dict[str, str]]:
    """Hash the copy as it is, and as it would be with the old region."""
    real, restored, done = Hasher(), Hasher(), 0
    old = disc.code.to_bytes(4, "big")
    progress("verify", 0)
    with open(temp, "rb") as f, ThreadPoolExecutor(6) as pool:
        while block := f.read(merge.CHUNK):
            if cancel.is_set():
                raise Cancelled
            for job in (real.add(pool, block)
                        + restored.add(pool, _replace(block, done, disc.offset, old))):
                job.result()
            done += len(block)
            progress("verify", done / disc.size)
    return real.hashes, restored.hashes


#################
# The whole job #
#################

def convert(source: Path, code: int, target: Path,
            progress: Progress = lambda stage, value: None, cancel: Event | None = None,
            overwrite: bool = False, online: bool = True,
            merged: Result | None = None) -> Conversion:
    """Write a copy of the ISO with another region. The source is only ever read.

    Pass the result of a merge to reuse its hashes, if that ISO is the source.
    """
    cancel = cancel or Event()
    progress("merge", 0)
    disc, target = read_disc(source), Path(target)
    if code == disc.code:
        raise DumpError(f"The region already is {disc.region}.")
    if code not in disc.targets:
        raise DumpError(f"{disc.header.system_name} discs do not have this region.")
    if target.suffix.lower() != ".iso" or part_number(target) is not None:
        raise DumpError("The name of the copy must end with .iso and cannot be a .part file.")
    temp = target.with_name(target.name + ".partial")
    for path in (target, temp):
        if path.exists() and path.samefile(disc.path):
            raise DumpError("The copy cannot replace the original ISO. Choose another name.")
    if target.exists() and not overwrite:
        raise DumpError(f"{target.name} already exists.")
    merge.check_folder(target.parent, disc.size)

    try:
        stamp = file_stamp(disc.path)
        known = (merged.hashes if merged and merged.stamp == stamp
                 and merged.iso.samefile(disc.path) else None)
        hasher = None if known else Hasher()
        _copy(disc, temp, code.to_bytes(4, "big"), hasher, progress, cancel)
        if file_stamp(disc.path) != stamp:
            raise DumpError("The original ISO was changed by another program. Try again.")
        real, restored = _read_back(disc, temp, progress, cancel)
        if restored != (known or hasher.hashes) or read_disc(temp).code != code:
            raise HashMismatch("The copy has errors, so it was deleted. "
                               "The original ISO was not changed.")
        progress("redump", 0)
        lookups = [check_redump(hashes, disc.header.system, disc.path.parent, online)
                   for hashes in (restored, real)]
        if cancel.is_set():
            raise Cancelled
        temp.replace(target)
        progress("redump", 1)
        return Conversion(target, real, restored, *lookups)
    except OSError as error:
        raise DumpError(f"Read or write error: {error.strerror or error}") from error
    finally:
        temp.unlink(missing_ok=True)
