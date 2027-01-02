"""Checking finished ISOs, the queue, exporting, and the notice of a new version."""

import hashlib
import json
import shutil
import sys
import zlib

import pytest

from cleanripstudio import batch, cli, config, dump, export, merge, online
from test_core import answer, dat, disc_image, files, isolated, make, sizes  # noqa: F401


def no_question(*_):
    pytest.fail("a folder was asked for")


# Checking finished ISOs


def test_check_finds_isos_and_changes_nothing(tmp_path, sizes, capsys):
    folder = tmp_path / "isos"
    (folder / "sub").mkdir(parents=True)
    data = disc_image(folder / "Known (USA region).iso")
    disc_image(folder / "sub/Other.iso", code=1)
    (folder / "x.part0.iso").write_bytes(data)
    dat(folder / "wii.dat", data, "Known")
    before = files(folder / "sub"), sorted(p.name for p in folder.iterdir())
    assert [d.title for d in dump.scan_isos(folder)] == ["Known (USA region)", "Other"]
    assert cli.main(["check", str(folder / "Known (USA region).iso"), "--offline"]) == 0
    assert cli.main(["check", str(folder), "--offline"]) == 1  # one is not in Redump
    text = capsys.readouterr().out
    assert "Redump match: Known" in text and "1 of 2 games verified" in text
    assert "Saved" not in text
    assert (files(folder / "sub"), sorted(p.name for p in folder.iterdir())) == before


def test_check_refuses_parts_and_other_files(tmp_path):
    part, other = tmp_path / "a.part0.iso", tmp_path / "b.iso"
    for path in (part, other):
        path.write_bytes(bytes(1000))
    with pytest.raises(dump.DumpError, match="one part"):
        dump.from_iso(part)
    assert "not a Wii" in dump.from_iso(other).problems()[0][0]
    with pytest.raises(dump.DumpError, match="Cannot read"):
        dump.from_iso(tmp_path / "gone.iso")


# The queue


def queue(tmp_path, *names):
    """Dumps of different games: the title on the disc makes the data differ."""
    return {name: make(tmp_path / f"sd/{n}", name, title=name.encode()[:30])
            for n, name in enumerate(names)}


def test_queue_goes_on_after_an_error(tmp_path, capsys):
    data = queue(tmp_path, "Alpha", "Beta", "Gamma")
    bad = tmp_path / "sd/1/Beta.part1.iso"
    bad.write_bytes(b"X" + bad.read_bytes()[1:])
    out = tmp_path / "out"
    assert cli.main(["merge", str(tmp_path / "sd"), "-o", str(out), "-y", "--offline"]) == 1
    assert files(out) == {"Alpha.iso": data["Alpha"], "Gamma.iso": data["Gamma"]}
    text = capsys.readouterr().out
    assert "2 of 3 games verified" in text and "[!!] Beta - Error" in text


def test_queue_keeps_two_versions_apart(tmp_path):
    data = queue(tmp_path, "Game (Europe)", "Game (USA)", "Else (USA)")
    dumps, out = dump.scan(tmp_path / "sd"), tmp_path / "out"
    jobs = batch.plan(dumps, no_question, out)
    batch.run_all(jobs, lambda *a: None, merge.Event(), False)
    assert files(out) == {"Game (Europe).iso": data["Game (Europe)"],
                          "Game (USA).iso": data["Game (USA)"], "Else.iso": data["Else (USA)"]}
    # On its own, or beside its parts, a game keeps the simple name.
    assert [j.target.name for j in batch.plan(dumps, no_question)].count("Game.iso") == 2


def test_queue_never_writes_one_file_twice(tmp_path):
    make(tmp_path / "sd/1", "Game")
    make(tmp_path / "sd/2", "Game")
    jobs = batch.plan(dump.scan(tmp_path / "sd"), no_question, tmp_path / "out")
    assert jobs[0].outcome is None and "same file name" in str(jobs[1].outcome)


