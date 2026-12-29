"""Start of the CleanRipStudio program. On Windows it has no console, so it uses message boxes."""

import ctypes
import sys


def show(text: str, icon: int) -> None:
    if sys.platform != "win32":
        print(text)
        return
    ctypes.windll.user32.MessageBoxW(None, text, "CleanRip Studio", icon)


def main() -> int:
    from cleanripstudio import __version__
    args = sys.argv[1:]
    if args == ["--version"]:
        show(f"CleanRip Studio {__version__}", 0x40)
        return 0
    if args not in ([], ["--gui"]):
        show(f"Unknown option: {' '.join(args)}\n\n"
             "This program only opens the window. For commands, use CleanRipStudio-cli.",
             0x30)
        return 2
    from cleanripstudio.gui import main as gui_main
    return gui_main()


if __name__ == "__main__":
    try:
        code = main()
    except Exception:
        if sys.platform != "win32":
            raise
        from cleanripstudio.__main__ import show_crash
        show_crash()
        code = 1
    sys.exit(code)
