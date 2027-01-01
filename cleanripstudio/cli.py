"""Command line: a numbered menu, or one command for scripts."""

from __future__ import annotations

import argparse
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from threading import Event
from typing import Iterator

from . import (__version__, awake, card, config, copies, details, diagnose, dropped, duplicates,
               export, library, packs, records, region, rename, repair, restore)
from .batch import Job, copy_status, plan, plan_import, run_all, status, summary
from .dump import (Dump, DumpError, file_size, from_iso, from_parts, gigabytes, plural, scan,
                   scan_isos)
from .merge import (Cancelled, HashMismatch, OutputError, Result, check_folder,
                    deletable_parts, delete_parts, is_in_place, run)
from .online import RELEASE_PAGE, newer_version

###################
# Words and marks #
###################

STAGES = {"merge": "Writing", "verify": "Verifying", "redump": "Checking Redump",
          "export": "Exporting", "recheck": "Verifying", "decrypt": "Decrypting",
          "diagnose": "Examining", "compare": "Comparing", "restore": "Restoring",
          "packs": "Reading", "pictures": "Pictures"}
RESULTS = {"match": "match", "no-match": "no_match", "not-checked": "unavailable",
           # for scripts, and what library.Filter calls them
           "damaged": "damaged", "missing-discs": "missing"}
MARKS = {"ok": "OK", "warn": "??", "bad": "!!", "todo": "--"}


##############
# Long jobs  #
##############

@contextmanager
def working() -> Iterator[None]:
    """The computer stays awake, and after half a minute the terminal makes a sound at the end."""
    since = time.monotonic()
    with awake.keep():
        yield
    if time.monotonic() - since >= 30 and sys.stdout.isatty() and config.load()["notify"]:
        print("\a", end="", flush=True)


###################################################################
# Questions                                                       #
# They repeat until the answer makes sense. Empty or 0 goes back. #
###################################################################

def ask_yes_no(question: str) -> bool:
    while True:
        answer = input(f"{question} [y/n]: ").strip().lower()
        if answer in ("y", "yes"):
            return True
        if answer in ("n", "no"):
            return False
        print("Please type y or n.")


def ask_number(count: int) -> int:
    while True:
        answer = input("Choose a number: ").strip()
        if answer.isascii() and answer.isdigit() and int(answer) <= count:
            return int(answer)
        print(f"Please type a number from 0 to {count}.")


def ask_numbers(count: int) -> list[int]:
    """One or more numbers, or 'all'. An empty list means back."""
    while True:
        words = input("Choose one or more numbers, or 'all': ").replace(",", " ").split()
        if [word.lower() for word in words] == ["all"]:
            return list(range(1, count + 1))
        if words == ["0"]:
            return []
        if words and all(w.isascii() and w.isdigit() and 1 <= int(w) <= count for w in words):
            return list(dict.fromkeys(map(int, words)))
        print(f"Please type numbers from 1 to {count}, 'all', or 0 to go back.")


def ask_path(question: str) -> Path | None:
    answer = input(f"{question} (empty to go back): ").strip().strip("\"'")
    # It can be saved in the settings, so it must not depend on the folder of the terminal.
    return Path(answer).expanduser().absolute() if answer else None


###########
# nodtool #
###########

def tool_allowed(settings: dict, assume_yes: bool = False) -> bool:
    """True if nodtool is there, or the user agrees to download it."""
    if export.tool_ready():
        return True
    if not settings["online"]:
        raise DumpError("This needs nodtool, but internet access is off.")
    return assume_yes or ask_yes_no(export.TOOL_QUESTION)


def get_tool() -> None:
    if not export.tool_ready():
        print("Downloading nodtool...")
        export.download_tool()


############
# Printing #
############

def show(dump: Dump) -> list[str]:
    """Print a dump's details and return the errors that block it."""
    header = dump.header
    print(f"\n{dump.title}")
    print(f"  Disc:     {header.game_id or '?'}  {header.system_name}  {header.region}")
    print(f"  Size:     {gigabytes(dump.size)} in {plural(len(dump.parts), 'file')}")
    for part in dump.parts:
        print(f"            {part.name}")
    if dump.info:
        for name, value in dump.info.hashes.items():
            print(f"  {name.upper() + ':':9} {value}")
    errors, warnings = dump.problems()
    for text in errors:
        print(f"  ERROR:    {text}")
    for text in warnings:
        print(f"  Warning:  {text}")
    return errors


def print_progress(stage: str, value: float) -> None:
    if not sys.stdout.isatty():
        return
    if stage == "redump":
        print(f"\r{STAGES[stage]}...{' ' * 40}", end="", flush=True)
        return
    bar = "#" * int(value * 30)
    print(f"\r{STAGES[stage]:10} [{bar:<30}] {value:4.0%}", end="", flush=True)


def report(result: Result, checked: bool = False) -> None:
    print(f"\n\n{'Checked' if checked else 'Saved'}: {result.iso}")
    if checked:
        pass  # only Redump matters for a finished ISO
    elif result.dumpinfo_match:
        print("[OK] The ISO is identical to the CleanRip dump.")
    else:
        print("[??] There were no CleanRip checksums to compare with.")
    redump = result.redump
    if redump.status == "match":
        print(f"[OK] Redump match: {redump.name} ({redump.source})")
    elif redump.status == "no_match":
        print(f"[!!] Not found in Redump ({redump.source}).")
    else:
        print("[??] Redump could not be checked. Try again when you are online.")
    for name, value in result.hashes.items():
        print(f"  {name.upper() + ':':6} {value}")


########################
# Merging and checking #
########################

