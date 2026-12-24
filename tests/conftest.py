"""pytest for the parts of AI Remove that need no model, no graphics card and no app: numpy, SciPy, Pillow, tifffile
and pytest are enough (Tk for the window's tests). From the repository: python -m pytest tests. CI runs them in its
lint job; the tools/ci_*.py scripts test the installed app end to end."""
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
for folder in ("airemove", "installer", "mcp"):
    sys.path.insert(0, str(ROOT / folder))
os.environ["AIREMOVE_LOG"] = os.devnull  # the app's log: not the repository's work/last-run.log
os.environ["AIREMOVE_LANG"] = "en"  # messages in English, whatever the computer's language
os.environ["AIREMOVE_NO_UPDATE_CHECK"] = "1"

import airemove as A  # noqa: E402
import choosing  # noqa: E402
import computer  # noqa: E402
import console  # noqa: E402
import folder  # noqa: E402
import hookup  # noqa: E402
import install  # noqa: E402
import kept  # noqa: E402
import launchers  # noqa: E402
import pyenv  # noqa: E402
import system  # noqa: E402
import unfinished  # noqa: E402


@pytest.fixture(autouse=True)
def no_commands(monkeypatch):
    """The installer's commands (the registry, launchctl, uv) never run from a test, whichever of its modules asks: this
    computer may have an AI Remove of its own. A test that needs one stands in for it where it is used."""
    def refused(cmd, *a, **k):
        pytest.fail(f"a real command: {cmd}")
    for m in (choosing, computer, console, folder, hookup, install, launchers, pyenv):
        for name in ("output", "run"):
            if hasattr(m, name):
                monkeypatch.setattr(m, name, refused)


@pytest.fixture(autouse=True)
def own_files(tmp_path, monkeypatch):
    """What the app writes in its install folder (airemove.json, work/*.json) goes to the test's own folder."""
    monkeypatch.setattr(system, "CONFIG_FILE", tmp_path / "airemove.json")
    monkeypatch.setattr(kept, "TIMINGS", tmp_path / "timings.json")
    monkeypatch.setattr(kept, "SETTINGS", tmp_path / "settings.json")
    monkeypatch.setattr(A, "UNFINISHED", unfinished.Unfinished())  # each test is a process of its own
