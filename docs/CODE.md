# The Code

Python 3.10 or newer. The window uses Qt for Python (PySide6). Everything else, with the command
line, needs only the standard library.

## Files

The logic knows nothing about the window. Both `gui.py` and `cli.py` call the same functions.

| File in `cleanripstudio/` | What it does |
|---|---|
| `dump.py` | finds the dumps in a folder and reads what they say about themselves |
| `merge.py` | joins the parts, verifies the ISO, deletes the parts |
| `online.py` | Redump, covers, and the number of the latest version |
| `batch.py` | several games in a row, and importing an SD card |
| `diagnose.py` | finds where a Wii dump is damaged |
| `export.py` | downloads and runs nodtool, writes WBFS and RVZ |
| `repair.py` | makes one good ISO from several damaged dumps |
| `restore.py` | turns a compressed game back into an ISO |
| `region.py` | writes a copy with another region |
| `library.py`, `records.py` | the games in a folder and the results that were already checked |
| `details.py` | year, developer, genre, players, and story from the GameTDB database |
| `packs.py` | every cover and disc for a console from the packs of GameTDB |
| `duplicates.py` | finds games with more than one copy and removes the chosen files |
| `copies.py` | exports many games, one after another |
| `rename.py` | gives files the names of Redump and takes that back |
| `dropped.py` | finds out what can be done with files and folders |
| `awake.py`, `notify.py` | keep the computer awake during a job and tell the user when it ends |
| `card.py` | finds a connected SD card with dumps |
| `config.py` | settings and folders |
| `cli.py` | the numbered menu and the commands |
| `gui.py`, `steps.py`, `art.py` | the main window, the three steps with their marks, the pictures |
| `home.py` | parts of the main window: icons, colored results, small covers, the cards, and the activities |
| `pick_dialog.py` | chooses which dumps of a folder to merge |
| `wall.py` | the wall of covers in the library |
| `themes.py` | the colors of all the windows, and how easy they are to read |
| `settings_dialog.py` | the settings |
| `background.py` | the jobs at the top of the main window that go on when their window is closed |
| `widgets.py` | what all the windows share: texts that wrap, path fields, fixed sizes |
| `job_dialog.py` and the other `*_dialog.py` | the other windows |

## From the Card to the Collection

1. `dump.scan` returns a `Dump` for each game.
2. `batch.plan` or `batch.plan_import` makes a `Job` of each. All the questions come here.
3. `batch.run_all` calls `merge.run` for each job, which returns a `Result` or raises an error.
4. `export.export` takes a `Result` because its checksums prove the copy.

## Rules

- **The dumps are only read.** `merge.delete_parts` is the only exception. It needs a perfect
  match with dumpinfo and Redump, and the user must agree.
- **Games are removed only by `duplicates.remove`.** The user chooses each file, and one good copy
  must stay.
- **No unfinished files.** Everything is written to a `.partial` file, verified, then renamed.
- **Long jobs run in a thread.** They report with `progress(stage, value)` and stop when the
  `cancel` event is set. Threads never touch widgets: they send Qt signals.
- **`DumpError` is for the user.** Its text is shown as it is.
- **No Nintendo data.** The Wii keys are not here: nodtool does the decryption. The tests use
  made-up data.

## Style

Each file is divided by blocks like this one:

```python
#################
# Section title #
#################
```

In the window, commands and titles are in Title Case. Results and messages are normal sentences.
Commands that open a window end with `…`.

Every window but the main one is a `widgets.Dialog`: it has a title, a description, and a fixed size that follows
its text. Use `widgets.Text` for texts and `widgets.PathField` for paths. A test checks with long
names that nothing is cut.
