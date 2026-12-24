"""The installer's steps that touch what is the user's: AI Remove still open, the space on each drive, the apps' own
settings, the menu entry, a question nobody answers. Every folder is the test's own; the computer is not touched."""
import json
import shutil
import subprocess
import sys
import time
import types

import pytest

import computer
import console
import folder
import hookup
import install as I
import launchers
import pyenv
import system


def no_answer(*a):
    raise EOFError


@pytest.fixture
def said(monkeypatch):
    lines = []
    monkeypatch.setattr(console.out, "write", lines.append)
    return lines


@pytest.fixture
def install(tmp_path):
    d = tmp_path / "AIRemove"
    exe = folder.launcher_exe(d)
    exe.parent.mkdir(parents=True)
    exe.write_text("the app")
    (d / "airemove.json").write_text("{}")
    return d


# ------------------------------------------------------------------------------------------------ AI Remove still open
@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere a running program's file can be replaced")
def test_a_running_program_is_seen(install):
    exe = folder.launcher_exe(install)
    assert not folder.in_use(exe) and not folder.in_use(install / "none.exe")
    shutil.copyfile(shutil.which("cmd"), exe)
    p = subprocess.Popen([str(exe)], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL)
    try:
        assert folder.in_use(exe)
    finally:
        p.kill()
        p.wait()


@pytest.mark.parametrize("yes, answers", [(True, None), (False, no_answer), (False, lambda *a: "")])
def test_nothing_is_changed_while_airemove_is_open(install, monkeypatch, said, yes, answers):
    monkeypatch.setattr(folder, "in_use", lambda p: p == folder.launcher_exe(install))
    monkeypatch.setattr("builtins.input", answers or (lambda *a: pytest.fail("asked with --yes")))
    monkeypatch.setattr(I, "ask", lambda *a, **k: True)
    monkeypatch.setattr(I, "unhook", lambda *a, **k: pytest.fail("the app's settings were changed"))
    with pytest.raises(console.Stop) as e:
        I.uninstall(install, False, yes)
    assert "AI Remove" in str(e.value) and folder.launcher_exe(install).exists()


def test_the_install_goes_on_once_it_is_closed(install, monkeypatch, said):
    open_for = [True, True, False]
    monkeypatch.setattr(folder, "in_use", lambda p: open_for.pop(0))
    monkeypatch.setattr("builtins.input", lambda *a: "")
    folder.need_closed(install, False)
    assert open_for == []


# ------------------------------------------------------------------------------------------------ the space needed
def test_the_space_is_counted_drive_by_drive(tmp_path, monkeypatch):
    c, e = tmp_path / "c" / "AIRemove", tmp_path / "e" / "models"
    monkeypatch.setattr(computer, "drive", lambda p: "e" if "e" in p.parts else "c")
    monkeypatch.setattr(computer, "gb_free", lambda p: 3.0 if "e" in p.parts else 50.0)
    assert computer.space([(c, 6.0), (e, 9.0), (c / "models", 1.0)]) == [(c, 50.0, 7.0), (e, 3.0, 9.0)]
    assert computer.short_of_space([(c, 50.0, 7.0), (e, 3.0, 9.0)]) == (e, 8.0)
    assert computer.short_of_space([(c, 50.0, 7.0)]) is None
    assert computer.short_of_space([(c, 1.0, 0.0)]) is None  # an update that downloads nothing


@pytest.mark.parametrize("folder", ["Lib/site-packages", "lib/python3.12/site-packages"])
@pytest.mark.parametrize("version, flavour, build, there", [
    ("cuda: Optional[str] = '12.8'", "cuda", "cu128", True), ("cuda: Optional[str] = '12.8'", "cuda", "cu126", False),
    ("cuda: Optional[str] = None", "rocm-win", None, True), (None, "cpu", None, False)])
def test_pytorch_already_there_is_not_counted(install, folder, version, flavour, build, there):
    if version:
        f = install / "venv" / folder / "torch" / "version.py"
        f.parent.mkdir(parents=True)
        f.write_text(f"__version__ = '2.9.1'\n{version}\n")
    assert pyenv.torch_there(install, flavour, build) is there


def test_a_models_folder_on_a_drive_not_there_is_said(tmp_path, monkeypatch):
    """A USB disk chosen for the models, unplugged: the installer looked for the folder above it for ever."""
    monkeypatch.setattr(I.Path, "exists", lambda p: False)
    with pytest.raises(console.Stop) as e:
        computer.gb_free(tmp_path / "models")
    assert "models" in str(e.value)


def test_the_graphics_cards_of_the_control_set_in_use(monkeypatch):
    asked = []
    monkeypatch.setattr(I.system, "system", lambda: "windows")
    monkeypatch.setattr(I.shutil, "which", lambda name: None)
    monkeypatch.setattr(computer, "output", lambda cmd, **k: asked.append(cmd[-1]) or "AMD Radeon RX 7800 XT|17163091968\n")
    assert computer.detect_gpus() == [("amd", "AMD Radeon RX 7800 XT", 16.0)]
    assert "CurrentControlSet" in asked[0] and "ControlSet001" not in asked[0]


