"""Shared by the two .spec files."""

import re
from pathlib import Path

from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct,
                                                 StringTable, VarFileInfo, VarStruct,
                                                 VSVersionInfo)

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
VERSION = re.search(r'__version__ = "(.+)"',
                    (ROOT / "cleanripstudio/__init__.py").read_text("utf-8")).group(1)
# The icon of both programs. Without it they get the standard one.
ICON = str(HERE / "icon.ico") if (HERE / "icon.ico").is_file() else None


def version_info(file_name: str, description: str) -> VSVersionInfo:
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
