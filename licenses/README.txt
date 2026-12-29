CleanRip Studio itself is under the GNU GPL, version 3 or later. See GPL-3.0.txt.
  Source: https://github.com/Im-Monee/CleanRipStudio

CleanRip Studio for Windows contains these works by other people.

Qt and Qt for Python (PySide6, Shiboken6)
  License: GNU LGPL version 3. See LGPL-3.0.txt, and GPL-3.0.txt, which it refers to.
  Used without changes, as separate DLL files that the program unpacks when it starts.
  Only in CleanRipStudio.exe, not in CleanRipStudio-cli.exe.
  Source: https://code.qt.io/cgit/pyside/pyside-setup.git/
          https://download.qt.io/official_releases/qt/
  You may replace these libraries with your own version: change the version in
  requirements-build.txt, or the files in .venv-build, and run build-windows.bat
  from the source of CleanRip Studio.

The logo and the icon
  Modified from the CleanRip logo by emu_kidid.
  License: GNU GPL version 2 or later. See LICENSE-CleanRip-GPLv2.txt.
  Source: https://github.com/emukidid/cleanrip
  The STUDIO lettering uses the Rokkitt font.
  Font license: SIL Open Font License 1.1. See LICENSE-Rokkitt.txt.
  CleanRip Studio is an unofficial companion tool, not made by CleanRip's author.

Inter, the font
  License: SIL Open Font License 1.1. See Inter-OFL.txt.
  Source: https://github.com/rsms/inter

Python, with the libraries it includes, such as OpenSSL
  License: see Python.txt.
  Source: https://www.python.org/downloads/source/

PyInstaller, the part that starts the program
  License: GNU GPL version 2 or later, with an exception that allows programs like
  this one. See PyInstaller.txt.
  Source: https://github.com/pyinstaller/pyinstaller

nodtool, used to export and read compressed games, and to decrypt damaged dumps
  Not included here. The program downloads it from its own page after asking you.
  License: MIT or Apache 2.0.
  Source: https://github.com/encounter/nod
