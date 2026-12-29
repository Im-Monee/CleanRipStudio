"""Start the window, or the command line with --cli or any command."""

import sys


def main() -> int:
    args = sys.argv[1:]
    if args in ([], ["--gui"]):
        try:
            from .gui import main as gui_main
        except ImportError as error:
            print(f"The window cannot start ({error}).\n"
                  "Install it with: pip install -r requirements.txt\n"
                  "Opening the command line instead.\n")
        else:
            return gui_main()
    from .cli import main as cli_main
    return cli_main([a for a in args if a not in ("--cli", "--gui")])


def show_crash() -> None:
    """Show the error in a message box: pythonw has no console to print it."""
    import ctypes
    import traceback
    ctypes.windll.user32.MessageBoxW(
        None, traceback.format_exc()[-2000:], "CleanRip Studio cannot start", 0x10)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        if sys.platform == "win32" and sys.stderr is None:
            show_crash()
        raise