def offer_to_delete(jobs: list[Job], settings: dict, assume_yes: bool, delete: bool) -> None:
    """After perfect merges, delete the parts if the user wants that.

    With assume_yes only the --delete-parts flag counts, never a saved choice.
    """
    done = [(job.dump, job.outcome) for job in jobs if isinstance(job.outcome, Result)]
    ready = [(dump, result) for dump, result in done if deletable_parts(dump, result)]
    if delete and len(ready) < len(done):
        print("Some parts were kept: only .part files of a merge that matches both "
              "dumpinfo and Redump are deleted.")
    if not ready:
        return
    choice = "delete" if delete else "keep" if assume_yes else settings["delete_parts"]
    if choice == "ask":
        print("\nThese ISOs are complete. You can delete these files:" if len(ready) > 1
              else "\nThe ISO is complete. You can delete these files:")
        for dump, _ in ready:
            for part in dump.parts:
                print(f"  {part.name}")
        size = sum(dump.size for dump, _ in ready)
        print(f"This frees {gigabytes(size)}. They cannot be recovered.")
        try:
            choice = "delete" if ask_yes_no("Delete the parts?") else "keep"
            if ask_yes_no("Remember this choice?"):
                config.save({**config.load(), "delete_parts": choice})
                settings["delete_parts"] = choice
        except (EOFError, KeyboardInterrupt):
            print("\nThe parts were kept.")
            return
    if choice == "delete":
        failed = []
        for dump, result in ready:
            try:
                failed += delete_parts(dump, result)
            except DumpError as error:
                failed.append(f"the parts of {dump.title}: {error}")
        for line in failed:
            print(f"Could not delete {line}")
        if not failed:
            print("The parts were deleted.")


def process(dumps: list[Dump], settings: dict, output: str | None = None,
            assume_yes: bool = False, overwrite: bool = False, delete: bool = False) -> bool:
    """Merge or check the games one after another. All the questions come first."""
    def ask_folder(dump: Dump, folder: Path, error: OutputError) -> Path | None:
        print(f"ERROR: The ISO of {dump.title} cannot be saved in {folder}. {error}")
        if assume_yes:
            print("Choose another folder with -o.")
            return None
        return ask_path("Save this ISO in another folder")

    many, checking = len(dumps) > 1, all(dump.check_only for dump in dumps)
    for dump in dumps:
        show(dump)
    jobs = plan(dumps, ask_folder, Path(output).expanduser() if output else None)
    waiting = [job for job in jobs if job.outcome is None]
    if not many and not waiting:
        return False
    if not checking:
        print()
        for job in waiting:
            print(f"  Output:   {job.target}")
    if waiting and not assume_yes:
        if many:
            question = (f"{'Check' if checking else 'Merge and verify'} "
                        f"{len(waiting)} {'ISOs' if checking else 'games'}?")
        else:
            question = ("Verify this ISO?" if is_in_place(waiting[0].dump, waiting[0].folder)
                        else "Merge and verify this dump?")
        if not ask_yes_no(question):
            return False
    for job in waiting:
        if job.replaces:
            if not assume_yes:
                job.overwrite = ask_yes_no(f"{job.target.name} already exists. Replace it?")
            elif not overwrite:
                print(f"ERROR: {job.target} already exists. Use --overwrite to replace it.")
            else:
                job.overwrite = True
            if not job.overwrite:
                job.outcome = DumpError(f"{job.target.name} already exists.")
    good = execute(jobs, settings, checking)
    offer_to_delete(jobs, settings, assume_yes, delete)
    if not assume_yes:
        offer_to_diagnose(jobs, settings)
    return good


def execute(jobs: list[Job], settings: dict, checking: bool = False) -> bool:
    """Run the jobs and print what happens. True if everything worked."""
    many = len(jobs) > 1

    def started(job: Job) -> None:
        if many:
            print(f"\n[{jobs.index(job) + 1}/{len(jobs)}] {job.dump.title}")

    def finished(job: Job) -> None:
        if isinstance(job.outcome, Result):
            report(job.outcome, checking)
            if copy_status(job)[0]:
                print(f"[{MARKS[copy_status(job)[1]]}] {copy_status(job)[0]}")
        elif isinstance(job.outcome, Cancelled):
            print("\nCanceled. Unfinished files were deleted.")
        else:
            print(f"\nERROR: {job.outcome}")

    with working():
        run_all(jobs, print_progress, Event(), settings["online"], started, finished)
    if many:
        print(f"\nSummary: {summary(jobs)}")
        for job in jobs:
            text, state = status(job.outcome)
            detail = f": {job.outcome}" if state == "bad" else ""
            copy, copy_state = copy_status(job)
            if copy:
                detail, state = f". {copy}", state if copy_state == "ok" else copy_state
            print(f"  [{MARKS[state]}] {job.dump.title} - {text}{detail}")
    if checking:
        return all(status(job.outcome)[1] == "ok" for job in jobs)
    return all(status(job.outcome)[1] != "bad" and job.outcome is not None
               and not isinstance(job.outcome, Cancelled)
               and copy_status(job)[1] in ("", "ok") for job in jobs)


######################
# Finding the damage #
######################

def offer_to_diagnose(jobs: list[Job], settings: dict) -> None:
    for job in jobs:
        if isinstance(job.outcome, HashMismatch) and not diagnose.why_not(job.dump):
            if ask_yes_no(f"Find where {job.dump.title} is damaged? It takes about a minute."):
                find_damage(job.dump, settings)


def find_damage(dump: Dump, settings: dict, output: str | None = None,
                assume_yes: bool = False) -> bool:
    """Show where a dump is damaged. True if no damage was found."""
    if reason := diagnose.why_not(dump):
        raise DumpError(reason)
    folder = Path(output).expanduser() if output else dump.folder
    while True:
        try:
            check_folder(folder, dump.size)
            break
        except OutputError as error:
            print(f"ERROR: The temporary file cannot be written in {folder}. {error}")
            if assume_yes or not (chosen := ask_path("Use another folder for it")):
                return False
            folder = chosen
    if not tool_allowed(settings, assume_yes):
        return False
    get_tool()
    try:
        with working():
            result = diagnose.diagnose(dump, folder, print_progress)
    except (KeyboardInterrupt, Cancelled):
        print("\nCanceled. The temporary file was deleted.")
        return False
    title, lines, advice = diagnose.describe(result)
    print(f"\n\n{dump.title}: {title}")
    for line in lines:
        print(f"  {line}")
    print(advice)
    return not result.places


