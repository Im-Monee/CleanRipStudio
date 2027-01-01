"""The covers of the library, the details from GameTDB, and duplicates."""

import io
import os
import threading
import urllib.error
import zipfile
from pathlib import Path

import pytest

from cleanripstudio import cli, details, dump, duplicates, library, online, records
from test_core import answer, disc_image, isolated, make, sizes  # noqa: F401
from test_gui import clipped, paper
from test_new import wait, window  # noqa: F401
from test_tools import compressed, settle  # noqa: F401

DATABASE = """<?xml version="1.0"?><datafile>
<game name="Fan game"><id>SB4P01</id><type>CUSTOM</type><developer>Someone</developer></game>
<game name="Known"><id>SB4P01</id><type/><developer>Nintendo EAD</developer>
<publisher>Nintendo</publisher><date year="2010" month="6" day="11"/>
<genre>action,platformer</genre><rating type="PEGI" value="3"/><wi-fi players="0"/>
<input players="2"/><locale lang="FR"><title>Non</title></locale>
<locale lang="EN"><title>Super Mario Galaxy 2</title><synopsis>A story.

More of it.</synopsis></locale></game>
<game name="Bare"><id>GM8P01</id><type>GameCube</type><date year="2003" month="" day=""/>
<input players="1"/><wi-fi players="4"/></game></datafile>"""


def packed(text=DATABASE):
    data = io.BytesIO()
    with zipfile.ZipFile(data, "w") as archive:
        archive.writestr("wiitdb.xml", text)
    return data.getvalue()


@pytest.fixture
def gametdb(monkeypatch):
    # Drawn here: Qt takes the thread that uses it first for the one of the windows, and the
    # menu looks for a new version in another thread.
    asked, picture = [], paper("lime", "white", "blue")

    def get(url, *_):
        if url == online.RELEASE_API:
            return b"{}"
        asked.append(url)
        if "wiitdb" in url:
            return packed()
        return picture
    monkeypatch.setattr(online, "_get", get)
    return asked


# Details


def test_details(gametdb):
    assert details.find("SB4P01") is None and not details.saved()
    details.download()
    found = details.find("SB4P01")
    assert found.title == "Super Mario Galaxy 2" and found.story == "A story.\n\nMore of it."
    assert found.lines == [
        ("Released", "June 11, 2010"), ("Developer", "Nintendo EAD"), ("Publisher", "Nintendo"),
        ("Genre", "Action, platformer"), ("Players", "1 to 2"), ("Rating", "PEGI 3")]
    assert details.find("GM8P01").lines == [
        ("Released", "2003"), ("Players", "1, up to 4 online")]
    assert details.find("XXXX99") is None
    assert not any("SB4P01" in url for url in gametdb)  # nobody learns which games there are


def test_a_broken_download_keeps_the_old_details(gametdb, monkeypatch):
    details.download()
    for bad in (b"<html>", packed("<html/>"), packed("broken")):
        monkeypatch.setattr(online, "_get", lambda *a, bad=bad: bad)
        with pytest.raises(dump.DumpError, match="could not be downloaded"):
            details.download()
    assert details.find("SB4P01") and not details.old()
    os.utime(details._file(), (1, 1))
    assert details.old()


def test_details_command(tmp_path, sizes, gametdb, capsys, monkeypatch):
    disc_image(tmp_path / "Known.iso")
    command = ["details", str(tmp_path / "Known.iso")]
    assert cli.main([*command, "--offline"]) == 1
    assert cli.main([*command, "-y"]) == 0
    text = capsys.readouterr().out
    assert "Developer: Nintendo EAD" in text and "gametdb.com/Wii/SB4P01" in text
    left = answer(monkeypatch, "7", str(tmp_path), "4", "1", "0", "0")
    assert cli.main([]) == 0 and next(left, None) is None
    assert "A story." in capsys.readouterr().out


# Duplicates


def remember(game, sha1, status="match"):
    records.remember(game.stamp, game.header.game_id,
                     records.Record({"crc32": "0", "sha1": sha1}, status))


def test_duplicates(tmp_path, sizes):
    data = compressed(tmp_path, sizes)  # one game as ISO, RVZ and WBFS
    disc_image(tmp_path / "Cube.iso", "gc")
    newer = bytearray(data)
    newer[7] = 1
    (tmp_path / "Known (Rev 1).iso").write_bytes(newer)  # another version is another game
    [group] = duplicates.find(library.scan(tmp_path))
    assert [g.kind for g in group.games] == ["ISO", "WBFS", "RVZ"]  # the largest first
    assert group.can_free == group.games[0].size + group.games[1].size
    assert group.data == duplicates.UNKNOWN
    for game in group.games:
        remember(game, "a")
    [group] = duplicates.find(library.scan(tmp_path))
    assert group.data == duplicates.SAME
    remember(group.games[2], "b")
    [group] = duplicates.find(library.scan(tmp_path))
    assert group.data == duplicates.DIFFERENT


