"""Find games that are in the library more than once, and remove the copies the user chooses."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from .dump import DumpError, gigabytes, plural
from .library import Game
from .merge import file_stamp

SAME, DIFFERENT, UNKNOWN = "same", "different", "unknown"
MEANING = {
    SAME: "All of these files hold exactly the same data.",
    DIFFERENT: "The data is not the same: one of them may be modified or made without the "
               "unused data of the disc.",
    UNKNOWN: "Not all of them were checked, so it is not certain that they hold the same data. "
             "Check them with Redump in the library to find out."}


######################
# Copies of one game #
######################

@dataclass
class Group:
    """Files with the same game ID, disc number and version."""
    games: list[Game]

    @property
    def title(self) -> str:
        return self.games[0].title

    @property
    def data(self) -> str:
        """SAME only if the checksums of every file prove it."""
        if any(game.damaged for game in self.games):
            return DIFFERENT
        known = [game.record.hashes.get("sha1") if game.record else None for game in self.games]
        found = {value for value in known if value}
        if len(found) > 1:
            return DIFFERENT
        return SAME if all(known) else UNKNOWN

    @property
    def can_free(self) -> int:
        """What is freed if only the smallest copy stays."""
        return sum(game.size for game in self.games) - min(game.size for game in self.games)


def find(games: list[Game]) -> list[Group]:
    groups: dict[tuple, list[Game]] = {}
    for game in games:
        if game.path.is_symlink():
            continue  # not a copy: without the real file there is nothing left
        header = game.header
        key = header.system, header.game_id, header.disc_number, header.version
        groups.setdefault(key, []).append(game)
    found = [Group(sorted(same, key=lambda game: -game.size))
             for same in groups.values() if len(same) > 1]
    return sorted(found, key=lambda group: -group.can_free)


def summary(groups: list[Group]) -> str:
    if not groups:
        return "There are no duplicates"
    space = sum(group.can_free for group in groups)
    return (f"{plural(len(groups), 'game')} with more than one copy  ·  up to "
            f"{gigabytes(space)} can be freed")


###############################################################
# Removing                                                    #
# One copy of each game must stay, and it must not be damaged #
###############################################################

def check(groups: list[Group], chosen: list[Game]) -> None:
    """Raise DumpError if the chosen files cannot be removed safely."""
    paths = {game.path for game in chosen}
    for group in groups:
        if not any(game.path in paths for game in group.games):
            continue
        rest = [game for game in group.games if game.path not in paths]
        if not rest:
            raise DumpError(f"Keep at least one copy of {group.title}.")
        try:
            safe = any(not game.damaged and file_stamp(game.path) == game.stamp for game in rest)
        except OSError:
            safe = False
        if not safe:
            raise DumpError(f"The other copy of {group.title} is damaged, changed, or no longer "
                            "there. Nothing was removed.")


def remove(groups: list[Group], chosen: list[Game], away: Callable[[Path], None]) -> list[str]:
    """Remove the files with away(), which raises OSError. Return a line for each that stays."""
    check(groups, chosen)
    failed = []
    for game in chosen:
        try:
            if file_stamp(game.path) != game.stamp:
                raise OSError(0, "it was changed")
            # The first file goes last: without it, the others of a split game are hidden.
            for path in reversed(game.files):
                away(path)
        except OSError as error:
            failed.append(f"{game.path.name}: {error.strerror or error}")
    return failed
