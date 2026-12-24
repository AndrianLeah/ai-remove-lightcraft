"""The MCP server's checks before it starts the installer: the values a client sends, and how they reach the .cmd
that Explorer runs on Windows. Nothing here starts an installer."""
import json
import subprocess
import sys
import threading
import time

import pytest

import airemove_mcp as M
import system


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


# ------------------------------------------------------------------------------------------------ answering
def call(i, name, **arguments):
    return {"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": {"name": name, "arguments": arguments}}


def served(monkeypatch, messages, **tools):
    """The replies to messages, in the order they came, with these tools' work replaced."""
    monkeypatch.setattr(M, "TOOLS", [(n, d, s, tools.get(n, f), ro) for n, d, s, f, ro in M.TOOLS])
    replies = []
    M.serve((json.dumps(m) for m in messages), replies.append)
    return replies


def test_a_long_removal_holds_no_other_answer(monkeypatch):
    """A removal takes minutes: ping and install_status waited for it, and a client gave the server up."""
    others = threading.Event()

    def removal(a):
        assert others.wait(10), "nothing else was answered meanwhile"
        return {"ok": True}

    def status(a):
        others.set()
        return {"status": "running"}

    replies = served(monkeypatch, [call(1, "remove_with_masks"), {"jsonrpc": "2.0", "id": 2, "method": "ping"},
                                   call(3, "install_status")], remove_with_masks=removal, install_status=status)
    assert [r["id"] for r in replies] == [2, 3, 1] and not any(r["result"].get("isError") for r in replies)


def test_two_removals_take_turns(monkeypatch):
    busy = []

    def removal(a):
        busy.append(1)
        time.sleep(0.05)
        assert len(busy) == 1
        busy.pop()
        return {"ok": True}

    replies = served(monkeypatch, [call(i, "remove_with_masks") for i in range(3)], remove_with_masks=removal)
    assert [r["id"] for r in replies] == [0, 1, 2] and not any(r["result"]["isError"] for r in replies)


def test_what_cannot_be_answered_stops_nothing(monkeypatch):
    replies = served(monkeypatch, [{"id": 1, "method": "no/such"}, {"method": "notifications/initialized"},
                                   call(2, "no_such_tool"), {"id": 3, "method": "ping"}, [1], "text"])
    assert {r["id"]: "error" in r for r in replies} == {1: True, 2: True, 3: False}


@pytest.mark.parametrize("asked, spoken", [("2025-06-18", "2025-06-18"), ("2024-11-05", "2024-11-05"),
                                           ("1999-01-01", M.PROTOCOL), (None, M.PROTOCOL)])
def test_only_a_protocol_it_speaks_is_agreed(asked, spoken):
    r = M.handle({"method": "initialize", "params": {"protocolVersion": asked}})
    assert r["protocolVersion"] == spoken


# ------------------------------------------------------------------------------------------------ the app's runs
def test_a_run_that_takes_too_long_ends_with_all_it_started(tmp_path):
    """On Windows the venv's python.exe starts the real one: ending it alone left that running, and the server
    waited for its output for ever."""
    beat = tmp_path / "beat"
    child = f"import time\nwhile True: open({str(beat)!r}, 'a').write('.'); time.sleep(0.05)"
    parent = f"import subprocess, sys; subprocess.run([sys.executable, '-c', {child!r}])"
    t0 = time.time()
    with pytest.raises(subprocess.TimeoutExpired):
        M.finished([sys.executable, "-c", parent], 2)
    assert time.time() - t0 < 12 and beat.exists()
    time.sleep(0.3)
    size = beat.stat().st_size
    time.sleep(0.5)
    assert beat.stat().st_size == size


def test_a_run_does_not_read_the_protocol(tmp_path):
    r = M.finished([sys.executable, "-c", "import sys; print(repr(sys.stdin.read())); sys.exit(3)"], 30)
    assert (r.returncode, r.stdout.strip()) == (3, "''")


# ------------------------------------------------------------------------------------------------ a photo's project
def test_the_project_of_a_result_is_its_originals(tmp_path):
    import zipfile
    for name in ("IMG [9].CR3", "IMG [9].jpg", "IMG [9]-AIRemove.jpg"):
        (tmp_path / name).write_bytes(b"x")
    for name, label in (("IMG [9].CR3", "the RAW's"), ("IMG [9].jpg", "the picture's")):
        with zipfile.ZipFile(tmp_path / f"{name}.airemove", "w") as z:
            z.writestr("project.json", json.dumps({"removals": [{"id": 1, "chosen": 0, "variants": [{"label": label}]}]}))
    r = M.project_info({"raw_path": str(tmp_path / "IMG [9]-AIRemove.jpg")})
    assert r["removals"][0]["chosen"] == "the picture's"


# ------------------------------------------------------------------------------------------------ the guide
def test_the_guide_names_the_buttons_as_the_window_does(monkeypatch):
    import i18n
    for name in ("_lang", "_catalog"):  # put back at the end
        monkeypatch.setattr(i18n, name, getattr(i18n, name))
    for lang, button in (("en", "Original"), ("it", "Originale")):
        i18n.set_language(lang)
        assert f'hold "{button}"' in M.guide({"topic": "use"})
    assert f"port is {system.LIGHTCRAFT.default_port} " in M.guide({"topic": "troubleshoot"})