def test_one_good_copy_always_stays(tmp_path, sizes):
    compressed(tmp_path, sizes)
    groups = duplicates.find(library.scan(tmp_path))
    iso, wbfs, rvz = groups[0].games
    everything = sorted(p for p in tmp_path.rglob("*") if p.is_file())

    def refused(chosen, text):
        with pytest.raises(dump.DumpError, match=text):
            duplicates.remove(groups, chosen, Path.unlink)
        assert sorted(p for p in tmp_path.rglob("*") if p.is_file()) == everything
    refused([iso, wbfs, rvz], "at least one")
    rvz.record = records.Record({}, "damaged")
    refused([iso, wbfs], "damaged")
    rvz.record = None
    rvz.stamp = (1, 1)
    refused([iso, wbfs], "changed")
    # A split game is removed with all its files. A file that changed stays.
    assert duplicates.remove(groups, [wbfs, rvz], Path.unlink) == ["Other.rvz: it was changed"]
    assert not list(tmp_path.rglob("*.wbf*")) or [p.name for p in tmp_path.rglob("*.wbf*")] == [
        "broken.wbfs"]
    assert iso.path.exists() and rvz.path.exists()


def test_duplicates_in_the_menu(tmp_path, sizes, monkeypatch, capsys):
    compressed(tmp_path, sizes)
    assert cli.main(["library", str(tmp_path), "--duplicates"]) == 0
    assert "1 game with more than one copy" in capsys.readouterr().out
    answer(monkeypatch, "7", str(tmp_path), "5", "y", "1", "n", "0", "0")
    assert cli.main([]) == 0 and (tmp_path / "Known.iso").exists()
    answer(monkeypatch, "7", "y", "5", "y", "1", "y", "0", "0")
    assert cli.main([]) == 0 and not (tmp_path / "Known.iso").exists()
    assert "not proven" in capsys.readouterr().out and (tmp_path / "Other.rvz").exists()


# The windows


@pytest.fixture(autouse=True)
def font(request):
    """The real font, so that the sizes are the real ones."""
    if "window" in request.fixturenames:
        window = request.getfixturevalue("window")
        window.app.setStyle("Fusion")
        window.gui.use_inter(window.app)


def open_library(window, folder, online_too, view):
    from cleanripstudio.library_dialog import LibraryDialog
    dialog = LibraryDialog(window, str(folder), online_too, view)
    dialog.app = window.app
    dialog.show()
    settle(window, lambda: dialog.games)
    return dialog


def test_wall_of_covers(tmp_path, window, sizes, gametdb):
    disc_image(tmp_path / "Known.iso")
    disc_image(tmp_path / "Cube.iso", "gc")
    dialog = open_library(window, tmp_path, True, "list")
    assert not dialog.wall.isVisible() and dialog.table.isVisible()
    assert dialog.list_button.isChecked() and not dialog.wall_button.isChecked()
    dialog.wall_button.click()
    assert dialog.wall_button.isChecked() and not dialog.list_button.isChecked()
    assert dialog.wall.isVisible() and not dialog.table.isVisible() and dialog.view == "covers"
    settle(window, lambda: dialog.wall.states == {"SB4P01": "offer", "GM8P01": "offer"})
    assert gametdb == [] and dialog.covers_button.isVisible()  # only when asked
    dialog.search.setText("cube")
    assert [dialog.wall.isRowHidden(row) for row in (0, 1)] == [False, True]
    dialog.covers_button.click()
    settle(window, lambda: dialog.wall.pictures.get("GM8P01"))
    assert dialog.wall.states["SB4P01"] == "offer" and not dialog.covers_button.isVisible()
    assert dialog.art.cover.state == "ready"  # beside the wall too
    dialog.search.clear()
    dialog.wall.setCurrentRow(1)
    assert dialog.current().title == "Known"
    dialog.wall.grab()  # draws a cover, a missing one and long titles
    assert clipped(dialog) == []
    dialog.list_button.click()
    assert dialog.table.isVisible() and not dialog.wall.isVisible() and dialog.view == "list"
    dialog.close()


