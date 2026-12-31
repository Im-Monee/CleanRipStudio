"""Make one good ISO from two or more damaged dumps of the same disc.

The dumps are compared in blocks of 32 KB. Where they differ, the right block is found in
one of two ways:

* The checksums inside a Wii disc say which dump is right (see diagnose.py). A sector is
  encrypted on its own, so it can be taken from another dump as it is.
* The rest of a Wii disc and all of a GameCube disc have no checksums. There, the possible
  combinations are tried until the whole disc is one that Redump knows. That is fast
  because of a property of CRC32: the effect of each change on the result can be calculated
  once, and the effects of several changes are just combined with XOR.
"""

from __future__ import annotations

import os
import zlib
from dataclasses import dataclass, field
from hashlib import sha1
from math import prod
from pathlib import Path
from threading import Event

from . import diagnose, export, records
from .dump import Dump, DumpError, plural, safe_name
from .merge import (CHUNK, Cancelled, OutputError, Progress, Result, check_folder, file_stamp,
                    hash_file)
from .online import check_redump, discs_of_size

BLOCK = diagnose.SECTOR
MOST_COMBINATIONS = 1 << 20
MOST_TRIES = 8  # each one reads the whole ISO
DIFFERENT_DISCS = 16  # two dumps of one disc cannot both be right where they differ
UNKNOWN, GOOD, BAD = 0, 1, 2


######################
# Results and errors #
######################

class NotRepairable(DumpError):
    """These dumps are not enough."""


@dataclass
class Repair:
    result: Result
    taken: list[tuple[str, int]] = field(default_factory=list)  # each dump, and bytes used from it
    unsure: int = 0  # places where nothing tells which dump is right


@dataclass
class Run:
    """Neighboring blocks that are taken from the same dump."""
    blocks: list[int]
    options: list[int]  # dumps that may be right; the first is used until one is proven


##########################################################
# CRC32 of a change                                      #
# Numbers are polynomials modulo 2, in zlib's bit order. #
##########################################################

def _multiply(a: int, b: int) -> int:
    result = 0
    for bit in range(31, -1, -1):
        if a >> bit & 1:
            result ^= b
        b = b >> 1 ^ (0xEDB88320 if b & 1 else 0)
    return result


def _shift(crc: int, count: int) -> int:
    """The effect of a change with this many bytes after it."""
    power = 1 << 23  # x^8: one byte
    while count:
        if count & 1:
            crc = _multiply(crc, power)
        power = _multiply(power, power)
        count >>= 1
    return crc


#####################
# Reading the dumps #
#####################

class Source:
    """The parts of a dump, read as one file."""

    def __init__(self, dump: Dump):
        self.files = []
        self.sizes = dump.part_sizes
        try:
            for part in dump.parts:
                self.files.append(open(part, "rb"))  # noqa: SIM115  (closed in close)
        except OSError:
            self.close()
            raise

    def close(self) -> None:
        for file in self.files:
            file.close()

    def read(self, offset: int, size: int) -> bytes:
        pieces, wanted = [], size
        for file, length in zip(self.files, self.sizes):
            if offset < length and wanted:
                file.seek(offset)
                pieces.append(file.read(min(wanted, length - offset)))
                wanted -= len(pieces[-1])
                offset += len(pieces[-1])
            offset -= length
        if wanted:
            raise DumpError("A dump could not be read to its end. Check the drive and try again.")
        return pieces[0] if len(pieces) == 1 else b"".join(pieces)

    def block(self, number: int, size: int) -> bytes:
        return self.read(number * BLOCK, min(BLOCK, size - number * BLOCK))


def label(dump: Dump) -> str:
    """What tells two dumps of one game apart: the folder, or the file of an ISO."""
    return dump.parts[0].name if dump.check_only else dump.folder.name


def why_not(dumps: list[Dump]) -> str:
    """Why these dumps cannot be combined, or ""."""
    if len(dumps) < 2:
        return "Add at least two dumps of the same disc."
    files = [part.resolve() for dump in dumps for part in dump.parts]
    if len(set(files)) < len(files):
        return "The same dump was added twice."
    for dump in dumps:
        # A damaged start is not an error here: another dump can replace it.
        if dump.parts_deleted:
            return f"The parts of {label(dump)} were deleted."
        if dump.header.system and (errors := dump.problems()[0]):
            return f"{label(dump)}: {' '.join(errors)}"
        if not all(part.is_file() for part in dump.parts):
            return f"The files of {label(dump)} are no longer there."
    known = {(d.header.system, d.header.game_id, d.header.disc_number)
             for d in dumps if d.header.system}
    if not known:
        return "None of these dumps starts like a Wii or GameCube disc."
    if len(known) > 1:
        return "These are dumps of different discs."
    if len({dump.size for dump in dumps}) > 1:
        return "The dumps do not have the same size, so one of them is not complete."
    return ""


