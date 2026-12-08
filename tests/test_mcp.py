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