def find_dump(paths: list[Path]) -> Dump:
    """One dump: its folder, its parts, or a finished ISO."""
    if len(paths) > 1 or not paths[0].is_dir():
        return from_parts(paths)
    dumps = scan(paths[0])
    if len(dumps) != 1:
        raise DumpError(f"{plural(len(dumps), 'dump')} found there. Choose the folder of one dump.")
    return dumps[0]


####################
# Repairing a dump #
####################

def repair_dumps(paths: list[Path], settings: dict, output: str | None = None,
                 assume_yes: bool = False, overwrite: bool = False) -> bool:
    """Make one ISO from several dumps: folders of dumps, or ISOs."""
    dumps: list[Dump] = []
    for path in paths:
        dumps += scan(path) if path.is_dir() else [from_iso(path)]
    if reason := repair.why_not(dumps):
        raise DumpError(reason)
    print()
    for dump in dumps:
        print(f"  {dump.title} [{dump.header.game_id or '?'}] - {repair.label(dump)}")
    target = choose_target(repair.suggested_path(dumps), dumps[0].size, output, assume_yes,
                           overwrite)
    if not target:
        return False
    if any(dump.header.system == "wii" for dump in dumps):
        if not tool_allowed(settings, assume_yes):
            return False
        get_tool()
    try:
        with working():
            done = repair.repair(dumps, target, print_progress, overwrite=target.exists(),
                                 online=settings["online"])
    except (KeyboardInterrupt, Cancelled):
        print("\nCanceled. The unfinished file was deleted.")
        return False
    title, lines, text = repair.describe(done)
    print(f"\n\nSaved: {done.result.iso}\n{title}")
    for line in lines:
        print(f"  {line}")
    good = done.result.redump.status == "match" or done.result.dumpinfo_match is True
    print(f"[{MARKS['ok' if good else 'warn']}] {text}")
    return good


def choose_target(suggested: Path, size: int, output: str | None, assume_yes: bool,
                  overwrite: bool) -> Path | None:
    """Where an ISO goes. None if the user goes back or the file may not be replaced."""
    target = Path(output).expanduser() if output else suggested
    while True:
        if target.suffix.lower() != ".iso":
            target = target / suggested.name  # a folder was given
        try:
            check_folder(target.parent, size)
            break
        except OutputError as error:
            print(f"ERROR: The ISO cannot be saved in {target.parent}. {error}")
            if assume_yes or not (chosen := ask_path("Save the ISO in another folder")):
                return None
            target = chosen
    print(f"  Output:   {target}")
    if target.exists() and not overwrite:
        if assume_yes:
            print(f"ERROR: {target} already exists. Use --overwrite to replace it.")
            return None
        if not ask_yes_no(f"{target.name} already exists. Replace it?"):
            return None
    return target


def choose_repair(settings: dict) -> None:
    print("Add two or more dumps of the same disc: the folder of each one or an ISO file.")
    paths: list[Path] = []
    while path := ask_path(f"Dump {len(paths) + 1}"):
        if path.exists():
            paths.append(path)
        else:
            print("File or folder not found.")
        if len(paths) > 1 and not ask_yes_no("Add another dump?"):
            break
    if paths:
        repair_dumps(paths, settings)


####################
# Restoring an ISO #
####################

def restore_iso(source: Path, settings: dict, output: str | None = None,
                assume_yes: bool = False, overwrite: bool = False) -> bool:
    """Turn an RVZ, WBFS, WIA or CISO file back into an ISO."""
    game = library.open_game(source)
    if game.kind == "ISO":
        raise DumpError("This file is already an ISO.")
    print(f"\n{game.title} [{game.header.game_id}]  {game.kind}  {gigabytes(game.size)}")
    target = choose_target(restore.suggested_path(game), restore.disc_size(game), output,
                           assume_yes, overwrite)
    if not target or not tool_allowed(settings, assume_yes):
        return False
    get_tool()
    try:
        with working():
            result = restore.restore(game, target, print_progress, overwrite=target.exists(),
                                     online=settings["online"])
    except (KeyboardInterrupt, Cancelled):
        print("\nCanceled. The unfinished ISO was deleted.")
        return False
    print(f"\n\nSaved: {result.iso}")
    print(f"[{MARKS['ok' if result.redump.status == 'match' else 'warn']}] "
          f"{restore.describe(result)[1]}")
    return True


########################
# Importing an SD card #
########################

def find_card() -> Path:
    cards = card.find()
    if not cards:
        raise DumpError("No SD card with CleanRip dumps was found.")
    return cards[0]


def import_card(source: Path, folder: Path, kind: str, keep_iso: bool, settings: dict,
                assume_yes: bool = False) -> bool:
    """Merge, verify and export every game on the card."""
    dumps = scan(source)
    if not dumps:
        raise DumpError("No CleanRip dumps found there.")
    jobs = plan_import(dumps, folder, kind, keep_iso)
    print(f"\n{source} -> {folder}")
    for job in jobs:
        print(f"  {job.dump.title} [{job.dump.header.game_id}] - "
              + (str(job.outcome) if job.outcome else gigabytes(job.dump.size)))
    waiting = [job for job in jobs if job.outcome is None]
    if waiting:
        if not assume_yes and not ask_yes_no(f"Import {len(waiting)} of {len(jobs)} games?"):
            return False
        if any(job.kind for job in waiting):
            if not tool_allowed(settings, assume_yes):
                return False
            get_tool()
    good = execute(jobs, settings)
    if waiting and not assume_yes:
        offer_to_delete(jobs, settings, False, False)
        offer_to_diagnose(jobs, settings)
    return good


