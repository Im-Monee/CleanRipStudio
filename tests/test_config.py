from cleanripstudio import config
from test_core import isolated  # noqa: F401  (a fixture for every test)


def test_settings_of_the_old_name_are_kept(tmp_path, monkeypatch):
    monkeypatch.undo()
    monkeypatch.setenv("APPDATA", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    old = tmp_path / "CleanRipCombiner"
    old.mkdir()
    (old / "settings.json").write_text('{"theme": "dark"}')
    (old / "checked.json").write_text("{}")
    assert config.load()["theme"] == "dark"
    assert (tmp_path / "CleanRipStudio/checked.json").exists() and not old.exists()
    old.mkdir()  # an old version ran again: the new settings stay
    (old / "settings.json").write_text('{"theme": "light"}')
    assert config.load()["theme"] == "dark"
