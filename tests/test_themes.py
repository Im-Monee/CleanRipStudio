"""Every text can be read in every theme, by the numbers and in the windows themselves."""

import pytest

pytest.importorskip("PySide6")

from cleanripstudio import config, themes
from test_core import disc_image, isolated, sizes  # noqa: F401  (fixtures)
from test_gui import app, clipped, windows  # noqa: F401

LOOKS = [(name, dark) for name in themes.NAMES for dark in (False, True)]
STATES = ("ok", "warn", "bad", "todo")


@pytest.mark.parametrize("name, dark", LOOKS)
def test_every_color_can_be_read(name, dark):
    c = themes.colors(name, dark)
    pairs = [(front, c[back]) for back in ("window", "base", "button", "chosen")
             for front in ("text", "muted", "accent", *STATES)]
    pairs += [("on", c["fill"]), ("text", c["border"])]  # buttons; the menu bar
    pairs += [("text", themes.mix(c["accent"], c["base"], 0.3))]  # selected on the wall
    pairs += [(state, themes.mix(c[state], c["base"], themes.BADGE)) for state in STATES]
    assert [(front, back) for front, back in pairs if themes.contrast(c[front], back) < 4.5] == []
    # A button can be told from the window, and the results from each other.
    assert themes.contrast(c["fill"], c["window"]) > 1.5
    assert len({c[state] for state in STATES}) == 4


def test_contrast():
    assert round(themes.contrast("#000000", "#ffffff")) == 21
    assert themes.contrast("#777777", "#777777") == 1


def test_every_window_fits_and_follows_every_theme(app, windows):  # noqa: F811
    main, settings = windows[0], windows[2]
    settings.settings = main.settings
    for name, dark in LOOKS:
        settings.looks[name].click()
        settings.modes["dark" if dark else "light"].click()
        app.processEvents()
        assert (config.load()["color"], config.load()["theme"]) == (name, "dark" if dark
                                                                    else "light")
        c = themes.colors(name, dark)
        for window in windows:
            assert clipped(window) == [], (window.windowTitle(), name)
            corner = window.grab().toImage().pixelColor(3, window.height() - 3).name()
            assert corner == c["window"], (window.windowTitle(), name, dark)
        item = main.table.item(0, 4)
        assert item.foreground().color().name() in [c[state] for state in STATES]


def test_an_unknown_theme_is_the_first_one():
    assert themes.colors("nothing", True) == themes.colors(themes.DEFAULT, True)


def test_progress_text_changes_color_on_the_full_part(app):  # noqa: F811
    from cleanripstudio.widgets import ProgressBar
    themes.apply(app, "dark-red", "light")
    bar = ProgressBar()
    bar.resize(300, 24)
    bar.setFormat("MMMMMMMMMMMMMMMM")
    bar.setValue(50)
    picture = bar.grab().toImage()

    def found(columns):
        return {picture.pixelColor(x, y).name() for x in columns for y in range(4, 20)}
    c = themes.colors("dark-red", False)
    assert {c["fill"], c["on"]} <= found(range(20, 145)) and c["text"] not in found(range(20, 145))
    assert {c["base"], c["text"]} <= found(range(155, 280))