# ------------------------------------------------------------------------------------------------ questions
def test_nobody_answering_is_no_consent_to_uninstall(install, monkeypatch, said):
    monkeypatch.setattr("builtins.input", no_answer)
    monkeypatch.setattr(I, "unhook", lambda *a, **k: pytest.fail("uninstalled"))
    I.uninstall(install, False, False)
    assert (install / "airemove.json").exists() and any("--yes" in line for line in said)


def test_nobody_answering_leaves_the_app_pending(monkeypatch):
    monkeypatch.setattr(hookup, "lc_running", lambda host: True)
    monkeypatch.setattr("builtins.input", no_answer)
    assert hookup.wait_closed(system.LIGHTCRAFT, False) is False


# ------------------------------------------------------------------------------------------------ the app's settings
@pytest.fixture
def app(tmp_path, monkeypatch):
    p = tmp_path / "ui.json"
    monkeypatch.setattr(hookup, "ui_json", lambda host: p)
    monkeypatch.setattr(hookup, "lc_request", lambda *a, **k: None)
    monkeypatch.setattr(hookup, "lc_running", lambda host: False)
    monkeypatch.setattr(hookup, "set_control_port", lambda port, cfg, host: ["set"])
    return p


def settings(p):
    return json.loads(p.read_text(encoding="utf-8"))["settings"]


def test_the_editor_the_user_had_comes_back(app, install, said):
    app.write_text(json.dumps({"settings": {"externalEditor": "C:/Photo.exe", "keymap": {hookup.EDIT_COMMAND: "Ctrl+E"}}}))
    ours, cfg = str(folder.launcher_exe(install)), {}
    for __ in range(2):  # an update finds its own editor there: not the one to put back
        assert hookup.configure_lightcraft(install, cfg, ours, True)[0] == "done"
        assert settings(app)["externalEditor"] == ours and settings(app)["keymap"][hookup.EDIT_COMMAND] == hookup.SHORTCUT
    hookup.unhook(install, cfg, yes=True)
    assert settings(app)["externalEditor"] == "C:/Photo.exe" and settings(app)["keymap"][hookup.EDIT_COMMAND] == "Ctrl+E"


def test_an_app_without_an_editor_has_none_again(app, install, said):
    app.write_text('{"settings": {}}')
    cfg = {}
    hookup.configure_lightcraft(install, cfg, str(folder.launcher_exe(install)), True)
    hookup.unhook(install, cfg, yes=True)
    assert settings(app)["externalEditor"] == "" and settings(app)["keymap"] == {}


def test_an_editor_replaced_while_the_app_is_open_is_kept_too(app, install, said, monkeypatch):
    now = {"externalEditor": "C:/Photo.exe", "keymap": {hookup.EDIT_COMMAND: "Ctrl+E"}}

    def live(port, method, params, timeout=10, host=None):
        if method == "ui.set":
            now.update(params.get("settings") or {})
            return {"ok": True, "result": {"settings": now}}
        if params["command"] == "app.setShortcut":
            now["keymap"] = {hookup.EDIT_COMMAND: params["params"]["shortcut"]}
        return {"ok": True, "result": {}}

    monkeypatch.setattr(hookup, "lc_request", live)
    cfg = {}
    hookup.configure_lightcraft(install, cfg, str(folder.launcher_exe(install)), True)
    assert now["externalEditor"] == str(folder.launcher_exe(install)) and now["keymap"][hookup.EDIT_COMMAND] == hookup.SHORTCUT
    hookup.unhook(install, cfg, yes=True)
    assert now == {"externalEditor": "C:/Photo.exe", "keymap": {hookup.EDIT_COMMAND: "Ctrl+E"}}


def test_a_settings_file_cut_short_is_put_back(app, install, monkeypatch, said):
    """It is written in place (a packaged app would not see a new file): a full disk must not empty it."""
    text = json.dumps({"settings": {"theme": "dark", "long": "x" * 500}})
    app.write_text(text)
    monkeypatch.setattr(hookup, "write_in_place", lambda p, t: (p.write_text(t[:20]), no_answer()))
    with pytest.raises(EOFError):
        hookup.edit_ui_json("ours")
    monkeypatch.undo()
    assert app.read_text() == text


def test_a_settings_file_cut_short_by_a_power_cut_is_read_from_its_copy(app, install, said, monkeypatch):
    app.write_text(json.dumps({"settings": {"theme": "dark"}}))
    monkeypatch.setattr(hookup, "write_in_place", lambda p, t: (p.write_text(""), sys.exit(9)))
    monkeypatch.setattr(hookup, "put_back", lambda *a: None)
    with pytest.raises(SystemExit):
        hookup.edit_ui_json("ours")
    monkeypatch.undo()
    monkeypatch.setattr(hookup, "ui_json", lambda host: app)
    hookup.edit_ui_json("ours")
    assert settings(app)["theme"] == "dark" and settings(app)["externalEditor"] == "ours"
    assert sorted(p.name for p in app.parent.glob("ui.json*")) == ["ui.json", "ui.json.before-airemove"]


