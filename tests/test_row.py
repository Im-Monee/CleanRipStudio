"""Buttons when the window changes its size, and the games removed from Recently Finished."""

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPointF, Qt
from PySide6.QtGui import QMouseEvent
from PySide6.QtTest import QTest

from cleanripstudio import config, library, records
from test_core import isolated, sizes  # noqa: F401  (fixtures)
from test_gui import clipped, settle
from test_home import folder  # noqa: F401
from test_new import until, window  # noqa: F401


def titles(window):  # noqa: F811
    return [button.game.dump.title for button in window.recent if button.game]


def test_no_button_is_cut_at_any_width(window, folder):  # noqa: F811
    window.setMinimumSize(0, 0)
    card, seen = window.game, set()
    for game in window.last_games():
        window.show_finished(game)
        for kind in ("ISO", "WBFS"):
            game.dump.kind = kind
            window.show_home()
            for width in (*range(1020, 1500, 24), 1180, 1920):
                window.resize(width, 780)
                settle(window.app)
                few = [button for button in card.actions if button.isVisible()]
                assert clipped(window) == [], (width, game.dump.title)
                seen.add(len(few))
                rest = [entry.text() for entry in card.more.menu().actions()]
                assert [b.text() for b in few] + rest == [b.text() for b in card.wanted]
                assert card.more.isVisible() == bool(rest)
    assert len(seen) > 1  # a wider window shows more of them


def test_remove_games_from_the_row(window, folder):  # noqa: F811
    settle(window.app)
    first, *others = titles(window)
    button, before = window.recent[0], sorted(folder.rglob("*"))
    place = QPointF(button.x_place().center())  # may be outside of the small screen of the tests
    window.app.sendEvent(button, QMouseEvent(
        QEvent.Type.MouseMove, place, button.mapToGlobal(place), Qt.MouseButton.NoButton,
        Qt.MouseButton.NoButton, Qt.KeyboardModifier.NoModifier))
    assert "No file is deleted" in button.toolTip()
    QTest.mouseClick(button, Qt.MouseButton.LeftButton, pos=button.x_place().center())
    assert titles(window) == others and window.shown is None  # the click did not open it
    QTest.keyClick(button, Qt.Key.Key_Delete)
    assert titles(window) == others[1:]
    assert window.attention.rows[0][1].x_place().isEmpty()  # only in this row
    window.clear_button.click()
    assert titles(window) == [] and window.no_recent.isVisible()
    assert not window.clear_button.isVisible()
    # It stays so, but the files, their results and the problems do too.
    assert len(config.load()["hidden_recent"]) == 4 and window.problems()
    assert sorted(folder.rglob("*")) == before and records.load()
    window.load_games()
    until(window, lambda: not window.listing)
    assert titles(window) == []
    # A game that is checked again is a recent one again, and a new name does not bring one back.
    game = next(g for g in library.scan(folder) if g.title == "Good")
    window.on_checked(game)
    assert titles(window) == ["Good"]
    window.clear_button.click()
    window.on_renamed({game.path: game.path.with_name("Better.iso")})
    assert str(game.path.with_name("Better.iso")) in config.load()["hidden_recent"]


def test_removed_games_in_broken_settings():
    config.save({**config.DEFAULTS, "hidden_recent": ["a", 1, None]})
    assert config.load()["hidden_recent"] == ["a"] and config.DEFAULTS["hidden_recent"] == []


def test_the_tools_are_in_groups(window):  # noqa: F811
    menu = window.menuBar().actions()[1].menu()
    menu.popup(window.pos())
    settle(window.app)
    names = [(action.defaultWidget().text() if hasattr(action, "defaultWidget") else
              action.text()).replace("&", "") for action in menu.actions()
             if not action.isSeparator()]
    assert names == ["Library…", "Compressed Games", "Export a Game…", "Export Several Games…",
                     "Restore ISO…", "Damaged Dumps", "Find the Damage…", "Repair Dump…",
                     "Modified Copies", "Convert Region…"]
    keys = [action.text()[action.text().index("&") + 1] for action in menu.actions()
            if "&" in action.text()]
    assert len({key.lower() for key in keys}) == len(keys) == 7
    menu.close()


def test_settings_say_why_nothing_can_be_downloaded(window):  # noqa: F811
    window.gui.use_inter(window.app)
    window.settings["online"] = False
    dialog = window.gui.SettingsDialog(window, window.settings)
    dialog.show()
    dialog.tabs[1][0].click()
    settle(window.app)
    assert dialog.offline.isVisible() and clipped(dialog) == []
    assert not any(button.isEnabled() for button in dialog.pack_buttons)
    assert dialog.pack_buttons[0].toolTip() == "Internet access is off."
    dialog.offline.findChild(window.gui.QPushButton).click()
    settle(window.app)
    assert not dialog.offline.isVisible() and config.load()["online"] and dialog.online.isChecked()
    assert all(button.isEnabled() and not button.toolTip() for button in dialog.pack_buttons)
    dialog.online.setChecked(False)
    assert dialog.offline.isVisible()
    dialog.close()


def test_the_card_is_filled_and_its_buttons_are_on_the_left(window, folder, monkeypatch):  # noqa: F811
    from cleanripstudio import details, facts
    known = details.Details("Good", "June 11, 2010", "Nintendo", "Nintendo", "Platform", "1 to 2",
                            "PEGI 3", "A long story about a game. " * 60)
    monkeypatch.setattr(details, "find", lambda game_id: known)
    facts.database.forget()
    window.show_finished(next(g for g in window.last_games() if g.dump.title == "Good"))
    until(window, lambda: any(facts.database.known.values()))
    card, shapes = window.game, []
    for width, height in ((1180, 780), (1500, 950), (1916, 1000), (1180, 780)):
        window.resize(width, height)
        settle(window.app)
        assert clipped(window) == []
        buttons = [b for b in (*card.actions, card.more, card.close_button) if b.isVisible()]
        places = [b.mapTo(card, b.rect().topLeft()).x() for b in buttons]
        assert places[0] == card.heading.mapTo(card, card.heading.rect().topLeft()).x()
        for n in range(1, len(buttons)):
            assert places[n] == places[n - 1] + buttons[n - 1].width() + card.row.spacing()
        assert card.art.height() >= card.page.height() * 0.85 or width == 1500
        # All of it is there at every size. In a small window, it scrolls.
        assert [name.text() for name, _ in card.facts.rows if name.isVisible()] == [
            "File", "Folder", "Size", "Released", "Developer", "Publisher", "Genre", "Players",
            "Rating", "CRC32", "SHA-1"]
        assert card.facts.story.text() == known.story
        assert card.panel.verticalScrollBar().maximum() > 0
        shapes.append(window.size())
    assert shapes[0] == shapes[3]  # a large cover does not hold it open
    window.resize(1916, 1000)
    settle(window.app)
    assert card.art.disc.isVisible()


def test_game_details_open_in_the_card(window, folder):  # noqa: F811
    settle(window.app)
    row = next(row for row in window.attention.rows if row[2].text() == "Game Details")
    row[2].click()
    assert window.shown.title == row[1].game.dump.title and window.game.facts.isVisible()
    window.cancel = object()
    window.show_home()
    assert [action.isEnabled() for _, _, action in window.attention.rows] == [True, False, False]
    window.cancel = None
