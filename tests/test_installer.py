"""The installer's work on the apps' settings and on the install folder: a ui.json it cannot use stops nothing, and
uninstall removes only what an install made. Nothing here touches the computer: the steps that would (the
registry, the apps' settings, shortcuts) are stand-ins, and every folder is the test's own."""
import json
import types

import pytest

import choosing
import console
import hookup
import install as I
import pyenv
import system


@pytest.fixture
def ui_json(tmp_path, monkeypatch):
    p = tmp_path / "ui.json"
    monkeypatch.setattr(hookup, "ui_json", lambda host: p)
    return p


@pytest.mark.parametrize("text", ["[1, 2]", '{"settings": []}', '{"settings": {"keymap": 3}}', "{not json"])
def test_ui_json_that_holds_no_settings_is_refused(ui_json, text):
    ui_json.write_text(text)
    with pytest.raises(ValueError):
        hookup.edit_ui_json("ed", host=system.LIGHTCRAFT)
    assert ui_json.read_text() == text


def test_ui_json_set_and_cleared(ui_json):
    ui_json.write_text(json.dumps({"settings": {"theme": "dark", "keymap": {"other": "Ctrl+K"}}}))
    assert hookup.edit_ui_json("C:/AI Remove.exe", host=system.LIGHTCRAFT)
    st = json.loads(ui_json.read_text())["settings"]
    assert st["externalEditor"] == "C:/AI Remove.exe" and st["theme"] == "dark"
    assert st["keymap"] == {"other": "Ctrl+K", hookup.EDIT_COMMAND: hookup.SHORTCUT}
    assert not hookup.edit_ui_json("", remove=lambda editor: False, host=system.LIGHTCRAFT)  # not ours: left
    assert hookup.edit_ui_json("", remove=lambda editor: True, host=system.LIGHTCRAFT)
    st = json.loads(ui_json.read_text())["settings"]
    assert st["externalEditor"] == "" and st["keymap"] == {"other": "Ctrl+K"}


def test_broken_ui_json_leaves_the_app_pending(ui_json, tmp_path, monkeypatch):
    monkeypatch.setattr(hookup, "set_control_port", lambda port, cfg, host: ["set"])
    monkeypatch.setattr(hookup, "lc_request", lambda *a, **k: None)
    monkeypatch.setattr(hookup, "wait_closed", lambda host, yes: True)
    ui_json.write_text("[1]")
    cfg = {}
    state, msg = hookup.configure_lightcraft(tmp_path, cfg, "C:/AI Remove.exe", True, system.LIGHTCRAFT)
    assert state == "pending" and cfg[system.LIGHTCRAFT.key] == "pending" and "ui.json" in msg


# ------------------------------------------------------------------------------------------------ uninstall
@pytest.fixture
def no_system(tmp_path, monkeypatch):
    """uninstall's steps outside the install folder, made harmless."""
    for name in ("unhook", "unset_control_port", "win_project_type", "linux_project_type"):
        monkeypatch.setattr(I, name, lambda *a, **k: None)
    monkeypatch.setattr(I, "output", lambda *a, **k: "")
    monkeypatch.setattr(I, "subprocess", types.SimpleNamespace(Popen=lambda *a, **k: None))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))


def folder(d, names, git=False):
    for name in names:
        p = d / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    if git:
        (d / ".git").mkdir()
    return d


INSTALL = ["airemove.json", "install.log", "venv/python", "models/lama/lama.onnx", "airemove/airemove.py",
           "README.md", "launcher/l.py", "airemove.json.1234.tmp", "uninstall.sh", "tools/bench.py"]


def test_uninstall_refuses_a_folder_that_is_no_install(tmp_path, no_system):
    d = folder(tmp_path / "Documents", ["thesis.docx", "Photos/IMG_1.CR3", "venv/x"])
    with pytest.raises(console.Stop):
        I.uninstall(d, False, True)
    assert sorted(p.name for p in d.iterdir()) == ["Photos", "thesis.docx", "venv"]


