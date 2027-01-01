"""Find out what can be done with files and folders that the user gives without saying why."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import library
from .dump import Dump, DumpError, part_number, scan


@dataclass
class Found:
    dumps: list[Dump] = field(default_factory=list)  # to merge
    games: list[library.Game] = field(default_factory=list)  # finished files
    folder: Path | None = None  # the games are all in this one

    @property
    def to_restore(self) -> library.Game | None:
        """One compressed file alone: its ISO is probably what the user wants."""
        alone = not self.dumps and not self.folder and len(self.games) == 1
        return self.games[0] if alone and self.games[0].kind != "ISO" else None


def _companion(path: Path) -> bool:
    return path.name.lower().endswith(("-dumpinfo.txt", ".bca"))


def _dump_of(path: Path) -> list[Dump]:
    """The whole dump that a part, a dumpinfo, or a .bca file belongs to."""
    return [dump for dump in scan(path.parent)
            if path in (*dump.parts, dump.bca, dump.info and dump.info.path)]


def look(paths: list[Path]) -> Found:
    found = Found()
    for path in paths:
        if path.is_dir():
            dumps = scan(path)
            found.dumps += dumps
            if not dumps and (games := library.scan(path)):
                found.games += games
                found.folder = path if len(paths) == 1 else None
        elif part_number(path) is not None or _companion(path):
            dumps = _dump_of(path)
            if not dumps:
                raise DumpError(f"The dump of {path.name} was not found in its folder.")
            found.dumps += dumps
        else:
            found.games.append(library.open_game(path))
    once = {tuple(dump.parts): dump for dump in found.dumps}  # also if each part was given
    found.dumps = list(once.values())
    found.games = list({game.path: game for game in found.games}.values())
    if not found.dumps and not found.games:
        raise DumpError("There are no CleanRip dumps or games here.")
    return found
