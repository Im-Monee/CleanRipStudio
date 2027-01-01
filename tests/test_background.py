"""Jobs that go on when their window is closed, pictures that do not flicker, and the packs."""

import io
import threading
import zipfile

import pytest

from cleanripstudio import cli, config, dump, library, online, packs, records
from cleanripstudio.art import downloads
from cleanripstudio.dump import DumpError
from cleanripstudio.merge import Cancelled
from test_collection import gametdb, open_library  # noqa: F401
from test_core import answer, disc_image, isolated, make, sizes  # noqa: F401
from test_gui import clipped, paper
from test_new import window  # noqa: F401
from test_tools import settle

PNG = b"\x89PNG"


# The arrows


@pytest.fixture
def two_games(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    """Two games in the main window, and downloads that wait for the gate."""
    gate, picture = threading.Semaphore(0), paper("lime", "white", "blue")

    def get(url, *_):
        gate.acquire()
        return picture
    monkeypatch.setattr(online, "_get", get)
    disc_image(tmp_path / "Known.iso")
    disc_image(tmp_path / "Cube.iso", "gc")
    window.settings["online"] = True
    first, second = (dump.from_iso(tmp_path / name) for name in ("Known.iso", "Cube.iso"))
    window.show_new(first)
    yield gate, lambda: window.show_game(first), lambda: window.show_game(second)
    gate.release(50)


def test_a_download_goes_on_when_another_game_is_shown(window, two_games):  # noqa: F811
    gate, first, second = two_games
    art = window.game.art
    art.cover.clicked.emit()
    art.disc.clicked.emit()
    second()
    assert (art.cover.state, art.disc.state) == ("offer", "offer")
    first()
    assert (art.cover.state, art.disc.state) == ("loading", "loading")
    second()
    gate.release(2)
    settle(window, lambda: not downloads.active)
    assert (art.cover.state, art.disc.state) == ("offer", "offer")
    first()
    assert (art.cover.state, art.disc.state) == ("ready", "ready")


def test_pictures_stay_when_the_details_are_closed(tmp_path, window, sizes, gametdb,  # noqa: F811
                                                   monkeypatch):
    from cleanripstudio import art, details_dialog
    disc_image(tmp_path / "Known.iso")
    dialog = open_library(window, tmp_path, True, "list")
    dialog.art.cover.clicked.emit()
    dialog.art.disc.clicked.emit()
    settle(window, lambda: (dialog.art.cover.state, dialog.art.disc.state) == ("ready", "ready")
           and not dialog.wall.downloading)
    changes = []
    monkeypatch.setattr(art.ArtView, "_set", lambda view, state: changes.append(state))
    monkeypatch.setattr(details_dialog.DetailsDialog, "exec", lambda _: None)
    changes.clear()
    dialog.open_details()
    window.refresh_pictures()
    assert "loading" not in changes and dialog.art.cover.state == "ready"
    monkeypatch.undo()


# In the background


class Slow:
    """Stands in for a job that ends when the test wants."""

    def __init__(self):
        self.go = threading.Event()

    def __call__(self, game, progress, cancel, _online):
        progress("verify", 0.5)
        while not self.go.wait(0.01):
            if cancel.is_set():
                raise Cancelled
        game.record = records.Record({"sha1": "0"}, "match", "Known")


@pytest.fixture
def busy_library(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    """The library is checking a game. exec() shows a window without waiting."""
    from cleanripstudio.job_dialog import JobDialog
    monkeypatch.setattr(JobDialog, "exec", lambda dialog: dialog.show())
    window.gui.use_inter(window.app)
    window.use_theme()
    window.setMinimumSize(1180, 780)  # the screen of the tests is smaller
    slow = Slow()
    monkeypatch.setattr(library, "check", slow)
    disc_image(tmp_path / "Known.iso")
    window.settings["library"] = str(tmp_path)
    window.open_library()
    [dialog] = window.findChildren(window.gui.LibraryDialog)
    settle(window, lambda: dialog.games)
    dialog.set_checked(0, True)
    dialog.toggle()
    settle(window, lambda: "50%" in dialog.progress.format())
    yield dialog, slow
    slow.go.set()
    settle(window, lambda: dialog.cancel is None)


def test_a_check_goes_on_in_the_background(window, busy_library):  # noqa: F811
    dialog, slow = busy_library
    assert dialog.close_button.text() == "Continue in Background"
    dialog.close()
    window.app.processEvents()
    assert not dialog.isVisible() and not dialog.cancel.is_set()
    [button] = window.background.buttons
    assert window.background.isVisible() and "50%" in button.accessibleName()
    assert not button.grab().isNull() and clipped(window) == []
    button.click()  # the same window comes back
    assert dialog.isVisible() and not window.background.isVisible()
    dialog.close()
    slow.go.set()
    settle(window, lambda: dialog.cancel is None)
    assert "Done" in window.background.buttons[0].accessibleName()
    assert [(game.dump.title, *game.words) for game in window.last_games()] == [
        ("Known", "In Redump", "ok")]
    window.background.buttons[0].click()
    dialog.close()
    assert not window.background.buttons


def test_closing_the_program_asks_first(window, busy_library, monkeypatch):  # noqa: F811
    dialog, _slow = busy_library
    dialog.close()
    monkeypatch.setattr(window, "may_stop", lambda working: working != [dialog])
    window.close()
    assert window.isVisible() and not dialog.cancel.is_set()
    monkeypatch.setattr(window, "may_stop", lambda working: working == [dialog])
    window.close()
    assert window.isVisible() and dialog.cancel.is_set()
    settle(window, lambda: not window.isVisible())
    assert dialog.cancel is None


# The packs


def picture(number):
    return PNG + bytes([number]) * (1000 + number)


@pytest.fixture
def site(monkeypatch):
    """Three packs. Returns the ranges that were asked for."""
    content = {
        "GameTDB-wii_cover-EN-2026-12-30.zip": {
            "wii/cover/EN/SB4P01.png": picture(1), "wii/cover/EN/GM8P01.png": picture(2),
            "wii/cover/EN/../../x.png": picture(9), "wii/cover/EN/WXYZ.png": picture(9)},
        "GameTDB-wii_cover-IT-2026-12-30.zip": {
            "wii/cover/IT/SB4P01.png": picture(3), "wii/cover/IT/RABI01.png": picture(4)},
        "GameTDB-wii_disc-EN-2026-12-30.zip": {"wii/disc/EN/SB4P01.png": picture(5)}}
    files, asked = {}, []
    for number, (name, entries) in enumerate(content.items()):
        data = io.BytesIO()
        with zipfile.ZipFile(data, "w", zipfile.ZIP_DEFLATED if number else 0) as archive:
            for path, body in entries.items():
                archive.writestr(path, body)
        files[packs.PACK.format(name=name)] = data.getvalue()

    def read_range(url, start, end):
        asked.append((url, start))
        for at in range(start, end, 500):
            yield files[url][at:min(end, at + 500)]
    monkeypatch.setattr(online, "read_range", read_range)
    monkeypatch.setattr(online, "get_tail", lambda url, size: (files[url][-size:],
                                                               len(files[url])))
    monkeypatch.setattr(online, "_get", lambda url, *_: " ".join(files).encode())
    return files, asked


def test_packs_bring_what_is_missing(site):
    files, asked = site
    plan = packs.look("wii")
    assert [(p.game_id, p.kind, p.language) for p in plan.pictures] == [
        ("SB4P01", "cover", "EN"), ("RABI01", "cover", "IT"), ("SB4P01", "disc", "EN")]
    assert "2 covers and 1 disc for Wii" in plan.describe()
    assert packs.download(plan) == 3 and len(asked) == 3
    wii = dump.DiscHeader("SB4P01", "", "wii")
    assert online.find_art(wii, online.COVER_KINDS, False) == picture(1)
    assert online.find_art(wii, online.DISC_KINDS, False) == picture(5)
    assert online.saved_kind(wii, online.COVER_KINDS) == "front"
    assert packs.look("wii").pictures == []
    assert [p.game_id for p in packs.look("gc").pictures] == ["GM8P01"]


def test_packs_stop_go_on_and_refuse_bad_data(site, monkeypatch):
    files, _asked = site
    plan, cancel = packs.look("wii"), threading.Event()
    with pytest.raises(Cancelled):
        packs.download(plan, lambda stage, value: value > 0 and cancel.set(), cancel)
    left = packs.look("wii")
    assert 0 < len(left.pictures) < 3
    address = packs.PACK.format(name=left.pictures[-1].pack)
    bad = bytearray(files[address])
    bad[left.pictures[-1].start + 60] ^= 1
    files[address] = bytes(bad)
    saved = packs.download(left)
    assert saved == len(left.pictures) - 1 and "1 picture did not" in packs.result(saved, left)
    # The list of a pack is kept, and what the site refuses is not tried again and again.
    monkeypatch.setattr(online, "get_tail", None)
    assert len(packs.look("wii").pictures) == 1


def test_packs_that_the_site_refuses(site, monkeypatch):
    plan, tried = packs.look("wii"), []

    def refuse(*_):
        tried.append(1)
        raise online.Refused
        yield
    monkeypatch.setattr(online, "read_range", refuse)
    with pytest.raises(DumpError, match="0 pictures that arrived stay here"):
        packs.download(plan)
    assert tried == [1]
    monkeypatch.setattr(online, "_get", lambda *_: b"nothing")
    with pytest.raises(DumpError, match="could not be read"):
        packs.look("wii")


def test_packs_in_the_menu_and_the_window(site, window, capsys):  # noqa: F811
    from cleanripstudio.packs_dialog import PacksDialog
    config.save(config.DEFAULTS)
    assert cli.main(["pictures", "gc", "-y"]) == 0
    assert "1 picture saved." in capsys.readouterr().out
    assert cli.main(["pictures", "gc", "--offline"]) == 1
    dialog = PacksDialog(window, "wii")
    dialog.app = window.app
    dialog.show()
    settle(window, lambda: dialog.cancel is None)
    assert "2 covers and 1 disc" in dialog.text.text() and clipped(dialog) == []
    dialog.toggle()
    settle(window, lambda: dialog.cancel is None)
    assert "3 pictures saved." == dialog.text.text() and not dialog.start_button.isEnabled()
    dialog.close()


def test_the_whole_cover_can_replace_a_front(tmp_path, window, sizes, monkeypatch):  # noqa: F811
    front, whole = paper("lime", "white", "blue"), paper("lime", "white", "red")
    online._write(online.art_path("SB4P01", "front"), front)
    monkeypatch.setattr(online, "_get", lambda *_: whole)
    disc_image(tmp_path / "Known.iso")
    window.settings["online"] = True
    window.show_new(dump.from_iso(tmp_path / "Known.iso"))
    assert window.game.art.cover.state == "ready" and window.game.art.cover.better
    window.game.art.cover.clicked.emit()
    assert window.game.art.cover.state == "loading"
    settle(window, lambda: window.game.art.cover.state == "ready")
    assert not window.game.art.cover.better and window.game.art.kinds["cover"] == "coverfullHQ"
