import time

import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QComboBox

from cleanripstudio import batch, config, dump, gui, library, merge
from cleanripstudio.art import GameArt
from cleanripstudio.rename_dialog import RenameDialog
from test_core import disc_image, isolated, make, sizes  # noqa: F401  (fixtures)


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    return gui.QApplication.instance() or gui.QApplication([])


def test_logo_only_until_there_is_a_folder(app, tmp_path):
    gui.use_icon(app)
    window = gui.Window(app)
    window.show()
    app.processEvents()
    assert not app.windowIcon().pixmap(32, 32).isNull()
    logo = window.game.logo
    assert logo.isVisible() and not window.game.art.isVisible()
    assert logo.accessibleName() == "CleanRip Studio"
    assert logo.geometry().right() <= logo.parent().width()
    window.settings["library"] = str(tmp_path)
    window.load_games()
    assert not logo.isVisible()
    window.close()


def test_missing_images_do_not_stop_the_program(app, tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "IMAGES", tmp_path / "none")
    gui.use_icon(app)
    window = gui.Window(app)
    window.show()
    app.processEvents()
    assert not window.game.logo.isVisible()
    assert window.game.ready_title.isVisible() and window.import_button.isVisible()
    window.close()


# Texts and sizes

LONG = "A Game with a Remarkably Long Name - The Return of the Even Longer Subtitle"


def clipped(window):
    """The texts in a window that do not fit in their place."""
    bad = []
    for widget in window.findChildren(gui.QWidget):
        if widget.window() is not window or not widget.isVisible() or not isinstance(
                widget, (gui.QLabel, gui.QPushButton, gui.QCheckBox, QComboBox)):
            continue
        needed = (widget.heightForWidth(widget.width()) if widget.hasHeightForWidth()
                  else widget.minimumSizeHint().height())
        text = widget.currentText() if isinstance(widget, QComboBox) else widget.text()
        if text and (widget.minimumSizeHint().width() > widget.width()
                     or needed > widget.height()):
            bad.append(text)
    return bad


def fixed(window):
    return window.minimumSize() == window.maximumSize() == window.size()


def settle(app):
    for _ in range(5):
        app.processEvents()


@pytest.fixture
def windows(app, tmp_path, sizes, monkeypatch):
    """Every window of the program, with long names and paths."""
    folder = tmp_path / ("a_long_folder_name_without_any_space" * 3) / "sub folder"
    folder.mkdir(parents=True)
    app.setStyle("Fusion")
    gui.use_inter(app)
    make(folder / "d", LONG)
    disc_image(folder / f"{LONG}.iso")
    main = gui.Window(app)
    main.setMinimumSize(1180, 780)  # the screen of the tests has only 800 x 600
    [dumped] = dump.scan(folder / "d")
    main.show_new(dumped)
    checked = merge.run(dump.from_iso(folder / f"{LONG}.iso"), folder, online=False)
    settings = {**config.DEFAULTS, "library": str(folder), "import_format": "wbfs"}
    jobs = [batch.Job(d, folder, outcome=dump.DumpError(f"Cannot write to {folder}: no."))
            for d in (dumped, dumped)]
    found = [main, gui.SummaryDialog(main, jobs), gui.SettingsDialog(main, settings),
             gui.ImportDialog(main, settings, str(folder)),
             gui.ExportDialog(main, checked, False),
             gui.RegionDialog(main, "", False, checked),
             gui.LibraryDialog(main, str(folder), False),
             gui.RepairDialog(main, [dumped], str(folder), False),
             gui.RestoreDialog(main, str(folder), False),
             gui.AboutDialog(main), gui.CopiesDialog(main, library.scan(folder), [], False),
             RenameDialog(main, library.scan(folder)), gui.PickDialog(main, [dumped] * 3),
             gui.DiagnoseDialog(main, dumped, False)]
    for window in found[7:9]:
        window.show_text("The Dump Was Not Repaired", f"{LONG} cannot be read in {folder}. " * 3)
    found[-1].show_text("2 Damaged Places, 2 KB in Total", f"{LONG}.part0.iso, at 1,000.0 MB: 32 KB damaged\n" * 11)
    found[4].show_message(f"Cannot write to {folder}: access denied.")
    for window in found:
        window.show()
    settle(app)
    yield found
    for window in found[::-1]:
        window.close()


def test_every_text_fits_and_only_the_main_window_can_be_resized(app, windows):
    assert windows[0].size() == windows[0].minimumSize() != windows[0].maximumSize()
    for window in windows:
        assert window is windows[0] or fixed(window), window.windowTitle()
        assert clipped(window) == [], window.windowTitle()


def test_every_window_and_menu_entry_has_a_description(windows):
    for window in windows[1:]:
        assert window.description.text().endswith(".")
    for menu in windows[0].menuBar().actions():
        for entry in menu.menu().actions():
            if not entry.isSeparator() and not isinstance(entry, gui.QWidgetAction):
                assert entry.toolTip() != entry.text().replace("&", "")


