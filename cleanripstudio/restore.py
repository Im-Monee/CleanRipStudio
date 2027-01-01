"""Turn a compressed game back into an ISO, and prove that it is the same game."""

from __future__ import annotations

from pathlib import Path
from threading import Event

from . import export, records
from .dump import DISC_SIZES, DumpError
from .library import Game
from .merge import Cancelled, HashMismatch, Progress, Result, check_folder, file_stamp, hash_file
from .online import check_redump

SOURCES = ("rvz", "wbfs", "wia", "ciso")


########################
# What can be restored #
########################

def disc_size(game: Game) -> int:
    """The size that the ISO will have. WBFS and CISO do not say it, so it is the likely one."""
    if game.kind in ("RVZ", "WIA"):
        with open(game.path, "rb") as f:
            f.seek(0x24)
            return int.from_bytes(f.read(8), "big")
    if game.header.system == "gc":
        return 0x0AE0B0 * 2048
    sizes = sorted(DISC_SIZES)
    return next((size for size in sizes[1:] if game.size <= size + 2**26), sizes[-1])


def suggested_path(game: Game) -> Path:
    return game.path.with_name(f"{game.file_title}.iso")


#################
# The whole job #
#################

def restore(game: Game, target: Path, progress: Progress = lambda stage, value: None,
            cancel: Event | None = None, overwrite: bool = False, online: bool = True) -> Result:
    """Write the ISO, read it back, and compare it with the compressed file.

    If the compressed file was checked before, the ISO must have the checksums of that time,
    so a file that went bad since then is noticed.
    """
    cancel, target = cancel or Event(), Path(target)
    temp = target.with_name(f"{target.stem}.partial.iso")
    try:
        if game.kind == "ISO":
            raise DumpError("This file is already an ISO.")
        if not game.path.is_file() or file_stamp(game.path) != game.stamp:
            raise DumpError(f"{game.path.name} was moved or changed. Choose it again.")
        if target.exists() and not overwrite:
            raise DumpError(f"{target.name} already exists.")
        size = disc_size(game)
        check_folder(target.parent, size)
        if not export.tool_ready():
            raise DumpError("nodtool is missing. Download it first.")
        export.run_tool(["convert", str(game.path.resolve()), str(temp.resolve())], "restore",
                        game.size, progress, cancel)
        hashes = hash_file(temp, progress, cancel)
        known = game.record.hashes if game.record else {}
        known = known or export.hash_image(game.path, game.size, progress, cancel)
        if any(hashes[k] != known[k] for k in known):
            raise HashMismatch(f"The ISO does not hold the same game as {game.path.name} when it "
                               "was checked, so it was deleted. The compressed file may be "
                               "damaged.")
        progress("redump", 0)
        redump = check_redump(hashes, game.header.system, game.path.parent, online)
        if cancel.is_set():
            raise Cancelled
        temp.replace(target)
        records.remember(file_stamp(target), game.header.game_id,
                         records.Record(hashes, redump.status, redump.name))
        return Result(target, hashes, None, redump, (), file_stamp(target))
    except OSError as error:
        raise DumpError(f"Read or write error: {error.strerror or error}") from error
    finally:
        temp.unlink(missing_ok=True)


def describe(result: Result) -> tuple[str, str]:
    """A headline and what the result means."""
    name = result.iso.name
    same = f"{name} was read back and holds the same game as the compressed file."
    if result.redump.status == "match":
        return "The Original ISO Is Back", f"{same} It matches Redump: {result.redump.name}."
    if result.redump.status == "no_match":
        return ("The ISO Is Saved, but It Is Not in Redump",
                f"{same} That file was probably made without the unused data of the disc or from "
                "a modified game. What was left out cannot be restored. The game can still be "
                "fine.")
    return ("The ISO Is Saved", f"{same} Redump could not be checked. Try again when you are "
            "online.")
