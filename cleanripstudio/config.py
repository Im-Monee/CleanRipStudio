"""Settings and cache folders, shared by the window and the command line."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from . import __version__

######################
# Names and defaults #
######################

APP = "CleanRipStudio"
OLD_APP = "CleanRipCombiner"  # the name before version 0.6
USER_AGENT = f"{APP}/{__version__}"
# theme: "light", "dark", or "system". color: a name in themes.py.
# delete_parts: "ask", "delete" or "keep" the .part files after a perfect merge.
# library: the folder with the games, where the SD card is imported to.
# library_view: "list" or "covers".
# parallel_covers: how many are downloaded at the same time. 0: all of them.
# keep_results: the Redump results stay after the program closes.
# hidden_recent: the files that the user removed from Recently Finished.
# notify: a message, or a sound on the command line, when a long job ends.
DEFAULTS = {"theme": "system", "color": "blue", "last_folder": "", "online": True,
            "delete_parts": "ask", "library": "", "library_view": "list",
            "import_format": "iso", "keep_iso": True, "parallel_covers": 4, "keep_results": False,
            "notify": True, "hidden_recent": []}


###########
# Folders #
###########

def _base(windows_var: str, xdg_var: str, fallback: str) -> Path:
    if sys.platform == "win32":
        root = Path(os.environ.get(windows_var) or Path.home())
    else:
        root = Path(os.environ.get(xdg_var) or Path.home() / fallback)
    if not (root / APP).exists() and (root / OLD_APP).is_dir():
        try:
            (root / OLD_APP).rename(root / APP)
        except OSError:
            pass  # in use: it starts with new settings
    return root / APP


def config_file() -> Path:
    return _base("APPDATA", "XDG_CONFIG_HOME", ".config") / "settings.json"


def cache_dir() -> Path:
    return _base("LOCALAPPDATA", "XDG_CACHE_HOME", ".cache") / "cache"


######################
# Reading and saving #
######################

def load() -> dict:
    settings = dict(DEFAULTS)
    try:
        saved = json.loads(config_file().read_text("utf-8"))
        settings.update({k: v for k, v in saved.items()
                         if k in DEFAULTS and type(v) is type(DEFAULTS[k])})
    except (OSError, ValueError, AttributeError):
        pass
    if settings["delete_parts"] not in ("ask", "delete", "keep"):
        settings["delete_parts"] = "ask"
    if settings["library_view"] not in ("list", "covers"):
        settings["library_view"] = "list"
    if settings["import_format"] not in ("iso", "wbfs", "rvz"):
        settings["import_format"] = "iso"
    settings["hidden_recent"] = [name for name in settings["hidden_recent"]
                                 if isinstance(name, str)]
    settings["parallel_covers"] = max(0, settings["parallel_covers"])
    return settings


def save(settings: dict) -> None:
    path = config_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".tmp")  # an interrupted write does not lose the old settings
    temp.write_text(json.dumps(settings, indent=2), "utf-8")
    temp.replace(path)
