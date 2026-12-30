import pytest

pytest.importorskip("PySide6")

from cleanripstudio import batch, config, dump, gui, merge
from test_core import disc_image, isolated, make, sizes  # noqa: F401  (fixtures)


@pytest.fixture
def app(monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(gui.Window, "show_art", lambda *a: None)
    return gui.QApplication.instance() or gui.QApplication([])


def test_logo_only_until_a_dump_is_shown(app, tmp_path):
    gui.use_icon(app)
    window = gui.Window(app)
    window.show()
    app.processEvents()
    assert not app.windowIcon().pixmap(32, 32).isNull()
    assert window.logo.isVisible() and not window.art.isVisible()
    assert window.logo.accessibleName() == "CleanRip Studio"
    assert window.logo.geometry().right() <= window.logo.parent().width()
    make(tmp_path / "d")
    window.set_dumps(dump.scan(tmp_path / "d"))
    assert not window.logo.isVisible() and window.art.isVisible()
    window.close()


def test_missing_images_do_not_stop_the_program(app, tmp_path, monkeypatch):
    monkeypatch.setattr(gui, "IMAGES", tmp_path / "none")
    gui.use_icon(app)
    window = gui.Window(app)
    window.show()
    app.processEvents()
    assert not window.logo.isVisible()
    assert window.title.text() == "Open a Dump to Begin"
    window.close()


# Texts and sizes

LONG = "A Game with a Remarkably Long Name - The Return of the Even Longer Subtitle"


def clipped(window):
    """The texts in a window that do not fit in their place."""
    bad = []
    for widget in window.findChildren(gui.QWidget):
        if widget.window() is not window or not widget.isVisible() or not isinstance(
                widget, (gui.QLabel, gui.QPushButton, gui.QCheckBox, gui.QComboBox)):
            continue
        needed = (widget.heightForWidth(widget.width()) if widget.hasHeightForWidth()
                  else widget.minimumSizeHint().height())
        text = widget.currentText() if isinstance(widget, gui.QComboBox) else widget.text()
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
    main.set_dumps(dump.scan(folder / "d") * 2)
    checked = merge.run(dump.from_iso(folder / f"{LONG}.iso"), folder, online=False)
    settings = {**config.DEFAULTS, "library": str(folder), "import_format": "wbfs"}
    jobs = [batch.Job(d, folder, outcome=dump.DumpError(f"Cannot write to {folder}: no."))
            for d in main.dumps]
    found = [main, gui.SummaryDialog(main, jobs), gui.SettingsDialog(main, settings),
             gui.ImportDialog(main, settings, str(folder)),
             gui.ExportDialog(main, checked, False),
             gui.RegionDialog(main, "", False, checked),
             gui.LibraryDialog(main, str(folder), False),
             gui.DiagnoseDialog(main, main.dumps[0], False)]
    found[-1].show_text("2 Damaged Places, 2 KB in Total", f"{LONG}.part0.iso, at 1,000.0 MB: 32 KB damaged\n" * 11)
    found[4].show_message(f"Cannot write to {folder}: access denied.")
    for window in found:
        window.show()
    settle(app)
    yield found
    for window in found[::-1]:
        window.close()


def test_every_text_fits_and_no_window_can_be_resized(app, windows):
    for window in windows:
        assert fixed(window), window.windowTitle()
        assert clipped(window) == [], window.windowTitle()


def test_every_window_and_menu_entry_has_a_description(windows):
    for window in windows[1:]:
        assert window.description.text().endswith(".")
    for menu in windows[0].menuBar().actions():
        for entry in menu.menu().actions():
            assert entry.isSeparator() or entry.toolTip() != entry.text().replace("&", "")


def test_long_paths_are_shortened_but_kept(app):
    field = gui.ImportDialog(None, dict(config.DEFAULTS), "/x" * 200).source
    field.resize(200, 30)
    assert field.text() == "/x" * 200 == field.toolTip()
    assert "…" in field.displayText() and len(field.displayText()) < 200


# Covers


def test_only_the_front_of_a_whole_cover_is_shown(app):
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QColor, QImage, QPainter

    paper = QImage(1024, 680, QImage.Format.Format_RGB32)
    paper.fill(QColor("red"))  # the back and the spine
    painter = QPainter(paper)
    painter.fillRect(538, 0, 486, 680, QColor("blue"))
    painter.end()
    buffer = QBuffer()
    buffer.open(QBuffer.OpenModeFlag.WriteOnly)
    paper.save(buffer, "PNG")
    view = gui.ArtView(*gui.COVER)
    view.show_data(bytes(buffer.data()))
    shown = view.pixmap.toImage()
    assert view.state == "ready"
    assert view.pixmap.deviceIndependentSize().toTuple() == gui.COVER
    for x in (2, shown.width() - 3):
        assert shown.pixelColor(x, shown.height() // 2) == QColor("blue")
    view.show_data(b"")
    assert view.state == "missing"
