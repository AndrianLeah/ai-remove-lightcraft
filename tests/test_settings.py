"""The Settings window: one at a time, over the window it was opened from. No window is opened."""
import types

import pytest

pytest.importorskip("tkinter")
import i18n  # noqa: E402
import settings  # noqa: E402
import uitheme  # noqa: E402


class Top:
    def __init__(self, exists=True):
        self.exists, self.raised = exists, 0

    def winfo_exists(self):
        if self.exists is None:
            raise settings_error()
        return self.exists

    def lift(self):
        self.raised += 1

    deiconify = focus_force = destroy = lambda self: None


def settings_error():
    import tkinter
    return tkinter.TclError("application has been destroyed")


@pytest.fixture
def opened(monkeypatch):
    """settings.open_window with the windows it makes counted."""
    import queue
    import tkinter
    made = []

    def init(self, master, on_change):
        self.top, self.closed, self.tk, self.jobs = Top(), False, tkinter, queue.Queue()
        self.master, self.on_change = master, on_change
        made.append(self)

    monkeypatch.setattr(settings.Window, "__init__", init)
    monkeypatch.setattr(settings, "_OPEN", {})
    return made


def test_the_window_already_open_comes_forward(opened):
    w = settings.open_window("panel")
    assert settings.open_window("panel") is w and w.top.raised == 1 and len(opened) == 1


@pytest.mark.parametrize("exists", [False, None])
def test_a_window_gone_with_its_master_is_opened_again(opened, exists):
    """Closing the panel's full window took its Settings with it: the gear did nothing from then on."""
    settings.open_window("full window").top.exists = exists
    assert settings.open_window("full window") is opened[-1] and len(opened) == 2


def test_from_another_window_it_is_that_windows(opened):
    first = settings.open_window("full window", on_change="its models")
    second = settings.open_window("panel", on_change="the panel's models")
    assert first.closed and second is opened[1] and second.on_change == "the panel's models"


def test_settings_alone_are_sharp(monkeypatch):
    """--settings opens no other window: it asks for the screen's real pixels itself, before the first one."""
    order = []
    monkeypatch.setattr(uitheme, "real_pixels", lambda: order.append("pixels"), raising=False)
    monkeypatch.setattr(settings, "Window", lambda *a: order.append("window") or types.SimpleNamespace(
        top=types.SimpleNamespace(mainloop=lambda: None)))
    settings.run()
    assert order == ["pixels", "window"]


def test_a_number_is_written_one_way(monkeypatch):
    monkeypatch.setattr(i18n, "language", lambda: "it")
    assert uitheme.num is i18n.num and i18n.num(6.8) == "6,8" and i18n.num(8.0) == "8"
