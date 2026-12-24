"""Rules of CONTRIBUTING.md ("What the code keeps to") that a program can check, on every module."""
import ast
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FILES = [p for d in ("airemove", "installer", "mcp", "tools") for p in sorted((ROOT / d).glob("*.py"))]


def dropped_answers(source):
    """The lines that run commands in the app (lc.run) and drop its answer: a refusal nobody hears of."""
    return [n.lineno for n in ast.walk(ast.parse(source))
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute)
            and n.value.func.attr == "run" and ast.unparse(n.value.func.value).split(".")[-1] == "lc"]


def test_an_answer_of_the_app_is_never_dropped():
    assert dropped_answers("self.lc.run([1])\nr = self.lc.run([1])\nrefused(lc, [1])") == [1]
    assert {p.name: at for p in FILES if (at := dropped_answers(p.read_text(encoding="utf-8")))} == {}


def test_every_name_is_defined():
    """A name used in a branch nobody runs stops the app the day somebody does."""
    pytest.importorskip("pyflakes")
    said = subprocess.run([sys.executable, "-m", "pyflakes", *map(str, FILES)], capture_output=True, text=True,
                          encoding="utf-8").stdout
    assert [line for line in said.splitlines() if "undefined name" in line and "unable to detect" not in line] == []
