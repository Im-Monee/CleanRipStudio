"""Export of many games, renaming, dropped files, the end of a long job, and missing discs."""

import sys
import time

import pytest

from cleanripstudio import (awake, cli, config, copies, dropped, dump, export, library, records,
                            rename)
from test_core import answer, disc_image, files, isolated, make, sizes  # noqa: F401
from test_gui import clipped, settle
from test_home import folder as home_folder  # noqa: F401
from test_new import choose, until, wait, window  # noqa: F401
from test_tools import compressed


def remember(game, status="match", name="", **hashes):
    records.remember(game.stamp, game.header.game_id, records.Record(
        hashes or {"crc32": "0", "md5": "0", "sha1": game.path.stem.lower()}, status, name))


def redump(tmp_path, **names):
    """The saved list: SHA-1 and name of each disc."""
    (tmp_path / "cache").mkdir(exist_ok=True)
    (tmp_path / "cache/wii.dat").write_text("<datafile>" + "".join(
        f'<game name="{name}"><rom sha1="{sha1.lower()}"/></game>' for sha1, name in names.items())
        + "</datafile>")


@pytest.fixture
def writer(monkeypatch):
    """Stands in for nodtool: a copy of 1000 bytes. An ISO named Bad cannot be written."""
    def write(result, target, progress, cancel, overwrite=False):
        progress("export", 0.5)
        if result.iso.stem == "Bad":
            raise dump.DumpError("nodtool failed")
        if target.exists():
            pytest.fail("a file would be replaced")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(bytes(1000))
        progress("verify", 1)
        return export.Export(target, 1000, result.stamp[0])
    monkeypatch.setattr(export, "export", write)
    monkeypatch.setattr(export, "tool_ready", lambda: True)


# Many exports


def test_plan_of_many_exports(tmp_path, sizes):
    compressed(tmp_path, sizes)
    disc_image(tmp_path / "Cube.iso", "gc")
    disc_image(tmp_path / "Hurt.iso")
    (tmp_path / "sub").mkdir()
    disc_image(tmp_path / "sub/Cube.iso")
    games = {str(g.path.relative_to(tmp_path)).replace("\\", "/"): g
             for g in library.scan(tmp_path)}
    games["Hurt.iso"].record = records.Record({"sha1": "0"}, "damaged")
    plan = {name: copies.plan([game], "wbfs")[0] for name, game in games.items()}
    assert "Already a RVZ" in str(next(c for c in plan.values() if c.game.kind == "RVZ").outcome)
    assert "do not use WBFS" in str(plan["Cube.iso"].outcome)
    assert copies.status(plan["Hurt.iso"]) == ("This ISO is damaged", "bad")
    assert plan["sub/Cube.iso"].target == tmp_path / "sub/Cube.wbfs"
    # Two games with one name in one folder, and a copy that is there already.
    first, second = copies.plan([games["Cube.iso"], games["sub/Cube.iso"]], "rvz", tmp_path / "o")
    assert first.outcome is None and copies.status(second)[1] == "bad"
    (tmp_path / "o").mkdir()
    (tmp_path / "o/Cube.rvz").write_bytes(b"mine")
    assert all(isinstance(c.outcome, copies.LeftOut) for c in copies.plan(
        [games["Cube.iso"], games["sub/Cube.iso"]], "rvz", tmp_path / "o"))


def test_space_for_many_exports(tmp_path, sizes, monkeypatch):
    disc_image(tmp_path / "A.iso")
    plan = copies.plan(library.scan(tmp_path), "rvz", tmp_path / "not there yet")
    assert copies.space(plan)[1] and "at most 0.00 GB" in copies.space(plan)[0]
    plan[0].game.size = 1 << 60
    assert not copies.space(plan)[1]
    assert copies.space([]) == ("", True)


def test_many_exports_go_on_after_an_error(tmp_path, sizes, writer, capsys):
    for code, name in enumerate(("Bad", "Good", "Zed")):
        disc_image(tmp_path / f"{name}.iso", code=code)
    command = ["export", str(tmp_path), "rvz", "-y", "--offline"]
    assert cli.main([*command, "-o", str(tmp_path / "out")]) == 1
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["Good.rvz", "Zed.rvz"]
    text = capsys.readouterr().out
    assert "2 of 3 exported" in text and "[!!] Bad - nodtool failed" in text
    (tmp_path / "Bad.iso").unlink()
    assert cli.main([*command, "-o", str(tmp_path / "out")]) == 0  # all are there already


