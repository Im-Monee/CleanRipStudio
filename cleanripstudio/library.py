"""The games in a folder, in every common disc format. The files are only read."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from threading import Event

from . import export, records
from .dump import (DiscHeader, Dump, DumpError, _folders, _is_id_name, gigabytes, part_number, plural,
                   read_header, safe_name)
from .merge import HashMismatch, Progress, Result, file_stamp, hash_file
from .online import RedumpResult, check_redump, saved_names

#######################
# Formats and results #
#######################

FORMATS = {".iso": "ISO", ".gcm": "ISO", ".wbfs": "WBFS", ".rvz": "RVZ", ".wia": "WIA",
           ".ciso": "CISO"}
STATUS = {"match": ("Redump match", "ok"), "no_match": ("Not in Redump", "warn"),
          "unavailable": ("Not checked", "todo"), "damaged": ("Damaged", "bad")}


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
    missing: tuple[int, ...] = ()  # the other discs that are not in the folder

    @property
    def title(self) -> str:
        """The name of the file, or of the folder if the file is only called like the ID."""
        stem = self.path.stem
        if not _is_id_name(stem, self.header.game_id):
            return stem
        folder = re.match(r"^(.+?) ?\[[^\]]+\]$", self.path.parent.name)
        return folder[1] if folder else self.header.title or stem

    @property
    def file_title(self) -> str:
        """For a new file: the title on the disc can have characters that a file name cannot."""
        return safe_name(self.title) or self.path.stem

    @property
    def files(self) -> list[Path]:
        """The file, and the others of a split WBFS."""
        found = [self.path]
        if self.kind == "WBFS":
            for n in range(1, 10):
                more = self.path.with_suffix(f".wbf{n}")
                if not more.is_file():
                    break
                found.append(more)
        return found

    @property
    def status(self) -> tuple[str, str]:
        """A few words, and a state from steps.STATES."""
        return STATUS[self.record.status if self.record else "unavailable"]

    @property
    def damaged(self) -> bool:
        return bool(self.record and self.record.status == "damaged")

    @property
    def needs_tool(self) -> bool:
        """To compare it with Redump. To verify it, every file but an ISO does."""
        return self.kind != "ISO" and (self.damaged or not (self.record and self.record.hashes))

    def as_dump(self) -> Dump:
        """The same game for the main window, where it can only be checked."""
        dump = Dump(self.title, [self.path], header=self.header, check_only=True, kind=self.kind)
        dump.part_sizes = [self.size]
        return dump

    @property
    def outcome(self) -> Result | HashMismatch | None:
        """The result of the last check, like the one of a merge. None if there is no result."""
        if self.damaged:
            return HashMismatch(f"{self.path.name} is damaged: its data is not the same as the "
                                "last time. Replace it with a good copy.")
        if self.status[1] == "todo":
            return None
        return Result(self.path, self.record.hashes, None,
                      RedumpResult(self.record.status, self.record.name, "checked before"),
                      (self.path,), self.stamp)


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
    stamp = file_stamp(path)
    game = Game(path, kind, header, stamp, 0, records.find(known, stamp, header.game_id))
    game.size = sum(file.stat().st_size for file in game.files)
    return game


def open_game(path: Path) -> Game:
    """One file, chosen by the user."""
    try:
        game = _read(Path(path), records.load())
    except OSError as error:
        raise DumpError(f"Cannot read {path}: {error.strerror or error}") from error
    if not game:
        raise DumpError(f"{Path(path).name} is not a Wii or GameCube game.")
    return game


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
    find_missing(found)
    return sorted(found, key=lambda game: (game.title.lower(), game.kind))


#################
# Missing discs #
#################

def _disc(name: str) -> tuple[str, int]:
    """'Game (Europe) (Disc 2)' -> 'Game (Europe)' and 2. 0 if it has only one disc."""
    match = re.match(r"(.+?) \(Disc (\d+)\)", name)
    return (match[1], int(match[2])) if match else (name, 0)


def find_missing(games: list[Game]) -> None:
    """Redump knows how many discs a game has. Without it, disc 2 still needs disc 1.

    All the discs of a game have the same ID.
    """
    here: dict[tuple, set[int]] = {}
    for game in games:
        here.setdefault((game.header.system, game.header.game_id), set()).add(
            game.header.disc_number)
    names = {system: saved_names(system, games[0].path.parent)
             for system in {game.header.system for game in games}}
    discs: dict[tuple, set[int]] = {}
    for system, known in names.items():
        for name in known.values():
            title, number = _disc(name)
            if number:
                discs.setdefault((system, title), set()).add(number)
    for game in games:
        system, number = game.header.system, game.header.disc_number
        sha1 = game.record.hashes.get("sha1", "") if game.record else ""
        needed = discs.get((system, _disc(names[system].get(sha1, ""))[0]), set(range(1, number)))
        game.missing = tuple(sorted(needed - here[system, game.header.game_id]))


def missing_text(game: Game) -> str:
    """'Disc 2 Missing', or nothing."""
    if not game.missing:
        return ""
    return (f"{'Disc' if len(game.missing) == 1 else 'Discs'} "
            f"{', '.join(map(str, game.missing))} Missing")


#############
# Filtering #
#############

@dataclass
class Filter:
    """What to show. An empty field shows everything."""
    text: str = ""  # words of the title, the file name or the ID
    system: str = ""  # "wii" or "gc"
    region: str = ""
    status: str = ""  # a key of STATUS, or "missing" for games without all their discs

    def shows(self, game: Game) -> bool:
        names = f"{game.title} {game.path.name} {game.header.game_id}".casefold()
        status = game.record.status if game.record else "unavailable"
        return (all(word in names for word in self.text.casefold().split())
                and self.system in ("", game.header.system)
                and self.region.casefold() in ("", game.header.region.casefold())
                and (self.status in ("", status) or self.status == "missing" and bool(
                    game.missing)))


##########################
# Checking and verifying #
##########################

def _hashes(game: Game, progress: Progress, cancel: Event) -> dict[str, str]:
    if game.kind == "ISO":
        return hash_file(game.path, progress, cancel)
    return export.hash_image(game.path, game.size, progress, cancel)


def _look_up(game: Game, hashes: dict[str, str], progress: Progress, online: bool) -> None:
    progress("redump", 0)
    redump = check_redump(hashes, game.header.system, game.path.parent, online)
    game.record = records.Record(hashes, redump.status, redump.name)
    records.remember(game.stamp, game.header.game_id, game.record)


def check(game: Game, progress: Progress, cancel: Event, online: bool) -> None:
    """Look a game up in Redump. Its checksums are calculated only the first time."""
    if game.damaged:
        verify(game, progress, cancel, online)  # the saved checksums are not those of the file
        return
    try:
        if file_stamp(game.path) != game.stamp:
            raise DumpError(f"{game.path.name} was changed. Refresh the list.")
        if game.record and game.record.hashes:
            hashes = game.record.hashes
        else:
            hashes = _hashes(game, progress, cancel)
        _look_up(game, hashes, progress, online)
    except OSError as error:
        raise DumpError(f"Read error: {error.strerror or error}") from error


def verify(game: Game, progress: Progress, cancel: Event, online: bool) -> None:
    """Read the whole file again and compare it with the checksums of the last time.

    Without them, this time is the first: the checksums are saved. A program that changes
    a file also changes its date, and then the file counts as a new one. So a difference
    here means that the data went bad on the drive.
    """
    known = game.record.hashes if game.record else {}
    try:
        if file_stamp(game.path) != game.stamp:
            raise DumpError(f"{game.path.name} was changed. Refresh the list.")
        try:
            hashes = _hashes(game, progress, cancel)
        except export.ToolError:
            if not known:
                raise
            hashes = {}  # it was readable the last time
        if known and (not hashes or any(hashes[k] != known[k] for k in hashes.keys() & known)):
            game.record = records.Record(known, "damaged", game.record.name)
            records.remember(game.stamp, game.header.game_id, game.record)
            raise game.outcome
        _look_up(game, {**known, **hashes}, progress, online)
    except OSError as error:
        raise DumpError(f"Read error: {error.strerror or error}") from error


def summary(games: list[Game], total: int = 0) -> str:
    """total is the number of all the games if only some of them are shown."""
    good = sum(game.status[1] == "ok" for game in games)
    size = sum(game.size for game in games)
    count = plural(len(games), "game")
    if total > len(games):
        count = f"{len(games)} of {plural(total, 'game')}"
    text = f"{count}  ·  {gigabytes(size)}  ·  {good} in Redump"
    damaged = sum(game.damaged for game in games)
    if damaged:
        text += f"  ·  {damaged} damaged"
    missing = len({(game.header.system, game.header.game_id) for game in games if game.missing})
    return f"{text}  ·  {missing} with missing discs" if missing else text
