"""Find a connected SD card or USB drive that CleanRip has written to."""

from __future__ import annotations

import sys
from pathlib import Path

####################
# Connected drives #
####################

LINUX = ("/media/", "/run/media/", "/mnt/")


def _drives() -> list[Path]:
    if sys.platform == "win32":
        import ctypes
        kernel = ctypes.windll.kernel32
        # The system drive is not a card. 2 is removable, 3 is fixed: many USB disks say so.
        names = [f"{chr(65 + n)}:\\" for n in range(26) if kernel.GetLogicalDrives() >> n & 1]
        return [Path(n) for n in names if n[0] != "C" and kernel.GetDriveTypeW(n) in (2, 3)]
    if sys.platform == "darwin":
        return list(Path("/Volumes").iterdir())
    lines = Path("/proc/mounts").read_text("utf-8", "replace").splitlines()
    mounts = [line.split()[1].replace("\\040", " ") for line in lines]
    return [Path(m) for m in mounts if m.startswith(LINUX)]


#####################
# Drives with dumps #
#####################

def has_dumps(drive: Path) -> bool:
    """CleanRip has a folder for each game. Its old versions write to the top of the drive."""
    try:
        return (any(not iso.parent.name.endswith("(incomplete)")
                    for iso in drive.glob("cleanrip/dumps/*/*.iso"))
                or any(drive.glob("*.part0.iso")) or any(drive.glob("*-dumpinfo.txt")))
    except OSError:
        return False


def find() -> list[Path]:
    try:
        return [drive for drive in _drives() if has_dumps(drive)]
    except OSError:
        return []
