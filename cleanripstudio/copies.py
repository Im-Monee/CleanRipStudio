"""Write WBFS or RVZ copies of several ISOs, one after another."""

from __future__ import annotations

import shutil
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Callable

from . import export, library
from .dump import DumpError, gigabytes
from .merge import Cancelled, Progress, Result
from .online import RedumpResult

NEEDED = ("crc32", "sha1")  # the checksums that prove a copy


class LeftOut(DumpError):
    """Nothing is wrong, but there is nothing to write for this game."""


@dataclass
class Copy:
    game: library.Game
    target: Path
    outcome: export.Export | Exception | None = None  # None until it is done


############
# Planning #
############

def plan(games: list[library.Game], kind: str, folder: Path | None = None) -> list[Copy]:
    """Each copy goes beside its ISO, or in the folder given. Files are never replaced."""
    copies, taken = [], set()
    for game in games:
        target = (folder or game.path.parent) / f"{game.file_title}.{kind}"
        copies.append(copy := Copy(game, target))
        if game.kind != "ISO":
            copy.outcome = LeftOut(f"Already a {game.kind} file")
        elif kind == "wbfs" and game.header.system != "wii":
            copy.outcome = LeftOut("GameCube games do not use WBFS")
        elif game.damaged:
            copy.outcome = DumpError("This ISO is damaged")
        elif target.exists():
            copy.outcome = LeftOut("The copy is already there")
        elif str(target).lower() in taken:
            copy.outcome = DumpError("Another game in this list has the same file name")
        else:
            taken.add(str(target).lower())
    return copies


def space(copies: list[Copy]) -> tuple[str, bool]:
    """How much space the copies can need, and True if there is enough for sure."""
    drives: dict[int, tuple[int, int]] = {}
    for copy in copies:
        if copy.outcome is None:
            folder = copy.target.parent
            while not folder.exists() and folder != folder.parent:
                folder = folder.parent  # it is created later
            try:
                drive, free = folder.stat().st_dev, shutil.disk_usage(folder).free
            except OSError:
                continue
            drives[drive] = drives.get(drive, (0, 0))[0] + copy.game.size, free
    if not drives:
        return "", True
    size, free = max(drives.values(), key=lambda drive: drive[0] - drive[1])
    return f"Needs at most {gigabytes(size)}. {gigabytes(free)} free.", size <= free


###########
# Running #
###########

def run_all(copies: list[Copy], progress: Progress, cancel: Event, online: bool,
            started: Callable[[Copy], None] = lambda copy: None,
            finished: Callable[[Copy], None] = lambda copy: None) -> None:
    """A game that fails does not stop the next ones, but Cancel does."""
    for copy in copies:
        if copy.outcome is not None:
            continue
        if cancel.is_set():
            return
        started(copy)
        try:
            copy.outcome = _write(copy, progress, cancel, online)
        except KeyboardInterrupt:  # Ctrl+C on the command line
            cancel.set()
            copy.outcome = Cancelled()
        except Exception as error:  # shown to the user
            copy.outcome = error
        finished(copy)


def _write(copy: Copy, progress: Progress, cancel: Event, online: bool) -> export.Export:
    game = copy.game
    if not game.record or not all(game.record.hashes.get(name) for name in NEEDED):
        library.check(game, progress, cancel, online)
    result = Result(game.path, game.record.hashes, None,
                    RedumpResult(game.record.status, game.record.name), (), game.stamp)
    # Reading the ISO and reading the copy back have the same name there.
    return export.export(result, copy.target, lambda stage, value: progress(
        "recheck" if stage == "verify" else stage, value), cancel)


####################
# Results in words #
####################

def status(copy: Copy) -> tuple[str, str]:
    """A few words for a list, and a state from steps.STATES."""
    outcome = copy.outcome
    if outcome is None:
        return "Ready", "todo"
    if isinstance(outcome, export.Export):
        if copy.game.record.status == "no_match":
            return f"Saved, {gigabytes(outcome.size)}. Not in Redump", "warn"
        return f"Saved, {gigabytes(outcome.size)}", "ok"
    if isinstance(outcome, Cancelled):
        return "Canceled", "todo"
    return str(outcome), "todo" if isinstance(outcome, LeftOut) else "bad"


def summary(copies: list[Copy]) -> str:
    done = [copy.outcome for copy in copies if isinstance(copy.outcome, export.Export)]
    text = f"{len(done)} of {len(copies)} exported"
    if done:
        text += (f"  ·  {gigabytes(sum(one.size for one in done))} instead of "
                 f"{gigabytes(sum(one.iso_size for one in done))}")
    return text