def test_covers_arrive_one_by_one(tmp_path, window, sizes, gametdb, monkeypatch):
    """Every arrow turns into an animation at once, and only some covers download together."""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest

    from cleanripstudio import art, wall
    monkeypatch.setattr(library, "_header", lambda path, kind: dump.DiscHeader(
        path.stem, "wii", path.stem))
    ids = [f"AB{n}P01" for n in range(6)]
    for name in ids:
        disc_image(tmp_path / f"{name}.iso")
    gate, lock, running, most = threading.Semaphore(0), threading.Lock(), [0], [0]
    picture = paper("lime", "white", "blue")

    def get(url, *_):
        with lock:
            running[0] += 1
            most[0] = max(most[0], running[0])
        gate.acquire()
        with lock:
            running[0] -= 1
        if "AB1P01" in url:
            raise OSError("offline")
        if "AB2P01" in url:
            raise urllib.error.HTTPError(url, 404, "", {}, None)
        return picture
    monkeypatch.setattr(online, "_get", get)
    dialog = open_library(window, tmp_path, True, "covers")
    shown = dialog.wall
    settle(window, lambda: list(shown.states.values()) == ["offer"] * 6)
    shown.parallel = 1
    place = wall.cover_place(shown.visualRect(shown.model().index(0, 0)).toRectF())
    arrow = art.arrow_place(place)[0].toPoint()
    QTest.mouseClick(shown.viewport(), Qt.MouseButton.LeftButton, pos=arrow)
    assert shown.states["AB0P01"] == dialog.art.cover.state == "loading"
    dialog.covers_button.click()
    assert list(shown.states.values()) == ["loading"] * 6
    assert dialog.stop_button.isVisible() and not dialog.covers_button.isVisible()
    gate.release()
    settle(window, lambda: "AB0P01" in shown.pictures)
    assert list(shown.states.values())[1:] == ["loading"] * 5 and most == [1]
    assert dialog.art.cover.state == "ready" and "1 of 6" in dialog.progress.format()
    dialog.stop_button.click()
    assert list(shown.states.values())[2:] == ["offer"] * 4
    shown.parallel = 0
    gate.release(3)  # this one tries every kind of cover
    settle(window, lambda: not shown.downloading)
    assert shown.states["AB1P01"] == "offer" and "1 cover could not" in dialog.progress.format()
    dialog.covers_button.click()
    settle(window, lambda: running == [5])
    gate.release(50)
    settle(window, lambda: not shown.downloading)
    assert most == [5] and sorted(shown.pictures) == [ids[0], *ids[3:]]
    assert shown.states["AB2P01"] == "missing"
    dialog.close()


def test_main_window_checks_a_compressed_game(tmp_path, window, sizes, monkeypatch):
    from cleanripstudio import export
    compressed(tmp_path, sizes)
    [game] = [g for g in library.scan(tmp_path) if g.kind == "RVZ"]
    monkeypatch.setattr(export, "tool_ready", lambda: True)
    monkeypatch.setattr(export, "hash_image", lambda *a: {"crc32": "0", "sha1": "0"})
    monkeypatch.setattr(library, "check_redump",
                        lambda *a: online.RedumpResult("match", "Other", "list"))
    window.show_new(game.as_dump())
    assert window.merge_button.text() == "Check with Redump"
    window.merge_button.click()
    wait(window)
    assert window.last_games()[0].words == ("In Redump", "ok")
    assert library.open_game(game.path).status[0] == "Redump match"


# Settings


def test_settings_are_saved_at_once(tmp_path, window):
    from cleanripstudio import config
    dialog = window.gui.SettingsDialog(window, window.settings)
    dialog.show()
    dialog.modes["dark"].click()
    dialog.looks["cherry"].click()
    dialog.online.setChecked(True)
    dialog.parallel.setCurrentIndex(dialog.parallel.findData(0))
    saved = config.load()
    assert saved["color"] == "cherry"
    assert (saved["theme"], saved["online"], saved["parallel_covers"]) == ("dark", True, 0)
    assert clipped(dialog) == []
    dialog.keep.setChecked(True)
    assert config.load()["keep_results"] and clipped(dialog) == []
    dialog.close()


