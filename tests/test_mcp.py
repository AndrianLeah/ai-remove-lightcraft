"""The MCP server's checks before it starts the installer: the values a client sends, and how they reach the .cmd
that Explorer runs on Windows. Nothing here starts an installer."""
import pytest

import airemove_mcp as M


def test_token_file_in_a_folder_not_made_yet(tmp_path):
    d = tmp_path / "new install"
    args = M._token_file(d, " hf_FAKE \n")
    assert args[0] == "--hf-token-file" and (d / ".hf-token").read_text() == "hf_FAKE"
    assert M._token_file(d, "") == []


@pytest.mark.parametrize("arg, held", [
    ("--yes", "--yes"),
    ("lama=C:\\models", "lama=C:\\models"),
    ("cpu&calc", '"cpu&calc"'),
    ("a|b>c<d^e", '"a|b>c<d^e"'),
    (r"C:\Users\A B\AIRemove", r'"C:\Users\A B\AIRemove"'),
    ("100%", '"100%%"'),
    ("%PATH%", '"%%PATH%%"'),
    ("", '""'),
])
def test_cmd_argument_held_as_text(arg, held):
    assert M._cmd_arg(arg) == held


@pytest.mark.parametrize("arg", ['a"b', "a\nb", "a\r\nb"])
def test_cmd_argument_that_cannot_be_held(arg):
    with pytest.raises(ValueError):
        M._cmd_arg(arg)


INSTALL = next(t[2] for t in M.TOOLS if t[0] == "install")


def test_allowed_install_values_pass():
    M.check_args(INSTALL, {"accept_licenses": True, "torch": "cpu", "apps": "both", "models": ["lama", "sam3"],
                           "model_dirs": {"lama": "C:/m", "sdxl": "D:/n"}, "install_dir": "C:/AI Remove"})


@pytest.mark.parametrize("bad", [{"torch": "cpu&calc"}, {"apps": "all & del"}, {"models": ["lama", "x&y"]},
                                 {"model_dirs": {"evil": "x"}}])
def test_values_outside_the_schema_are_refused(bad):
    with pytest.raises(ValueError):
        M.check_args(INSTALL, bad)


def test_refused_before_the_tool_runs(monkeypatch):
    monkeypatch.setattr(M, "_launch_installer", lambda *a, **k: pytest.fail("the installer was started"))
    r = M.handle({"method": "tools/call", "params": {"name": "install",
                                                     "arguments": {"accept_licenses": True, "torch": "cpu&calc"}}})
    assert r["isError"] and "torch" in r["content"][0]["text"]
    r = M.handle({"method": "tools/call", "params": {"name": "install", "arguments": ["not", "an", "object"]}})
    assert r["isError"]


@pytest.fixture
def ended_pid():
    import subprocess
    import sys
    p = subprocess.Popen([sys.executable, "-c", "pass"])
    p.wait()
    return p.pid


def test_a_status_whose_installer_is_gone_reads_interrupted(tmp_path, ended_pid):
    import json
    import os
    (tmp_path / "install-status.json").write_text(json.dumps({"state": "running", "step": [3, 7], "pid": ended_pid}))
    assert M.install_status({"install_dir": str(tmp_path)})["status"]["state"] == "interrupted"
    (tmp_path / "install-status.json").write_text(json.dumps({"state": "running", "pid": os.getpid()}))
    assert M.install_status({"install_dir": str(tmp_path)})["status"]["state"] == "running"
    (tmp_path / "install-status.json").write_text(json.dumps({"state": "running"}))  # an older installer's
    assert M.install_status({"install_dir": str(tmp_path)})["status"]["state"] == "running"


def test_no_second_installer_and_no_token_left(tmp_path, monkeypatch):
    import json
    import os
    import subprocess
    import sys
    alive = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"])
    try:
        (tmp_path / "install.lock").write_text(json.dumps({"pid": alive.pid}))
        monkeypatch.setattr(M.subprocess, "Popen", lambda *a, **k: pytest.fail("an installer was started"))
        r = M.install({"accept_licenses": True, "install_dir": str(tmp_path), "hf_token": "hf_FAKE"})
        assert r["started"] is False and str(alive.pid) in r["error"]
        assert not (tmp_path / ".hf-token").exists()
        with pytest.raises(RuntimeError):
            M._launch_installer(["--configure-lightcraft"], tmp_path)
    finally:
        alive.kill()
        alive.wait()
    assert os.path.exists(tmp_path / "install.lock")
