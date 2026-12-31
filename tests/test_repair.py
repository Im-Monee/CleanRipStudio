"""Repairing a dump, restoring an ISO, and the filters and the verification of the library."""

import random
import zlib
from hashlib import sha1
from threading import Event

import pytest

from cleanripstudio import cli, diagnose, dump, export, library, merge, repair, restore
from test_core import answer, dat, disc_image, files, isolated, make, sizes  # noqa: F401
from test_new import tool, wait, window  # noqa: F401
from test_tools import DATA, SECTOR, compressed, decrypt, decrypted, settle, wii_dump  # noqa: F401

BLOCK = repair.BLOCK


def test_crc_of_a_change():
    data = bytearray(random.Random(1).randbytes(100_000))
    before = zlib.crc32(data)
    change = random.Random(2).randbytes(777)
    for at in (0, 5000, 100_000 - 777):
        other = bytearray(data)
        other[at:at + 777] = bytes(a ^ b for a, b in zip(data[at:at + 777], change))
        effect = repair._shift(zlib.crc32(change) ^ zlib.crc32(bytes(777)), 100_000 - at - 777)
        assert before ^ effect == zlib.crc32(other)


# GameCube: only Redump can tell


def copies(folder, data, *damage):
    """ISOs with other bytes in the blocks given for each."""
    found = []
    for n, blocks in enumerate(damage):
        copy = bytearray(data)
        for block in blocks:
            copy[block * BLOCK + 9:block * BLOCK + 99] = random.Random(n * 100 + block).randbytes(90)
        path = folder / f"copy{n}/Game.iso"
        path.parent.mkdir(parents=True)
        path.write_bytes(copy)
        found.append(dump.from_iso(path))
    return found


@pytest.fixture
def gamecube(tmp_path, sizes):
    data = disc_image(tmp_path / "original.iso", "gc")
    dat(tmp_path / "gc.dat", data, "The Game (Europe)")
    return data


@pytest.mark.parametrize("damage", [
    ((3, 7, 8), (5, 21)),  # 21 is the last block, which is shorter
    ((3, 4), (5, 6)),  # neighbors, damaged in different dumps
    ((3,), (3, 5), (5, 9)),
    ((0,), (5,)),  # the start of the disc
])
def test_gamecube_is_repaired_with_redump(tmp_path, gamecube, damage):
    dumps = copies(tmp_path, gamecube, *damage)
    before = [d.parts[0].read_bytes() for d in dumps]
    done = repair.repair(dumps, tmp_path / "out/Game.iso", online=False)
    assert files(tmp_path / "out") == {"Game.iso": gamecube}
    assert done.result.redump.status == "match" and done.unsure == 0
    assert "Repaired" in repair.describe(done)[0]
    assert [d.parts[0].read_bytes() for d in dumps] == before
    [game] = library.scan(tmp_path / "out")
    assert game.status[1] == "ok"  # the library knows the result
    assert merge.deletable_parts(dumps[0], done.result) == []


@pytest.mark.parametrize("damage, text", [
    (((3, 5), (3, 9)), "no combination"),  # block 3 is bad in both, in different ways
    (((3,), ()), "not damaged"),
    (((3,), (3,)), "no combination"),
])
def test_nothing_is_saved_without_proof(tmp_path, gamecube, damage, text):
    dumps = copies(tmp_path, gamecube, *damage)
    with pytest.raises(repair.NotRepairable, match=text):
        repair.repair(dumps, tmp_path / "out/Game.iso", online=False)
    assert files(tmp_path / "out") == {}


def test_what_cannot_be_combined(tmp_path, gamecube):
    one, two = copies(tmp_path, gamecube, (3,), (5,))
    assert "at least two" in repair.why_not([one])
    assert "twice" in repair.why_not([one, one])
    disc_image(tmp_path / "wii.iso")
    assert "different discs" in repair.why_not([one, dump.from_iso(tmp_path / "wii.iso")])
    short = tmp_path / "short.iso"
    short.write_bytes(gamecube[:-5])
    assert "same size" in repair.why_not([one, dump.from_iso(short)])
    assert repair.why_not([one, two]) == ""
    with pytest.raises(dump.DumpError, match="overwrite"):
        repair.repair([one, two], one.parts[0], overwrite=True)
    same = copies(tmp_path / "same", gamecube, (3,))[0]
    same.parts[0].write_bytes(one.parts[0].read_bytes())
    with pytest.raises(repair.NotRepairable, match="identical"):
        repair.repair([one, same], tmp_path / "out/Game.iso", online=False)


def test_cancel_leaves_nothing(tmp_path, gamecube):
    dumps, cancel = copies(tmp_path, gamecube, (3,), (5,)), Event()
    with pytest.raises(merge.Cancelled):
        repair.repair(dumps, tmp_path / "out/Game.iso",
                      lambda stage, value: stage == "verify" and cancel.set(), cancel, online=False)
    assert files(tmp_path / "out") == {}


