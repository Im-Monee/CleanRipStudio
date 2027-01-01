"""Start of the CleanRipStudio-cli program: the numbered menu and the commands."""

import sys

from cleanripstudio.cli import main

if __name__ == "__main__":
    sys.exit(main([a for a in sys.argv[1:] if a != "--cli"]))
