"""The installer's console: what it says (install.log, install-status.json), asks and runs; one installer at a time in a
folder."""
import atexit
import json
import os
import shutil
import subprocess
import sys
import time

import system
from i18n import _

VERSION = system.VERSION


class Out:
    """Console + install.log + install-status.json (the MCP server polls the last two)."""

    def __init__(self):
        self.log_file = None
        self.status_file = None
        self.step = (0, 7)
        try:
            sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    def attach(self, d):
        d.mkdir(parents=True, exist_ok=True)
        lock_install(d)  # before the log and the status: another installer's stay its own
        self.log_file = d / "install.log"
        self.status_file = d / "install-status.json"

    def write(self, text):
        print(text, flush=True)
        self.note(text)

    def note(self, text):
        """To the log only (what the user typed is on the screen already)."""
        if self.log_file:
            with open(self.log_file, "a", encoding="utf-8") as f:
                f.write(text + "\n")

    def status(self, state, message="", **extra):
        """install-status.json, replaced whole: a reader never sees half of it. On Windows the replace fails while
        another program has the file open (the MCP server's install_status, a Get-Content poll; sharing delete does not
        help): tried again for half a second, then left for the next status — install.log has everything."""
        if self.status_file:
            data = {"state": state, "step": list(self.step), "message": message, "version": VERSION,
                    "updated": time.strftime("%Y-%m-%d %H:%M:%S"), "pid": os.getpid(), **extra}
            tmp = self.status_file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
            for __ in range(10):
                try:
                    os.replace(tmp, self.status_file)
                    return
                except PermissionError:
                    time.sleep(0.05)

    def title(self, n, text):
        self.step = (n, 7)
        self.write(f"\n[{n}/7] {text}")
        self.status("running", text)


out = Out()


class Stop(Exception):
    pass


def ask(question, default=True, yes=False, nobody="default"):
    """A yes/no question. nobody: what it means that there is nobody to answer (no terminal)."""
    if yes:
        return default
    hint = _("[Y/n]") if default else _("[y/N]")
    while True:
        try:
            a = input(f"{question} {hint} ").strip().lower()
        except EOFError:
            return default if nobody == "default" else nobody
        if not a:
            return default
        if a[0] in "ysj":  # yes / sì / ja
            return True
        if a[0] == "n":
            return False


def run(cmd, env=None, check=True, quiet=False, cwd=None):
    """Run a command, its output going to the console and the log; returns (code, output)."""
    if not quiet:
        out.write("  $ " + " ".join(str(c) for c in cmd))
    p = subprocess.Popen([str(c) for c in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env, cwd=cwd,
                         text=True, encoding="utf-8", errors="replace")
    lines = []
    for line in p.stdout:
        line = line.rstrip()
        lines.append(line)
        if not quiet:
            out.write("    " + line)
    code = p.wait()
    if check and code:
        raise Stop(_("the command failed ({code}): {command} …", code=code, command=" ".join(str(c) for c in cmd[:4]))
                   + "\n" + "\n".join(lines[-15:]))
    return code, "\n".join(lines)


def another_install(d, pid):
    return Stop(_("Another installation is running in {dir} (process {pid}): wait until it ends, or close its window.",
                  dir=d, pid=pid))


def lock_install(d):
    """install.lock in the install folder d, this installer's (made whole or not at all: two starting at once cannot
    both have it), or Stop when another installer runs there. A lock its installer left (a closed window, a crash) is
    taken over. Removed when this installer ends (unlock_install)."""
    lock = d / system.INSTALL_LOCK
    for __ in range(3):
        try:
            fd = os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            pid = system.install_running(d)
            if pid:
                raise another_install(d, pid)
            try:
                lock.unlink()  # its installer is gone
            except FileNotFoundError:
                pass
            continue
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"pid": os.getpid(), "started": time.strftime("%Y-%m-%d %H:%M:%S")}, f)
        atexit.register(unlock_install, lock)
        return lock
    raise another_install(d, system.install_running(d) or "?")


def unlock_install(lock):
    """The lock removed, when it is still this installer's."""
    try:
        if json.loads(lock.read_text(encoding="utf-8")).get("pid") == os.getpid():
            lock.unlink()
    except (OSError, ValueError, AttributeError):
        pass


def output(cmd, timeout=30):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8",
                              errors="replace").stdout
    except (OSError, subprocess.SubprocessError):
        return ""


def para(text, first="  ", rest="    "):
    """A paragraph wrapped to the console."""
    import textwrap
    width = max(60, min(shutil.get_terminal_size((100, 20)).columns, 110) - 1)
    out.write(textwrap.fill(text, width, initial_indent=first, subsequent_indent=rest))


def prompt(text):
    try:
        a = input(text).strip()
    except EOFError:
        a = ""
    out.note(text + a)
    return a