def choose_import(settings: dict) -> None:
    cards = card.find()
    source = cards[0] if cards else ask_path("SD card")
    if not source:
        return
    if cards:
        print(f"Found: {source}")
    saved = settings["library"]
    if saved and ask_yes_no(f"Save the games in {saved}?"):
        folder = Path(saved)
    elif not (folder := ask_path("Folder for your games")):
        return
    kinds = ["iso", *export.FORMATS]
    for number, name in enumerate(kinds, 1):
        print(f"{number}. {export.FORMATS.get(name, 'ISO')}")
    print("0. Back")
    if not (number := ask_number(len(kinds))):
        return
    kind = kinds[number - 1]
    keep = kind == "iso" or ask_yes_no("Keep the ISO too?")
    settings.update(library=str(folder), import_format=kind, keep_iso=keep)
    import_card(source, folder, kind, keep, settings)


###########
# Library #
###########

def show_library(folder: Path, settings: dict, check: bool = False, assume_yes: bool = False,
                 verify: bool = False, wanted: library.Filter | None = None) -> bool:
    """List the games in a folder.

    True if, after a check, all of them are in Redump, or, after verifying, all are intact.
    """
    every = library.scan(folder)
    if not every:
        raise DumpError("No games found there.")
    games = [game for game in every if wanted is None or wanted.shows(game)]
    good = True
    if check or verify:
        if any(game.kind != "ISO" if verify else game.needs_tool for game in games):
            if not tool_allowed(settings, assume_yes):
                return False
            get_tool()
        with working():
            for number, game in enumerate(games, 1):
                print(f"\n[{number}/{len(games)}] {game.title}")
                try:
                    job = library.verify if verify else library.check
                    job(game, print_progress, Event(), settings["online"])
                except DumpError as error:
                    print(f"\nERROR: {error}")
                    good = False
                except (KeyboardInterrupt, Cancelled):
                    print("\nCanceled.")
                    good = False
                    break
        library.find_missing(every)
    print()
    for game in games:
        text, state = game.status
        print(f"  [{MARKS[state]}] {game.title} [{game.header.game_id}]  {game.kind}  "
              f"{gigabytes(game.size)}  {text}"
              + (f"  {library.missing_text(game)}" if game.missing else ""))
    print(library.summary(games, len(every)))
    return good and (not check or all(game.status[1] == "ok" for game in games))


def choose_details(games: list[library.Game], settings: dict) -> None:
    for number, game in enumerate(games, 1):
        print(f"{number}. {game.title} [{game.header.game_id}]")
    print("0. Back")
    if number := ask_number(len(games)):
        show_details(games[number - 1], settings)


def show_details(game: library.Game, settings: dict, assume_yes: bool = False) -> bool:
    """What GameTDB knows about a game. True if it knows it."""
    if not details.saved() or (details.old() and settings["online"] and not assume_yes):
        if not settings["online"]:
            raise DumpError("The details are not downloaded yet, and internet access is off.")
        if assume_yes or ask_yes_no("Download the details of every game from GameTDB? It is about "
                                    "2.5 MB."):
            print("Downloading details...")
            details.download()
        elif not details.saved():
            return False
    found = details.find(game.header.game_id)
    print(f"\n{found.title if found and found.title else game.title} [{game.header.game_id}]")
    print(f"  {'Console:':11}{game.header.system_name}\n  {'Region:':11}{game.header.region}")
    if not found:
        print("GameTDB does not know this game.")
        return False
    for name, value in found.lines:
        print(f"  {name + ':':11}{value}")
    if found.story:
        print(f"\n{found.story}")
    print(f"\nFrom GameTDB: {details.PAGE.format(game_id=game.header.game_id)}")
    return True


def get_pictures(system: str, settings: dict, assume_yes: bool = False) -> bool:
    """Download every cover and disc of GameTDB for a console. The window shows them."""
    if not settings["online"]:
        raise DumpError("The pictures come from GameTDB, but internet access is off.")
    print("Looking at what is missing here...")
    try:
        plan = packs.look(system, print_progress)
        print(f"\n{plan.describe()}")
        if not plan.pictures:
            return True
        if not assume_yes and not ask_yes_no("Download them? You can stop with Ctrl+C and go on "
                                             "later."):
            return False
        with working():
            saved = packs.download(plan, print_progress)
    except KeyboardInterrupt:
        print("\nStopped. The pictures that arrived stay here.")
        return False
    print(f"\n{packs.result(saved, plan)}")
    return saved == len(plan.pictures)


def show_duplicates(folder: Path, ask: bool = True) -> None:
    """List the games with more than one copy, and offer to delete some of the files."""
    groups = duplicates.find(library.scan(folder))
    print()
    numbered: list[library.Game] = []
    for group in groups:
        print(f"{group.title} [{group.games[0].header.game_id}]")
        for game in group.games:
            numbered.append(game)
            print(f"  {len(numbered)}. {game.path}  {game.kind}  {gigabytes(game.size)}  "
                  f"{game.status[0]}")
        print(f"  {duplicates.MEANING[group.data]}")
    print(f"{duplicates.summary(groups)}.")
    if not groups or not ask or not ask_yes_no("Delete some of these files?"):
        return
    chosen = [numbered[n - 1] for n in ask_numbers(len(numbered))]
    if not chosen:
        return
    duplicates.check(groups, chosen)
    print("These files will be deleted. They cannot be recovered:")
    for game in chosen:
        print(f"  {game.path}")
    paths = {game.path for game in chosen}
    for group in groups:
        if group.data != duplicates.SAME and any(g.path in paths for g in group.games):
            print(f"Warning: it is not proven that the copy of {group.title} you keep holds the "
                  "same data.")
    if not ask_yes_no(f"Delete them and free {gigabytes(sum(g.size for g in chosen))}?"):
        print("The files were kept.")
        return
    failed = duplicates.remove(groups, chosen, Path.unlink)
    for line in failed:
        print(f"Could not delete {line}")
    if not failed:
        print("The files were deleted.")