def test_queue_asks_for_a_folder_once_and_counts_all_the_space(tmp_path, monkeypatch):
    queue(tmp_path, "Alpha", "Beta", "Gamma")
    pc, asked = tmp_path / "pc", []
    monkeypatch.setattr(merge, "_filesystem", lambda f: "ntfs" if f == pc else "vfat")
    monkeypatch.setattr(merge, "FAT32_LIMIT", 400_000)

    def ask(found, folder, error):
        asked.append(found.title)
        return pc
    dumps = dump.scan(tmp_path / "sd")
    jobs = batch.plan(dumps, ask)
    assert asked == ["Alpha"] and {job.folder for job in jobs} == {pc}
    # Room for two of the three.
    monkeypatch.setattr(merge.shutil, "disk_usage",
                        lambda f: merge.shutil._ntuple_diskusage(9, 9, 1_100_000))
    jobs = batch.plan(dumps, ask)
    assert [job.outcome is None for job in jobs] == [True, True, False]
    assert "free space" in str(jobs[2].outcome)


def test_queue_cancel_leaves_the_rest_alone(tmp_path):
    queue(tmp_path, "Alpha", "Beta", "Gamma")
    out, cancel = tmp_path / "out", merge.Event()
    jobs = batch.plan(dump.scan(tmp_path / "sd"), no_question, out)
    batch.run_all(jobs, lambda *a: None, cancel, False,
                  lambda job: job is jobs[1] and cancel.set())
    assert [batch.status(job.outcome)[0] for job in jobs] == [
        "Verified", "Canceled", "Not started"]
    assert [p.name for p in out.iterdir()] == ["Alpha.iso"]


def test_menu_queue_deletes_parts_once_at_the_end(tmp_path, monkeypatch):
    data = queue(tmp_path, "Alpha", "Beta")
    games = "".join(
        f'<game name="{n}"><rom crc="{zlib.crc32(d):08x}" md5="{hashlib.md5(d).hexdigest()}" '
        f'sha1="{hashlib.sha1(d).hexdigest()}"/></game>' for n, d in data.items())
    (tmp_path / "sd/wii.dat").write_text(f"<datafile>{games}</datafile>")
    left = answer(monkeypatch, "1", str(tmp_path / "sd"), "5", "all", "y", "y", "n", "0")
    assert cli.main([]) == 0
    assert next(left, None) is None
    assert sorted(p.name for p in (tmp_path / "sd").rglob("*.iso")) == ["Alpha.iso", "Beta.iso"]


# Exporting


@pytest.fixture
def tool(monkeypatch):
    """Stands in for nodtool: the copy is the same data behind a short header."""
    calls = []

    def run_tool(args, stage, size, progress, cancel):
        calls.append(args[0])
        progress(stage, 0.5)
        if cancel.is_set():
            raise merge.Cancelled
        if args[0] == "convert":
            with open(args[1], "rb") as source, open(args[2], "wb") as out:
                out.write(b"HEAD")
                shutil.copyfileobj(source, out)
            return ""
        with open(args[1], "rb") as copy:
            data = copy.read()[4:]
        return (f"Redump: Not found\nCRC32 : {zlib.crc32(data):08x}\n"
                f"SHA-1 : {hashlib.sha1(data).hexdigest()}\nXXH64 : 0011\n")
    monkeypatch.setattr(export, "run_tool", run_tool)
    monkeypatch.setattr(export, "tool_ready", lambda: True)
    return calls


def checked(path):
    return merge.run(dump.from_iso(path), path.parent, online=False)


def test_export_command(tmp_path, sizes, tool, capsys):
    iso = tmp_path / "in/Game.iso"
    iso.parent.mkdir()
    data = disc_image(iso)
    args = ["export", str(iso), "wbfs", "-o", str(tmp_path / "out"), "-y", "--offline"]
    assert cli.main(args) == 0
    assert files(tmp_path / "out") == {"Game.wbfs": b"HEAD" + data}
    assert files(iso.parent) == {"Game.iso": data}
    assert cli.main(args) == 1  # exists
    assert cli.main([*args, "--overwrite"]) == 0
    assert "holds the same game" in capsys.readouterr().out


