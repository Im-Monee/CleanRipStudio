# Building

## Run from source

Needs Python 3.10 or newer. The first start downloads the window toolkit.

* Windows: double-click `start-windows.bat`
* Linux: run `./start-linux.sh`

The command line needs nothing but Python: `python3 -m cleanripstudio --cli`

## Tests

    python3 -m pip install pytest
    python3 -m pytest

They use made-up data, never game files. The tests of the window need PySide6.

## Build the Windows programs

Double-click `build-windows.bat`. The first time it downloads the build tools into `.venv-build`.
The two programs and the zip go in the `dist` folder. Their icon is `packaging\icon.ico`.

GitHub can also build them: in *Actions*, choose *Windows programs*, then *Run workflow*. The zip goes in a
draft release, which stays hidden until you publish it.
