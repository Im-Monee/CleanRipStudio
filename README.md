<p align="center">
  <img src="cleanripstudio/images/logo.png" alt="" width="520">
</p>

<h1 align="center">CleanRip Studio</h1>

<p align="center">
  <b>Turns the Wii and GameCube dumps of <a href="https://github.com/emukidid/cleanrip">CleanRip</a> into a verified collection</b>
</p>

<p align="center">
  <a href="https://github.com/Im-Monee/CleanRipStudio/releases/latest"><img src="https://img.shields.io/github/v/release/Im-Monee/CleanRipStudio?label=release&color=e8743b" alt="Latest release"></a>
  <a href="https://github.com/Im-Monee/CleanRipStudio/releases"><img src="https://img.shields.io/github/downloads/Im-Monee/CleanRipStudio/total?label=downloads&color=4c9a2a" alt="Downloads"></a>
  <a href="#install"><img src="https://img.shields.io/badge/platform-Windows%20%2F%20Linux-1b76cc" alt="Platform: Windows and Linux"></a>
  <a href="#install"><img src="https://img.shields.io/badge/processor-x64%20%2F%20ARM64%20%2F%20x86-7a52c7" alt="Processor: x64, ARM64 and x86"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-GPL--3.0--or--later-0b7fc0" alt="License: GPL 3.0 or later"></a>
</p>

<p align="center">
  <a href="https://github.com/Im-Monee/CleanRipStudio/releases/latest">Download</a> •
  <a href="#features">Features</a> •
  <a href="#screenshots">Screenshots</a> •
  <a href="#requirements">Requirements</a> •
  <a href="#install">Install</a> •
  <a href="#update">Update</a> •
  <a href="#help">Help</a> •
  <a href="#documentation">Documentation</a> •
  <a href="docs/BUILDING.md">Building</a> •
  <a href="#credits-and-license">Credits and License</a>
</p>

---