def test_cancel_stops_the_queue_of_exports(tmp_path, sizes, writer):
    from threading import Event
    for code, name in enumerate(("A", "B")):
        disc_image(tmp_path / f"{name}.iso", code=code)
    plan, cancel = copies.plan(library.scan(tmp_path), "rvz"), Event()
    copies.run_all(plan, lambda *a: None, cancel, False, finished=lambda copy: cancel.set())
    assert isinstance(plan[0].outcome, export.Export) and plan[1].outcome is None


def test_menu_exports_and_renames(tmp_path, sizes, writer, monkeypatch, capsys):
    for code, name in enumerate(("a", "b")):
        disc_image(tmp_path / f"{name}.iso", code=code)
    for game in library.scan(tmp_path):
        remember(game)
    redump(tmp_path, a="Alpha (Europe) (En,Fr)", b="Beta (USA)")
    left = answer(monkeypatch, "7", str(tmp_path), "6", "1 2", "2", "y", "y", "7", "1", "y", "8",
                  "7", "2", "y", "0", "0")
    assert cli.main([]) == 0 and next(left, None) is None
    names = {p.name for p in tmp_path.iterdir() if p.is_file()}
    assert {"a.rvz", "b.rvz", "Alpha (Europe) (En,Fr).iso", "Beta (USA).iso"} <= names
    assert "2 games with the old name again" in capsys.readouterr().out


def test_window_exports_many(tmp_path, window, sizes, writer, monkeypatch):  # noqa: F811
    for code, name in enumerate(("Bad", "Good", "Left")):
        disc_image(tmp_path / f"{name}.iso", code=code)
    games = library.scan(tmp_path)
    shown = []
    monkeypatch.setattr(window.gui.CopiesDialog, "exec", lambda dialog: shown.append(dialog))
    window.open_copies_window(games, [tmp_path / "Bad.iso", tmp_path / "Good.iso"])
    [dialog] = shown
    dialog.show()
    settle(window.app)
    assert clipped(dialog) == [] and dialog.start_button.text() == "Export 2 Games"
    dialog.format.setCurrentIndex(1)
    dialog.set_folder(str(tmp_path / "out"))
    dialog.start_button.click()
    assert not dialog.table.isEnabled()
    until(window, lambda: dialog.cancel is None)
    words = [dialog.table.item(row, 3).text() for row in range(3)]
    assert words[0] == "nodtool failed" and "Saved" in words[1] and words[2] == "Ready"
    assert (tmp_path / "out/Good.rvz").is_file() and not (tmp_path / "out/Left.rvz").exists()
    assert "1 of 2 exported" in dialog.note.text()
    dialog.close()


# Renaming


def test_rename_and_undo(tmp_path, sizes):
    redump(tmp_path, a="Same (Europe) (Rev 1)", b="Same (USA)", c="Alone: Two (Japan)",
           SB4P01="Loader (Europe)", f="Dump (Europe)")
    tmp_path = tmp_path / "games"
    tmp_path.mkdir()
    for code, name in enumerate(("a", "b", "c", "e", "SB4P01", "f")):
        disc_image(tmp_path / f"{name}.iso", code=code)
    (tmp_path / "f-dumpinfo.txt").write_text("x")
    for game in library.scan(tmp_path):
        remember(game)
    before = files(tmp_path)
    games = library.scan(tmp_path)
    plan = {change.old.name: change.new.name for change in rename.plan(games)}
    assert plan == {"a.iso": "Same (Europe) (Rev 1).iso", "b.iso": "Same (USA).iso",
                    "c.iso": "Alone - Two.iso"}
    assert rename.plan(games, True)[2].new.name == "Alone - Two (Japan).iso"
    done, failed = rename.apply(rename.plan(games))
    assert len(done) == 3 and failed == [] and rename.can_undo() == 3
    assert rename.plan(library.scan(tmp_path)) == []  # the same names the next time
    (tmp_path / "Same (USA).iso").write_bytes(b"another file")  # not the one that was renamed
    done, failed = rename.undo()
    assert len(done) == 2 and "changed" in failed[0] and rename.can_undo() == 1
    now = files(tmp_path)
    assert {k: now[k] for k in ("a.iso", "c.iso")} == {k: before[k] for k in ("a.iso", "c.iso")}
    assert now["Same (USA).iso"] == b"another file"


