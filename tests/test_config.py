"""The JSON files several programs share (airemove.json, work/settings.json, work/timings.json): written whole, and an
airemove.json that cannot be read never written over."""
import json
import sys
from pathlib import Path

import pytest

import airemove as A
import system


def test_write_json_replaces_the_file_whole(tmp_path):
    p = tmp_path / "a.json"
    p.write_text('{"old": true, "long": "' + "x" * 1000 + '"}')
    system.write_json(p, {"new": 1}, indent=1)
    assert json.loads(p.read_text()) == {"new": 1}
    assert [f.name for f in tmp_path.iterdir()] == ["a.json"]


def test_save_config_changes_only_its_keys():
    system.save_config(app_paths={"lightcraft": {"app": "L"}}, models_dir="M", model_paths={"lama": "F"})
    system.save_config(models_dir=None, model_paths={"lama": "G"})
    assert system.config() == {"app_paths": {"lightcraft": {"app": "L"}}, "model_paths": {"lama": "G"}}


@pytest.mark.parametrize("broken", ['{"app_paths": {"lightcraft"', "[1, 2]", '"text"'])
def test_save_config_never_writes_over_a_file_it_cannot_read(broken):
    system.CONFIG_FILE.write_text(broken)
    with pytest.raises(OSError):
        system.save_config(models_dir="X")
    assert system.CONFIG_FILE.read_text() == broken


def test_window_settings_and_timings():
    A.remember("model", "lama")
    A.remember("variants", 3)
    assert A.setting("model") == "lama" and A.setting("variants") == 3 and A.setting("none", 7) == 7
    A.measured("save", 4.0)
    A.measured("save", 2.0)
    assert A.expected("save") == 3.0


def test_every_module_has_a_name_of_its_own():
    """The app's, the installer's and the MCP server's folders are on one path in Settings and in the server: of two
    modules with one name, one would be taken for the other."""
    root = Path(system.__file__).resolve().parent.parent
    names = [p.stem for d in ("airemove", "installer", "mcp") for p in (root / d).glob("*.py")]
    assert sorted(names) == sorted(set(names)) and not set(names) & set(sys.stdlib_module_names)
