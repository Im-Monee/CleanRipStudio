# Details

## The main window

It shows the folder with your games, what is running, the games with a problem, six activities, and the
last five games. The full list is only in the library.

* **Ready to Start** has one button for all that is new in the folder: dumps to merge and games to
  check. Click on one of them to start only that. While a game runs, its steps and progress are here.
  When every game is checked, you see the covers of the newest ones.
* A game that you open is shown with its cover, its file, and its checksums. If you downloaded the
  game details, you also see the year, the genre, and more. A larger window shows more of this.
* A cover that is not saved has an arrow here, too. Click it to download the cover from GameTDB.
  If internet access is off, the arrow is faint, and a click asks whether to turn it on.
* **Needs Your Attention** shows the games that are damaged or not in Redump, each with a button for
  the next step.
* **Recently Finished** has the last games that were merged or checked. Click a game to see its result
  and what you can do with it. The X of a game removes it from the row, and *Clear All* removes all of
  them. The files and their results stay, and a game that you check again comes back.
* **Merge a Dump** finds the dumps in a folder. If there is more than one, you choose the ones to merge.

### Drag and drop

Drag files or folders onto the main window. The program finds out what they are: dumps are merged,
finished games are checked with Redump, and one compressed game is restored to an ISO.

* One part is enough: the program finds the others in the same folder.
* For a folder with finished games, it asks whether to check them or to use the folder as your library.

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
* It only finds the damage. To repair it, you need another dump of the disc: see below.

## Repair a dump

*Tools > Repair Dump*. If a disc is scratched, each dump of it is often damaged in other places. This takes the good
data from two or more dumps of the same disc and makes one good ISO. The dumps are only read. They
can be CleanRip folders or ISOs.

* **Wii:** where the dumps differ, the checksums on the disc show which one is right. This is done
  in blocks of 32 KB. A block that is damaged in every dump cannot be repaired: clean the disc,
  dump it again, and add that dump, too.
* **GameCube, and the few parts of a Wii disc without checksums:** the possible combinations are
  tried until the whole disc is one that Redump knows. This needs the Redump list and works if the
  dumps differ in up to about 20 places.
* The ISO is read back and looked up in Redump. If Redump does not know it, it is saved only if it
  is identical to a dumpinfo file, or if all the data with checksums on a Wii disc is right. The
  program then says what is not certain. In every other case, nothing is saved.
* If the dumps are identical, there is nothing to combine: the disc could not be read in the same
  places each time.
* It needs as much free space as one ISO.

## Library

*Tools > Library*. Lists the games in a folder and those inside it. The main window shows the
same folder. *Check with Redump* works on the games you check. The results stay until the program
closes, even if you rename or move a file. To keep them longer, turn on *Keep the Redump results* in
*File > Settings*, which also shows how much space they use.

* **Search and filters:** by name or ID, console, region, and result. The line above the list shows
  the number and the total size of the games that are shown.
* **Verify Files** reads the files again and compares them with the checksums from the last time. If
  the data changed but the date of the file did not, the file went bad on the drive and is marked
  as *Damaged*. The first time, the checksums are only saved. They stay after the program closes, and
  so does the *Damaged* mark. Without check marks, it verifies all
  the games that are shown.
* A file that a program changed has a new date, so it counts as a new file, not as a damaged one.

Many programs leave unused data out of WBFS files. Such a file is not in Redump, but the game can
still be fine.

*List* and *Covers* choose between the list and a wall of covers, and the program remembers your
choice. The dot on a cover has the color of its Redump result. Double-click a game for its details.

The arrow on a game downloads its cover, and *Get Missing Covers* downloads all of them. Each cover
appears as soon as it is there. *File > Settings* has how many are downloaded together: from one at a
time to all at once. If GameTDB refuses some, their arrows come back, and you can try again. A game
without a cover on GameTDB shows *No cover available*.

### Rename files

*Rename Files* in the library gives your files the names of Redump. You see every old and new name
before anything changes, and you choose the files.

* Simple names are like those of merged games. Full names also have the region and the languages. Two
  versions of a game in one folder always get their full names.
* A file is never replaced. All the files of a split game are renamed together.
* Files that are named like the game ID or have it in brackets stay as they are because USB loaders
  need that name. So do files that belong to a CleanRip dump.
* *Undo Last Renaming* gives the old names back, even after the program was closed. A file that changed
  in the meantime is left alone.

### Missing discs

Some games have more than one disc. If one of them is not in your folder, the main window and the
library show which one is missing. Redump knows how many discs a game has, so the game must be checked
once.

### All the covers and discs

*File > Settings* has a button for Wii and one for GameCube. They download every cover and disc for
that console from the packs that GameTDB offers. The window shows the size before it starts: about
500 MB for Wii and 250 MB for GameCube.

* Pictures that are already here are kept. You can stop at any time. The next time, only the
  missing pictures are downloaded.
* The packs have the front of each cover in a smaller size. A small arrow on such a cover downloads
  the whole one.
* GameTDB sends only so many files to one computer. If it stops, the program says so, and you can go
  on later.

## Game details

*Game Details* in the library shows the release date, developer, publisher, genre, players, age
rating, and story of a game.