def test_uninstall_keeps_the_users_files(tmp_path, no_system):
    d = folder(tmp_path / "AIRemove", INSTALL + ["my notes.txt", "Photos/IMG_2.CR3"])
    I.uninstall(d, False, True)
    assert sorted(p.name for p in d.iterdir()) == ["Photos", "my notes.txt"]


def test_uninstall_removes_an_install_folder_whole(tmp_path, no_system):
    d = folder(tmp_path / "AIRemove", INSTALL)
    I.uninstall(d, False, True)
    assert not d.exists()


def test_uninstall_keeping_the_models(tmp_path, no_system):
    d = folder(tmp_path / "AIRemove", INSTALL)
    I.uninstall(d, True, True)
    assert [p.name for p in d.iterdir()] == ["models"] and (d / "models" / "lama" / "lama.onnx").exists()


def test_uninstall_in_a_clone_keeps_its_code(tmp_path, no_system):
    d = folder(tmp_path / "clone", INSTALL + ["installer/install.py", "mcp/airemove_mcp.py", "AGENTS.md", "notes.md"],
               git=True)
    I.uninstall(d, False, True)
    assert sorted(p.name for p in d.iterdir()) == [".git", "AGENTS.md", "README.md", "airemove", "installer", "mcp",
                                                   "notes.md", "tools"]


# ------------------------------------------------------------------------------------------------ pinned packages
UV_NO_VERSION = """  x No solution found when resolving dependencies:
  `-> Because there is no version of numpy==2.5.4 and you require numpy==2.5.4, we can conclude that your
      requirements are unsatisfiable."""
UV_NETWORK = """error: Failed to fetch: `https://pypi.org/simple/numpy/`
  Caused by: Request failed after 3 retries"""


@pytest.mark.parametrize("text, missing", [
    (UV_NO_VERSION, True),
    ("ERROR: Could not find a version that satisfies the requirement torch==2.9.1", True),
    ("ERROR: No matching distribution found for torch==2.9.1", True),
    (UV_NETWORK, False),
    ("error: failed to write to file: No space left on device (os error 28)", False),
])
def test_pin_missing_told_apart(text, missing):
    assert pyenv.pin_missing(text) == missing


@pytest.fixture
def runs(monkeypatch):
    """console.run answering each call with the next (code, output) of `runs.answers`; the commands in `runs.calls`."""
    state = types.SimpleNamespace(answers=[], calls=[])

    def run(cmd, env=None, check=True, quiet=False, cwd=None):
        state.calls.append(cmd[0])
        code, txt = state.answers.pop(0)
        if check and code:
            raise console.Stop("failed")
        return code, txt

    monkeypatch.setattr(pyenv, "run", run)
    return state


def test_pinned_installed(runs):
    runs.answers = [(0, "Installed 5 packages")]
    pyenv.pinned(["pinned"], ["newest"], {}, "newest instead")
    assert runs.calls == ["pinned"]


def test_newest_only_when_a_pin_does_not_exist_here(runs):
    runs.answers = [(1, UV_NO_VERSION), (0, "ok")]
    pyenv.pinned(["pinned"], ["newest"], {}, "newest instead")
    assert runs.calls == ["pinned", "newest"]


def test_a_network_blip_is_tried_again(runs):
    runs.answers = [(2, UV_NETWORK), (0, "ok")]
    pyenv.pinned(["pinned"], ["newest"], {}, "newest instead")
    assert runs.calls == ["pinned", "pinned"]


def test_a_failing_network_stops_the_install_never_the_newest(runs):
    runs.answers = [(2, UV_NETWORK), (2, UV_NETWORK)]
    with pytest.raises(console.Stop):
        pyenv.pinned(["pinned"], ["newest"], {}, "newest instead")
    assert runs.calls == ["pinned", "pinned"]


