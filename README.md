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
it shows where. It works on Windows and Linux, with a window or with a numbered menu.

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
| **Import an SD card** | one click for the whole card: it finds the dumps, then merges, verifies, and exports them |
| **Find the damage** | shows which places of a bad Wii dump are damaged and in which `.part` file |
| **Library** | all your games with cover, format, size, and Redump result: ISO, WBFS, RVZ, WIA, and CISO |
| **Merge and verify** | joins the parts and compares the ISO with every checksum in `-dumpinfo.txt`, then with Redump |
| **Several games** | select the games you want, or the whole SD card. They run one after another, with a summary at the end. |
| **Check ISOs** | looks up ISOs you already have in Redump without changing them |
| **Export** | writes a smaller copy: WBFS for USB loaders or RVZ for Dolphin. The ISO stays as it is. |
| **Convert region** | writes a copy with a different region lock. The language and the game do not change. |

How each of these works is in [docs/DETAILS.md](docs/DETAILS.md).

## Screenshots

<table>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/library.png"><img src="docs/screenshots/library.png" alt="Library"></a>
      <p align="center"><b>Library</b><br>all your games, with their Redump result</p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/about.png"><img src="docs/screenshots/about.png" alt="About"></a>
      <p align="center"><b>About</b><br>who made the program and how</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/import.png"><img src="docs/screenshots/import.png" alt="Import SD Card"></a>
      <p align="center"><b>Import SD Card</b><br>merges, verifies, and saves the whole card</p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/settings.png"><img src="docs/screenshots/settings.png" alt="Settings"></a>
      <p align="center"><b>Settings</b><br>theme, internet access, and saved pictures</p>
    </td>
  </tr>
  <tr>
    <td width="50%" valign="top">
      <a href="docs/screenshots/export.png"><img src="docs/screenshots/export.png" alt="Export"></a>
      <p align="center"><b>Export</b><br>a smaller copy for USB loaders or Dolphin</p>
    </td>
    <td width="50%" valign="top">
      <a href="docs/screenshots/damage.png"><img src="docs/screenshots/damage.png" alt="Find the Damage"></a>
      <p align="center"><b>Find the Damage</b><br>where a bad dump is damaged</p>
    </td>
  </tr>
</table>

The games and results in the pictures are examples. The covers and discs come from [GameTDB](https://www.gametdb.com).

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

To choose the games yourself, use *File > Open CleanRip Folder*, then *Merge and Verify*. The ISO then goes in the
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
- The list of known discs comes from [Redump](https://redump.info), and the covers from
  [GameTDB](https://www.gametdb.com).
- Exporting, finding the damage, and reading compressed games use [nodtool](https://github.com/encounter/nod) by Luke Street (MIT or Apache 2.0).
  It is not included; the program downloads it after asking you.
- The window uses Qt for Python and the Inter font. Every license is in
  [licenses/](licenses/README.txt).

Wii and GameCube are trademarks of Nintendo. This project is not affiliated with Nintendo.