def test_too_many_places_still_try_whole_dumps(tmp_path, monkeypatch, gamecube):
    monkeypatch.setattr(repair, "MOST_COMBINATIONS", 2)
    dumps = copies(tmp_path, gamecube, (3, 9, 12), (5,))
    with pytest.raises(repair.NotRepairable):
        repair.repair(dumps, tmp_path / "out/Game.iso", online=False)


# Wii: the checksums on the disc tell


def wii_dumps(tmp_path, *damage):
    """Dumps of one disc with changed bytes at the places given for each."""
    found = []
    for n, places in enumerate(damage):
        image = decrypted()
        for at in places:
            image[at] ^= n + 1
        found.append(wii_dump(tmp_path / f"d{n}", image))
    good = decrypted()
    good[:6] = b"SB4P01"
    return found, bytes(good)


def test_wii_is_repaired_without_redump(tmp_path, decrypt):
    dumps, good = wii_dumps(tmp_path, (DATA + 5 * SECTOR + 0x1234, 0x58005),
                            (DATA + 100 * SECTOR + 0x10, DATA + 6 * SECTOR + 0x500))
    done = repair.repair(dumps, tmp_path / "out/Game.iso", online=False)
    assert files(tmp_path / "out") == {"Game.iso": good}
    assert done.unsure == 0 and done.result.redump.status == "unavailable"
    title, lines, text = repair.describe(done)
    assert title == "The Game Data Is Repaired" and len(lines) == 2 and "online" in text
    assert [name for name, _ in done.taken] == ["d0", "d1"]


def test_wii_outside_the_checksums_needs_redump(tmp_path, decrypt):
    dumps, good = wii_dumps(tmp_path, (DATA + 5 * SECTOR + 0x1234, 0x20000), (0x30000,))
    done = repair.repair(dumps, tmp_path / "out/Game.iso", online=False)
    assert done.unsure == 2
    assert "nothing shows which one" in repair.describe(done)[2]
    dat(tmp_path / "wii.dat", good)
    done = repair.repair(dumps, tmp_path / "out/Game.iso", overwrite=True, online=False)
    assert files(tmp_path / "out") == {"Game.iso": good} and done.unsure == 0


@pytest.mark.parametrize("damage", [
    (DATA + 5 * SECTOR + 0x1234,), (DATA + 5 * SECTOR + 0x1234, DATA + 9 * SECTOR + 0x999)])
def test_wii_damaged_in_every_dump(tmp_path, decrypt, damage):
    dumps, _ = wii_dumps(tmp_path, damage, (damage[0],))
    with pytest.raises(repair.NotRepairable, match="1 place on the disc cannot be repaired"):
        repair.repair(dumps, tmp_path / "out/Game.iso", online=False)
    assert files(tmp_path / "out") == {}


def test_two_versions_are_not_mixed(tmp_path, decrypt):
    dumps, _ = wii_dumps(tmp_path, ())
    other = decrypted()
    base = DATA
    # Another game in the first group, with correct checksums.
    other[base:base + diagnose.GROUP] = other[base + diagnose.GROUP:base + 2 * diagnose.GROUP]
    table = bytearray(other[0x58000:0x58000 + diagnose.H3_SIZE])
    table[:20] = table[20:40]
    other[0x58000:0x58000 + diagnose.H3_SIZE] = table
    other[0x502C0 + 0x1F4:0x502C0 + 0x208] = sha1(table).digest()
    dumps.append(wii_dump(tmp_path / "other", other))
    with pytest.raises(repair.NotRepairable, match="different versions"):
        repair.repair(dumps, tmp_path / "out/Game.iso", online=False)


def test_a_bad_copy_is_repaired_with_dumpinfo(tmp_path, sizes):
    """The dump was right, but both copies of it went bad later."""
    for n, at in enumerate((100_000, 400_000)):
        data = make(tmp_path / f"d{n}", "Game")
        part = tmp_path / f"d{n}/Game.part{int(at >= 300_000)}.iso"
        bad = bytearray(part.read_bytes())
        bad[at % 300_000] ^= 1
        part.write_bytes(bad)
    dumps = [dump.scan(tmp_path / f"d{n}")[0] for n in range(2)]
    for found in dumps:
        found.header.system = "gc"  # no checksums inside
    done = repair.repair(dumps, tmp_path / "out/Game.iso", online=False)
    assert files(tmp_path / "out") == {"Game.iso": data} and done.result.dumpinfo_match