def suggested_path(dumps: list[Dump]) -> Path:
    first = next((dump for dump in dumps if dump.header.system), dumps[0])
    path = first.folder / f"{first.title}.iso"
    return path.with_name(safe_name(f"{first.title} (repaired)") + ".iso") if path.exists() else path


#########################
# Finding what is right #
#########################

def _compare(sources: list[Source], size: int, progress: Progress,
             cancel: Event) -> tuple[list[int], list[int]]:
    """The blocks that are not the same in every dump, and the CRC32 of each dump."""
    different, crcs = [], [0] * len(sources)
    progress("compare", 0)
    for start in range(0, size, CHUNK):
        if cancel.is_set():
            raise Cancelled
        data = [source.read(start, min(CHUNK, size - start)) for source in sources]
        same = all(other == data[0] for other in data[1:])
        for n, chunk in enumerate(data):
            # Until they differ for the first time, all of them have the same CRC32.
            crcs[n] = crcs[0] if n and same and not different else zlib.crc32(chunk, crcs[n])
        if not same:
            for at in range(0, len(data[0]), BLOCK):
                if any(other[at:at + BLOCK] != data[0][at:at + BLOCK] for other in data[1:]):
                    different.append((start + at) // BLOCK)
        progress("compare", min(1, (start + CHUNK) / size))
    return different, crcs


def _states(dump: Dump, folder: Path, progress: Progress, cancel: Event) -> bytearray:
    """For each block: GOOD or BAD if the disc has checksums for it."""
    states = bytearray(-(-dump.size // BLOCK))
    if dump.header.system != "wii":
        return states
    try:
        found = diagnose.examine(dump, folder, progress, cancel)
    except OutputError:
        raise
    except DumpError:
        return states  # its start is damaged: the other dumps may still tell
    for start, end in found.covered:
        first, last = -(-start // BLOCK), min(end // BLOCK, len(states))
        states[first:last] = bytes([GOOD]) * max(0, last - first)
    for start, end in found.bad:
        first, last = start // BLOCK, min(-(-end // BLOCK), len(states))
        states[first:last] = bytes([BAD]) * max(0, last - first)
    return states


def _places(blocks: list[int]) -> list[list[int]]:
    """Neighboring blocks together."""
    places: list[list[int]] = []
    for block in blocks:
        if places and block == places[-1][-1] + 1:
            places[-1].append(block)
        else:
            places.append([block])
    return places


def _choose(sources: list[Source], states: list[bytearray], different: list[int], size: int
            ) -> tuple[dict[int, int], list[tuple[int, list[int]]], list[int], bool]:
    """What the checksums on the disc decide.

    Returns the dump to use for each block that is certain, the blocks that are not certain
    with the dumps that may be right, those that are damaged in every dump, and whether
    everything with checksums is proven.
    """
    chosen, still_open, lost, conflicts = {}, [], [], 0
    proven = any(GOOD in state for state in states)
    unequal = set(different)
    for block, found in enumerate(zip(*states)):
        if block not in unequal:
            if BAD in found and GOOD not in found:
                lost.append(block)
            continue
        data = [source.block(block, size) for source in sources]
        pool = [n for n, state in enumerate(found) if state == GOOD]
        if not pool:
            wrong = {data[n] for n, state in enumerate(found) if state == BAD}
            pool = [n for n in range(len(sources)) if data[n] not in wrong]
            proven = proven and not wrong
        if not pool:
            lost.append(block)
        elif len({data[n] for n in pool}) == 1:
            chosen[block] = pool[0]
        else:
            still_open.append((block, pool))
            conflicts += GOOD in found
    if conflicts > DIFFERENT_DISCS:
        raise NotRepairable("These are dumps of different versions of the game: the data differs, "
                            "but it is correct in more than one of them.")
    return chosen, still_open, lost, proven


#######################
# Trying combinations #
#######################

def _runs(still_open: list[tuple[int, list[int]]], single: bool) -> list[Run]:
    runs: list[Run] = []
    for block, pool in still_open:
        if (not single and runs and runs[-1].options == pool
                and runs[-1].blocks[-1] == block - 1):
            runs[-1].blocks.append(block)
        else:
            runs.append(Run([block], pool))
    return runs


def _effects(run: Run, sources: list[Source], size: int) -> dict[int, int]:
    """How each option changes the CRC32 of the disc. Options with the same data are left out."""
    seen, effects = set(), {}
    first = run.options[0]
    after = size - min(size, (run.blocks[-1] + 1) * BLOCK)
    for option in run.options:
        content, change, zeros = sha1(), 0, 0
        for block in run.blocks:
            old, new = sources[first].block(block, size), sources[option].block(block, size)
            content.update(new)
            difference = (int.from_bytes(old, "big") ^ int.from_bytes(new, "big")
                          ).to_bytes(len(old), "big")
            change = zlib.crc32(difference, change)
            zeros = zlib.crc32(bytes(len(old)), zeros)
        if content.digest() not in seen:
            seen.add(content.digest())
            effects[option] = _shift(change ^ zeros, after)
    return effects


def _combinations(runs: list[Run], effects: list[dict[int, int]], crc: int,
                  wanted: set[int]) -> list[list[int]]:
    """The choices for each run that give one of the wanted CRC32s."""
    if prod(map(len, effects)) > MOST_COMBINATIONS:
        # Too many. At least try one dump for all of them.
        found = []
        for dump in sorted({option for run in runs for option in run.options}):
            choice = [dump if dump in effect else run.options[0]
                      for run, effect in zip(runs, effects)]
            total = crc
            for option, effect in zip(choice, effects):
                total ^= effect[option]
            if total in wanted:
                found.append(choice)
        return found
    totals = [crc]
    for effect in effects:
        totals = [total ^ change for change in effect.values() for total in totals]
    found = []
    for number, total in enumerate(totals):
        if total in wanted:
            choice = []
            for effect in effects:
                number, digit = divmod(number, len(effect))
                choice.append(list(effect)[digit])
            found.append(choice)
    return found


#################
# The whole job #
#################

def _write(target: Path, sources: list[Source], use: dict[int, int], size: int,
           progress: Progress, cancel: Event) -> int:
    """Write the ISO: the first dump, with the blocks in use from the others. Return its CRC32."""
    crc = 0
    with open(target, "wb") as out:
        for start in range(0, size, CHUNK):
            if cancel.is_set():
                raise Cancelled
            data = bytearray(sources[0].read(start, min(CHUNK, size - start)))
            for block in range(start // BLOCK, -(-(start + len(data)) // BLOCK)):
                if use.get(block):
                    at = block * BLOCK - start
                    data[at:at + BLOCK] = sources[use[block]].block(block, size)
            out.write(data)
            crc = zlib.crc32(data, crc)
            progress("merge", (start + len(data)) / size)
        out.flush()
        os.fsync(out.fileno())
    return crc


def _patch(target: Path, sources: list[Source], use: dict[int, int], changes: dict[int, int],
           size: int) -> None:
    with open(target, "r+b") as out:
        for block, dump in changes.items():
            if use.get(block, 0) != dump:
                out.seek(block * BLOCK)
                out.write(sources[dump].block(block, size))
                use[block] = dump
        out.flush()
        os.fsync(out.fileno())


def _matches(hashes: dict[str, str], known: list[dict[str, str]]) -> bool:
    return any(all(hashes[k] == v for k, v in entry.items()) for entry in known)


def repair(dumps: list[Dump], target: Path, progress: Progress = lambda stage, value: None,
           cancel: Event | None = None, overwrite: bool = False, online: bool = True) -> Repair:
    """Combine the dumps, which are only ever read.

    The ISO is kept if Redump or a dumpinfo file confirms it, or if all the data that has
    checksums on a Wii disc is proven. Otherwise nothing is saved.
    """
    cancel, target = cancel or Event(), Path(target)
    if reason := why_not(dumps):
        raise DumpError(reason)
    if target.resolve() in [part.resolve() for dump in dumps for part in dump.parts]:
        raise OutputError("The ISO would overwrite one of the dumps.")
    if target.exists() and not overwrite:
        raise DumpError(f"{target.name} already exists.")
    size, header = dumps[0].size, next(d.header for d in dumps if d.header.system)
    check_folder(target.parent, size)
    if header.system == "wii" and not export.tool_ready():
        raise DumpError("nodtool is missing. Download it first.")
    temp, sources = target.with_name(target.name + ".partial"), []
    try:
        for dump in dumps:
            sources.append(Source(dump))
        different, crcs = _compare(sources, size, progress, cancel)
        if not different:
            raise NotRepairable("The dumps are identical, so there is nothing to combine. If they "
                                "are damaged, the same places could not be read each time.")
        redump = discs_of_size(size, header.system, dumps[0].folder, online)
        infos = [d.info.hashes for d in dumps if d.info and d.info.hashes]
        # A dump with a read error matches its own dumpinfo, which then proves nothing. If it
        # does not match, its files were damaged later, and the dumpinfo shows how they were.
        infos = [info for info in infos if int(info.get("crc32", "0"), 16) not in crcs]
        known = redump + [info for info in infos if "crc32" in info]
        for dump, crc in zip(dumps, crcs):
            if any(int(entry["crc32"], 16) == crc for entry in redump):
                raise NotRepairable(f"{label(dump)} is not damaged: Redump knows its checksum. "
                                    "Use that dump.")

        states = [_states(dump, target.parent, progress, cancel) for dump in dumps]
        use, still_open, lost, proven = _choose(sources, states, different, size)
        if lost:
            places = _places(lost)
            where = ", ".join(f"{place[0] * BLOCK / 1024**2:,.1f} MB" for place in places[:5])
            raise NotRepairable(
                f"{plural(len(places), 'place')} on the disc cannot be repaired because every "
                f"dump is damaged there (at {where}{', ...' if len(places) > 5 else ''}). Clean "
                "the disc, dump it again, and add that dump, too.")

        use.update((block, pool[0]) for block, pool in still_open)
        written = _write(temp, sources, use, size, progress, cancel)
        hashes = hash_file(temp, progress, cancel)
        if int(hashes["crc32"], 16) != written:
            raise DumpError("The ISO could not be read back correctly. Check the drive.")
        confirmed = _matches(hashes, known)
        wanted, tries = {int(entry["crc32"], 16) for entry in known}, 0
        for single in (False, True):
            if confirmed or not still_open or not wanted:
                break
            runs = _runs(still_open, single)
            if single and len(runs) > 20:
                break  # 2 to the power of 20 is the limit
            effects = [_effects(run, sources, size) for run in runs]
            for choice in _combinations(runs, effects, written, wanted):
                if tries == MOST_TRIES:
                    break
                tries += 1
                _patch(temp, sources, use, {block: option for run, option in zip(runs, choice)
                                            for block in run.blocks}, size)
                hashes = hash_file(temp, progress, cancel)
                if confirmed := _matches(hashes, known):
                    break
        if not confirmed and tries:  # back to the first choice
            _patch(temp, sources, use, {block: pool[0] for block, pool in still_open}, size)
            hashes = hash_file(temp, progress, cancel)
        unsure = 0 if confirmed else len(_places([block for block, _ in still_open]))
        if not confirmed and not proven:
            raise NotRepairable(
                f"The dumps differ in {plural(len(_places(different)), 'place')}, and no "
                "combination of them is a disc that Redump knows, so nothing was saved. "
                + ("" if redump else "The Redump list is missing: allow internet access and try "
                   "again. ") + "Another dump of the disc can help.")
        progress("redump", 0)
        found = check_redump(hashes, header.system, dumps[0].folder, online)
        if cancel.is_set():
            raise Cancelled
        temp.replace(target)
        stamp = file_stamp(target)
        records.remember(stamp, header.game_id, records.Record(hashes, found.status, found.name))
        taken = [0] * len(dumps)
        for block in different:
            taken[use.get(block, 0)] += min(BLOCK, size - block * BLOCK)
        return Repair(Result(target, hashes, True if _matches(hashes, infos) else None, found,
                             (), stamp), list(zip(map(label, dumps), taken)), unsure)
    except OSError as error:
        raise DumpError(f"Read or write error: {error.strerror or error}") from error
    finally:
        for source in sources:
            source.close()
        temp.unlink(missing_ok=True)


####################
# Results in words #
####################

def describe(repair: Repair) -> tuple[str, list[str], str]:
    """A headline, what was taken from each dump, and what the result means."""
    result = repair.result
    lines = [f"{diagnose.data_size(size)} of the places that differ are from {name}"
             for name, size in repair.taken if size]
    if result.redump.status == "match":
        return ("The Dump Is Repaired", lines,
                f"{result.iso.name} matches Redump: {result.redump.name}.")
    if result.dumpinfo_match:
        return ("The Dump Is Repaired", lines,
                f"{result.iso.name} is identical to what CleanRip read from the disc, but "
                + ("Redump does not know it." if result.redump.status == "no_match"
                   else "Redump could not be checked."))
    text = f"Everything in {result.iso.name} that has checksums on the disc is correct. "
    if repair.unsure:
        text += (f"The dumps also differ in {plural(repair.unsure, 'place')} without checksums, "
                 "such as headers and unused space, and nothing shows which one is right there. ")
    text += ("It is not in Redump, so it is not a perfect copy." if result.redump.status == "no_match"
             else "Redump could not be checked. Try again when you are online.")
    return "The Game Data Is Repaired", lines, text
