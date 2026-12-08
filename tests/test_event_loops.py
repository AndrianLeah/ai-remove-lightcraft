"""The window's and the panel's event loops: an error in one event is shown and the loop goes on (it used to stop
for good, leaving Save and Remove disabled or the panel no longer following the app). No window is opened."""
import queue
import types

import pytest

pytest.importorskip("tkinter")
import panel  # noqa: E402
import ui  # noqa: E402


def window():
    rounds = []
    app = types.SimpleNamespace(closed=False, events=queue.Queue(), seen=[], poll=None,
                                root=types.SimpleNamespace(after=lambda ms, f: rounds.append(ms)),
                                update_progress=lambda: None, panel=types.SimpleNamespace(fit=lambda: None),
                                fit_status=lambda: None)
    app.post = lambda kind, data=None: app.events.put((kind, data))
    app.on_boom = lambda data: 1 / 0
    app.on_fine = lambda data: app.seen.append(data)
    app.on_error = lambda data: app.seen.append(("error", data.splitlines()[-1]))
    return app, rounds


def test_window_shows_the_error_and_goes_on():
    app, rounds = window()
    app.post("boom")
    app.post("fine", 1)
    ui.App.poll(app)
    assert rounds == [120]
    assert app.seen == [1, ("error", "ZeroDivisionError: division by zero")]
    app.post("fine", 2)
    ui.App.poll(app)
    assert rounds == [120, 120] and app.seen[-1] == 2


def test_window_goes_on_when_its_progress_fails():
    app, rounds = window()
    app.update_progress = lambda: [][0]
    with pytest.raises(IndexError):
        ui.App.poll(app)
    assert rounds == [120]


def test_closed_window_stops_polling():
    app, rounds = window()
    app.closed = True
    ui.App.poll(app)
    assert rounds == []


def test_panel_loops_go_on_after_an_error():
    rounds, status = [], {}
    p = types.SimpleNamespace(pump=None, follow=None, root=types.SimpleNamespace(after=lambda ms, f: rounds.append(ms)),
                              status=types.SimpleNamespace(configure=lambda **k: status.update(k)))
    p._pump = lambda: 1 / 0
    p._follow = lambda: [][0]
    panel.Panel.pump(p)
    panel.Panel.follow(p)
    panel.Panel.follow(p)
    assert rounds == [100, 250, 250]
    assert status["text"].startswith("ZeroDivisionError") and status["fg"] == panel.WARN
