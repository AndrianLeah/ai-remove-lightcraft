"""An install folder: what goes there and where, its airemove.json, whether its AI Remove is open."""
import copy
import json
import re
import shutil
import time
from pathlib import Path

import system
from i18n import _
from console import Stop, out

PKG = Path(__file__).resolve().parent.parent  # the unzipped package (or the install itself, for repairs)


def in_use(program):
    """Whether a program runs from this file. Windows then refuses to write it — an antivirus reading it does for a
    moment, hence more than one look; elsewhere the file of a running program can be replaced: never."""
    if system.system() != "windows" or not program.exists():
        return False
    for __ in range(4):
        try:
            with open(program, "r+b"):
                return False
        except PermissionError:
            time.sleep(0.25)
    return True


def need_closed(d, yes):
    """Stop while AI Remove runs from d: on Windows its files could be neither replaced nor removed, and the step would
    end half way. The user is asked to close it, up to three times (never with --yes)."""
    tries = 0
    while in_use(launcher_exe(d)):
        try:
            if yes or tries >= 3:
                raise EOFError
            input("  " + _("AI Remove is open: close it (its window and its panel), then press Enter… "))
        except EOFError:
            raise Stop(_("AI Remove is open: close it (its window and its panel), then start again. Nothing was "
                         "changed.")) from None
        tries += 1


COPY = ["airemove", "mcp", "installer", "assets", "README.md", "README.it.md", "GUIDE.md", "GUIDE.it.md", "AGENTS.md",
        "THIRD-PARTY-NOTICES.md", "LICENSE.txt"]


def copy_app(d):
    if d.resolve() == PKG.resolve():
        out.write("  " + _("installing in the package folder (no copy)"))
        return
    for name in COPY:
        src = PKG / name
        if not src.exists():
            continue
        dst = d / name
        if src.is_dir():
            shutil.copytree(src, dst, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            for f in dst.rglob("*.py"):  # a module only an older version had: it could be taken for another's
                if not (src / f.relative_to(dst)).exists() and not (d / ".git").exists():
                    f.unlink()
        else:
            shutil.copy2(src, dst)
    out.write("  " + _("app copied to {dir}", dir=d))


def venv_python(d):
    return d / "venv" / ("Scripts/python.exe" if system.system() == "windows" else "bin/python")


def models_root(d, cfg):
    """The install's models folder: <install>/models, or the one chosen since in AI Remove's Settings window
    (airemove.json "models_dir": model_files.models_dir), where the missing models are downloaded too."""
    return Path(cfg["models_dir"]) if cfg.get("models_dir") else d / "models"


def launcher_exe(d):
    return d / "venv" / ("Scripts/airemove.exe" if system.system() == "windows" else "bin/airemove")


KEPT = ".before-airemove"  # what had the name of one of our files, kept next to it until uninstall


class Cfg(dict):
    """airemove.json, with what it held when it was `read`: write_cfg changes only what the installer changed since."""

    def __init__(self, data):
        super().__init__(data)
        self.read = copy.deepcopy(data)


def _cfg_now(d):
    try:
        data = json.loads((d / "airemove.json").read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def read_cfg(d):
    return Cfg(_cfg_now(d))


def write_cfg(d, cfg):
    """What the installer changed in cfg since it read it, into the file as it is now: an installation takes up to an
    hour, and the Settings window may have saved there meanwhile. cfg becomes what is written."""
    now = _cfg_now(d)
    for k in set(cfg.read) - set(cfg):
        now.pop(k, None)
    now.update({k: v for k, v in cfg.items() if k not in cfg.read or cfg.read[k] != v})
    system.write_json(d / "airemove.json", now, indent=1, ensure_ascii=False)  # whole: the app may be reading it
    cfg.clear()
    cfg.update(now)
    cfg.read = copy.deepcopy(now)


# what an install puts in its folder, and what older versions put there; with the code (COPY, and the rest of the
# package where it was installed in the unpacked package) unless the folder is a clone of the repository. Anything
# else in the folder is the user's and stays
MADE = {"venv", "python", "bin", "models", "work", "launcher", "airemove.json", "install.log", "install-status.json",
        "install-status.tmp", "install.lock", "run-installer.cmd", ".hf-token", "Uninstall AI Remove.cmd",
        "Uninstall AI Remove.command", "uninstall.sh", "airemove-flatpak.sh", "60-lightcraft-control.conf"}
CODE = set(COPY) | {"tools", "CONTRIBUTING.md", "SECURITY.md", "Install on Windows.cmd", "Install on Mac.command",
                    "Install on Linux.sh"}


def made_here(d, item):
    """Whether item in the install folder d is the install's own: uninstall removes those only."""
    if item.name in CODE:
        return not (d / ".git").exists()
    return item.name in MADE or re.fullmatch(r"(airemove\.json|install-status\.json)\.\d+\.tmp", item.name) is not None
