"""The two scripts that start the installer: the folder asked for with --dir, however it is written, is the one uv and
Python go to. A stand-in uv says what it was given; nothing is downloaded."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

INSTALLER = Path(__file__).resolve().parent.parent / "installer"
WIN = sys.platform == "win32"


@pytest.fixture
def home(tmp_path):
    """bootstrap(args) -> (the install folder it chose, what it passed to the installer)."""
    bin_ = tmp_path / "path"
    bin_.mkdir()
    if WIN:
        (bin_ / "uv.cmd").write_text("@echo HOME=%AIREMOVE_HOME%\r\n@echo ARGS=%*\r\n")
        cmd = [shutil.which("powershell"), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
               str(INSTALLER / "bootstrap.ps1")]
    else:
        (bin_ / "uv").write_text('#!/bin/sh\necho "HOME=$AIREMOVE_HOME"\necho "ARGS=$*"\n')
        (bin_ / "uv").chmod(0o755)
        cmd = ["sh", str(INSTALLER / "bootstrap.sh")]

    def bootstrap(*args):
        env = dict(os.environ, PATH=f"{bin_}{os.pathsep}{os.environ['PATH']}")
        env.pop("AIREMOVE_HOME", None)
        out = subprocess.run(cmd + list(args), capture_output=True, text=True, env=env, timeout=60).stdout.splitlines()
        return next(x[5:] for x in out if x.startswith("HOME=")), next(x[5:] for x in out if x.startswith("ARGS="))
    return bootstrap


def test_the_folder_asked_for(home, tmp_path):
    d = str(tmp_path / "AI Remove")
    for args in (["--yes", "--dir", d], [f"--dir={d}", "--yes"]):
        where, passed = home(*args)
        assert where == d and "--yes" in passed


@pytest.mark.skipif(not WIN, reason="drives")
def test_a_whole_drive_is_not_the_folder_it_is_in(home):
    """"F:" is the current folder of that drive."""
    root = Path.cwd().anchor
    assert home("--dir", root)[0] == root
