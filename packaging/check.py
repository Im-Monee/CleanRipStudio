"""Try the programs in the dist folder: a real export of a made-up disc, then the window."""

import subprocess
import sys
import tempfile
import time
from pathlib import Path

from build_info import HAS_WINDOW, ROOT, SUFFIX, VERSION, WINDOWS

DIST = ROOT / "dist"
GAMECUBE = 1_459_978_240  # the size of every GameCube disc


def check_export() -> None:
    program = str(DIST / f"CleanRipStudio-cli{SUFFIX}")
    version = subprocess.run([program, "--version"], capture_output=True, text=True, check=True)
    assert version.stdout.strip() == VERSION, version.stdout
    with tempfile.TemporaryDirectory() as folder:
        iso = Path(folder) / "Example.iso"
        if WINDOWS:  # the empty part of the disc then takes no space on the drive
            iso.touch()
            subprocess.run(["fsutil", "sparse", "setflag", str(iso)], capture_output=True)
        with iso.open("r+b" if iso.exists() else "wb") as file:
            file.write(b"GXXE01".ljust(0x1C, b"\0") + b"\xc2\x33\x9f\x3d" + b"Example Game")
            file.seek(GAMECUBE - 1)
            file.write(b"\0")
        # This downloads nodtool, writes the copy and reads it back.
        subprocess.run([program, "export", str(iso), "rvz", "-y"], check=True, timeout=600)
        assert iso.with_suffix(".rvz").stat().st_size > 0


def window_is_open() -> bool:
    if WINDOWS:
        import ctypes
        return bool(ctypes.windll.user32.FindWindowW(None, "CleanRip Studio"))
    return subprocess.run(["xdotool", "search", "--name", "^CleanRip Studio$"],
                          capture_output=True).returncode == 0


def check_window() -> None:
    program = subprocess.Popen([str(DIST / f"CleanRipStudio{SUFFIX}")])
    try:
        for _ in range(60):
            time.sleep(1)
            assert program.poll() is None, "The window program stopped."
            if window_is_open():
                return
        raise AssertionError("The window did not open.")
    finally:
        if WINDOWS:
            # The program runs in a second process, which would stay open.
            subprocess.run(["taskkill", "/PID", str(program.pid), "/T", "/F"], capture_output=True)
        else:
            program.terminate()


if __name__ == "__main__":
    check_export()
    if HAS_WINDOW:
        check_window()
    print("The programs work.")
    sys.exit()