def ask_filter() -> library.Filter:
    """Four short questions. Empty means everything."""
    wanted = library.Filter(input("Name or ID (empty for all): ").strip())
    if number := ask_choice("Console", ["Wii", "GameCube"]):
        wanted.system = ("wii", "gc")[number - 1]
    wanted.region = input("Region, such as Europe or USA (empty for all): ").strip()
    if number := ask_choice("Result", [*(text for text, _ in library.STATUS.values()),
                                       "Missing discs"]):
        wanted.status = [*library.STATUS, "missing"][number - 1]
    return wanted


def ask_choice(name: str, choices: list[str]) -> int:
    print(f"{name}:")
    for number, text in enumerate(choices, 1):
        print(f"{number}. {text}")
    print("0. All")
    return ask_number(len(choices))


def choose_library(settings: dict) -> None:
    saved = settings["library"]
    if not (saved and ask_yes_no(f"Open {saved}?")):
        if not (folder := ask_path("Folder with your games")):
            return
        saved = str(folder)
    show_library(Path(saved), settings)
    settings["library"] = saved
    wanted = library.Filter()
    while True:
        print("\n1. Search and filter\n2. Check these games with Redump\n"
              "3. Verify these files: read them again to find damage\n"
              "4. Details of a game\n5. Find duplicates\n"
              "6. Export several of these games to WBFS or RVZ\n"
              "7. Rename files to their Redump names\n"
              f"8. Undo the last renaming ({plural(rename.can_undo(), 'game')})\n0. Back")
        choice = ask_number(8)
        if choice == 0:
            return
        if choice == 1:
            wanted = ask_filter()
        if choice == 4:
            choose_details([g for g in library.scan(Path(saved)) if wanted.shows(g)], settings)
            continue
        if choice == 5:
            show_duplicates(Path(saved))
            continue
        if choice == 6:
            choose_copies([g for g in library.scan(Path(saved)) if wanted.shows(g)], settings)
            continue
        if choice == 7:
            rename_files([g for g in library.scan(Path(saved)) if wanted.shows(g)])
            continue
        if choice == 8:
            undo_renaming()
            continue
        show_library(Path(saved), settings, choice == 2, verify=choice == 3, wanted=wanted)


#############
# Exporting #
#############

def export_iso(source: Path, settings: dict, kind: str = "", output: str | None = None,
               assume_yes: bool = False, overwrite: bool = False) -> bool:
    """Check an ISO, then write a WBFS or RVZ copy of it."""
    dump = from_iso(source)
    if show(dump):
        return False
    kinds = export.formats_for(source)
    if kind and kind not in kinds:
        raise DumpError("GameCube games can only be exported to RVZ.")
    if not kind and not (kind := choose_kind(kinds)):
        return False
    target = Path(output).expanduser() if output else source.parent
    while True:
        if target.suffix.lower() != f".{kind}":
            target = target / f"{source.stem}.{kind}"  # a folder was given
        try:
            check_folder(target.parent, dump.size)
            break
        except OutputError as error:
            print(f"ERROR: The copy cannot be saved in {target.parent}. {error}")
            if assume_yes or not (chosen := ask_path("Save the copy in another folder")):
                return False
            target = chosen
    print(f"  Output:   {target}")
    if target.exists() and not overwrite:
        if assume_yes:
            print(f"ERROR: {target} already exists. Use --overwrite to replace it.")
            return False
        if not (overwrite := ask_yes_no(f"{target.name} already exists. Replace it?")):
            return False
    if not tool_allowed(settings, assume_yes):
        return False
    get_tool()
    try:
        with working():
            result = run(dump, dump.folder, print_progress, online=settings["online"])
        report(result, True)
        if result.redump.status != "match" and not assume_yes and not ask_yes_no(
                "Redump does not confirm this ISO. Export it anyway?"):
            return False
        with working():
            done = export.export(result, target, print_progress, overwrite=overwrite)
    except (KeyboardInterrupt, Cancelled):
        print("\nCanceled. The unfinished copy was deleted.")
        return False
    print(f"\n\nSaved: {done.path}")
    print(f"[OK] The copy holds the same game: {gigabytes(done.size)} instead of "
          f"{gigabytes(done.iso_size)}.")
    return True


def choose_kind(kinds: list[str]) -> str:
    """One of the formats, or nothing to go back."""
    for number, name in enumerate(kinds, 1):
        print(f"{number}. {export.FORMATS[name]}")
    print("0. Back")
    number = ask_number(len(kinds))
    return kinds[number - 1] if number else ""


def choose_copies(games: list[library.Game], settings: dict) -> None:
    isos = [game for game in games if game.kind == "ISO"]
    if not isos:
        print("There are no ISOs here.")
        return
    for number, game in enumerate(isos, 1):
        print(f"{number}. {game.title} [{game.header.game_id}]  {gigabytes(game.size)}  "
              f"{game.status[0]}")
    print("0. Back")
    if not (numbers := ask_numbers(len(isos))) or not (kind := choose_kind(list(export.FORMATS))):
        return
    folder = None
    if not ask_yes_no("Save each copy beside its ISO?"):
        if not (folder := ask_path("Folder for the copies")):
            return
    export_games([isos[n - 1] for n in numbers], kind, folder, settings)


def export_games(games: list[library.Game], kind: str, folder: Path | None, settings: dict,
                 assume_yes: bool = False) -> bool:
    """Export many ISOs. True if there is a copy of each in the end."""
    jobs = copies.plan(games, kind, folder)
    print()
    for job in jobs:
        print(f"  {job.game.title} - {job.outcome or job.target}")
    waiting = [job for job in jobs if job.outcome is None]
    if waiting:
        text, enough = copies.space(waiting)
        print(text + ("" if enough else " This may be too little."))
        if not assume_yes and not ask_yes_no(f"Export {plural(len(waiting), 'game')}?"):
            return False
        if not tool_allowed(settings, assume_yes):
            return False
        get_tool()

        def started(job: copies.Copy) -> None:
            print(f"\n[{waiting.index(job) + 1}/{len(waiting)}] {job.game.title}")
        with working():
            copies.run_all(waiting, print_progress, Event(), settings["online"], started,
                           lambda job: print(f"\n{copies.status(job)[0]}"))
    print(f"\nSummary: {copies.summary(jobs)}")
    for job in jobs:
        text, state = copies.status(job)
        print(f"  [{MARKS[state]}] {job.game.title} - {text}")
    return all(isinstance(job.outcome, (export.Export, copies.LeftOut)) for job in jobs)


