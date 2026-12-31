"""Year, developer, genre, players and story of a game, from the database of GameTDB.

The whole database is downloaded when the user asks for it, so GameTDB is never told which
games someone has. Its FAQ allows the use in programs with a link to the site:
https://www.gametdb.com/Main/FAQ
"""

from __future__ import annotations

import http.client
import threading
import time
import xml.etree.ElementTree as ET
import zipfile
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from . import online
from .dump import DumpError

DATABASE = "https://www.gametdb.com/wiitdb.zip?LANG=EN&GAMECUBE=1"
PAGE = "https://www.gametdb.com/Wii/{game_id}"
MAX_AGE = 30 * 24 * 3600  # then an update is offered

_lock = threading.Lock()
_loaded: tuple[float, dict[str, Details]] | None = None  # date of the file, games by ID


############
# One game #
############

@dataclass
class Details:
    title: str = ""
    released: str = ""
    developer: str = ""
    publisher: str = ""
    genre: str = ""
    players: str = ""
    rating: str = ""
    story: str = ""

    @property
    def lines(self) -> list[tuple[str, str]]:
        """What is known, with its name."""
        found = (("Released", self.released), ("Developer", self.developer),
                 ("Publisher", self.publisher), ("Genre", self.genre),
                 ("Players", self.players), ("Rating", self.rating))
        return [(name, value) for name, value in found if value]


########################
# Reading the database #
########################

def _number(node: ET.Element | None, name: str) -> int:
    text = node.get(name, "") if node is not None else ""
    return int(text) if text.isascii() and text.isdigit() else 0


def _date(node: ET.Element | None) -> str:
    months = ("January February March April May June July August September October "
              "November December").split()
    year, month, day = (_number(node, name) for name in ("year", "month", "day"))
    if not year:
        return ""
    if not 1 <= month <= 12:
        return str(year)
    return f"{months[month - 1]} {day}, {year}" if day else f"{months[month - 1]} {year}"


def _details(game: ET.Element) -> Details:
    def text(name: str) -> str:
        return " ".join((game.findtext(name) or "").split())
    english = next((x for x in game.iter("locale") if x.get("lang") == "EN"), None)
    title = (english.findtext("title") or "").strip() if english is not None else ""
    story = (english.findtext("synopsis") or "").strip() if english is not None else ""
    count, together = _number(game.find("input"), "players"), _number(game.find("wi-fi"), "players")
    players = f"1 to {count}" if count > 1 else "1" if count else ""
    if together > 1:
        players += f"{', ' if players else ''}up to {together} online"
    rating = game.find("rating")
    genre = ", ".join(word.strip() for word in text("genre").split(",") if word.strip())
    return Details(
        title, _date(game.find("date")), text("developer"), text("publisher"),
        genre[:1].upper() + genre[1:], players,
        f"{rating.get('type', '')} {rating.get('value', '')}".strip()
        if rating is not None and rating.get("value") else "", story)


def _parse(data: bytes) -> dict[str, Details]:
    root = ET.fromstring(data)
    if root.tag != "datafile":
        raise ValueError("not the database")
    # Games made by fans have the type CUSTOM and can use the ID of a real one.
    return {game.findtext("id", ""): _details(game) for game in root.iter("game")
            if game.findtext("type") in (None, "", "Wii", "GameCube")}


def _file() -> Path:
    return online.cache_dir() / "wiitdb.xml"


def saved() -> bool:
    return _file().is_file()


def old() -> bool:
    """True if an update is worth offering."""
    return saved() and time.time() - _file().stat().st_mtime > MAX_AGE


def find(game_id: str) -> Details | None:
    """The details of a game from the saved database. The first call takes a moment."""
    global _loaded
    with _lock:
        try:
            date = _file().stat().st_mtime
            if not _loaded or _loaded[0] != date:
                _loaded = date, _parse(_file().read_bytes())
        except (OSError, ValueError, ET.ParseError):
            return None
        return _loaded[1].get(game_id)


def download() -> None:
    try:
        with zipfile.ZipFile(BytesIO(online._get(DATABASE, 60))) as archive:
            data = archive.read("wiitdb.xml")
        _parse(data)  # never replace a good file with a broken one
        online._write(_file(), data)
    except (OSError, ValueError, KeyError, ET.ParseError, zipfile.BadZipFile,
            http.client.HTTPException) as error:
        raise DumpError(f"The details could not be downloaded from GameTDB: {error}") from error
