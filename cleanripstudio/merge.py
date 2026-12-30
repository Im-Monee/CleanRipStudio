"""Join the parts, verify the ISO against dumpinfo, then look it up in Redump."""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import zlib
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from threading import Event
from typing import Callable

from .dump import Dump, DumpError, gigabytes, part_number, simple_name
from .online import RedumpResult, check_redump

##########
# Limits #
##########

CHUNK = 8 * 1024 * 1024
FAT32_LIMIT = 4 * 1024**3 - 1
Progress = Callable[[str, float], None]  # stage ("merge", "verify", "redump"), 0..1


######################
# Results and errors #
######################

class Cancelled(Exception):
    pass


class HashMismatch(DumpError):
    """The finished ISO differs from what it should be."""


class OutputError(DumpError):
    """This folder cannot take the ISO, but another one could."""


@dataclass
class Result:
    iso: Path
    hashes: dict[str, str]
    dumpinfo_match: bool | None  # None when there was nothing to compare with
    redump: RedumpResult = field(default_factory=lambda: RedumpResult("unavailable"))
    parts: tuple[Path, ...] = ()  # the files it was made from
    stamp: tuple[int, int] = (0, 0)  # shows later whether the ISO was changed

    @property
    def perfect(self) -> bool:
        return self.dumpinfo_match is True and self.redump.status == "match"


######################
# Where the ISO goes #
######################

def file_stamp(path: Path) -> tuple[int, int]:
    stat = path.stat()
    return stat.st_size, stat.st_mtime_ns


def output_path(dump: Dump, folder: Path) -> Path:
    if dump.check_only:
        return dump.parts[0]
    return Path(folder) / f"{dump.iso_name or dump.title}.iso"


def is_in_place(dump: Dump, folder: Path) -> bool:
    """True if the dump is one whole ISO that already is the final file."""
    return (len(dump.parts) == 1 and part_number(dump.parts[0]) is None
            and output_path(dump, folder).resolve() == dump.parts[0].resolve())


def _filesystem(folder: Path) -> str:
    folder = folder.resolve()
    if sys.platform == "win32":
        import ctypes
        name = ctypes.create_unicode_buffer(64)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            folder.anchor, None, 0, None, None, None, name, 64)
        return name.value.lower() if ok else ""
    try:
        lines = Path("/proc/mounts").read_text("utf-8", "replace").splitlines()
    except OSError:
        return ""
    best, kind = "", ""
    for line in lines:
        fields = line.split()
        mount = fields[1].replace("\\040", " ")
        if folder.is_relative_to(mount) and len(mount) >= len(best):
            best, kind = mount, fields[2]
    return kind.lower()


def check_folder(folder: Path, size: int, reserved: dict[int, int] | None = None) -> None:
    """Raise OutputError if a file of this size cannot be written to this folder.

    reserved holds the bytes that other jobs will need, for each drive (st_dev).
    """
    folder = Path(folder)
    probe = folder / ".cleanripstudio.tmp"
    try:
        folder.mkdir(parents=True, exist_ok=True)
        free = shutil.disk_usage(folder).free
        # Only a real write shows a locked SD card or a protected folder.
        with open(probe, "wb"):
            pass
        probe.unlink()
        size_needed = size + (reserved or {}).get(folder.stat().st_dev, 0)
    except OSError as error:
        raise OutputError(f"Cannot write to {folder}: {error.strerror or error}.") from error
    if size > FAT32_LIMIT and _filesystem(folder) in ("vfat", "msdos", "fat32", "fat"):
        raise OutputError("This drive is FAT32, which cannot hold files over 4 GB.")
    if free < size_needed:
        raise OutputError(
            f"Not enough free space: {gigabytes(size_needed)} needed, {gigabytes(free)} free.")


def check_output(dump: Dump, folder: Path, reserved: dict[int, int] | None = None) -> None:
    """Raise OutputError if the ISO cannot be written to this folder."""
    if is_in_place(dump, folder):
        return  # nothing is written
    if output_path(dump, folder).resolve() in [p.resolve() for p in dump.parts]:
        raise OutputError("The ISO would overwrite the original dump.")
    check_folder(folder, dump.size, reserved)


#######################
# Writing and hashing #
#######################

def _join(dump: Dump, target: Path, progress: Progress, cancel: Event) -> None:
    total, done = dump.size, 0
    with open(target, "wb") as out:
        for part in dump.parts:
            with open(part, "rb") as source:
                while block := source.read(CHUNK):
                    if cancel.is_set():
                        raise Cancelled
                    out.write(block)
                    done += len(block)
                    progress("merge", done / total)
        out.flush()
        os.fsync(out.fileno())
    if done != total or target.stat().st_size != total:
        raise DumpError("The merged file has the wrong size. Check the SD card and try again.")


