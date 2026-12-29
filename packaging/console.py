"""Start of the CleanRipStudio-cli program: the numbered menu and the commands."""

import sys

from cleanripstudio.cli import main

if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        # Output saved to a file may not have every letter of a game's title.
        stream.reconfigure(errors="replace")
    sys.exit(main([a for a in sys.argv[1:] if a != "--cli"]))