* They come from [GameTDB](https://www.gametdb.com), a free database that anyone can improve. Some
  games have no story there, and a few are missing.
* The first time, the program downloads the whole database (about 2.5 MB). GameTDB does not learn
  which games you have. After a month, you can update it.

## Find duplicates

*Find Duplicates* in the library lists the games that are in the folder more than once, for
example, as ISO and as RVZ, and how much space you can free.

* Files count as the same game if the game ID, the disc number, and the version of the disc are
  the same. If all of them were checked, the program also says whether they hold the same data.
* Nothing is selected for you. The window moves the files you check to the Recycle Bin. The numbered
  menu deletes them for good after asking twice.
* One copy of each game always stays, and the program checks that it is not damaged or changed.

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

## Color themes

*File > Settings* has ten color themes for all the windows: Blue, Ocean, Forest, Honey, Sunset, Cherry,
Dark Red, Lavender, Mocha, and Graphite. Each has a light and a dark form. *System* follows the choice
of your computer.

The colors of the results are the same in every theme: green for a match, yellow for not in Redump,
and red for an error. All the texts have the contrast of 4.5 to 1 that the WCAG rules ask for, and a
test checks it.

## Jobs in the background

A window that is working has the button *Continue in Background*. Closing the window does the same: the
job goes on, and the top of the main window shows its name and progress. Click it to open the window
again. A job that ended stays there until you open it.

If you close the program while something is working, it asks first. Unfinished files are deleted.

If a job takes more than half a minute and you are using another program, a message tells you when it
ends. You can turn this off in the settings. In the numbered menu, it is a sound.

The computer does not go to sleep by itself during a job. The screen can still turn off. On Linux, this
needs systemd.

## Several games

*Merge a Dump* lists the games in a folder, each with a check box. *Select All* takes all of them.

* Every question comes before the first game starts: another folder or files to replace.
* A game with an error does not stop the next ones. Cancel stops them all.
* If two versions of one game would get the same file name, they get their full names.
* The summary shows the result of each game. The question about the parts comes once, at the end.

## Check ISOs

*File > Check ISOs*. Calculates the checksums of finished ISOs and looks them up in Redump. Nothing is written. An ISO
that was modified, trimmed, or converted to another region is not in Redump.

## Export

*Tools > Export a Game*. An ISO that has not been checked yet is checked first.

* **WBFS** is for USB loaders on the Wii. It is not available for GameCube games.
* **RVZ** is for the Dolphin emulator.

The work is done by [nodtool](https://github.com/encounter/nod), here and in *Restore ISO*, *Find the
Damage*, *Repair Dump*, and the library. The first time, the program
asks to download it (about 3.5 MB) and runs it only if its SHA-256 is the expected one. After
writing, the whole game is read back from the copy, and its checksums must be those of the ISO.
If not, the copy is deleted.

A WBFS file over 4 GB does not fit on a FAT32 drive, and the program does not split it.

### Many games at once

Check the games in the library and choose *Export Games*, or use *Tools > Export Several Games*. Before
it starts, the window shows how much space the copies can need at most.

* A game with an error does not stop the next ones. An ISO that has not been checked yet is checked first.
* GameCube games are left out if you choose WBFS. Files that are already there are not replaced.

## Restore ISO

*Tools > Restore ISO*, or the button in the library. Writes the ISO of an RVZ, WBFS, WIA, or CISO file, which stays as
it is.

* The ISO is read back. It must have the same checksums as the compressed file, or as the file had
  when it was checked before. If not, the ISO is deleted.
* It is then looked up in Redump. It matches if the compressed file was made from a full ISO, as
  *Export* does. If another program left out the unused data, the ISO works the same, but
  that data cannot be restored, and the ISO is not in Redump.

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
    ./start-linux.sh repair /media/sd/dumps/FIRST /media/sd/dumps/SECOND -o ~/ISOs -y
    ./start-linux.sh library ~/Games --check
    ./start-linux.sh library ~/Games --verify -y
    ./start-linux.sh library ~/Games --search mario --console wii --region europe --result match
    ./start-linux.sh library ~/Games --duplicates
    ./start-linux.sh library ~/Games --result missing-discs
    ./start-linux.sh rename ~/Games -y
    ./start-linux.sh rename --undo
    ./start-linux.sh open ~/Downloads/GAME
    ./start-linux.sh details ~/Games/GAME.iso -y
    ./start-linux.sh pictures wii -y
    ./start-linux.sh list /media/sd
    ./start-linux.sh merge /media/sd -o ~/ISOs -y
    ./start-linux.sh check ~/ISOs
    ./start-linux.sh export ~/ISOs/GAME.iso rvz -y
    ./start-linux.sh export ~/ISOs rvz -o ~/Games -y
    ./start-linux.sh restore ~/Games/GAME.rvz -o ~/ISOs -y
    ./start-linux.sh region ~/ISOs/GAME.iso usa -y

`-y` answers yes to every question, including the download of nodtool. `merge -y` never deletes the
parts unless you add `--delete-parts`. `--offline` uses no internet.

`import` finds the SD card by itself or takes its folder: `import /media/sd -o ~/Games`.

The exit code is 0 only if everything worked. For `diagnose`, it means that no damage was found. For `check`, it means that every ISO is in Redump.
For `library --verify`, it means that every file is intact. For `repair`, it means that Redump or dumpinfo confirms the ISO.

## Internet

Covers and disc pictures come from GameTDB. They are downloaded only when you click the arrow in
their place or *Get Missing Covers*, and only the game ID is sent. The packs with all of them are
downloaded only when you ask in *File > Settings*, which can also delete all these pictures. The
details of the games are one file for all of them, downloaded only when you ask. The Redump list
comes from redump.info. At start, the program asks GitHub for the number of the latest version. You
can turn all of this off with *Allow Internet Access* in *File > Settings*.
