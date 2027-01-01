"""The main window: the folder, the game in the card, the problems, and the last games."""

import os

import pytest

from cleanripstudio import dump, library, merge, online, records
from test_collection import remember
from test_core import disc_image, isolated, make, sizes  # noqa: F401  (fixtures)
from test_gui import LONG, clipped, settle
from test_new import choose, until, wait, window  # noqa: F401
from test_tools import compressed


@pytest.fixture
def folder(tmp_path, window, sizes):  # noqa: F811
    """One game for each result, and the window as large as on a real screen."""
    window.gui.use_inter(window.app)
    window.use_theme()
    window.setMinimumSize(1180, 780)
    games = tmp_path / "games"
    for n, name in enumerate(("Bad", "Good", "New", "Other", LONG)):
        disc_image(games / f"{name}.iso")
        os.utime(games / f"{name}.iso", (n + 1, n + 1))
    for game in library.scan(games):
        if status := {"Bad": "damaged", "Good": "match", "New": ""}.get(game.title, "no_match"):
            remember(game, "a", status)
    window.settings["library"] = str(games)
    window.load_games()
    until(window, lambda: not window.listing)
    return games


def texts(window):  # noqa: F811
    settle(window.app)
    assert clipped(window) == []
    card = window.game
    return card.heading.text(), (card.title if card.pages.currentIndex() else
                                 card.ready_title).text()


def test_nothing_is_there_at_the_start(tmp_path, window, monkeypatch):  # noqa: F811
    window.gui.use_inter(window.app)
    window.use_theme()
    window.setMinimumSize(1180, 780)
    assert texts(window) == ("Welcome", "Choose the Folder with Your Games")
    assert window.folder_title.text() == "No Folder Yet" and window.no_recent.isVisible()
    assert window.attention.nothing.isVisible() and not window.change_button.isVisible()
    (tmp_path / "empty").mkdir()
    choose(monkeypatch, window, tmp_path / "empty")
    window.game.start_button.click()
    until(window, lambda: not window.listing)
    assert texts(window) == ("Ready to Start", "No Games Here Yet")
    assert not window.game.start_button.isVisible() and window.change_button.isVisible()
    assert window.gui.config.load()["library"] == str(tmp_path / "empty")


def test_problems_and_last_games(window, folder):  # noqa: F811
    # The only game that is ready has the whole card.
    assert texts(window) == ("Ready to Start", "New") and window.shown is None
    assert window.merge_button.isVisible() and not window.game.close_button.isVisible()
    assert window.folder_text.text().startswith("5 games") and "1 damaged" in (
        window.folder_text.text())
    assert [game.words[0] for game in window.problems()] == [
        "Damaged", "Not in Redump", "Not in Redump"]
    buttons = [row[2].text() for row in window.attention.rows]
    assert buttons == ["Repair Dump…", "Game Details…", "Game Details…"]
    assert not window.attention.more.isVisible()
    assert [game.dump.title for game in window.last_games()] == [LONG, "Other", "Good", "Bad"]
    assert window.recent[3].isVisible() and not window.recent[4].isVisible()
    for button in window.recent[:4] + [row[1] for row in window.attention.rows]:
        button.click()
        assert texts(window)[0] == "Result" and window.game.close_button.isVisible()
        assert window.game.title.text() == button.game.dump.title
        assert window.repair_button.isVisible() == (button.game.words[0] != "In Redump")
        assert not button.grab().isNull()
    window.game.close_button.click()
    assert window.shown is None and texts(window)[0] == "Ready to Start"


def test_more_problems_than_room(window, folder):  # noqa: F811
    for game in library.scan(folder):
        remember(game, "a", "no_match")
    window.load_games()
    until(window, lambda: not window.listing)
    assert texts(window)[1] == "Everything Is Checked"
    assert len(window.game.ready_covers.games) == 5 and window.game.ready_covers.isVisible()
    assert not window.game.ready_covers.grab().isNull()
    assert window.attention.more.isVisible()
    assert window.attention.more.text() == "2 More in the Library"


def test_the_start_button_merges_and_checks_what_is_new(tmp_path, window, folder,  # noqa: F811
                                                        monkeypatch):
    window.settings["delete_parts"] = "keep"
    make(folder / "d", "Dump")
    monkeypatch.setattr(merge, "check_redump", lambda *a: online.RedumpResult("match", "X", "list"))
    window.load_games()
    until(window, lambda: not window.listing)
    assert texts(window)[1] == "1 Game to Merge and 1 Game to Check"
    rows = [button for button in window.game.ready_games if button.isVisible()]
    assert [row.game.words[0] for row in rows] == ["2 parts to merge", "Not checked yet"]
    rows[1].click()  # one of them, and back
    assert window.shown.title == "New" and window.merge_button.text() == "Check with Redump"
    window.game.close_button.click()
    assert window.game.start_button.text() == "Merge and Check All"
    window.game.start_button.click()
    assert window.game.heading.text() == "In Progress"
    assert not window.recent[0].isEnabled()  # the card stays on the game that runs
    wait(window)
    until(window, lambda: not window.listing)
    assert window.new_dumps == [] and (folder / "d/X.iso").is_file()
    assert {game.dump.title for game in window.last_games()[:2]} == {"New", "Dump"}
    window.game.close_button.click()
    assert texts(window)[1] == "Everything Is Checked"


