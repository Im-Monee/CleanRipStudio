# Building

## Run from source

Requires Python 3.10 or newer. The first start downloads the window toolkit.

* Windows: double-click `start-windows.bat`
* Linux: run `./start-linux.sh`

The command line needs nothing but Python: `python3 -m cleanripstudio --cli`

## Tests

    python3 -m pip install pytest
    python3 -m pytest

They use made-up data, never game files. The tests of the window need PySide6.

## Build the programs

A program is built on the kind of computer it is for. The result goes in the `dist` folder.

* Windows: double-click `build-windows.bat`. The first time, it downloads the build tools into `.venv-build`.
* Linux: in a Python environment of its own, run

      python3 -m pip install -r requirements-build.txt
      python3 packaging/build.py

Qt for Python does not exist for 32-bit computers. There, install `requirements-build-cli.txt`
instead: only the command line is built.

`python3 packaging/check.py` tries the programs in `dist`: it exports a made-up disc, which
downloads nodtool, and opens the window. On Linux, it needs `xdotool`.

GitHub can build all of them: in *Actions*, choose *Programs*, then *Run workflow*. The files go in a
draft release, which stays hidden until you publish it. If that version is already published, they
stay in the run, unless you tick *Replace the files of this version*.