def test_long_paths_are_shortened_but_kept(app):
    field = gui.ImportDialog(None, dict(config.DEFAULTS), "/x" * 200).source
    field.resize(200, 30)
    assert field.text() == "/x" * 200 == field.toolTip()
    assert "…" in field.displayText() and len(field.displayText()) < 200


# Covers

COVER, DISC = (150, 210), (134, 134)

def paper(back, spine, front):
    """A whole cover with one color for each side, as a PNG."""
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QColor, QImage, QPainter

    image = QImage(1024, 680, QImage.Format.Format_RGB32)
    image.fill(QColor(back))
    painter = QPainter(image)
    painter.fillRect(486, 0, 52, 680, QColor(spine))
    painter.fillRect(538, 0, 486, 680, QColor(front))
    painter.end()
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    image.save(buffer, "PNG")
    return bytes(buffer.data())


@pytest.mark.parametrize("system, spine, plastic", [
    ("wii", "white", 245), ("wii", "blue", 245), ("wii", "#c62206", 195), ("wii", "black", 18),
    ("gc", "white", 18)])
def test_the_case_is_drawn_from_the_whole_cover(app, system, spine, plastic):
    from PySide6.QtGui import QColor, QImage

    from cleanripstudio import art

    image = art.case_picture(QImage.fromData(paper("lime", spine, "blue")),
                             system == "gc").toImage()

    def color(x, y):  # in the pixels of the measured case
        return image.pixelColor(int(x * art.CASE_SCALE), int(y * art.CASE_SCALE))
    for x, y in ((18, 9), (161, 18), (161, 215), (18, 229)):
        assert color(x, y) == QColor("blue")
    assert abs(color(165, 120).red() - plastic) <= 2
    assert abs(color(12.5, 120).red() - QColor(spine).red() * 0.914) <= 3
    assert color(2, 2).alpha() < 10 < color(90, 238).alpha() < 130  # only the shadow


def test_covers_and_missing_pictures(app):
    view = GameArt(COVER, DISC).cover
    view.show_data(paper("lime", "white", "blue"), "wii")
    assert view.state == "ready"
    size = view.pixmap.deviceIndependentSize()
    assert size.width() <= COVER[0] and size.height() == COVER[1]
    view.show_data(b"", "wii")
    assert view.state == "missing"


def test_pictures_are_only_downloaded_when_asked(app, tmp_path, monkeypatch):
    from cleanripstudio import online

    make(tmp_path / "d")
    header = dump.scan(tmp_path / "d")[0].header
    asked = []

    def get(url, *_):
        asked.append(url)
        return paper("lime", "white", "blue")
    monkeypatch.setattr(online, "_get", get)
    art = GameArt(COVER, DISC)
    art.show_game(header, True)
    settle(app)
    assert (art.cover.state, art.disc.state, asked) == ("offer", "offer", [])
    art.cover.clicked.emit()
    end = time.time() + 10
    while art.cover.state != "ready":
        assert time.time() < end
        app.processEvents()
    assert art.disc.state == "offer" and len(asked) == 1 and "coverfullHQ" in asked[0]
    other = GameArt(COVER, DISC)
    other.show_game(header, False)  # offline: what was saved, and the other needs a yes
    assert (other.cover.state, other.disc.state) == ("ready", "off")
    settings = gui.SettingsDialog(gui.Window(app), dict(config.DEFAULTS))
    assert "1 picture " in settings.pictures_note.text()
    settings.pictures_button.click()
    assert online.saved_art() == [] and not settings.pictures_button.isEnabled()


# Columns


def test_columns_fill_the_list_and_keep_a_smallest_width(app, windows):
    from PySide6.QtCore import Qt
    main = windows[-2]
    columns, header = main.columns, main.table.horizontalHeader()

    def check():
        assert sum(columns.widths()) == main.table.viewport().width()
        small = [columns.smallest(n) for n in range(header.count())]
        assert all(w >= s for w, s in zip(columns.widths(), small)), (columns.widths(), small)
        area = main.table.viewport().geometry()
        for column, line in enumerate(columns.dividers):
            assert line.x() == area.x() + sum(columns.widths()[:column + 1]) - 1
            assert line.geometry().bottom() == area.bottom()
    assert header.defaultAlignment() == Qt.AlignmentFlag.AlignCenter
    check()
    for column in range(header.count()):
        for width in (5, 3000, 90):
            header.resizeSection(column, width)
            check()
    before = columns.widths()
    main.setMinimumSize(0, 0)
    main.setMaximumSize(5000, 5000)
    main.resize(1700, 1000)
    settle(app)
    check()
    assert columns.widths()[1:] == before[1:] and columns.widths()[0] > before[0]
    main.resize(600, 400)
    settle(app)
    check()


def test_the_main_window_can_grow(app, windows):
    main = windows[0]
    small = main.size()
    main.resize(1700, 1000)
    settle(app)
    assert clipped(main) == []
    main.resize(100, 100)
    settle(app)
    assert main.size() == small and clipped(main) == []
