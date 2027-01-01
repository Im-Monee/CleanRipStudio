"""Give the files of the library the names that Redump has for them, and take that back."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from . import config
from .dump import DumpError, _is_id_name, safe_name, simple_name
from .library import Game
from .merge import file_stamp
from .online import saved_names


@dataclass
class Change:
    game: Game
    old: Path
    stem: str  # the new name without its ending
    problem: str = ""  # why it cannot be done

    def target(self, path: Path) -> Path:
        return path.with_name(self.stem + path.suffix)

    @property
    def new(self) -> Path:
        return self.target(self.old)


############
# Planning #
############

def _can_change(game: Game) -> bool:
    """Loaders find a game by a name like its ID, and a dump belongs to its dumpinfo."""
    stem, game_id = game.path.stem, game.header.game_id
    return not (game.damaged or _is_id_name(stem, game_id) or stem.lower() == "game"
                or f"[{game_id}]" in stem.upper()
                or game.path.with_name(f"{stem}-dumpinfo.txt").exists())


def _redump_names(games: list[Game]) -> dict[Path, str]:
    """The checksums are always saved, so the saved list knows the names without a new check."""
    lists = {system: saved_names(system, games[0].path.parent)
             for system in {game.header.system for game in games}}
    found = {}
    for game in games:
        if game.record:
            name = (game.record.status == "match" and game.record.name or
                    lists[game.header.system].get(game.record.hashes.get("sha1", ""), ""))
            if simple_name(name):
                found[game.path] = name
    return found


def unknown(games: list[Game]) -> int:
    """How many games must be checked before anyone can tell their names."""
    return sum(not (game.record and game.record.hashes) for game in games)


def _taken(old: Path, new: Path) -> bool:
    """Only the case can differ: then it is the same file."""
    return new.exists() and not new.samefile(old)


def plan(games: list[Game], full: bool = False) -> list[Change]:
    """The files that would get another name.

    The simple names are the ones of merged games. Where two different games in a folder would
    share one, both get their full names.
    """
    redump = _redump_names(games)
    known = [game for game in games if game.path in redump and _can_change(game)]
    names: dict[tuple, set[str]] = {}
    for game in known:
        name = redump[game.path]
        names.setdefault((game.path.parent, simple_name(name).lower()), set()).add(name)
    changes, taken = [], set()
    for game in known:
        stem = simple_name(redump[game.path])
        if full or len(names[game.path.parent, stem.lower()]) > 1:
            stem = safe_name(redump[game.path])
        change = Change(game, game.path, stem)
        place = str(change.new).lower()
        if change.new.name == game.path.name:
            taken.add(place)
            continue
        if place in taken or any(_taken(path, change.target(path)) for path in game.files):
            change.problem = "Another file has this name"
        taken.add(place)
        changes.append(change)
    return changes


############################################################
# Renaming                                                 #
# The old names are saved first, so it can be taken back.  #
# Each entry has the files of a game: old, new, and stamp. #
############################################################

def _log() -> Path:
    return config.config_file().with_name("renamed.json")


def _read() -> list[list]:
    try:
        saved = json.loads(_log().read_text("utf-8"))
        return [[(Path(old), Path(new), (size, date)) for old, new, size, date in files]
                for files in saved]
    except (OSError, ValueError, TypeError):
        return []


def _save(entries: list[list]) -> None:
    path = _log()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps([[(str(old), str(new), *stamp) for old, new, stamp in files]
                                for files in entries]), "utf-8")
    temp.replace(path)


def _move(files: list[tuple[Path, Path, tuple[int, int]]]) -> None:
    """All the files of a game, or none."""
    done = []
    try:
        for old, new, stamp in files:
            if file_stamp(old) != stamp:
                raise OSError(0, "it was changed")
            if _taken(old, new):
                raise OSError(0, "another file has the new name")
            old.rename(new)
            done.append((old, new))
    except OSError:
        for old, new in reversed(done):
            new.rename(old)
        raise


def _moved(entries: list[list]) -> dict[Path, Path]:
    return {files[0][0]: files[0][1] for files in entries}


def apply(changes: list[Change]) -> tuple[dict[Path, Path], list[str]]:
    """Rename the files. Return the old and new path of each, and a line for each that failed."""
    wanted = [change for change in changes if not change.problem]
    entries, done, failed, before = [], [], [], _read()
    try:
        for change in wanted:
            game = change.game  # with its date from when its name was looked up
            entries.append([(path, change.target(path),
                             game.stamp if path == game.path else file_stamp(path))
                            for path in game.files])
        _save(entries)
    except OSError as error:
        raise DumpError(f"Nothing was renamed: {error.strerror or error}") from error
    for files in entries:
        try:
            _move(files)
            done.append(files)
        except OSError as error:
            failed.append(f"{files[0][0].name}: {error.strerror or error}")
    _save(done or before)  # if nothing changed, the last renaming can still be taken back
    return _moved(done), failed


def can_undo() -> int:
    """How many games the last renaming changed."""
    return len(_read())


def undo() -> tuple[dict[Path, Path], list[str]]:
    """Give the files of the last renaming their old names again."""
    left, done, failed = [], [], []
    for files in reversed(_read()):
        try:
            _move(back := [(new, old, stamp) for old, new, stamp in files])
            done.append(back)
        except OSError as error:
            left.insert(0, files)
            failed.append(f"{files[0][1].name}: {error.strerror or error}")
    _save(left)
    return _moved(done), failed