def test_repair_commands(tmp_path, gamecube, monkeypatch, capsys):
    dumps = copies(tmp_path, gamecube, (3,), (5,))
    paths = [str(d.parts[0]) for d in dumps]
    out = tmp_path / "out"
    assert cli.main(["repair", *paths, "-o", str(out), "-y", "--offline"]) == 0
    assert files(out) == {"Game (repaired).iso": gamecube}
    assert cli.main(["repair", *paths, "-o", str(out), "-y", "--offline"]) == 1  # exists
    assert "[OK] Game (repaired).iso matches Redump" in capsys.readouterr().out
    left = answer(monkeypatch, "9", *[paths[0], paths[1]], "n", "0")
    assert cli.main([]) == 0 and next(left, None) is None
    assert (tmp_path / "copy0/Game (repaired).iso").read_bytes() == gamecube


# Restoring


@pytest.fixture
def unpack(monkeypatch):
    """Stands in for nodtool: a compressed game is the disc behind 0x58 bytes."""
    def run_tool(args, stage, size, progress, cancel):
        with open(args[1], "rb") as source:
            data = source.read()[0x58:]
        if args[0] == "convert":
            with open(args[2], "wb") as out:
                out.write(data)
        return f"CRC32 : {zlib.crc32(data):08x}\nSHA-1 : {sha1(data).hexdigest()}\n"
    monkeypatch.setattr(export, "run_tool", run_tool)
    monkeypatch.setattr(export, "tool_ready", lambda: True)


def rvz(path, data):
    head = bytearray(b"RVZ\1" + bytes(0x54))
    head[0x24:0x2C] = len(data).to_bytes(8, "big")
    path.write_bytes(head + data)


def test_restore_command(tmp_path, gamecube, unpack, capsys):
    rvz(tmp_path / "Game.rvz", gamecube)
    packed = (tmp_path / "Game.rvz").read_bytes()
    args = ["restore", str(tmp_path / "Game.rvz"), "-y", "--offline"]
    assert cli.main(args) == 0
    assert (tmp_path / "Game.iso").read_bytes() == gamecube
    assert (tmp_path / "Game.rvz").read_bytes() == packed
    assert "It matches Redump" in capsys.readouterr().out
    assert cli.main(args) == 1  # exists
    assert cli.main([*args, "--overwrite"]) == 0
    assert cli.main(["restore", str(tmp_path / "Game.iso"), "-y"]) == 1


def test_restore_notices_a_file_that_went_bad(tmp_path, gamecube, unpack):
    import os
    path = tmp_path / "Game.rvz"
    rvz(path, gamecube)
    [game] = [g for g in library.scan(tmp_path) if g.kind == "RVZ"]
    library.check(game, lambda *a: None, Event(), False)
    stamp = path.stat()
    path.write_bytes(path.read_bytes()[:-1] + b"X")
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    with pytest.raises(merge.HashMismatch):
        restore.restore(library.open_game(path), tmp_path / "back.iso", online=False)
    assert not list(tmp_path.glob("back*"))


def test_restore_says_when_redump_does_not_know_it(tmp_path, gamecube, unpack):
    rvz(tmp_path / "Game.rvz", gamecube[:-10] + bytes(10))
    done = restore.restore(library.open_game(tmp_path / "Game.rvz"), tmp_path / "a.iso",
                           online=False)
    assert done.iso.is_file() and "Not in Redump" in restore.describe(done)[0]


# The library


def go_bad(path):
    """Change a byte but not the date, as a failing drive would."""
    import os
    stamp = path.stat()
    path.write_bytes(path.read_bytes()[:-1] + b"X")
    os.utime(path, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))


def test_verify_finds_a_file_that_went_bad(tmp_path, sizes, capsys):
    data = disc_image(tmp_path / "Known.iso")
    dat(tmp_path / "wii.dat", data)
    args = ["library", str(tmp_path), "--verify", "--offline"]
    assert cli.main(args) == 0 and cli.main(args) == 0  # the first time saves the checksums
    go_bad(tmp_path / "Known.iso")
    assert cli.main(["library", str(tmp_path), "--check", "--offline"]) == 0  # not read again
    assert cli.main(args) == 1
    assert "Known.iso is damaged" in capsys.readouterr().out
    [game] = library.scan(tmp_path)
    assert game.status == ("Damaged", "bad") and "1 damaged" in library.summary([game])
    # Checking it does not hide the damage. A good copy with the same date does.
    assert cli.main(["library", str(tmp_path), "--check", "--offline"]) == 1
    import os
    (tmp_path / "Known.iso").write_bytes(data)
    os.utime(tmp_path / "Known.iso", ns=(game.stamp[1], game.stamp[1]))
    assert cli.main(args) == 0
    assert library.scan(tmp_path)[0].status == ("Redump match", "ok")