############
# Renaming #
############

def rename_files(games: list[library.Game], assume_yes: bool = False,
                 full: bool | None = None) -> bool:
    """Show the old and new names, then rename. True if nothing is left to do."""
    if full is None:
        print("1. Simple names, such as Super Mario Galaxy 2\n"
              "2. Full names, such as Super Mario Galaxy 2 (Europe) (En,Fr,De,Es,It)\n0. Back")
        if not (number := ask_number(2)):
            return False
        full = number == 2
    changes = rename.plan(games, full)
    unknown = rename.unknown(games)
    if unknown:
        print(f"{plural(unknown, 'game')} not checked yet. Check with Redump first to rename "
              "them too.")
    if not changes:
        print("Every file that matches Redump already has its name.")
        return not unknown
    print()
    for change in changes:
        note = f"  ({change.problem})" if change.problem else ""
        print(f"  {change.game.path.name}\n    -> {change.new.name}{note}")
    possible = [change for change in changes if not change.problem]
    if not possible or not assume_yes and not ask_yes_no(
            f"Rename {plural(len(possible), 'game')}?"):
        return False
    done, failed = rename.apply(possible)
    print(f"{plural(len(done), 'game')} renamed. You can undo this.")
    for line in failed:
        print(f"Not renamed: {line}")
    return not failed and len(possible) == len(changes)


def undo_renaming() -> bool:
    done, failed = rename.undo()
    print(f"{plural(len(done), 'game')} with the old name again.")
    for line in failed:
        print(f"Not renamed: {line}")
    return not failed


############################
# Any file, without a menu #
############################

def open_any(paths: list[Path], settings: dict, assume_yes: bool = False) -> bool:
    """Merge dumps, check finished games, or restore one compressed game."""
    for path in paths:
        if not path.exists():
            raise DumpError(f"File or folder not found: {path}")
    found = dropped.look(paths)
    if found.to_restore:
        return restore_iso(found.to_restore.path, settings, assume_yes=assume_yes)
    if found.folder:
        show_library(found.folder, settings)
        if not assume_yes and not ask_yes_no("Check these games with Redump?"):
            return True
        return show_library(found.folder, settings, True, assume_yes)
    if any(game.needs_tool for game in found.games) and not tool_allowed(settings, assume_yes):
        return False
    dumps = found.dumps
    if len(dumps) > 1 and not assume_yes:
        dumps = choose_from(dumps)
    dumps = dumps + [game.as_dump() for game in found.games]
    return bool(dumps) and process(dumps, settings, assume_yes=assume_yes)


#########################
# Converting the region #
#########################

def convert(source: Path, settings: dict, name: str = "", output: str | None = None,
            assume_yes: bool = False, overwrite: bool = False) -> bool:
    disc = region.read_disc(source)
    print(f"\n{disc.path.name}\n  Region now: {disc.region} ({disc.header.system_name})")
    codes = {text.lower(): code for code, text in disc.targets.items()}
    if name:
        if name.lower() == disc.region.lower():
            raise DumpError(f"The region already is {disc.region}.")
        if name.lower() not in codes:
            raise DumpError(f"Unknown region. Choose one of: {', '.join(codes)}.")
        code = codes[name.lower()]
    else:
        choices = list(disc.targets.items())
        for number, (_, text) in enumerate(choices, 1):
            print(f"{number}. {text}")
        print("0. Back")
        if not (number := ask_number(len(choices))):
            return False
        code = choices[number - 1][0]

    suggested = disc.suggested_path(code)
    target = Path(output).expanduser() if output else suggested
    while True:
        if target.suffix.lower() != ".iso":
            target = target / suggested.name  # a folder was given
        try:
            check_folder(target.parent, disc.size)
            break
        except OutputError as error:
            print(f"ERROR: The copy cannot be saved in {target.parent}. {error}")
            if assume_yes or not (chosen := ask_path("Save the copy in another folder")):
                return False
            target = chosen
    print(f"  New region: {disc.targets[code]}\n  Output:     {target}\n\n{disc.notice}\n")
    if not assume_yes and not ask_yes_no("Write the converted copy?"):
        return False
    if target.exists() and not overwrite:
        if assume_yes:
            print(f"ERROR: {target} already exists. Use --overwrite to replace it.")
            return False
        if not (overwrite := ask_yes_no(f"{target.name} already exists. Replace it?")):
            return False
    try:
        with working():
            done = region.convert(source, code, target, print_progress, overwrite=overwrite,
                                  online=settings["online"])
    except (KeyboardInterrupt, Cancelled):
        print("\nCanceled. The unfinished copy was deleted.")
        return False
    print(f"\n\nSaved: {done.iso}")
    print(f"[OK] Only the region changed ({disc.region} to {disc.targets[code]}).")
    original, copy = done.original_redump, done.copy_redump
    if original.status == "match":
        print(f"[OK] Original is in Redump: {original.name} ({original.source})")
        print("     The modified copy itself is not in Redump, which is expected.")
    elif copy.status == "match":
        print(f"[OK] This copy is an original Redump disc: {copy.name} ({copy.source})")
    elif original.status == "no_match":
        print(f"[!!] Original is not in Redump ({original.source}).")
    else:
        print("[??] Redump could not be checked. Try again when you are online.")
    return True


#####################
# The numbered menu #
#####################

def choose_dump(settings: dict) -> None:
    folder = ask_path("CleanRip folder or SD card")
    if not folder:
        return
    dumps = scan(folder)
    if not dumps:
        print("No CleanRip dumps found there.")
        return
    settings["last_folder"] = str(folder)
    if chosen := choose_from(dumps):
        process(chosen, settings)