def test_more_games_to_check_than_room(tmp_path, window, sizes):  # noqa: F811
    window.gui.use_inter(window.app)
    window.use_theme()
    window.setMinimumSize(1180, 780)
    for n in range(6):
        disc_image(tmp_path / f"{n}.iso", code=n)
    window.settings["library"] = str(tmp_path)
    window.load_games()
    until(window, lambda: not window.listing)
    assert texts(window)[1] == "6 Games to Check"
    assert window.game.ready_note.text().endswith("2 more are not shown here.")
    # After a check without internet, the only game left does not hide its result or the button.
    for n in range(5):
        (tmp_path / f"{n}.iso").unlink()
    window.load_games()
    until(window, lambda: not window.listing)
    window.merge_button.click()
    wait(window)
    until(window, lambda: not window.listing)
    window.game.close_button.click()
    assert texts(window)[1] == "1 Game to Check" and window.game.start_button.isVisible()
    assert window.game.ready_note.text() == ""


def test_known_checksums_are_not_calculated_again(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    disc_image(tmp_path / "a.iso")
    [game] = library.scan(tmp_path)
    remember(game, "a", "unavailable")
    monkeypatch.setattr(library, "_hashes", lambda *a: pytest.fail("the file was read"))
    monkeypatch.setattr(library, "check_redump",
                        lambda *a: online.RedumpResult("match", "Known", "list"))
    window.merge([dump.from_iso(tmp_path / "a.iso")])
    wait(window)
    assert window.last_games()[0].words[0] == "In Redump"


def test_a_repaired_or_deleted_game_is_no_problem(tmp_path, window, sizes):  # noqa: F811
    data = disc_image(tmp_path / "a.iso")
    iso = dump.from_iso(tmp_path / "a.iso")
    window.remember(iso, merge.HashMismatch("bad"))
    assert [game.words[0] for game in window.problems()] == ["Damaged"]
    window.remember(iso, merge.Cancelled())
    assert len(window.problems()) == 1  # a canceled check says nothing new
    (tmp_path / "a.iso").unlink()
    assert window.problems() == []
    (tmp_path / "a.iso").write_bytes(data)
    window.remember(iso, merge.Result(tmp_path / "a.iso", {}, None,
                                      online.RedumpResult("match", "", ""), (), (0, 0)))
    assert window.problems() == [] and len(window.last_games()) == 1


def test_export_asks_for_an_iso_that_was_checked(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    shown, box = [], window.gui.QMessageBox
    monkeypatch.setattr(window.gui.ExportDialog, "exec", lambda dialog: shown.append(dialog))
    monkeypatch.setattr(box, "question", lambda *a: box.StandardButton.Yes)
    monkeypatch.setattr(library, "check_redump",
                        lambda *a: online.RedumpResult("match", "Known", "list"))
    disc_image(tmp_path / "a.iso")
    choose(monkeypatch, window, tmp_path / "a.iso")
    window.open_export()
    wait(window)  # it was checked first
    assert shown == [] and window.export_button.isVisible()
    window.export_button.click()
    window.show_game(None)
    window.open_export()
    assert len(shown) == 2


def test_compressed_games_have_no_buttons_for_an_iso(tmp_path, window, sizes):  # noqa: F811
    compressed(tmp_path, sizes)
    for game in library.scan(tmp_path):
        remember(game, "a", "no_match")
    for game in library.scan(tmp_path):
        window.show_finished(window.gui.Finished(game.as_dump(), game.outcome))
        iso = game.kind == "ISO"
        assert window.restore_button.isVisible() == (not iso)
        assert window.repair_button.isVisible() == iso
        menu = [entry.text() for entry in window.game.more.menu().actions()]
        assert window.game.more.isVisible() == bool(menu)
        assert ("Export…" in menu) == iso


def test_the_result_of_a_library_check_is_in_the_last_games(tmp_path, window, sizes):  # noqa: F811
    disc_image(tmp_path / "a.iso")
    [game] = library.scan(tmp_path)
    window.on_checked(game)
    assert window.last_games() == []
    game.record = records.Record({"sha1": "0"}, "match", "Known")
    window.on_checked(game)
    assert window.recent[0].accessibleName() == "a: In Redump"
