"""The window's and the panel's event loops: an error in one event is shown and the loop goes on (it used to stop
for good, leaving Save and Remove disabled or the panel no longer following the app). No window is opened."""
import queue
import types

import numpy as np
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
    app.on_error = lambda data: app.seen.append(("error", data))
    return app, rounds


def test_window_shows_the_error_and_goes_on():
    app, rounds = window()
    app.post("boom")
    app.post("fine", 1)
    ui.App.poll(app)
    assert rounds == [120]
    assert app.seen[0] == 1 and app.seen[1][0] == "error"
    assert "ZeroDivisionError: division by zero" in app.seen[1][1]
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


# ------------------------------------------------------------------------------------------------ SAM 3's worker
class Sam:
    def __init__(self, error=None):
        self.error = error

    def click(self, x, y):
        if self.error:
            raise self.error
        return np.ones((4, 4), bool), "logit"


def sam_window(monkeypatch, sam=None, load_error=None, jobs=()):
    import threading
    freed = []
    monkeypatch.setattr(ui.engines, "available", lambda: {"sam3": True})
    monkeypatch.setattr(ui.engines, "_free_gpu", lambda: freed.append(True))
    posted = []

    def load_sam():
        if load_error:
            raise load_error

    app = types.SimpleNamespace(clicks=queue.Queue(), base_ready=threading.Event(), posted=posted, freed=freed,
                                s=types.SimpleNamespace(base="photo", load_sam=load_sam, get_sam=lambda: sam),
                                preload_sdxl=lambda: None)
    app.post = lambda kind, data=None: posted.append((kind, data))
    app.base_ready.set()
    app.drawn = app.base_ready
    for job in list(jobs) + [("exit",)]:
        app.clicks.put(job)
    ui.App.sam_worker(app)
    return app


def test_sam_out_of_memory_on_a_click_is_said_plainly(monkeypatch):
    app = sam_window(monkeypatch, Sam(RuntimeError("HIP out of memory. Tried to allocate 1.00 GiB")),
                     jobs=[("new", 10, 20), ("new", 11, 21)])
    errors = [d for k, d in app.posted if k == "error"]
    assert ("sam_ready", None) in app.posted and len(errors) == 2 and app.freed == [True, True]
    assert all(e.startswith("SAM 3 ran out of graphics memory") and "Traceback" not in e for e in errors)


def test_other_sam_errors_keep_their_traceback(monkeypatch):
    app = sam_window(monkeypatch, Sam(ValueError("a bug")), jobs=[("new", 10, 20)])
    (error,) = [d for k, d in app.posted if k == "error"]
    assert "ValueError: a bug" in error and app.freed == []


def test_a_click_that_works(monkeypatch):
    app = sam_window(monkeypatch, Sam(), jobs=[("new", 10, 20)])
    assert [k for k, __ in app.posted] == ["sam_ready", "obj"]


def test_sam_that_cannot_start_leaves_the_brush(monkeypatch):
    app = sam_window(monkeypatch, load_error=RuntimeError("CUDA out of memory."))
    (no_sam, why), (error, said) = app.posted
    assert no_sam == "no_sam" and error == "error" and why == said and "Brush" in why and "memory" in why