def choose_from(dumps: list[Dump]) -> list[Dump]:
    print()
    for number, dump in enumerate(dumps, 1):
        print(f"{number}. {dump.title} [{dump.header.game_id}] - {gigabytes(dump.size)}")
    print("0. Back")
    return [dumps[n - 1] for n in ask_numbers(len(dumps))]


def find_isos(paths: list[Path]) -> list[Dump]:
    dumps = []
    for path in paths:
        dumps += scan_isos(path) if path.is_dir() else [from_iso(path)]
    if not dumps:
        raise DumpError("No ISO files found there.")
    return dumps


def choose_parts(settings: dict) -> None:
    paths = []
    print("Enter the parts in order, from first to last.")
    while path := ask_path(f"Part {len(paths)}" if paths else "First part"):
        if path.is_file():
            paths.append(path)
        else:
            print("File not found.")
        if paths and not ask_yes_no("Add another part?"):
            break
    if paths:
        process([from_parts(paths)], settings)


def menu(settings: dict) -> int:
    print(f"CleanRip Studio {__version__}")
    newer: list[str] = []
    if settings["online"]:
        # The menu does not wait for the answer.
        threading.Thread(target=lambda: newer.append(newer_version()), daemon=True).start()
    while True:
        if any(newer):
            print(f"\nVersion {newer.pop()} is available: {RELEASE_PAGE}")
        print(f"\n1. Open a CleanRip folder\n2. Select the parts of a dump\n"
              f"3. Check finished ISOs with Redump\n4. Export an ISO to WBFS or RVZ\n"
              f"5. Convert the region of an ISO\n"
              f"6. Import an SD card: merge, verify, and export every game\n"
              f"7. Library: the games in a folder\n"
              f"8. Find where a dump is damaged\n"
              f"9. Repair a dump: combine two or more damaged ones\n"
              f"10. Restore the ISO of an RVZ, WBFS, WIA, or CISO file\n"
              f"11. Internet access: {'on' if settings['online'] else 'off'}\n"
              f"12. Reset saved choices (delete parts: {settings['delete_parts']})\n"
              f"13. Keep the Redump results after the program closes: "
              f"{'on' if settings['keep_results'] else 'off'} ({file_size(records.size())})\n"
              f"14. Download all the covers and discs of GameTDB\n"
              f"15. Open any file or folder: merge, check, or restore what is there\n"
              f"16. Make a sound when a long job ends: {'on' if settings['notify'] else 'off'}\n"
              f"0. Exit")
        try:
            choice = ask_number(16)
            if choice == 0:
                return 0
            if choice == 1:
                choose_dump(settings)
            elif choice == 2:
                choose_parts(settings)
            elif choice == 3:
                if path := ask_path("ISO file, or a folder of ISOs"):
                    process(find_isos([path]), settings)
            elif choice == 4:
                if path := ask_path("ISO file"):
                    export_iso(path, settings)
            elif choice == 5:
                if path := ask_path("ISO file"):
                    convert(path, settings)
            elif choice == 6:
                choose_import(settings)
            elif choice == 7:
                choose_library(settings)
            elif choice == 8:
                if path := ask_path("Folder of the dump, or an ISO file"):
                    find_damage(find_dump([path]), settings)
            elif choice == 9:
                choose_repair(settings)
            elif choice == 10:
                if path := ask_path("Compressed game"):
                    restore_iso(path, settings)
            elif choice == 11:
                settings["online"] = not settings["online"]
            elif choice == 12:
                settings["delete_parts"] = "ask"
            elif choice == 14:
                print("1. Wii\n2. GameCube\n0. Back")
                if number := ask_number(2):
                    get_pictures(("wii", "gc")[number - 1], settings)
            elif choice == 15:
                if path := ask_path("File or folder"):
                    open_any([path], settings)
            elif choice == 16:
                settings["notify"] = not settings["notify"]
            else:
                records.keep_results(not settings["keep_results"])
                settings["keep_results"] = not settings["keep_results"]
            config.save(settings)
        except DumpError as error:
            print(f"ERROR: {error}")
        except OSError as error:
            print(f"ERROR: {error.strerror or error}")
        except (EOFError, KeyboardInterrupt):
            print()
            return 0


########################
# Commands for scripts #
########################