@pytest.mark.parametrize("problem", ["damaged", "changed", "cancel", "part", "gamecube"])
def test_export_leaves_nothing_behind(tmp_path, sizes, tool, problem, monkeypatch):
    iso, event = tmp_path / "Game.iso", merge.Event()
    disc_image(iso, "gc" if problem == "gamecube" else "wii")
    result = checked(iso)
    if problem == "damaged":
        monkeypatch.setattr(export, "_hashes", lambda text: {"crc32": "0", "sha1": "0"})
    elif problem == "changed":
        iso.write_bytes(iso.read_bytes()[:-1] + b"X")
    elif problem == "cancel":
        event.set()
    elif problem == "part":
        (tmp_path / "Game.part1.iso").write_bytes(b"x")
    before = files(tmp_path)
    with pytest.raises(merge.Cancelled if problem == "cancel" else dump.DumpError):
        export.export(result, tmp_path / "Game.wbfs", cancel=event)
    assert files(tmp_path) == before


def test_only_the_expected_tool_is_saved(tmp_path, monkeypatch):
    monkeypatch.setattr(export, "cache_dir", lambda: tmp_path / "cache")
    monkeypatch.setattr(export, "_tool", lambda: ("tool", hashlib.sha256(b"good").hexdigest()))
    monkeypatch.setattr(export, "_get", lambda *a: b"bad")
    with pytest.raises(dump.DumpError, match="not the expected"):
        export.download_tool()
    assert not export.tool_path().exists() and not export.tool_ready()
    monkeypatch.setattr(export, "_get", lambda *a: b"good")
    export.download_tool()
    assert export.tool_ready()
    export.tool_path().write_bytes(b"changed")
    assert not export.tool_ready()


# Covers


def test_old_covers_with_usb_loader_on_them_are_not_used(tmp_path, monkeypatch):
    make(tmp_path / "d")
    header = dump.scan(tmp_path / "d")[0].header
    old = online.cache_dir() / "art" / "SB4P01-cover3D.png"
    old.parent.mkdir(parents=True)
    old.write_bytes(b"\x89PNG old")
    asked = []

    def get(url, *_):
        asked.append(url)
        if "/coverfull/" in url:
            return b"\x89PNG whole"
        raise online.urllib.error.HTTPError(url, 404, "", None, None)
    monkeypatch.setattr(online, "_get", get)
    assert online.find_art(header, online.COVER_KINDS) == b"\x89PNG whole"
    assert asked[0] == "https://art.gametdb.com/wii/coverfullHQ/EN/SB4P01.png"
    assert not any("cover3D" in url for url in asked)


# New versions


@pytest.mark.parametrize("tag, found", [
    ("v99.0.0", "99.0.0"), ("99.1", "99.1"), ("v0.0.1", ""), ("nightly", ""), (None, "")])
def test_newer_version(monkeypatch, tag, found):
    monkeypatch.setattr(online, "_get", lambda *a, **k: json.dumps({"tag_name": tag}).encode())
    assert online.newer_version() == found


def test_no_message_when_nothing_is_published():
    assert online.newer_version() == ""  # _get raises OSError, like a 404


def test_the_version_numbers_compare_as_numbers(monkeypatch):
    monkeypatch.setattr(online, "__version__", "0.9.0")
    monkeypatch.setattr(online, "_get", lambda *a, **k: b'{"tag_name": "v0.10.0"}')
    assert online.newer_version() == "0.10.0"


# The window