CleanRip Studio takes the Wii and GameCube dumps that
[CleanRip](https://github.com/emukidid/cleanrip) writes to an SD card. It joins the parts, proves
that every byte is right, and saves the games in the format you want. If a Wii dump is damaged,
it shows where, and it can combine two damaged dumps into a good one. It works on Windows and Linux, with a window or with a numbered menu.

![The main window with four games, a cover, and a disc](docs/window.png)

> [!NOTE]
> **No game data is included.** You need your own dumps. They are only read: the program never
> changes them, and it deletes the parts only if you say so.

> [!IMPORTANT]
> This is an **unofficial** companion tool. It was not made or endorsed by emu_kidid, the author
> of CleanRip. The code was written with help from AI.

## Features

| | |
|---|---|
| **Main window** | the folder with your games, the game that is running, the ones with a problem, six activities, and the last five games |
| **Import an SD card** | one click for the whole card: it finds the dumps, then merges, verifies, and exports them |
| **Find the damage** | shows which places of a bad Wii dump are damaged and in which `.part` file |
| **Repair a dump** | makes one good ISO from two or more dumps of the same disc that are damaged in different places |
| **Library** | all your games with cover, format, size, and Redump result: ISO, WBFS, RVZ, WIA, and CISO. With search and filters, as a list or as a wall of covers. |
| **Game details** | year, developer, genre, players, and story of each game, from GameTDB |
| **All covers and discs** | downloads every cover and disc that GameTDB has for Wii or GameCube, if you want them all |
| **Find duplicates** | shows the games you have more than once and how much space you can free. One good copy always stays. |
| **Verify the library** | reads your files again and tells you if one went bad on the drive |
| **Merge and verify** | joins the parts and compares the ISO with every checksum in `-dumpinfo.txt`, then with Redump |
| **Several games** | select the games you want, or the whole SD card. They run one after another, with a summary at the end. |
| **Color themes** | ten of them, such as Cherry, Forest, Honey, and Dark Red, each with a light and a dark form |
| **Work in the background** | close the window of a long job and it goes on. The top of the main window shows its progress. |
| **Check ISOs** | looks up ISOs you already have in Redump without changing them |
| **Export** | writes a smaller copy: WBFS for USB loaders or RVZ for Dolphin. The ISO stays as it is. |
| **Export many games** | writes WBFS or RVZ copies of many ISOs in one go and shows the space they need first |
| **Rename files** | gives your files the names of Redump. You see every new name first and can undo it. |
| **Missing discs** | tells you if a disc of a game with more than one is not in your folder |
| **Drag and drop** | drag files onto the main window, and the program merges, checks, or restores them |
| **Long jobs** | the computer stays awake, and a message tells you when the job ends |
| **Restore ISO** | turns an RVZ, WBFS, WIA, or CISO file back into an ISO and looks it up in Redump |
| **Convert region** | writes a copy with a different region lock. The language and the game do not change. |

How each of these works is in [docs/DETAILS.md](docs/DETAILS.md).

## Screenshots

<p align="center">
  <a href="docs/screenshots/library-window.png"><img src="docs/screenshots/library-window.png" alt="The library with four games" width="99%"></a>
  <a href="docs/screenshots/import-window.png"><img src="docs/screenshots/import-window.png" alt="Importing an SD card" width="49%"></a>
  <a href="docs/screenshots/export-window.png"><img src="docs/screenshots/export-window.png" alt="Exporting a game" width="49%"></a>
</p>

<sub>The games and results are examples. Covers and discs from <a href="https://www.gametdb.com">GameTDB</a>.</sub>

## Requirements

| | |
|---|---|
| **Computer** | Windows 10 or newer, or Linux, with a 64-bit Intel, AMD, or ARM processor. 32-bit computers get the numbered menu without the window. |
| **Dumps** | the folder made by CleanRip, on the SD card or copied to the computer |
| **Free space** | 1.4 GB for a GameCube game, 4.4 GB or 8 GB for a Wii game |
| **Internet** | for the Redump list, the covers, nodtool, and the notice of new versions. You can turn it off. |

## Install

1. Download the file for your computer from [Releases](../../releases/latest). You do not need Python.

   | Computer | Windows | Linux |
   |---|---|---|
   | **Intel or AMD, 64-bit** (most computers) | `windows.zip` | `linux-x64.tar.gz` |
   | **ARM, 64-bit** | `windows-arm64.zip` | `linux-arm64.tar.gz` |
   | **Intel or AMD, 32-bit** (numbered menu only) | `windows-x86-cli.zip` | `linux-x86-cli.tar.gz` |

2. Extract it to a folder of its own and keep the files together.
3. Start it.
   - **Windows:** open `CleanRipStudio.exe`. If SmartScreen stops it, choose *More info*, then *Run anyway*. For the numbered menu, open `CleanRipStudio-cli.exe`.
   - **Linux:** run `./CleanRipStudio`, or `./CleanRipStudio-cli` for the numbered menu. They need glibc 2.35 or newer, such as Ubuntu 22.04 (on ARM, 2.39, such as Ubuntu 24.04; on 32-bit, 2.36, such as Debian 12). On an older or different system, use the source code: see [docs/BUILDING.md](docs/BUILDING.md).
4. Connect the SD card and choose *Import SD Card*. Pick a folder for your games and a format,
   then choose *Import*.

To choose the games yourself, use *Merge a Dump*, then *Merge and Verify*. The ISO then goes in the
same folder as the parts. SD cards are often FAT32, which cannot hold files over 4 GB: in that
case, the program asks for another folder.

## Update

When a new version is available, the window shows a button that opens the download page. Extract the
new version over the old one. Your settings are kept.

## Help

Open an [issue](../../issues). Say which system you use, what you did, and the message you saw.
Never attach game files.

## Documentation

Everything is in [docs/](docs/README.md):

- [docs/DETAILS.md](docs/DETAILS.md): what each function does and the commands for scripts.
- [docs/BUILDING.md](docs/BUILDING.md): running from source, the tests, and building the programs.
- [docs/CODE.md](docs/CODE.md): how the code is organized, for programmers.

## Credits and License

CleanRip Studio is under the [GNU General Public License, version 3](LICENSE) or later.

- The logo and the icon are modified from the CleanRip logo by
  [emu_kidid](https://github.com/emukidid/cleanrip) (GPL, version 2 or later).
- The list of known discs comes from [Redump](https://redump.info), and the covers and
  details of the games come from [GameTDB](https://www.gametdb.com).
- Exporting, restoring, finding and repairing the damage, and reading compressed games use [nodtool](https://github.com/encounter/nod) by Luke Street (MIT or Apache 2.0).
  It is not included; the program downloads it after asking you.
- The window uses Qt for Python and the Inter font. Every license is in
  [licenses/](licenses/README.txt).

Wii and GameCube are trademarks of Nintendo. This project is not affiliated with Nintendo.
