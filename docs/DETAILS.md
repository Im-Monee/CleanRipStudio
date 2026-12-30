# Details

## Import an SD card

*File > Import SD Card*. The button turns blue when a connected card has finished dumps. You choose the folder for your
games and the format once: the program remembers them.

* Every game is merged, verified, looked up in Redump, and, if you want, exported.
* Games that are already in the folder are skipped.
* Nothing is exported if neither dumpinfo nor Redump confirms the ISO.
* Without *Keep the ISO too*, the ISO is deleted after the copy was read back and is right. The
  parts then stay on the card.
* GameCube games stay ISO if you choose WBFS.

## Find the damage

If a Wii dump does not match dumpinfo, or an ISO is not in Redump, *Find the Damage* shows which
places are wrong and in which `.part` file.

* A Wii disc has checksums for each KB of its partitions. On the disc used for the tests, that is
  98.5% of the data. The rest is headers and unused space: damage there cannot be located.
* The place is exact to 1 KB, or to 32 KB if the checksums themselves are damaged.
* It needs as much free space as the ISO for a while because the data has to be decrypted first.
* GameCube discs have no such checksums.
* It finds the damage, but it cannot repair it.

## Library

*Tools > Library*. Lists the games of a folder and those inside it. *Check with Redump* works on the games you check.
The result is remembered, even if you rename or move the file.

Many programs leave unused data out of WBFS files. Such a file is not in Redump, but the game can
still be fine.

## Merge and verify

1. Finds the dumps in the folder you choose, or takes the parts you select.
2. Joins the parts. A dump that is one whole ISO with the final name is only checked, not copied.
3. Reads the ISO back and compares it with every checksum in `-dumpinfo.txt` (CRC32, MD5, SHA-1).
   If one differs, the ISO is deleted and Redump is not checked.
4. Looks the ISO up in the Redump list from redump.info. Offline, it uses the last downloaded
   list or the `wii.dat` / `gc.dat` that CleanRip keeps on the SD card.

If the ISO matches both dumpinfo and Redump, the program offers to delete the parts. You can save
your answer and reset it in Settings.

The `.bca` file is not part of the ISO. Keep it if you want to submit the dump to Redump.

## Several games

With more than one game in the list, each has a check box. *Select All* takes the whole SD card.

* Every question comes before the first game starts: another folder or files to replace.
* A game with an error does not stop the next ones. Cancel stops them all.
* If two versions of one game would get the same file name, they get their full names.
* The summary shows the result of each game. The question about the parts comes once, at the end.

## Check ISOs

*File > Check ISOs*. Calculates the checksums of finished ISOs and looks them up in Redump. Nothing is written. An ISO
that was modified, trimmed, or converted to another region is not in Redump.

## Export

*Tools > Export*, after a game was merged or checked.

* **WBFS** is for USB loaders on the Wii. It is not available for GameCube games.
* **RVZ** is for the Dolphin emulator.

The work is done by [nodtool](https://github.com/encounter/nod), here and in *Find the Damage* and
the library. The first time, the program
asks to download it (about 3.5 MB) and runs it only if its SHA-256 is the expected one. After
writing, the whole game is read back from the copy, and its checksums must be those of the ISO.
If not, the copy is deleted.

A WBFS file over 4 GB does not fit on a FAT32 drive, and the program does not split it.

## Convert region

*Tools > Convert Region*. Writes a copy of a complete ISO with another region: Japan, USA, Europe, or Korea (Wii only).

* Only the region lock changes. The language, game ID, video mode, and content do not.
* The copy is read back. With the old region put back in memory, its checksums must be those of
  the original, so nothing else changed. Those checksums are then looked up in Redump. The copy
  itself is not in Redump because no such disc was ever made.
* The copy is for emulators and loaders. On a real Wii, never accept a system update from a disc
  converted from another region: it can damage the console.

## Commands for scripts

On Windows, use `CleanRipStudio-cli.exe`; on Linux, `./start-linux.sh`:

    ./start-linux.sh import -o ~/Games --format rvz -y
    ./start-linux.sh diagnose /media/sd/cleanrip/dumps/GAME
    ./start-linux.sh library ~/Games --check
    ./start-linux.sh list /media/sd
    ./start-linux.sh merge /media/sd -o ~/ISOs -y
    ./start-linux.sh check ~/ISOs
    ./start-linux.sh export ~/ISOs/GAME.iso rvz -y
    ./start-linux.sh region ~/ISOs/GAME.iso usa -y

`-y` answers yes to every question, including the download of nodtool. `merge -y` never deletes the
parts unless you add `--delete-parts`. `--offline` uses no internet.

`import` finds the SD card by itself or takes its folder: `import /media/sd -o ~/Games`.

The exit code is 0 only if everything worked. For `diagnose`, it means that no damage was found. For `check`, it means that every ISO is in Redump.

## Internet

Covers and disc pictures come from GameTDB. They are downloaded only when you click the arrow in
their place, and only the game ID is sent. *File > Settings* can delete all of them. The Redump list comes from
redump.info. At start, the program asks GitHub for the number of the latest version. You can turn
all of this off with *Allow internet access* in *File > Settings*.
