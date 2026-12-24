"""AI Remove's entries in Chromaforge's Photo > Edit In menu (its editors.json): added by the installer next to the user's
own, taken out by uninstall, and never written for a Chromaforge that could not read them."""
import json

import pytest

import console
import folder
import hookup
import system

CF = system.CHROMAFORGE
THEIRS = {"name": "DxO PhotoLab", "app": "C:/DxO.exe", "mode": "sourceFile", "menu": "single", "later": [1, "ù"]}


@pytest.fixture
def said(monkeypatch):
    lines = []
    monkeypatch.setattr(console.out, "write", lines.append)
    return lines


@pytest.fixture
def d(tmp_path):
    exe = folder.launcher_exe(tmp_path / "AIRemove")
    exe.parent.mkdir(parents=True)
    exe.write_text("the app")
    return tmp_path / "AIRemove"


@pytest.fixture
def app(tmp_path, monkeypatch, said):
    """Chromaforge 26.52.1, closed: app.version and app.live change that. Its editors.json."""
    home = tmp_path / "Chromaforge"
    home.mkdir()
    (home / "ui.json").write_text("{}")
    p = home / "editors.json"
    app = type("App", (), {"file": p, "version": "chromaforge-cli 26.52.1\n", "live": None, "asked": []})()

    def request(port, method, params, timeout=10, host=None):
        app.asked.append(params.get("command", method))
        return app.live(method, params) if app.live else None

    monkeypatch.setenv("CHROMAFORGE_CONFIG_DIR", str(home))
    monkeypatch.setenv("CHROMAFORGE_CLI", "chromaforge-cli")
    monkeypatch.setattr(hookup, "output", lambda cmd: app.version if cmd == ["chromaforge-cli", "--version"] else 1 / 0)
    monkeypatch.setattr(hookup, "lc_request", request)
    monkeypatch.setattr(hookup, "lc_running", lambda host: app.live is not None)
    monkeypatch.setattr(hookup, "set_control_port", lambda port, cfg, host: ["set"])
    return app


def setup(d, cfg=None, host=CF):
    cfg = {} if cfg is None else cfg
    hookup.configure_lightcraft(d, cfg, str(folder.launcher_exe(d)), True, host)
    return cfg


def entries(app):
    return json.loads(app.file.read_text(encoding="utf-8"))


def test_the_entries_are_added(app, d):
    setup(d)
    (ours,) = entries(app)
    assert ours["name"] == "AI Remove" and ours["app"] == str(folder.launcher_exe(d))
    assert ours["mode"] == "sourceFile" and ours["menu"] == "actions"  # the photo's own file, as Ctrl+Shift+X
    assert ours["args"] == ["--app", "chromaforge"]
    assert ours["actions"] == [{"label": "Remove…", "args": ["--tab", "remove"]},
                               {"label": "Remove reflections…", "args": ["--tab", "reflect"]}]


def test_the_users_own_entries_stay_as_they_are(app, d):
    app.file.write_text(json.dumps([THEIRS]), encoding="utf-8")
    cfg = setup(d)
    assert entries(app)[0] == THEIRS and [x["name"] for x in entries(app)] == ["DxO PhotoLab", "AI Remove"]
    hookup.unhook(d, cfg, CF, yes=True)
    assert entries(app) == [THEIRS]


def test_an_update_finds_its_entries_there(app, d):
    setup(d)
    before = app.file.stat().st_mtime_ns, app.file.read_bytes()
    setup(d)
    assert (app.file.stat().st_mtime_ns, app.file.read_bytes()) == before


@pytest.mark.parametrize("version", ["chromaforge-cli 26.48.0", "lightcraft-classic-cli 26.45.4", ""])
def test_a_chromaforge_that_cannot_read_them_gets_none(app, d, version):
    """An older one refuses the whole file for a word it does not know: the user's own entries would be gone."""
    app.version = version
    setup(d)
    assert not app.file.exists()


def test_lightcraft_gets_none(app, d, monkeypatch, tmp_path):
    monkeypatch.setenv("LIGHTCRAFT_CONFIG_DIR", str(tmp_path / "LightCraft"))
    setup(d, host=system.LIGHTCRAFT)
    assert not (tmp_path / "LightCraft" / "editors.json").exists()


@pytest.mark.parametrize("program", ["C:/another/venv/Scripts/airemove.exe", ""])
def test_an_entry_of_that_name_that_is_not_ours_is_left(app, d, program):
    theirs = [{"name": "AI Remove", "app": program}]
    app.file.write_text(json.dumps(theirs))
    cfg = setup(d)
    assert entries(app) == theirs
    hookup.unhook(d, cfg, CF, yes=True)
    assert entries(app) == theirs


@pytest.mark.parametrize("text", ["{not json", '{"a": 1}', "[3]"])
def test_a_file_that_is_not_a_list_of_entries_is_left(app, d, said, text):
    app.file.write_text(text)
    cfg = setup(d)
    assert cfg["chromaforge"] == "done" and any("editors.json" in line for line in said)  # the rest goes on
    hookup.unhook(d, cfg, CF, yes=True)
    assert app.file.read_text() == text


def test_a_write_cut_short_leaves_the_users_entries(app, d, monkeypatch):
    app.file.write_text(json.dumps([THEIRS]))
    write = hookup.write_in_place

    def full_disk(p, text):
        write(p, text[:20] if p == app.file else text)
        if p == app.file:
            raise OSError("no space left")

    monkeypatch.setattr(hookup, "write_in_place", full_disk)
    setup(d)
    assert entries(app) == [THEIRS] and [f.name for f in app.file.parent.glob("editors*")] == ["editors.json"]


# ------------------------------------------------------------------------------------------------ with the app open
class Open:
    """The app running: it refuses another external editor, and reads its entries once (`kept`: before ours)."""

    def __init__(self, app, kept=None):
        self.app, self.kept = app, kept

    def __call__(self, method, params):
        if method == "ui.set":
            return {"ok": not params, "result": {"settings": {}}}
        now = self.kept if self.kept is not None else entries(self.app) if self.app.file.exists() else []
        if params["command"] == "editIn.presets":
            return {"ok": True, "result": {"builtin": [], "user": now}}
        if params["command"] == "editIn.deletePreset":
            left = [x for x in now if x["name"] != params["params"]["name"]]
            if left == now:
                return {"ok": False, "error": "no preset"}
            self.app.file.write_text(json.dumps(left))
        return {"ok": True, "result": {}}


def test_an_open_app_has_them_at_once(app, d, said):
    app.live = Open(app)
    setup(d)
    assert [x["name"] for x in entries(app)] == ["AI Remove"]
    assert any("Remove reflections…" in line for line in said) and not any("next start" in line for line in said)


def test_an_open_app_that_read_its_entries_before_is_said_to_need_a_new_start(app, d, said):
    app.live = Open(app, kept=[])
    setup(d)
    assert [x["name"] for x in entries(app)] == ["AI Remove"] and any("next start" in line for line in said)


@pytest.mark.parametrize("kept", [None, []])
def test_uninstall_takes_them_out_of_an_open_app(app, d, kept):
    cfg = setup(d)
    app.live = Open(app, kept)
    hookup.unhook(d, cfg, CF, yes=True)
    assert "editIn.deletePreset" in app.asked and entries(app) == []