def test_results_are_kept_only_if_wanted(tmp_path, sizes, monkeypatch, capsys):
    from cleanripstudio import config
    for name in ("A", "B"):
        disc_image(tmp_path / f"{name}.iso")
    os.utime(tmp_path / "B.iso", (1, 1))

    def results(restart=True):
        if restart:
            monkeypatch.setattr(records, "_session", {})
            records.start()
        return [game.status[0] for game in library.scan(tmp_path)]
    first, second = library.scan(tmp_path)
    remember(first, "a")
    remember(second, "b", "damaged")
    assert results(restart=False) == ["Redump match", "Damaged"]
    assert results() == ["Not checked", "Damaged"]
    assert library.scan(tmp_path)[0].record.hashes["sha1"] == "a"  # for Verify Files
    remember(first, "a")
    left = answer(monkeypatch, "13", "0")  # keep them from now on
    assert cli.main([]) == 0 and next(left, None) is None and config.load()["keep_results"]
    assert results() == ["Redump match", "Damaged"]
    records.keep_results(False)
    config.save({**config.load(), "keep_results": False})
    assert results(restart=False) == ["Redump match", "Damaged"]
    assert results() == ["Not checked", "Damaged"]


def test_sizes_are_in_the_unit_that_fits():
    assert [dump.file_size(n) for n in (1, 1000, 2698, 5 * 1024**2, 3 * 1024**3, 1024**4)] == [
        "1 byte", "1000 bytes", "2.6 KB", "5.0 MB", "3.0 GB", "1.0 TB"]


def test_window_details(tmp_path, window, sizes, gametdb, monkeypatch):
    from cleanripstudio import facts
    from cleanripstudio.facts import database
    window.gui.use_inter(window.app)
    window.use_theme()
    pages = []
    monkeypatch.setattr(facts.QDesktopServices, "openUrl", lambda url: pages.append(url.toString()))
    box = window.gui.QMessageBox
    monkeypatch.setattr(box, "question", lambda *a: answer_box)
    disc_image(tmp_path / "Known.iso")
    window.settings["online"] = False
    dialog = open_library(window, tmp_path, False, "list")
    settle(window, lambda: not database.reading)

    def texts(shown):
        return [label.text() for row in shown.rows for label in row if label.isVisibleTo(shown)]
    shown = dialog.facts
    assert "Known.iso" in texts(shown) and "2.5 MB" in shown.story.text()
    answer_box = box.StandardButton.No
    shown.get_button.click()
    assert not database.busy and not details.saved()
    answer_box = box.StandardButton.Yes
    with monkeypatch.context() as broken:
        broken.setattr(online, "_get", lambda *a: b"<html>")
        shown.get_button.click()
        settle(window, lambda: not database.busy)
    assert "could not be downloaded" in shown.story.text() and shown.get_button.isVisible()
    shown.download()
    assert database.busy and shown.story.text() == "Downloading the details…"
    settle(window, lambda: shown.story.text().startswith("A story."))
    assert "Nintendo EAD" in texts(shown) and not shown.get_button.isVisible()
    for _ in range(5):
        window.app.processEvents()
    assert clipped(dialog) == []
    shown.show_game("SB4P01", [("File", "Known.iso")],  # the longest texts
                    {"crc32": "d" * 8, "md5": "d" * 32, "sha1": "d" * 40}, True)
    for _ in range(5):
        window.app.processEvents()
    assert dialog.panel.widget().width() <= dialog.panel.viewport().width()
    dialog.page_button.click()
    window.show_new(library.open_game(tmp_path / "Known.iso").as_dump())
    settle(window, lambda: "Nintendo EAD" in texts(window.game.facts))
    window.page_button.click()
    assert pages == ["https://www.gametdb.com/Wii/SB4P01"] * 2
    os.utime(details._file(), (1, 1))
    shown.refresh()
    assert shown.get_button.text() == "Update Details" and shown.get_button.isVisible()
    dialog.close()


def test_window_duplicates(tmp_path, window, sizes, monkeypatch):
    from PySide6.QtCore import Qt
    from cleanripstudio import duplicates_dialog
    compressed(tmp_path, sizes)
    monkeypatch.setattr(duplicates_dialog, "to_trash", Path.unlink)
    dialog = duplicates_dialog.DuplicatesDialog(window, library.scan(tmp_path))
    dialog.show()
    assert not dialog.remove_button.isEnabled() and "not certain" in dialog.note.text()
    dialog.files[0][0].setCheckState(0, Qt.CheckState.Checked)
    assert [g.path.name for g in dialog.chosen()] == ["Known.iso"]
    assert dialog.remove_button.text().startswith("Remove 1 File")
    window.app.processEvents()
    assert clipped(dialog) == []
    dialog.move_files(dialog.chosen())
    assert not (tmp_path / "Known.iso").exists() and dialog.removed and len(dialog.files) == 2
    dialog.move_files([dialog.files[0][1]])
    assert "no duplicates" in dialog.title.text() and not dialog.tree.isVisible()
    dialog.close()