# ------------------------------------------------------------------------------------------------ airemove.json
def test_what_settings_saved_during_the_install_stays(install):
    (install / "airemove.json").write_text('{"torch": "cpu", "models_dir": "D:/old", "gone": 1}')
    cfg = folder.read_cfg(install)
    cfg["torch"] = "cuda"
    del cfg["gone"]
    (install / "airemove.json").write_text('{"torch": "cpu", "models_dir": "E:/new", "gone": 1, "language": "it"}')
    folder.write_cfg(install, cfg)
    now = json.loads((install / "airemove.json").read_text())
    assert now == {"torch": "cuda", "models_dir": "E:/new", "language": "it"} == cfg
    cfg["models"] = ["lama"]
    folder.write_cfg(install, cfg)
    assert folder.read_cfg(install)["models"] == ["lama"] and folder.read_cfg(install)["models_dir"] == "E:/new"


# ------------------------------------------------------------------------------------------------ files
def test_a_module_an_older_version_had_goes(install, tmp_path, monkeypatch, said):
    package = tmp_path / "package"
    for f in ("airemove/airemove.py", "airemove/new.py"):
        (package / f).parent.mkdir(parents=True, exist_ok=True)
        (package / f).write_text("new")
    for f in ("airemove/airemove.py", "airemove/retired.py", "airemove/notes.txt"):
        (install / f).parent.mkdir(parents=True, exist_ok=True)
        (install / f).write_text("old")
    monkeypatch.setattr(folder, "PKG", package)
    folder.copy_app(install)
    assert sorted(p.name for p in (install / "airemove").iterdir()) == ["airemove.py", "new.py", "notes.txt"]
    assert (install / "airemove" / "airemove.py").read_text() == "new"


def test_a_menu_entry_that_is_not_ours_comes_back(install, tmp_path, monkeypatch, said):
    entry = tmp_path / "applications" / "airemove.desktop"
    entry.parent.mkdir()
    entry.write_text("[Desktop Entry]\nName=Another program\nExec=other %f\n")
    launchers.write_entry(entry, f'[Desktop Entry]\nExec="{folder.launcher_exe(install)}" %f\n', install)
    launchers.write_entry(entry, f'[Desktop Entry]\nExec="{folder.launcher_exe(install)}" %F\n', install)  # an update
    assert "%F" in entry.read_text()
    launchers.remove_entry(entry, tmp_path / "another install")  # not its own: left
    assert "%F" in entry.read_text()
    launchers.remove_entry(entry, install)
    assert "Another program" in entry.read_text() and len(list(entry.parent.iterdir())) == 1


def test_uninstall_says_where_the_models_chosen_in_settings_stay(install, tmp_path, monkeypatch, said):
    models = tmp_path / "My models"
    (models / "lama").mkdir(parents=True)
    (install / "airemove.json").write_text(json.dumps({"models_dir": str(models)}))
    for name in ("unhook", "unset_control_port", "win_project_type", "linux_project_type"):
        monkeypatch.setattr(I, name, lambda *a, **k: None)
    monkeypatch.setattr(I, "output", lambda *a, **k: "")
    monkeypatch.setattr(I, "subprocess", types.SimpleNamespace(Popen=lambda *a, **k: None))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg"))
    I.uninstall(install, False, True)
    assert models.exists() and any(str(models) in line for line in said)


@pytest.mark.skipif(sys.platform != "win32", reason="elsewhere what is in use is removed at once")
def test_what_is_in_use_goes_once_it_is_free(install, tmp_path, monkeypatch, said):
    """The MCP server that asked for the uninstall may run on the install's own Python: one try left gigabytes there."""
    for name in ("unhook", "unset_control_port", "win_project_type", "output"):
        monkeypatch.setattr(I, name, lambda *a, **k: "")
    monkeypatch.setattr(I, "REMOVE_EVERY", 1)
    monkeypatch.setattr("tempfile.tempdir", str(tmp_path))
    held = install / "venv" / "held.pyd"
    with open(held, "w"):
        I.uninstall(install, False, True)
        time.sleep(1.5)  # a try goes by
        assert held.exists() and any("in use" in line for line in said)
    end = time.time() + 8
    while (install.exists() or list(tmp_path.glob("*.cmd"))) and time.time() < end:
        time.sleep(0.1)
    assert not install.exists() and not list(tmp_path.glob("*.cmd"))


# ------------------------------------------------------------------------------------------------ macOS
@pytest.mark.parametrize("text, script", [
    ("/Users/x/AI Remove", '"/Users/x/AI Remove"'),
    ("/a/Removè D'Angelo", '"/a/Remov" & (character id 232) & " D\'Angelo"'),
    ('a"b\\c', '"a\\"b\\\\c"'), ("日本", '(character id 26085) & (character id 26412)'), ("", '""')])
def test_an_applescript_text_is_plain_ascii(text, script):
    """osacompile may take a script's bytes as MacRoman: an accent in the install folder would name another folder."""
    assert launchers.applescript_text(text) == script and script.isascii()