@pytest.fixture
def window(tmp_path, monkeypatch):
    gui = pytest.importorskip("cleanripstudio.gui")
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    config.save({**config.DEFAULTS, "online": False})
    app = gui.QApplication.instance() or gui.QApplication([])
    window = gui.Window(app)
    window.gui, window.shown_dialogs = gui, []
    monkeypatch.setattr(gui.SummaryDialog, "exec",
                        lambda dialog: window.shown_dialogs.append(dialog.windowTitle()))
    gui.use_inter(app)
    window.use_theme()
    window.setMinimumSize(1180, 780)  # the screen of the tests has only 800 x 600
    window.show()
    errors = []  # Qt only prints an error in a slot, and the test would go on
    monkeypatch.setattr(sys, "excepthook", lambda kind, error, trace: errors.append(error))
    yield window
    window.close()
    assert errors == []


def wait(window):
    import time
    end = time.time() + 20
    while window.cancel is not None:
        assert time.time() < end
        window.app.processEvents()
        time.sleep(0.005)


def choose(monkeypatch, window, folder):
    """Every window to choose files or a folder gives this answer."""
    files = window.gui.QFileDialog
    monkeypatch.setattr(files, "getExistingDirectory", lambda *a: str(folder))
    monkeypatch.setattr(files, "getOpenFileName", lambda *a: (str(folder), ""))
    monkeypatch.setattr(files, "getOpenFileNames", lambda *a: ([str(folder)], ""))


def until(window, ready):
    import time
    end = time.time() + 20
    while not ready():
        assert time.time() < end
        window.app.processEvents()
        time.sleep(0.005)


def test_window_queue(tmp_path, window, monkeypatch):
    queue(tmp_path, "Alpha", "Beta", "Gamma")
    (tmp_path / "sd/1/Beta.part0.iso").unlink()  # cannot be merged, so it has no box
    dialogs = []

    def run(dialog):
        dialogs.append(dialog)
        dialog.show()
        assert [d.title for d in dialog.chosen()] == ["Alpha", "Gamma"]
        assert dialog.start_button.text() == "Merge and Verify 2 Games"
        assert dialog.table.item(1, 4).text() == "Error"
        dialog.select_all.click()
        assert dialog.chosen() == [] and not dialog.start_button.isEnabled()
        dialog.select_all.click()
        dialog.start_button.click()
        return dialog.result()
    monkeypatch.setattr(window.gui.PickDialog, "exec", run)
    choose(monkeypatch, window, tmp_path / "sd")
    window.activities[1].click()
    until(window, lambda: window.cancel)
    assert window.game.heading.text() == "In Progress" and window.game.cancel_button.isVisible()
    assert not window.activities[1].isEnabled() and window.activities[3].isEnabled()
    wait(window)
    assert [(game.dump.title, game.words[0]) for game in window.last_games()] == [
        ("Gamma", "Verified"), ("Alpha", "Verified")]
    assert window.shown_dialogs == ["Summary"] and len(dialogs) == 1
    assert window.game.heading.text() == "Result" and window.export_button.isVisible()


def test_window_checks_isos(tmp_path, window, sizes, monkeypatch):
    data = disc_image(tmp_path / "a.iso")
    dat(tmp_path / "wii.dat", data)
    choose(monkeypatch, window, tmp_path / "a.iso")
    window.activities[2].click()  # starts at once: the files were just chosen
    wait(window)
    assert window.last_games()[0].words == ("In Redump", "ok") and window.shown_dialogs == []
    assert window.game.steps.labels[1].text() == "Checksums calculated"


def test_window_shows_a_new_version(window):
    assert not window.version_button.isVisible()
    window.on_new_version("")
    assert not window.version_button.isVisible()
    window.on_new_version("9.0")
    assert window.version_button.isVisible() and "9.0" in window.version_button.text()


def test_window_export(tmp_path, window, sizes, tool, monkeypatch):
    from cleanripstudio import export_dialog
    disc_image(tmp_path / "a.iso")
    dialog = export_dialog.ExportDialog(window, checked(tmp_path / "a.iso"), False)
    dialog.format.setCurrentIndex(1)
    assert dialog.target.text().endswith("a.rvz")
    dialog.toggle()
    wait_for = dialog
    wait_for.app = window.app
    wait(wait_for)
    assert (tmp_path / "a.rvz").is_file() and "same game" in dialog.message.text()
