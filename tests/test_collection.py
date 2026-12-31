"""The covers of the library, the details from GameTDB, and duplicates."""

import io
import os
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
    settle(window, lambda: len(dialog.wall.pictures) == 2)
    assert gametdb == [] and dialog.covers_button.isVisible()  # only when asked
    dialog.search.setText("cube")
    assert [dialog.wall.isRowHidden(row) for row in (0, 1)] == [False, True]
    dialog.covers_button.click()
    wait(dialog)
    settle(window, lambda: dialog.wall.pictures["GM8P01"])
    assert not dialog.wall.pictures["SB4P01"] and not dialog.covers_button.isVisible()
    dialog.search.clear()
    dialog.wall.setCurrentRow(1)
    assert dialog.current().title == "Known"
    dialog.wall.grab()  # draws a cover, a missing one and long titles
    assert clipped(dialog) == []
    dialog.list_button.click()
    assert dialog.table.isVisible() and not dialog.wall.isVisible() and dialog.view == "list"
    dialog.close()


def test_window_details(tmp_path, window, sizes, gametdb):
    from cleanripstudio.details_dialog import DetailsDialog
    disc_image(tmp_path / "Known.iso")
    dialog = DetailsDialog(window, library.open_game(tmp_path / "Known.iso"), True)
    dialog.app = window.app
    dialog.show()
    assert "Get Details" in dialog.story.text() and dialog.start_button.isVisible()
    dialog.toggle()
    wait(dialog)
    window.app.processEvents()
    assert dialog.story.text().startswith("A story.") and not dialog.start_button.isVisible()
    texts = [label.text() for label in dialog.findChildren(type(dialog.story))]
    assert "Nintendo EAD" in texts and clipped(dialog) == []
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
