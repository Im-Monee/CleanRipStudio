"""Several games, one after another. Everything is asked before the first one starts."""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from threading import Event
from typing import Callable

from . import export, library
from .dump import Dump, DumpError, gigabytes, plural, safe_name
from .merge import (Cancelled, OutputError, Progress, Result, check_output, is_in_place,
                    file_stamp, output_path, run)
from .online import RedumpResult
from .records import Record, remember


#########################
# One game in the queue #
#########################

@dataclass
class Job:
    dump: Dump
    folder: Path
    overwrite: bool = False
    outcome: Result | Exception | None = None  # None until it is done
    kind: str = ""  # also write a copy in this format, from export.FORMATS
    keep_iso: bool = True  # if not, only the copy stays
    copy: export.Export | Exception | None = None

    @property
    def target(self) -> Path:
        return output_path(self.dump, self.folder)

    @property
    def replaces(self) -> bool:
        """True if a file with the final name is there already."""
        return (self.outcome is None and not is_in_place(self.dump, self.folder)
                and self.target.exists())


class AlreadyThere(DumpError):
    """The game was imported before."""


###############################################################
# Planning                                                    #
# Every question is asked here, before the first game starts. #
###############################################################

def plan(dumps: list[Dump], ask_folder: Callable[[Dump, Path, OutputError], Path | None],
         folder: Path | None = None) -> list[Job]:
    """Choose where each ISO goes: beside its parts, or in the folder given.

    ask_folder is called when that is not possible. Its answer is then tried for
    the next games too. If it returns None, that game is left out with the error.
    """
    jobs, reserved, other = [], {}, None
    for dump in dumps:
        dump.iso_name = ""
        job = Job(dump, folder or dump.folder)
        jobs.append(job)
        if errors := dump.problems()[0]:
            job.outcome = DumpError(" ".join(errors))
            continue
        fallback = other
        while True:
            try:
                check_output(dump, job.folder, reserved)
                break
            except OutputError as error:
                if fallback:
                    chosen, fallback = fallback, None
                else:
                    chosen = other = ask_folder(dump, job.folder, error) or other
                    if chosen is None or chosen == job.folder:
                        job.outcome = error
                        break
                job.folder = chosen
        if job.outcome is None and not is_in_place(dump, job.folder):
            drive = job.folder.stat().st_dev
            reserved[drive] = reserved.get(drive, 0) + dump.size
    _name_apart(jobs)
    return jobs


def _same_game(dump: Dump, game: library.Game) -> bool:
    """True if the checksums in dumpinfo are those of this file, whatever its name is."""
    expected = dump.info.hashes if dump.info else {}
    found = game.record.hashes if game.record and not game.damaged else {}
    both = expected.keys() & found.keys()
    return bool(both) and all(expected[k] == found[k] for k in both)


def merged(dump: Dump, games: list[library.Game]) -> bool:
    """True if one of these games is the ISO of this dump, also with its name from Redump."""
    return output_path(dump, dump.folder).exists() or any(
        _same_game(dump, game) or (game.path.parent, game.header.game_id, game.size)
        == (dump.folder, dump.header.game_id, dump.size) for game in games)


def plan_import(dumps: list[Dump], folder: Path, kind: str, keep_iso: bool) -> list[Job]:
    """Every game goes to one folder. Those that are there already are left out."""
    jobs = []
    for dump in dumps:
        dump.iso_name = ""
        # Loaders for GameCube games do not use WBFS.
        wanted = kind if kind != "wbfs" or dump.header.system == "wii" else ""
        jobs.append(job := Job(dump, folder, kind="" if wanted == "iso" else wanted))
        job.keep_iso = keep_iso or not job.kind
        if errors := dump.problems()[0]:
            job.outcome = DumpError(" ".join(errors))
    _name_apart(jobs)
    games = library.scan(folder) if Path(folder).is_dir() else []
    for job in jobs:
        if job.outcome is None:
            kind = "ISO" if job.keep_iso else job.kind.upper()
            for game in games:
                if game.kind == kind and _same_game(job.dump, game):
                    job.outcome = AlreadyThere(f"{game.path.name} is already in the folder.")
        if job.outcome is None:
            wanted = job.target if job.keep_iso else job.target.with_suffix(f".{job.kind}")
            if wanted.exists():
                job.outcome = AlreadyThere(f"{wanted.name} is already in the folder.")
    return jobs