def test_rename_never_replaces_a_file(tmp_path, sizes):
    for code, name in enumerate(("a", "b")):
        disc_image(tmp_path / f"{name}.iso", code=code)
    for game in library.scan(tmp_path):
        remember(game)
    redump(tmp_path, a="Same (Europe)", b="Same (Europe)")
    first, second = rename.plan(library.scan(tmp_path))
    assert not first.problem and second.problem
    (tmp_path / "Same.iso").write_bytes(b"mine")  # after the plan
    done, failed = rename.apply([first, second])
    assert not done and "another file" in failed[0] and rename.can_undo() == 0
    assert (tmp_path / "Same.iso").read_bytes() == b"mine" and (tmp_path / "a.iso").is_file()


def test_rename_all_the_files_of_a_split_game(tmp_path, sizes):
    compressed(tmp_path, sizes)
    for path in (tmp_path / "Best Game [SB4P01]").iterdir():
        path.rename(tmp_path / f"Old{path.suffix}")
    game, stem = library.open_game(tmp_path / "Old.wbfs"), "Old"
    remember(game, name="New Name (Europe)")
    game = library.open_game(game.path)
    [change] = rename.plan([game])
    rename.apply([change])
    assert (tmp_path / "New Name.wbfs").is_file() and (tmp_path / "New Name.wbf1").is_file()
    rename.undo()
    (tmp_path / "New Name.wbf1").write_bytes(b"in the way")
    done, failed = rename.apply([change])
    assert not done and failed  # all the files, or none
    assert (tmp_path / f"{stem}.wbfs").is_file() and (tmp_path / f"{stem}.wbf1").is_file()


def test_only_the_case_changes(tmp_path, sizes):
    disc_image(tmp_path / "alpha.iso")
    [game] = library.scan(tmp_path)
    remember(game, name="Alpha (Europe)")
    rename.apply(rename.plan(library.scan(tmp_path)))
    assert [p.name for p in tmp_path.glob("*.iso")] == ["Alpha.iso"]


def test_rename_command(tmp_path, sizes, capsys):
    disc_image(tmp_path / "a.iso")
    assert cli.main(["rename", str(tmp_path), "-y"]) == 1  # nobody knows its name yet
    assert "1 game not checked yet" in capsys.readouterr().out
    [game] = library.scan(tmp_path)
    remember(game)
    redump(tmp_path, a="Alpha (Europe)")
    assert cli.main(["rename", str(tmp_path), "-y"]) == 0 and (tmp_path / "Alpha.iso").is_file()
    assert cli.main(["rename", "--undo"]) == 0 and (tmp_path / "a.iso").is_file()