def test_verify_a_compressed_file_that_cannot_be_read(tmp_path, gamecube, unpack, monkeypatch):
    rvz(tmp_path / "Game.rvz", gamecube)
    game = library.open_game(tmp_path / "Game.rvz")

    def fail(*_):
        raise export.ToolError("nodtool failed: bad data")
    good = export.run_tool
    monkeypatch.setattr(export, "run_tool", fail)
    with pytest.raises(export.ToolError):  # never read before: nothing to compare with
        library.verify(game, lambda *a: None, Event(), False)
    monkeypatch.setattr(export, "run_tool", good)
    library.verify(game, lambda *a: None, Event(), False)
    monkeypatch.setattr(export, "run_tool", fail)
    with pytest.raises(merge.HashMismatch):
        library.verify(game, lambda *a: None, Event(), False)
    assert game.damaged


def test_filters(tmp_path, sizes, capsys, monkeypatch):
    compressed(tmp_path, sizes)
    disc_image(tmp_path / "Cube Game.iso", "gc")
    games = library.scan(tmp_path)

    def shown(**fields):
        return [g.title for g in games if library.Filter(**fields).shows(g)]
    assert len(shown()) == 4
    assert shown(text="GAME best") == ["Best Game"] and shown(text="gm8p") == ["Cube Game"]
    assert shown(system="gc") == ["Cube Game"] and shown(region="usa") == []
    assert shown(status="match") == [] and len(shown(status="unavailable")) == 4
    assert cli.main(["library", str(tmp_path), "--search", "game", "--console", "wii"]) == 0
    text = capsys.readouterr().out
    assert "Best Game" in text and "Cube" not in text and "1 of 4 games" in text
    left = answer(monkeypatch, "7", str(tmp_path), "1", "", "2", "europe", "0", "0", "0")
    assert cli.main([]) == 0 and next(left, None) is None
    assert "1 of 4 games" in capsys.readouterr().out


# The windows


def test_window_library_filters_and_verifies(tmp_path, window, sizes):
    from cleanripstudio.library_dialog import LibraryDialog
    data = disc_image(tmp_path / "Known.iso")
    dat(tmp_path / "wii.dat", data)
    disc_image(tmp_path / "Cube.iso", "gc")
    dialog = LibraryDialog(window, str(tmp_path), False)
    dialog.app = window.app
    dialog.show()
    settle(window, lambda: dialog.games)
    dialog.select_all.click()
    dialog.search.setText("known")
    assert dialog.shown() == [1] == dialog.selected()  # a hidden game has no check mark
    assert dialog.current().title == "Known" and "1 of 2 games" in dialog.summary.text()
    dialog.set_checked(1, False)
    assert dialog.verify_button.text() == "Verify Shown Files"
    for _ in range(2):
        dialog.verify_button.click()
        wait(dialog)
    assert dialog.games[1].status[1] == "ok" and dialog.games[0].record is None
    go_bad(tmp_path / "Known.iso")
    dialog.verify_button.click()
    wait(dialog)
    assert dialog.table.item(1, 5).text() == "Damaged" and "damaged" in dialog.details.text()
    assert not dialog.export_button.isEnabled()
    dialog.search.setText("nothing like this")
    assert dialog.shown() == [] and dialog.current() is None
    assert not dialog.verify_button.isVisible()
    dialog.search.clear()
    dialog.region.setCurrentIndex(dialog.region.findData("Europe"))
    assert len(dialog.shown()) == 2
    dialog.close()


def test_window_repairs(tmp_path, window, gamecube):
    from cleanripstudio.repair_dialog import RepairDialog
    dumps = copies(tmp_path, gamecube, (3,), (5,))
    dialog = RepairDialog(window, dumps[:1], "", False)
    dialog.app = window.app
    dialog.show()
    assert not dialog.start_button.isEnabled() and "at least two" in dialog.text.text()
    dialog.add(dumps)
    assert dialog.table.rowCount() == 2 and dialog.start_button.isEnabled()
    dialog.toggle()
    wait(dialog)
    assert dialog.title.text() == "The Dump Is Repaired"
    assert (tmp_path / "copy0/Game (repaired).iso").read_bytes() == gamecube
    dialog.table.selectRow(0)
    dialog.remove()
    assert len(dialog.dumps) == 1 and not dialog.start_button.isEnabled()
    dialog.close()


def test_window_restores(tmp_path, window, gamecube, unpack):
    from cleanripstudio.restore_dialog import RestoreDialog
    rvz(tmp_path / "Game.rvz", gamecube)
    dialog = RestoreDialog(window, "", False)
    dialog.app = window.app
    dialog.show()
    assert not dialog.start_button.isEnabled()
    dialog.set_game(library.open_game(tmp_path / "Game.rvz"))
    dialog.toggle()
    wait(dialog)
    assert dialog.title.text() == "The Original ISO Is Back"
    assert (tmp_path / "Game.iso").read_bytes() == gamecube
    dialog.close()
