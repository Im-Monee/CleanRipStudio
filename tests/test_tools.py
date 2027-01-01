"""Finding the damage, importing an SD card, and the library."""

import os
import shutil
import struct
from hashlib import sha1
from threading import Event

import pytest

from cleanripstudio import batch, card, cli, config, diagnose, dump, export, library, merge
from test_core import answer, dat, disc_image, files, isolated, make, sizes  # noqa: F401
from test_new import queue, tool, wait, window  # noqa: F401

SECTOR, DATA = 0x8000, 0x80000


def decrypted(groups=2):
    """An image with one partition whose hashes are all correct."""
    image, h3 = bytearray(DATA + groups * diagnose.GROUP), b""
    image[0x18:0x1C] = b"\x5d\x1c\x9e\xa3"
    image[0x40000:0x40008] = struct.pack(">II", 1, 0x40020 // 4)
    image[0x40020:0x40028] = struct.pack(">II", 0x50000 // 4, 0)
    start = 0x50000
    image[start + 0x2A4:start + 0x2C0] = struct.pack(
        ">7I", 0x208, 0x2C0 // 4, 0, 0, 0x8000 // 4, (DATA - start) // 4,
        groups * diagnose.GROUP // 4)
    for g in range(groups):
        base = DATA + g * diagnose.GROUP
        h0s = []
        for n in range(64):
            at = base + n * SECTOR
            image[at + 0x400:at + SECTOR] = bytes([g + 1, n]) * (0x7C00 // 2)
            h0s.append(b"".join(sha1(image[o:o + 0x400]).digest()
                                for o in range(at + 0x400, at + SECTOR, 0x400)))
        h1s = [b"".join(sha1(h).digest() for h in h0s[k:k + 8]) for k in range(0, 64, 8)]
        h2 = b"".join(sha1(h).digest() for h in h1s)
        for n in range(64):
            at = base + n * SECTOR
            image[at:at + 620] = h0s[n]
            image[at + 0x280:at + 0x320] = h1s[n // 8]
            image[at + 0x340:at + 0x3E0] = h2
        h3 += sha1(h2).digest()
    table = h3.ljust(diagnose.H3_SIZE, b"\0")
    image[start + 0x8000:start + 0x8000 + len(table)] = table
    image[start + 0x2C0 + 0x1F4:start + 0x2C0 + 0x208] = sha1(table).digest()
    return image


@pytest.mark.parametrize("at, place", [
    (None, []),
    (DATA + 5 * SECTOR + 0x1234, [(DATA + 5 * SECTOR + 0x1000, 0x400)]),  # data: 1 KB
    (DATA + 5 * SECTOR + 0x10, [(DATA + 5 * SECTOR, SECTOR)]),  # its hashes: the sector
    (DATA + 5 * SECTOR + 0x350, [(DATA + 5 * SECTOR, 0x400)]),
    (0x58000 + 5, [(0x58000, diagnose.H3_SIZE)]),
    (0x100, []),  # nothing on the disc covers this
])
def test_damage_is_found_where_it_is(tmp_path, at, place):
    image = decrypted()
    if at is not None:
        image[at] ^= 1
    (tmp_path / "a.iso").write_bytes(image)
    found = diagnose.check_image(tmp_path / "a.iso", lambda *a: None, Event())
    assert [(p.start, p.bad) for p in found.places] == place


def wii_dump(folder, image):
    folder.mkdir(parents=True)
    half = len(image) // 2
    image[:6] = b"SB4P01"
    for n, data in enumerate((image[:half], image[half:])):
        (folder / f"Game.part{n}.iso").write_bytes(data)
    (folder / "Game-dumpinfo.txt").write_text(f"CRC32: 00000000\r\nSHA-1: {'0' * 40}\r\n")
    return dump.scan(folder)[0]


@pytest.fixture
def decrypt(monkeypatch):
    """Stands in for nodtool: joins the parts, which are not encrypted here."""
    def run_tool(args, stage, size, progress, cancel):
        assert args[:2] == ["convert", "--decrypt"]
        first = diagnose.Path(args[2])
        first_two = [first, first.with_name(first.name.replace("part0", "part1"))]
        diagnose.Path(args[3]).write_bytes(b"".join(p.read_bytes() for p in first_two))
        return ""
    monkeypatch.setattr(export, "run_tool", run_tool)
    monkeypatch.setattr(export, "tool_ready", lambda: True)


def test_diagnose_names_the_part_and_cleans_up(tmp_path, decrypt, monkeypatch, capsys):
    image = decrypted()
    image[DATA + 5 * SECTOR + 0x1234] ^= 1
    image[DATA + 100 * SECTOR + 0x1234] ^= 1
    found = wii_dump(tmp_path / "d", image)
    before = files(tmp_path / "d")
    result = diagnose.diagnose(found, tmp_path / "d")
    assert [p.files for p in result.places] == [["Game.part0.iso"], ["Game.part1.iso"]]
    assert result.places[1].offset == DATA + 100 * SECTOR + 0x1000 - len(image) // 2
    assert "2 Damaged Places, 2 KB" in diagnose.describe(result)[0]
    # The command line offers it after a merge that fails.
    answer(monkeypatch, "y", "y")
    assert cli.main(["merge", str(tmp_path / "d"), "--offline"]) == 1
    assert "Game.part1.iso, at" in capsys.readouterr().out
    assert files(tmp_path / "d") == before


def test_most_of_the_disc_wrong(tmp_path, decrypt):
    image = decrypted()
    image[DATA:] = bytes(len(image) - DATA)
    title, lines, advice = diagnose.describe(
        diagnose.diagnose(wii_dump(tmp_path / "d", image), tmp_path))
    assert "Most" in title and "missing" in advice


def test_what_cannot_be_diagnosed(tmp_path, sizes):
    disc_image(tmp_path / "gc.iso", "gc")
    assert "GameCube" in diagnose.why_not(dump.from_iso(tmp_path / "gc.iso"))
    make(tmp_path / "d", name="Game")
    parts = sorted((tmp_path / "d").glob("*.part*.iso"))
    parts[1].rename(tmp_path / "d/second.iso")
    assert "original names" in diagnose.why_not(
        dump.from_parts([parts[0], tmp_path / "d/second.iso"]))


# Importing


@pytest.mark.parametrize("args, kept", [
    (["--format", "iso"], ["Alpha.iso", "Beta.iso"]),
    (["--format", "rvz"], ["Alpha.iso", "Alpha.rvz", "Beta.iso", "Beta.rvz"]),
    (["--format", "wbfs", "--no-iso"], ["Alpha.wbfs", "Beta.wbfs"]),
])
def test_import_command(tmp_path, tool, monkeypatch, capsys, args, kept):
    data = queue(tmp_path, "Alpha", "Beta")
    monkeypatch.setattr(dump, "DISC_SIZES", {len(data["Alpha"]): "test"})
    sd = {p: p.read_bytes() for p in (tmp_path / "sd").rglob("*.*")}
    command = ["import", str(tmp_path / "sd"), "-o", str(tmp_path / "out"), "-y", "--offline"]
    assert cli.main([*command, *args]) == 0
    assert sorted(files(tmp_path / "out")) == kept
    calls = len(tool)
    assert cli.main([*command, *args]) == 0  # nothing is done twice
    assert "already in the folder" in capsys.readouterr().out and len(tool) == calls
    assert {p: p.read_bytes() for p in (tmp_path / "sd").rglob("*.*")} == sd


def test_import_knows_a_game_that_redump_renamed(tmp_path, tool, monkeypatch):
    data = queue(tmp_path, "SHORT")
    monkeypatch.setattr(dump, "DISC_SIZES", {len(data["SHORT"]): "test"})
    dat(tmp_path / "sd/wii.dat", data["SHORT"], "The Long Name (Europe)")

    def plan():
        return batch.plan_import(dump.scan(tmp_path / "sd"), tmp_path / "out", "rvz", True)
    batch.run_all(plan(), lambda *a: None, Event(), False)
    assert sorted(files(tmp_path / "out")) == ["The Long Name.iso", "The Long Name.rvz"]
    assert "The Long Name.iso is already" in str(plan()[0].outcome)


def test_import_keeps_the_iso_if_the_copy_fails(tmp_path, tool, monkeypatch):
    data = queue(tmp_path, "Alpha")
    monkeypatch.setattr(dump, "DISC_SIZES", {len(data["Alpha"]): "test"})
    monkeypatch.setattr(export, "_hashes", lambda text: {"crc32": "0", "sha1": "0"})
    jobs = batch.plan_import(dump.scan(tmp_path / "sd"), tmp_path / "out", "rvz", False)
    batch.run_all(jobs, lambda *a: None, Event(), False)
    assert files(tmp_path / "out") == {"Alpha.iso": data["Alpha"]}
    assert batch.copy_status(jobs[0])[1] == "bad"


def test_card_is_found(tmp_path, monkeypatch):
    for name in ("empty", "new", "old"):
        (tmp_path / name).mkdir()
    for name in ("empty/cleanrip/dumps/[X] (incomplete)", "new/cleanrip/dumps/Game [X]"):
        (tmp_path / name).mkdir(parents=True)
        (tmp_path / name / "X.part0.iso").touch()
    (tmp_path / "old/a.part0.iso").touch()
    monkeypatch.setattr(card, "_drives", lambda: [tmp_path / n for n in ("empty", "new", "old",
                                                                         "gone")])
    assert [p.name for p in card.find()] == ["new", "old"]


# The library


def compressed(folder, sizes):
    data = disc_image(folder / "Known.iso")
    (folder / "Best Game [SB4P01]").mkdir()
    (folder / "Best Game [SB4P01]/SB4P01.wbfs").write_bytes(
        b"WBFS" + bytes(4) + b"\x09" + bytes(503) + data[:0x100])
    (folder / "Best Game [SB4P01]/SB4P01.wbf1").write_bytes(bytes(50))
    (folder / "Other.rvz").write_bytes(b"RVZ\1" + bytes(0x54) + data[:0x80])
    (folder / "x.part0.iso").write_bytes(data)
    (folder / "linux.iso").write_bytes(bytes(1000))
    (folder / "broken.wbfs").write_bytes(b"WBFS")
    return data


def test_library_reads_every_format(tmp_path, sizes):
    data = compressed(tmp_path, sizes)
    games = library.scan(tmp_path)
    assert [(g.title, g.kind, g.header.game_id[3:]) for g in games] == [
        ("Best Game", "WBFS", "P01"), ("Known", "ISO", "P01"), ("Other", "RVZ", "P01")]
    assert games[0].size == 512 + 0x100 + 50 and games[1].size == len(data)


def test_library_remembers_what_was_checked(tmp_path, sizes, monkeypatch, capsys):
    data = disc_image(tmp_path / "Known.iso")
    dat(tmp_path / "wii.dat", data)
    assert cli.main(["library", str(tmp_path), "--check", "--offline"]) == 0
    monkeypatch.setattr(library, "hash_file", lambda *a: pytest.fail("read again"))
    (tmp_path / "Known.iso").rename(tmp_path / "New name.iso")
    [game] = library.scan(tmp_path)
    assert game.title == "New name" and game.status == ("Redump match", "ok")
    library.check(game, lambda *a: None, Event(), False)
    changed = tmp_path / "New name.iso"
    changed.write_bytes(data[:-1] + b"X")
    os.utime(changed, (1, 1))  # another date, even where the clock of the system is slow
    [game] = library.scan(tmp_path)
    assert game.record is None


def test_merged_games_are_known_to_the_library(tmp_path, tool, monkeypatch):
    data = queue(tmp_path, "Alpha")
    monkeypatch.setattr(dump, "DISC_SIZES", {len(data["Alpha"]): "test"})
    dat(tmp_path / "sd/wii.dat", data["Alpha"], "Alpha")
    jobs = batch.plan_import(dump.scan(tmp_path / "sd"), tmp_path / "out", "rvz", True)
    batch.run_all(jobs, lambda *a: None, Event(), False)
    monkeypatch.setattr(library, "_header", lambda path, kind: jobs[0].dump.header)
    assert [g.status[0] for g in library.scan(tmp_path / "out")] == ["Redump match"] * 2


# The windows


def test_window_imports(tmp_path, window, tool, monkeypatch):
    from cleanripstudio import import_dialog
    data = queue(tmp_path, "Alpha", "Beta")
    monkeypatch.setattr(dump, "DISC_SIZES", {len(data["Alpha"]): "test"})
    window.card_timer.stop()
    settle(window, lambda: not window.looking)
    window.on_cards([tmp_path / "sd"])
    assert window.import_button.objectName() == "found"
    assert window.import_button.note.text() == f"Found: {tmp_path / 'sd'}"

    def run(dialog):
        assert dialog.source.text() == str(tmp_path / "sd")
        dialog.target.setText(str(tmp_path / "out"))
        dialog.format.setCurrentIndex(dialog.format.findData("rvz"))
        dialog.keep.setChecked(False)
        dialog.start()
        return dialog.result()
    monkeypatch.setattr(import_dialog.ImportDialog, "exec", run)
    window.open_import()
    wait(window)
    assert sorted(files(tmp_path / "out")) == ["Alpha.rvz", "Beta.rvz"]
    assert window.shown_dialogs == ["Summary"] and "RVZ saved" in window.game.notes.text()
    assert not window.export_button.isVisible()  # the ISO is gone
    assert config.load()["import_format"] == "rvz"
    window.open_import()  # everything is there, so nothing starts
    assert window.cancel is None


def test_window_library(tmp_path, window, sizes):
    from cleanripstudio.library_dialog import LibraryDialog
    data = compressed(tmp_path, sizes)
    dat(tmp_path / "wii.dat", data)
    dialog = LibraryDialog(window, str(tmp_path), False)
    dialog.app = window.app
    dialog.show()
    settle(window, lambda: dialog.games)
    assert dialog.table.rowCount() == 3
    dialog.table.selectRow(1)
    assert not dialog.export_button.isEnabled()
    assert not dialog.start_button.isVisible()  # nothing has a check mark
    dialog.set_checked(1, True)
    assert dialog.start_button.isVisible() and dialog.start_button.text() == "Check with Redump"
    dialog.toggle()
    wait(dialog)
    assert dialog.table.item(1, 5).text() == "Redump match"
    assert "1 in Redump" in dialog.summary.text() and dialog.export_button.isEnabled()
    assert dialog.selected() == [] and not dialog.start_button.isVisible()
    dialog.select_all.click()
    assert dialog.selected() == [0, 1, 2] and dialog.start_button.text() == "Check 3 with Redump"
    dialog.select_all.click()
    assert dialog.selected() == []
    dialog.export()
    assert dialog.export_result.iso.name == "Known.iso" and not dialog.isVisible()


def settle(window, ready):
    import time
    end = time.time() + 20
    while not ready():
        assert time.time() < end
        window.app.processEvents()
        time.sleep(0.005)


def test_window_offers_the_diagnosis(tmp_path, window, decrypt):
    from cleanripstudio.diagnose_dialog import DiagnoseDialog
    image = decrypted()
    image[DATA + 0x1234] ^= 1
    window.show_new(wii_dump(tmp_path / "d", image))
    assert not window.damage_button.isVisible()
    window.merge_button.click()
    wait(window)
    assert window.damage_button.isVisible()
    dialog = DiagnoseDialog(window, window.shown, False)
    dialog.app = window.app
    dialog.toggle()
    wait(dialog)
    assert "1 Damaged Place" in dialog.title.text() and "part0" in dialog.text.text()
