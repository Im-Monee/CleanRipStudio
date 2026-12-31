"""Remember the checksums and the Redump result of files that were checked.

A file is known by its size, date and game ID, so it can be renamed or moved.
The checksums are always saved, because Verify Files needs them. The Redump results are
saved only if the user wants that. If not, they are gone when the program closes.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass

from . import config

_lock = threading.RLock()
_session: dict[str, Record] = {}  # what was checked since the program started


####################
# One checked file #
####################

@dataclass
class Record:
    hashes: dict[str, str]
    status: str  # as in online.RedumpResult, or "damaged"
    name: str = ""  # in Redump

    def without_result(self) -> Record:
        """That a file went bad is not from Redump, so it stays."""
        return self if self.status == "damaged" else Record(self.hashes, "unavailable")


######################
# Reading and saving #
######################

def _file():
    return config.config_file().with_name("checked.json")


def _key(stamp: tuple[int, int], game_id: str) -> str:
    return f"{stamp[0]}-{stamp[1]}-{game_id}"


def _read() -> dict[str, Record]:
    try:
        saved = json.loads(_file().read_text("utf-8"))
        return {key: Record(**value) for key, value in saved.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def _write(known: dict[str, Record], results: bool) -> None:
    if not results:
        known = {key: record.without_result() for key, record in known.items()}
    try:
        path = _file()
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(".tmp")
        temp.write_text(json.dumps({k: asdict(v) for k, v in known.items()}), "utf-8")
        temp.replace(path)
    except OSError:
        pass  # it will be checked again next time


def load() -> dict[str, Record]:
    with _lock:
        saved = _read()
        if not config.load()["keep_results"]:
            saved = {key: record.without_result() for key, record in saved.items()}
        return saved | _session


def find(known: dict[str, Record], stamp: tuple[int, int], game_id: str) -> Record | None:
    return known.get(_key(stamp, game_id))


def remember(stamp: tuple[int, int], game_id: str, record: Record) -> None:
    with _lock:
        _session[_key(stamp, game_id)] = record
        _write(_read() | _session, config.load()["keep_results"])


def keep_results(on: bool) -> None:
    """Save the results from now on, or delete the saved ones. The program still has them.

    Call this before the setting changes: without it, load() does not see the saved results.
    """
    with _lock:
        _session.update(load())
        _write(_session, on)


def start() -> None:
    """Delete the results of the last time, unless the user wants to keep them."""
    with _lock:
        saved = _read()
        if not config.load()["keep_results"] and any(
                record != record.without_result() for record in saved.values()):
            _write(saved, False)


def size() -> int:
    """The bytes on the drive."""
    try:
        return _file().stat().st_size
    except OSError:
        return 0