def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(
        prog="cleanripstudio",
        description="Join and verify the split dumps made by CleanRip. "
                    "With no command, it shows a numbered menu.")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command")
    listing = commands.add_parser("list", help="show the dumps found in a folder")
    listing.add_argument("folder", type=Path)
    merge = commands.add_parser("merge", help="merge a dump folder, or parts in order")
    merge.add_argument("path", type=Path, nargs="+")
    merge.add_argument("-o", "--output", help="folder for the ISO (default: beside the parts)")
    merge.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    merge.add_argument("--overwrite", action="store_true", help="with -y, replace existing ISOs")
    merge.add_argument("--delete-parts", action="store_true",
                       help="delete the .part files if the ISO matches dumpinfo and Redump")
    check = commands.add_parser("check", help="check finished ISOs with Redump")
    check.add_argument("path", type=Path, nargs="+", help="ISO files, or folders of ISOs")
    smaller = commands.add_parser("export", help="check ISOs, then write smaller copies")
    smaller.add_argument("iso", type=Path, help="an ISO, or a folder to export all its ISOs")
    smaller.add_argument("format", choices=list(export.FORMATS), type=str.lower)
    smaller.add_argument("-o", "--output", help="folder or file for the copy")
    change = commands.add_parser("region", help="write a copy of an ISO with another region")
    change.add_argument("iso", type=Path)
    change.add_argument("region", choices=["japan", "usa", "europe", "korea"], type=str.lower)
    change.add_argument("-o", "--output", help="folder or .iso file for the copy")
    whole = commands.add_parser("import", help="merge, verify, and export a whole SD card")
    whole.add_argument("card", type=Path, nargs="?", help="default: the connected SD card")
    whole.add_argument("-o", "--output", required=True, help="folder for the games")
    whole.add_argument("--format", choices=["iso", *export.FORMATS], default="iso",
                       type=str.lower)
    whole.add_argument("--no-iso", action="store_true", help="keep only the exported copy")
    whole.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    games = commands.add_parser("library", help="list the games in a folder")
    games.add_argument("folder", type=Path)
    games.add_argument("--check", action="store_true", help="check them with Redump")
    games.add_argument("--verify", action="store_true",
                       help="read the files again to find those that went bad")
    games.add_argument("--duplicates", action="store_true",
                       help="list the games with more than one copy")
    games.add_argument("--search", default="", help="only games with these words or this ID")
    games.add_argument("--console", choices=["wii", "gc"], default="", type=str.lower)
    games.add_argument("--region", default="", help="such as Europe or USA")
    games.add_argument("--result", choices=list(RESULTS), default="", type=str.lower)
    games.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    names = commands.add_parser("rename", help="give files the names that Redump has for them")
    names.add_argument("folder", type=Path, nargs="?")
    names.add_argument("--full", action="store_true", help="with region and languages")
    names.add_argument("--undo", action="store_true", help="take the last renaming back")
    names.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    anything = commands.add_parser("open", help="merge, check, or restore what is there")
    anything.add_argument("path", type=Path, nargs="+")
    anything.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    about = commands.add_parser("details", help="show year, developer, genre, players, and story")
    about.add_argument("file", type=Path)
    about.add_argument("-y", "--yes", action="store_true", help="do not ask to download them")
    every = commands.add_parser("pictures", help="download every cover and disc of GameTDB")
    every.add_argument("console", choices=list(packs.CONSOLES), type=str.lower)
    every.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    damage = commands.add_parser("diagnose", help="find where a Wii dump is damaged")
    damage.add_argument("path", type=Path, nargs="+", help="folder of the dump, parts, or ISO")
    damage.add_argument("-o", "--output", help="folder for the temporary file")
    damage.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
    fix = commands.add_parser("repair", help="make one good ISO from several damaged dumps")
    fix.add_argument("path", type=Path, nargs="+", help="folders of dumps, or ISOs")
    fix.add_argument("-o", "--output", help="folder or .iso file for the result")
    back = commands.add_parser("restore", help="turn an RVZ, WBFS, WIA, or CISO file into an ISO")
    back.add_argument("file", type=Path)
    back.add_argument("-o", "--output", help="folder or .iso file for the ISO")
    for command in (smaller, change, fix, back):
        command.add_argument("-y", "--yes", action="store_true", help="do not ask to confirm")
        command.add_argument("--overwrite", action="store_true", help="with -y, replace the file")
    for command in (merge, check, smaller, change, whole, games, damage, fix, back,
                    about, every, anything):
        command.add_argument("--offline", action="store_true", help="do not use the internet")
    args = parser.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")  # not every terminal has all the letters
    settings = config.load()
    records.start()
    if not args.command:
        return menu(settings)
    try:
        if args.command == "list":
            dumps = scan(args.folder)
            for dump in dumps:
                show(dump)
            print(f"\n{plural(len(dumps), 'dump')} found.")
            return 0
        if args.command == "rename":
            if args.undo:
                return 0 if undo_renaming() else 1
            if not args.folder:
                raise DumpError("Choose the folder with your games.")
            return 0 if rename_files(library.scan(args.folder), args.yes, args.full) else 1
        settings["online"] = settings["online"] and not args.offline
        if args.command == "open":
            return 0 if open_any(args.path, settings, args.yes) else 1
        if args.command == "check":
            return 0 if process(find_isos(args.path), settings, assume_yes=True) else 1
        if args.command == "import":
            return 0 if import_card(args.card or find_card(), Path(args.output).expanduser(),
                                    args.format, not args.no_iso, settings, args.yes) else 1
        if args.command == "details":
            return 0 if show_details(library.open_game(args.file), settings, args.yes) else 1
        if args.command == "pictures":
            return 0 if get_pictures(args.console, settings, args.yes) else 1
        if args.command == "library" and args.duplicates:
            show_duplicates(args.folder, ask=False)
            return 0
        if args.command == "library":
            wanted = library.Filter(args.search, args.console, args.region,
                                    RESULTS.get(args.result, ""))
            return 0 if show_library(args.folder, settings, args.check, args.yes, args.verify,
                                     wanted) else 1
        if args.command == "repair":
            return 0 if repair_dumps(args.path, settings, args.output, args.yes,
                                     args.yes and args.overwrite) else 1
        if args.command == "restore":
            return 0 if restore_iso(args.file, settings, args.output, args.yes,
                                    args.yes and args.overwrite) else 1
        if args.command == "diagnose":
            return 0 if find_damage(find_dump(args.path), settings, args.output,
                                    args.yes) else 1
        if args.command == "export" and args.iso.is_dir():
            isos = [game for game in library.scan(args.iso) if game.kind == "ISO"]
            if not isos:
                raise DumpError("No ISO files found there.")
            return 0 if export_games(isos, args.format, Path(args.output).expanduser()
                                     if args.output else None, settings, args.yes) else 1
        if args.command == "export":
            return 0 if export_iso(args.iso, settings, args.format, args.output, args.yes,
                                   args.yes and args.overwrite) else 1
        if args.command == "region":
            return 0 if convert(args.iso, settings, args.region, args.output, args.yes,
                                args.yes and args.overwrite) else 1
        if len(args.path) == 1 and args.path[0].is_dir():
            dumps = scan(args.path[0])
        else:
            dumps = [from_parts(args.path)]
        if not dumps:
            raise DumpError("No CleanRip dumps found there.")
        return 0 if process(dumps, settings, args.output, args.yes, args.overwrite,
                            args.delete_parts) else 1
    except DumpError as error:
        print(f"ERROR: {error}")
        return 1
    except OSError as error:
        print(f"ERROR: {error.strerror or error}")
        return 1
    except (EOFError, KeyboardInterrupt):
        print()
        return 1
