"""Remember the checksums and the Redump result of files that were checked.

A file is known by its size, date and game ID, so it can be renamed or moved.
"""

from __future__ import annotations

import json
import threading
from dataclasses import asdict, dataclass

from . import config

_lock = threading.Lock()


####################
# One checked file #
####################

@dataclass
class Record:
    hashes: dict[str, str]
    status: str  # as in online.RedumpResult
    name: str = ""  # in Redump


######################
# Reading and saving #
######################

def _file():
    return config.config_file().with_name("checked.json")


def _key(stamp: tuple[int, int], game_id: str) -> str:
    return f"{stamp[0]}-{stamp[1]}-{game_id}"


def load() -> dict[str, Record]:
    try:
        saved = json.loads(_file().read_text("utf-8"))
        return {key: Record(**value) for key, value in saved.items()}
    except (OSError, ValueError, TypeError, AttributeError):
        return {}


def find(known: dict[str, Record], stamp: tuple[int, int], game_id: str) -> Record | None:
    return known.get(_key(stamp, game_id))


def remember(stamp: tuple[int, int], game_id: str, record: Record) -> None:
    with _lock:
        known = load()
        known[_key(stamp, game_id)] = record
        try:
            path = _file()
            path.parent.mkdir(parents=True, exist_ok=True)
            temp = path.with_suffix(".tmp")
            temp.write_text(json.dumps({k: asdict(v) for k, v in known.items()}), "utf-8")
            temp.replace(path)
        except OSError:
            pass  # it will be checked again next time