# ------------------------------------------------------------------------------------------------ retired models
def models(d):
    for f in ("objectclear/unet/model.safetensors", "lama/lama.onnx"):
        (d / f).parent.mkdir(parents=True, exist_ok=True)
        (d / f).write_text("x")
    return d


def test_retired_model_removed_from_the_installs_own_models(tmp_path):
    d = models(tmp_path / "models")
    choosing.retire_models(d)
    assert sorted(p.name for p in d.iterdir()) == ["lama"]


def test_a_models_folder_chosen_in_settings_keeps_everything(tmp_path, monkeypatch):
    said = []
    monkeypatch.setattr(console.out, "write", said.append)
    d = models(tmp_path / "ComfyUI models")
    choosing.retire_models(d, own=False)
    assert sorted(p.name for p in d.iterdir()) == ["lama", "objectclear"]
    assert len(said) == 1 and str(d / "objectclear") in said[0]


# ------------------------------------------------------------------------------------------- one installer at a time
@pytest.fixture
def other_process():
    """A process that runs while the test needs it (another installer), and one that has ended (a crashed one)."""
    import subprocess
    import sys
    alive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    gone = subprocess.Popen([sys.executable, "-c", "pass"])
    gone.wait()
    yield types.SimpleNamespace(alive=alive.pid, gone=gone.pid)
    alive.kill()
    alive.wait()


def lock_of(d, pid):
    d.mkdir(parents=True, exist_ok=True)
    (d / system.INSTALL_LOCK).write_text(json.dumps({"pid": pid}))


def test_pid_alive(other_process):
    import os
    assert system.pid_alive(os.getpid()) and system.pid_alive(other_process.alive)
    assert not any(system.pid_alive(p) for p in (other_process.gone, None, 0, -1, True, "123"))


def test_a_second_installer_stops_before_touching_anything(tmp_path, other_process):
    d = tmp_path / "AIRemove"
    lock_of(d, other_process.alive)
    (d / "install-status.json").write_text('{"state": "running"}')
    with pytest.raises(console.Stop):
        console.lock_install(d)
    assert json.loads((d / system.INSTALL_LOCK).read_text())["pid"] == other_process.alive
    assert (d / "install-status.json").read_text() == '{"state": "running"}'


def test_a_lock_left_by_a_crashed_installer_is_taken_over(tmp_path, other_process):
    import os
    d = tmp_path / "AIRemove"
    lock_of(d, other_process.gone)
    lock = console.lock_install(d)
    assert json.loads(lock.read_text())["pid"] == os.getpid()
    console.unlock_install(lock)
    assert not lock.exists()


def test_unlock_leaves_another_installers_lock(tmp_path, other_process):
    d = tmp_path / "AIRemove"
    lock_of(d, other_process.alive)
    console.unlock_install(d / system.INSTALL_LOCK)
    assert (d / system.INSTALL_LOCK).exists()


def test_uninstall_waits_for_a_running_install(tmp_path, no_system, other_process):
    d = folder(tmp_path / "AIRemove", INSTALL)
    lock_of(d, other_process.alive)
    with pytest.raises(console.Stop):
        I.uninstall(d, False, True)
    assert (d / "venv" / "python").exists()


# ------------------------------------------------------------------------------------------- the install's settings
def test_an_update_reads_the_installs_settings(tmp_path):
    """Run from an unpacked release package, the installer reads the install's airemove.json, not the package's: the
    programs chosen in Settings are found."""
    d = tmp_path / "AIRemove"
    d.mkdir()
    (d / "airemove.json").write_text('{"app_paths": {"lightcraft": {"app": "D:/Portable/LightCraft.exe"}}}')
    I.use_settings_of(d)
    assert system.CONFIG_FILE == d / "airemove.json"
    assert system.LIGHTCRAFT.chosen() == {"app": "D:/Portable/LightCraft.exe"}
