"""The games in a folder, in every common disc format. The files are only read."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from . import export, records
from .dump import (DiscHeader, DumpError, _folders, _is_id_name, gigabytes, part_number, plural,
                   read_header)
from .merge import Progress, file_stamp, hash_file
from .online import check_redump

#######################
# Formats and results #
#######################

FORMATS = {".iso": "ISO", ".gcm": "ISO", ".wbfs": "WBFS", ".rvz": "RVZ", ".wia": "WIA",
           ".ciso": "CISO"}
STATUS = {"match": ("Redump match", "ok"), "no_match": ("Not in Redump", "warn"),
          "unavailable": ("Not checked", "todo")}


############
# One game #
############

@dataclass
class Game:
    path: Path
    kind: str
    header: DiscHeader
    stamp: tuple[int, int]
    size: int  # with the other files of a split WBFS
    record: records.Record | None = None

    @property
    def title(self) -> str:
        """The name of the file, or of the folder if the file is only called like the ID."""
        stem = self.path.stem
        if not _is_id_name(stem, self.header.game_id):
            return stem
        folder = re.match(r"^(.+?) ?\[[^\]]+\]$", self.path.parent.name)
        return folder[1] if folder else self.header.title or stem

    @property
    def status(self) -> tuple[str, str]:
        """A few words, and a state from steps.STATES."""
        return STATUS[self.record.status if self.record else "unavailable"]

    @property
    def needs_tool(self) -> bool:
        return self.kind != "ISO" and not (self.record and self.record.hashes)


######################
# Searching a folder #
######################

def _header(path: Path, kind: str) -> DiscHeader:
    """Each format keeps the start of the disc as it is, at a known place."""
    offset = 0
    with open(path, "rb") as f:
        start = f.read(12)
    if len(start) < 12:
        return DiscHeader()
    if kind == "WBFS":
        if start[:4] != b"WBFS" or start[8] > 16:
            return DiscHeader()
        offset = 1 << start[8]
    elif kind in ("RVZ", "WIA"):
        if start[:4] not in (b"RVZ\1", b"WIA\1"):
            return DiscHeader()
        offset = 0x58
    elif kind == "CISO":
        if start[:4] != b"CISO":
            return DiscHeader()
        offset = 0x8000
    return read_header(path, offset)


def _read(path: Path, known: dict[str, records.Record]) -> Game | None:
    kind = FORMATS.get(path.suffix.lower())
    if (not kind or path.name.startswith(".") or part_number(path) is not None
            or ".partial." in path.name or not path.is_file()):
        return None
    header = _header(path, kind)
    if not header.system:
        return None
    stamp, size = file_stamp(path), 0
    if kind == "WBFS":
        for n in range(1, 10):
            more = path.with_suffix(f".wbf{n}")
            if not more.is_file():
                break
            size += more.stat().st_size
    return Game(path, kind, header, stamp, stamp[0] + size,
                records.find(known, stamp, header.game_id))


def scan(root: Path) -> list[Game]:
    known, found = records.load(), []
    for folder in _folders(Path(root)):
        try:
            paths = list(folder.iterdir())
        except OSError:
            continue
        for path in paths:
            try:
                if game := _read(path, known):
                    found.append(game)
            except OSError:
                continue  # a file that cannot be read does not hide the others
    return sorted(found, key=lambda game: (game.title.lower(), game.kind))


########################
# Checking with Redump #
########################

def check(game: Game, progress: Progress, cancel: Event, online: bool) -> None:
    """Look a game up in Redump. Its checksums are calculated only the first time."""
    try:
        if file_stamp(game.path) != game.stamp:
            raise DumpError(f"{game.path.name} was changed. Refresh the list.")
        if game.record and game.record.hashes:
            hashes = game.record.hashes
        elif game.kind == "ISO":
            hashes = hash_file(game.path, progress, cancel)
        else:
            hashes = export.hash_image(game.path, game.size, progress, cancel)
        progress("redump", 0)
        redump = check_redump(hashes, game.header.system, game.path.parent, online)
    except OSError as error:
        raise DumpError(f"Read error: {error.strerror or error}") from error
    game.record = records.Record(hashes, redump.status, redump.name)
    records.remember(game.stamp, game.header.game_id, game.record)


def summary(games: list[Game]) -> str:
    good = sum(game.status[1] == "ok" for game in games)
    size = sum(game.size for game in games)
    return f"{plural(len(games), 'game')}  ·  {gigabytes(size)}  ·  {good} in Redump"