def test_window_renames(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    from cleanripstudio import library_dialog
    disc_image(tmp_path / "a.iso")
    disc_image(tmp_path / "b.iso", code=1)
    for game in library.scan(tmp_path):
        if game.title == "a":
            remember(game)
            window.on_checked(library.open_game(game.path))
    redump(tmp_path, a="Alpha (Europe)")
    window.settings["library"] = str(tmp_path)

    def use(dialog):
        dialog.show()
        settle(window.app)
        assert clipped(dialog) == [] and "1 game not checked" in dialog.note.text()
        dialog.start_button.click()
        assert (tmp_path / "Alpha.iso").is_file() and dialog.changes == []
        dialog.undo_button.click()
        assert len(dialog.changes) == 1 and not dialog.undo_button.isEnabled()
        dialog.start_button.click()
        dialog.close()

    def use_library(dialog):
        dialog.show()
        until(window, lambda: dialog.games)
        dialog.rename_button.click()
        dialog.close()
    monkeypatch.setattr(library_dialog.RenameDialog, "exec", use)
    monkeypatch.setattr(library_dialog.LibraryDialog, "exec", use_library)
    window.open_library()
    until(window, lambda: not window.listing)
    assert [game.title for game in window.games] == ["Alpha", "b"]
    assert [game.dump.title for game in window.last_games()] == ["Alpha"]


# Files without a menu


def test_look_at_what_was_dropped(tmp_path, sizes):
    data = make(tmp_path / "d", "Dump")
    make(tmp_path / "d2", "Other")
    (tmp_path / "games").mkdir()
    compressed(tmp_path / "games", sizes)
    (tmp_path / "games/x.part0.iso").unlink()
    packed = next((tmp_path / "games").glob("*.rvz"))
    iso = next((tmp_path / "games").glob("*.iso"))
    assert data and [d.title for d in dropped.look([tmp_path / "d"]).dumps] == ["Dump"]
    for name in ("Dump.part1.iso", "Dump-dumpinfo.txt", "Dump.bca"):
        [found] = dropped.look([tmp_path / "d" / name]).dumps
        assert len(found.parts) == 2  # the whole dump, also from one of its files
    assert len(dropped.look([*(tmp_path / "d").iterdir()]).dumps) == 1
    assert dropped.look([packed]).to_restore.path == packed
    assert dropped.look([iso]).to_restore is None
    assert dropped.look([packed, iso]).to_restore is None
    found = dropped.look([tmp_path / "games"])
    assert found.folder == tmp_path / "games" and len(found.games) == 3
    (tmp_path / "x.txt").write_text("x")
    (tmp_path / "none").mkdir()
    for path in (tmp_path / "x.txt", tmp_path / "none"):
        with pytest.raises(dump.DumpError):
            dropped.look([path])


def test_open_command(tmp_path, sizes, capsys, monkeypatch):
    make(tmp_path / "d", "Dump")
    assert cli.main(["open", str(tmp_path / "d/Dump.part0.iso"), "-y", "--offline"]) == 0
    assert (tmp_path / "d/Dump.iso").is_file()
    (tmp_path / "g").mkdir()
    disc_image(tmp_path / "g/a.iso")
    left = answer(monkeypatch, "15", f'"{tmp_path / "g"}"', "n", "16", "0")
    assert cli.main([]) == 0 and next(left, None) is None
    assert config.load()["notify"] is False
    assert cli.main(["open", str(tmp_path / "gone")]) == 1


class Drag:
    """A drag of files from another program."""

    def __init__(self, gui, paths):
        from PySide6.QtCore import QMimeData
        self.data, self.accepted = QMimeData(), False
        self.data.setUrls([gui.QUrl.fromLocalFile(str(path)) for path in paths])

    def mimeData(self):
        return self.data

    def setDropAction(self, action):
        self.action = action

    def accept(self):
        self.accepted = True


def drop(window, *paths):  # noqa: F811
    drag = Drag(window.gui, paths)
    window.dragEnterEvent(drag)
    if drag.accepted:
        assert window.drop_area.isVisible() and not window.drop_area.grab().isNull()
        window.dropEvent(drag)
        until(window, lambda: window.scanning)
        until(window, lambda: not window.scanning)
        assert not window.drop_area.isVisible()
        assert drag.action == window.gui.Qt.DropAction.CopyAction
    return drag.accepted


def test_drop_on_the_window(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    box = window.gui.QMessageBox
    warned, restored = [], []
    monkeypatch.setattr(box, "warning", lambda *a: warned.append(a[2]))
    monkeypatch.setattr(window, "open_restore", lambda game=None: restored.append(game.kind))
    make(tmp_path / "d", "Dump")
    (tmp_path / "g").mkdir()
    compressed(tmp_path / "g", sizes)
    (tmp_path / "g/x.part0.iso").unlink()
    assert drop(window, tmp_path / "d/Dump.part0.iso")
    assert window.shown.title == "Dump" and window.merge_button.text() == "Merge and Verify"
    assert drop(window, next((tmp_path / "g").glob("*.rvz"))) and restored == ["RVZ"]
    assert drop(window, next((tmp_path / "g").glob("*.iso")))
    wait(window)
    assert window.last_games()[0].dump.check_only
    (tmp_path / "x.txt").write_text("x")
    assert drop(window, tmp_path / "x.txt") and "not a Wii or GameCube" in warned[0]
    monkeypatch.setattr(box, "exec", lambda dialog: None)
    monkeypatch.setattr(box, "clickedButton", lambda dialog: next(
        b for b in dialog.buttons() if b.text() == "Use as My Library"))
    assert drop(window, tmp_path / "g") and window.settings["library"] == str(tmp_path / "g")
    window.cancel = object()
    assert not drop(window, tmp_path / "d")
    window.cancel = None


# The end of a long job


def test_the_computer_stays_awake(monkeypatch):
    if sys.platform == "win32":
        import ctypes
        state = ctypes.windll.kernel32.SetThreadExecutionState
        with awake.keep():
            assert state(ctypes.c_uint(0x80000001)) & 0xFFFFFFFF == 0x80000001
        assert state(ctypes.c_uint(0x80000000)) & 0xFFFFFFFF == 0x80000000
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(awake.subprocess, "Popen", lambda *a, **k: (_ for _ in ()).throw(
        FileNotFoundError()))
    with awake.keep():  # without systemd, the job runs anyway
        pass


def test_a_message_only_after_a_long_job_and_if_the_user_is_away(
        tmp_path, window, sizes, monkeypatch):  # noqa: F811
    shown = []
    monkeypatch.setattr(window.notifier, "show", lambda *text: shown.append(text))
    monkeypatch.setattr(window.notifier, "away", lambda: True)
    disc_image(tmp_path / "a.iso")
    start, now = time.monotonic, [0]
    monkeypatch.setattr(window.gui.time, "monotonic", lambda: start() + now[0])
    dumps = [dump.from_iso(tmp_path / "a.iso")]
    window.merge(dumps)
    wait(window)
    assert shown == []
    now[0] = 0
    window.merge(dumps)
    now[0] = 60
    wait(window)
    assert shown == [("a", "Not verified")]
    window.settings["notify"] = False
    window.job_ended("x", "y", 0)
    window.settings["notify"] = True
    monkeypatch.setattr(window.notifier, "away", lambda: False)
    window.job_ended("x", "y", 0)
    assert len(shown) == 1


def test_a_message_of_its_own_if_the_system_shows_none(window, monkeypatch):  # noqa: F811
    from cleanripstudio import notify
    monkeypatch.setattr(notify.sys, "platform", "win32")
    monkeypatch.setattr(notify.QSystemTrayIcon, "supportsMessages", lambda: False)
    window.notifier.show("The Games Are Done", "5 of 5 games verified " * 9)
    message = window.notifier.message
    settle(window.app)
    assert message.isVisible() and clipped(message) == []
    assert message.testAttribute(window.gui.Qt.WidgetAttribute.WA_ShowWithoutActivating)
    message.mousePressEvent(None)
    assert not message.isVisible()
    window.notifier.show("Another", "One")
    window.notifier.on_state(window.gui.Qt.ApplicationState.ApplicationActive)
    assert window.notifier.message is None


# Missing discs


def test_missing_discs(tmp_path, sizes):
    first = disc_image(tmp_path / "One.iso")
    second = bytearray(first)
    second[6] = 1
    redump(tmp_path, One="Long (Europe) (Disc 1) (Rev 1)", x="Long (Europe) (Disc 2)",
           y="Long (USA) (Disc 3)", Solo="Solo (Europe)")
    [game] = library.scan(tmp_path)
    assert game.missing == ()  # not checked: nobody knows that there are more discs
    remember(game)
    [game] = library.scan(tmp_path)
    assert game.missing == (2,) and library.missing_text(game) == "Disc 2 Missing"
    assert "1 with missing discs" in library.summary([game])
    assert library.Filter(status="missing").shows(game)
    (tmp_path / "Two.iso").write_bytes(second)
    assert [game.missing for game in library.scan(tmp_path)] == [(), ()]
    (tmp_path / "One.iso").unlink()
    [game] = library.scan(tmp_path)
    assert game.missing == (1,)  # also without a check


def test_missing_disc_on_the_main_window(tmp_path, window, sizes, capsys):  # noqa: F811
    games = tmp_path / "games"
    games.mkdir()
    data = bytearray(disc_image(games / "One.iso"))
    data[6] = 1
    (games / "One.iso").write_bytes(data)
    window.settings["library"] = str(games)
    window.load_games()
    until(window, lambda: not window.listing)
    [game] = window.problems()
    assert game.words == ("Disc 1 Missing", "warn")
    assert window.attention.rows[0][2].text() == "Game Details…"
    window.attention.rows[0][1].click()
    assert "Disc 1 Missing" in window.game.notes.text()
    assert window.merge_button.text() == "Check with Redump"
    assert cli.main(["library", str(games), "--result", "missing-discs"]) == 0
    assert "Disc 1 Missing" in capsys.readouterr().out