class Hasher:
    """CRC32, MD5 and SHA-1 of the same data."""

    def __init__(self) -> None:
        self.crc32 = 0
        self.md5 = hashlib.md5(usedforsecurity=False)
        self.sha1 = hashlib.sha1(usedforsecurity=False)

    def _crc(self, block: bytes) -> None:
        self.crc32 = zlib.crc32(block, self.crc32)

    def add(self, pool: ThreadPoolExecutor, block: bytes) -> list[Future]:
        """Start hashing a block. Wait for the jobs before adding the next one."""
        return [pool.submit(work, block)
                for work in (self._crc, self.md5.update, self.sha1.update)]

    @property
    def hashes(self) -> dict[str, str]:
        return {"crc32": f"{self.crc32:08x}", "md5": self.md5.hexdigest(),
                "sha1": self.sha1.hexdigest()}


def hash_file(path: Path, progress: Progress, cancel: Event) -> dict[str, str]:
    total, done, hasher = path.stat().st_size, 0, Hasher()
    progress("verify", 0)
    with open(path, "rb") as f, ThreadPoolExecutor(3) as pool:
        while block := f.read(CHUNK):
            if cancel.is_set():
                raise Cancelled
            for job in hasher.add(pool, block):
                job.result()
            done += len(block)
            progress("verify", done / total)
    return hasher.hashes


########################################################################
# The whole job                                                        #
# Write to a .partial file, verify it, and only then give it its name. #
########################################################################

def run(dump: Dump, folder: Path, progress: Progress = lambda stage, value: None,
        cancel: Event | None = None, overwrite: bool = False, online: bool = True) -> Result:
    """Merge a dump. The original files are only ever read.

    The ISO gets its final name only once it matches dumpinfo, and Redump is
    looked up only after that.
    """
    cancel = cancel or Event()
    if dump.parts_deleted:
        raise DumpError("The parts of this dump were deleted.")
    errors, _ = dump.problems()
    if errors:
        raise DumpError(" ".join(errors))
    progress("merge", 0)
    in_place = is_in_place(dump, folder)
    check_output(dump, folder)
    final = output_path(dump, folder)
    if final.exists() and not overwrite and not in_place:
        raise DumpError(f"{final.name} already exists in the output folder.")

    # In place there is no unfinished copy: the ISO is read and never touched.
    temp = None if in_place else final.with_name(final.name + ".partial")
    try:
        if temp:
            _join(dump, temp, progress, cancel)
        hashes = hash_file(temp or final, progress, cancel)
        expected = dump.info.hashes if dump.info else {}
        wrong = [k for k, v in expected.items() if hashes[k] != v]
        if wrong:
            names = ", ".join({"crc32": "CRC32", "md5": "MD5", "sha1": "SHA-1"}[k] for k in wrong)
            raise HashMismatch(
                f"The ISO does not match the dumpinfo file ({names} differ)"
                + (", so it was deleted. Your original parts are untouched." if temp
                   else ". The file was not changed.")
                + " Copy the dump again from the SD card, or dump the disc again."
            )
        progress("redump", 0)
        redump = check_redump(hashes, dump.header.system, dump.folder, online)
        if cancel.is_set():
            raise Cancelled
        if temp:
            if redump.status == "match" and simple_name(redump.name) and not dump.iso_name:
                better = final.with_name(simple_name(redump.name) + ".iso")
                # Never replace a file the user was not asked about.
                if better != final and not better.exists():
                    final = better
            temp.replace(final)
        progress("redump", 1)
        return Result(final, hashes, True if expected else None, redump,
                      tuple(dump.parts), file_stamp(final))
    except OSError as error:
        raise DumpError(f"Read or write error: {error.strerror or error}") from error
    finally:
        if temp:
            temp.unlink(missing_ok=True)


#####################################################################
# Deleting the parts                                                #
# The only code that deletes files of the user. Any doubt means no. #
#####################################################################

def deletable_parts(dump: Dump, result: Result) -> list[Path]:
    """The .part files that are safe to delete after this merge, or nothing at all.

    Safe means: the ISO matches dumpinfo and Redump, it is still there with the
    right size, and every file is a numbered part of this very dump.
    """
    if dump.parts_deleted or not result.perfect or result.parts != tuple(dump.parts):
        return []
    names = {f"{dump.name}.part{n}.iso".lower() for n in range(len(dump.parts))}
    if {p.name.lower() for p in dump.parts} != names:
        return []
    try:
        if not result.iso.is_file() or file_stamp(result.iso) != result.stamp:
            return []
        if result.stamp[0] != dump.size or any(result.iso.samefile(p) for p in dump.parts):
            return []
    except OSError:
        return []
    return list(dump.parts)


def delete_parts(dump: Dump, result: Result) -> list[str]:
    """Delete the parts for good. Return one line for each file that is still there."""
    parts = deletable_parts(dump, result)
    if not parts:
        raise DumpError("The parts were kept: it is not certain that the ISO replaces them.")
    failed = []
    for part in parts:
        try:
            part.unlink()
            dump.parts_deleted = True
        except OSError as error:
            failed.append(f"{part.name}: {error.strerror or error}")
    return failed
