"""One test for each bug that was found by reading the whole program again."""

import os
import subprocess
import sys
import threading
from pathlib import Path

import pytest

from cleanripstudio import (cli, config, copies, dump, duplicates, library, online, records,
                            rename, restore)
from test_core import answer, disc_image, isolated, make, sizes  # noqa: F401
from test_more import redump, remember
from test_new import until, window  # noqa: F401


def wbfs(path, title=b"", size=0):
    """A WBFS file with only the start of a disc."""
    data = bytearray(0x260)
    data[:4], data[8] = b"WBFS", 9
    data[0x200:0x206] = b"SB4P01"
    data[0x218:0x21C] = b"\x5d\x1c\x9e\xa3"
    data[0x220:0x220 + len(title)] = title
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return library.open_game(path)


def test_settings_survive_an_interrupted_write(tmp_path, monkeypatch):
    config.save({**config.DEFAULTS, "library": "D:/Games"})
    write = Path.write_text

    def half(path, text, *args):
        write(path, text[:20], *args)
        raise OSError("the drive is full")
    monkeypatch.setattr(Path, "write_text", half)
    with pytest.raises(OSError):
        config.save({**config.DEFAULTS, "library": "E:/Games"})
    assert config.load()["library"] == "D:/Games"


def test_one_unreadable_dump_does_not_hide_the_others(tmp_path, monkeypatch):
    make(tmp_path / "good")
    make(tmp_path / "gone", "Gone")
    read = dump.read_header

    def broken(path, offset=0):
        if path.name.startswith("Gone"):
            raise OSError(5, "Input/output error")
        return read(path, offset)
    monkeypatch.setattr(dump, "read_header", broken)
    assert [d.title for d in dump.scan(tmp_path)] == ["Super Mario Galaxy 2"]
    with pytest.raises(dump.DumpError, match="Input/output error"):
        dump.scan(tmp_path / "gone")  # not "there are no dumps"
    with pytest.raises(dump.DumpError, match="Input/output error"):
        dump.from_parts([tmp_path / "gone/Gone.part0.iso", tmp_path / "gone/Gone.part1.iso"])


def test_commands_show_system_errors_in_words(monkeypatch, tmp_path, capsys):
    def fail(*_):
        raise OSError(21, "The device is not ready")
    monkeypatch.setattr(cli, "scan", fail)
    assert cli.main(["list", str(tmp_path)]) == 1
    assert "ERROR: The device is not ready" in capsys.readouterr().out


def test_size_of_a_compressed_file_larger_than_a_disc(tmp_path):
    game = wbfs(tmp_path / "Big.wbfs")
    game.size = 20 * 1024**3
    assert restore.disc_size(game) == max(dump.DISC_SIZES)


def test_title_of_the_disc_as_file_name(tmp_path):
    """A file called like the ID shows the title of the disc, which can have any character."""
    game = wbfs(tmp_path / "SB4P01.wbfs", b"ZELDA: WHO/WHAT?")
    assert restore.suggested_path(game) == tmp_path / "ZELDA - WHOWHAT.iso"
    disc = tmp_path / "SB4P01.iso"
    data = disc_image(disc)
    disc.write_bytes(data[:0x20] + b"A: B?".ljust(0x40, b"\0") + data[0x60:])
    assert copies.plan([library.open_game(disc)], "rvz")[0].target == tmp_path / "A - B.rvz"


def test_undo_stays_if_nothing_is_renamed(tmp_path, sizes):
    disc_image(tmp_path / "one.iso")
    remember(library.open_game(tmp_path / "one.iso"), name="First (Europe)")
    rename.apply(rename.plan(library.scan(tmp_path)))
    change = rename.plan(library.scan(tmp_path), full=True)
    (tmp_path / "First.iso").write_bytes(b"changed")
    done, failed = rename.apply(change)
    assert not done and failed and rename.can_undo() == 1


def test_name_with_the_id_in_brackets_stays(tmp_path):
    game = wbfs(tmp_path / "Galaxy 2 [SB4P01].wbfs")
    remember(game, name="Super Mario Galaxy 2 (Europe)")
    assert not rename.plan(library.scan(tmp_path))


def test_a_disc_without_sha1_in_the_list_names_nothing(tmp_path):
    redump(tmp_path, **{"": "Other Game (Europe) (Disc 2)"})
    game = wbfs(tmp_path / "Mine.wbfs")
    remember(game, "no_match", crc32="00000000")
    games = library.scan(tmp_path)
    assert not rename.plan(games) and not games[0].missing


def test_a_link_is_not_another_copy(tmp_path, monkeypatch):
    """Without the real file, the link that stays would be worth nothing."""
    for name in ("Real", "Link"):
        remember(wbfs(tmp_path / f"{name}.wbfs"), sha1="1")
    assert duplicates.find(library.scan(tmp_path))
    monkeypatch.setattr(Path, "is_symlink", lambda path: path.name == "Link.wbfs")
    assert not duplicates.find(library.scan(tmp_path))


def test_typed_paths_do_not_depend_on_the_folder(tmp_path, monkeypatch):
    (tmp_path / "games").mkdir()
    monkeypatch.chdir(tmp_path)
    answer(monkeypatch, "games")
    assert cli.ask_path("Folder") == tmp_path / "games"


def test_unfinished_files_are_not_checked(tmp_path, sizes):
    disc_image(tmp_path / "Done.iso")
    disc_image(tmp_path / "Other.partial.iso")
    assert [d.name for d in dump.scan_isos(tmp_path)] == ["Done"]


def test_titles_that_the_terminal_cannot_show(tmp_path):
    make(tmp_path / "dump", "スーパーマリオ")
    done = subprocess.run(
        [sys.executable, "-m", "cleanripstudio", "list", str(tmp_path / "dump")],
        cwd=Path(__file__).parents[1], capture_output=True,
        env={**os.environ, "PYTHONIOENCODING": "cp1252", "PYTHONUTF8": "0"})
    assert done.returncode == 0 and b"1 dump found" in done.stdout, done.stderr


def test_enter_in_the_search_opens_nothing(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from cleanripstudio.library_dialog import LibraryDialog
    disc_image(tmp_path / "One.iso")
    opened = []
    monkeypatch.setattr(LibraryDialog, "choose_folder", lambda self: opened.append("folder"))
    monkeypatch.setattr(LibraryDialog, "start", lambda self, **_: opened.append("job"))
    dialog = LibraryDialog(window, str(tmp_path), False)
    dialog.show()
    until(window, lambda: dialog.games)
    dialog.search.setFocus()
    QTest.keyClicks(dialog.search, "one")
    QTest.keyClick(dialog.search, Qt.Key.Key_Return)
    assert not opened and dialog.isVisible()
    dialog.close()


def test_discs_with_the_same_date_are_not_confused(tmp_path, sizes):
    """They share the ID and the size, and the files of an archive can share the date."""
    for name, place, value in (("one", 6, 0), ("two", 6, 1), ("new", 7, 1)):
        data = bytearray(disc_image(tmp_path / f"{name}.iso"))
        data[place] = value
        (tmp_path / f"{name}.iso").write_bytes(data)
        os.utime(tmp_path / f"{name}.iso", (1, 1))
    games = {game.title: game for game in library.scan(tmp_path)}
    library.check(games["one"], lambda *_: None, threading.Event(), False)
    games = {game.title: game for game in library.scan(tmp_path)}
    assert games["one"].record and not games["two"].record and not games["new"].record
    library.verify(games["two"], lambda *_: None, threading.Event(), False)
    assert not games["two"].damaged