def _name_apart(jobs: list[Job]) -> None:
    """Two versions of one game have the same simple name: give them their full names."""
    def key(job: Job) -> str:
        return str(job.target.resolve()).lower()
    waiting = [job for job in jobs if job.outcome is None]
    count = Counter(map(key, waiting))
    for job in [job for job in waiting if count[key(job)] > 1]:
        if not is_in_place(job.dump, job.folder):
            job.dump.iso_name = safe_name(job.dump.full_name)
    seen = set()
    for job in waiting:
        if key(job) in seen:
            job.outcome = DumpError("Another game in this list has the same file name.")
        seen.add(key(job))


###########
# Running #
###########

def _export(job: Job, progress: Progress, cancel: Event) -> None:
    """Write the copy of a merged game, and delete the ISO made for it if it is not wanted."""
    result = job.outcome
    if not (result.dumpinfo_match or result.redump.status == "match"):
        raise DumpError("No copy was made, because nothing confirms that this ISO is correct.")
    if not export.tool_ready():
        export.download_tool()
    # The copy is verified too, but the steps of the merge are over.
    job.copy = export.export(result, result.iso.with_suffix(f".{job.kind}"),
                             lambda stage, value: progress(
                                 "recheck" if stage == "verify" else stage, value), cancel)
    if not job.keep_iso and result.iso not in result.parts and (
            file_stamp(result.iso) == result.stamp):
        try:
            result.iso.unlink()
        except OSError:
            pass  # the copy is ready, and one file too many does no harm


def _check(dump: Dump, progress: Progress, cancel: Event, online: bool) -> Result:
    """Look a finished game up in Redump, also a compressed one or one that went bad."""
    game = library.open_game(dump.parts[0])
    if game.needs_tool and not export.tool_ready():
        export.download_tool()
    library.check(game, progress, cancel, online)
    redump = RedumpResult(game.record.status, game.record.name, "Redump list")
    return Result(game.path, game.record.hashes, None, redump, (game.path,), game.stamp)


def _was_read(dump: Dump) -> bool:
    """Its checksums are known, so it is not read again just to ask Redump.

    One that went bad is read, but not as if it were new: that would hide the damage.
    """
    try:
        record = dump.check_only and library.open_game(dump.parts[0]).record
        return bool(record and record.hashes)
    except DumpError:
        return False


def run_all(jobs: list[Job], progress: Progress, cancel: Event, online: bool,
            started: Callable[[Job], None] = lambda job: None,
            finished: Callable[[Job], None] = lambda job: None) -> None:
    """Run each job. A game that fails does not stop the next ones, but Cancel does."""
    for job in jobs:
        if job.outcome is not None:
            continue
        if cancel.is_set():
            return
        started(job)
        try:
            if job.dump.kind != "ISO" or _was_read(job.dump):
                job.outcome = _check(job.dump, progress, cancel, online)
            else:
                job.outcome = run(job.dump, job.folder, progress, cancel, job.overwrite, online)
        except KeyboardInterrupt:  # Ctrl+C on the command line
            cancel.set()
            job.outcome = Cancelled()
        except Exception as error:  # shown to the user
            job.outcome = error
        if isinstance(job.outcome, Result):
            remember(job.outcome.stamp, job.dump.header.game_id, Record(
                job.outcome.hashes, job.outcome.redump.status, job.outcome.redump.name))
            if job.kind:
                try:
                    _export(job, progress, cancel)
                except KeyboardInterrupt:
                    cancel.set()
                    job.copy = Cancelled()
                except Exception as error:  # shown to the user
                    job.copy = error
        finished(job)


####################
# Results in words #
####################

def status(outcome: Result | Exception | None) -> tuple[str, str]:
    """A few words for a list, and a state from steps.STATES."""
    if outcome is None:
        return "Not started", "todo"
    if isinstance(outcome, Cancelled):
        return "Canceled", "todo"
    if isinstance(outcome, AlreadyThere):
        return "Already there", "ok"
    if isinstance(outcome, Exception):
        return "Error", "bad"
    if outcome.redump.status == "match":
        return "Redump match", "ok"
    if outcome.redump.status == "no_match":
        return "Not in Redump", "warn"
    return ("Verified", "ok") if outcome.dumpinfo_match else ("Not verified", "warn")


def copy_status(job: Job) -> tuple[str, str]:
    """The same for the copy, or ("", "") if none was wanted."""
    if not job.kind or not isinstance(job.outcome, Result):
        return "", ""
    if isinstance(job.copy, export.Export):
        return f"{job.kind.upper()} saved, {gigabytes(job.copy.size)}", "ok"
    if job.copy is None or isinstance(job.copy, Cancelled):
        return f"{job.kind.upper()} canceled", "todo"
    return f"No {job.kind.upper()}: {job.copy}", "bad"


def summary(jobs: list[Job]) -> str:
    good = sum(status(job.outcome)[1] == "ok" for job in jobs)
    return f"{good} of {plural(len(jobs), 'game')} verified"
