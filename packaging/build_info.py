"""Shared by build.py and the two .spec files."""

import platform
import re
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = re.search(r'__version__ = "(.+)"',
                    (ROOT / "cleanripstudio/__init__.py").read_text("utf-8")).group(1)
# The icon of both programs. Without it they get the standard one.
ICON = str(HERE / "icon.ico") if (HERE / "icon.ico").is_file() else None
WINDOWS = sys.platform == "win32"
SUFFIX = ".exe" if WINDOWS else ""
HOOKS = [] if WINDOWS else [str(HERE / "linux_hook.py")]
# Qt for Python does not exist for 32-bit computers, so they only get the command line.
HAS_WINDOW = struct.calcsize("P") == 8


def package_name() -> str:
    """The name of the download, without its ending."""
    system = "windows" if WINDOWS else "linux"
    if not HAS_WINDOW:
        kind = "-x86-cli"
    elif platform.machine().lower() in ("arm64", "aarch64"):
        kind = "-arm64"
    else:
        kind = "" if WINDOWS else "-x64"
    return f"CleanRipStudio-{VERSION}-{system}{kind}"


def version_info(file_name: str, description: str):
    """What Windows shows in the properties of a program."""
    if not WINDOWS:
        return None
    from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                     StringTable, VarFileInfo, VarStruct,
                                                     VSVersionInfo)
    numbers = tuple(([int(n) for n in VERSION.split(".")] + [0] * 4)[:4])
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([StringTable("040904B0", [
            StringStruct("FileDescription", description),
            StringStruct("FileVersion", VERSION),
            StringStruct("OriginalFilename", file_name),
            StringStruct("ProductName", "CleanRip Studio"),
            StringStruct("ProductVersion", VERSION)])]),
            VarFileInfo([VarStruct("Translation", [0x409, 1200])])])
