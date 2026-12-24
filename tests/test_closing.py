"""Closing the panel or the window: never in the middle of something that would leave the app's photo changed or a file
half written; what was chosen and not saved is asked about; a failed save closes nothing."""
import threading
import time

import pytest

pytest.importorskip("tkinter")
import airemove as A  # noqa: E402
import panel  # noqa: E402
import rig  # noqa: E402
import ui  # noqa: E402

DEVELOP = {"crop": {"rect": [0.1, 0.1, 0.8, 0.8]}, "optics": {"lens_profile": True}, "geometry": {}, "masks": []}


class App:
    """The app's channel: `ran` holds the commands; `gate` holds the first export until it is set; `fails` names the
    commands that answer with an error, that many times."""
    name = "LightCraft"

    def __init__(self, gate=None, fails=None):
        self.ran, self.gate, self.fails, self.reached = [], gate, dict(fails or {}), threading.Event()

    def run(self, cmds):
        out = []
        for c in cmds:
            self.ran.append((c["command"], c["params"]))
            if c["command"] == "app.export" and self.gate is not None:
                self.reached.set()
                self.gate.wait(5)
            left = self.fails.get(c["command"], 0)
            if left:
                self.fails[c["command"]] = left - 1
            out.append({"ok": False, "error": "busy"} if left else {"ok": True, "result": {}})
        return out


def put_back(lc):
    """Whether the photo's own crop was the last one the app was given."""
    crops = [p["settings"].get("crop") for c, p in lc.ran if c == "develop.merge"]
    return bool(crops) and crops[-1] == DEVELOP["crop"]


@pytest.fixture
def pan(monkeypatch, tmp_path):
    p = rig.make_panel(monkeypatch)
    monkeypatch.setattr(A, "panel_link", lambda host: tmp_path / "no-panel.json")
    p.asked, p.answer = [], True
    monkeypatch.setattr(panel.messagebox, "askyesno", lambda t, q, **k: p.asked.append(q) or p.answer)
    return p


# ------------------------------------------------------------------------------------------------ the panel
def test_the_panel_waits_until_the_apps_photo_is_put_back(pan):
    gate = threading.Event()
    lc = App(gate)
    pan.busy = True
    t = threading.Thread(target=A.render_neutral, args=(lc, 1, {"develop": DEVELOP}, "base.png"))
    t.start()
    lc.reached.wait(5)
    pan.close()
    pan.root.turn(0.1)
    assert not pan.root.destroyed and not put_back(lc)
    gate.set()
    pan.root.turn()
    t.join()
    assert pan.root.destroyed and put_back(lc)


def test_the_panel_waits_for_a_save(pan, monkeypatch, tmp_path):
    s = pan.sessions[1] = rig.photo(monkeypatch)
    gate, started, written = threading.Event(), threading.Event(), []

    def write_all():
        started.set()
        gate.wait(5)
        written.append(True)
        return tmp_path / "x.dng", 5, False

    s.write_all = write_all
    pan.photo = (1, "IMG_1.CR3", [], None, True)
    pan.update_buttons = lambda: None
    threading.Thread(target=pan.worker, daemon=True).start()
    pan.save()
    started.wait(5)
    pan.close(ask=False)
    pan.root.turn(0.1)
    assert not pan.root.destroyed
    gate.set()
    pan.root.turn()
    assert pan.root.destroyed and written == [True]


def test_an_app_that_does_not_answer_does_not_hold_the_panel_open(pan, monkeypatch):
    never = threading.Event()
    pan.layout_before = {"path": "mine.png", "show": True}
    pan.lc.call = lambda *a: never.wait(20)
    monkeypatch.setattr(panel, "LEAVE_WAIT", 0.2, raising=False)
    t0 = time.time()
    pan.close()
    assert time.time() - t0 < 0.15  # the panel's own thread never waits for the app
    pan.root.turn(3)
    assert pan.root.destroyed and pan.root.hidden
    never.set()


# ------------------------------------------------------------------------------------------------ the photo put back
def test_putting_the_photo_back_is_tried_again(monkeypatch):
    lc = App(fails={"mask.adjust": 0})
    dev = dict(DEVELOP, masks=[{"id": 3, "name": "Remove", "adjust": {"exposure": 0.5}}])
    real, seen = lc.run, []

    def run(cmds):
        out = real(cmds)
        for c, r in zip(cmds, out):  # the first attempt to put the development back fails
            if c["command"] == "develop.merge" and "crop" in c["params"]["settings"]:
                seen.append(1)
                if len(seen) == 1:
                    r.update(ok=False, error="busy")
        return out

    lc.run = run
    A.render_neutral(lc, 1, {"develop": dev}, "base.png", dev["masks"], "mask.png")
    assert len(seen) == 2 and put_back(lc)


def test_a_photo_that_cannot_be_put_back_is_said(monkeypatch):
    lc = App()
    real = lc.run

    def run(cmds):
        out = real(cmds)
        for c, r in zip(cmds, out):
            if c["command"] == "develop.merge" and "crop" in c["params"]["settings"]:
                r.update(ok=False, error="the photo is gone")
        return out

    lc.run = run
    with pytest.raises(A.Fail) as e:
        A.render_neutral(lc, 1, {"develop": DEVELOP}, "base.png")
    assert "the photo is gone" in str(e.value) and "History" in str(e.value)


# ------------------------------------------------------------------------------------------------ the window
@pytest.fixture
def exits(monkeypatch):
    out = []
    monkeypatch.setattr(A.system, "hard_exit", lambda code=0: out.append(code))
    return out


def test_the_window_waits_for_the_project_being_saved(monkeypatch, exits, tmp_path):
    s = rig.photo(monkeypatch, path=tmp_path / "IMG_1.jpg")
    gate, started, saved = threading.Event(), threading.Event(), []

    def slow(session):
        started.set()
        gate.wait(5)
        saved.append(True)

    monkeypatch.setattr(A.project, "save", slow)
    s.save_project = lambda: A.Session.save_project(s)
    w = rig.make_window(s, monkeypatch)
    ui.App.autosave(w)
    w.quit()
    w.root.turn(0.1)
    assert exits == []
    gate.set()
    w.root.turn()
    assert exits == [0] and saved == [True]


def test_an_error_elsewhere_does_not_end_a_save(monkeypatch):
    w = rig.make_window(rig.photo(monkeypatch), monkeypatch, writing=True, quit_after_save=True)
    w.on_error("SAM 3 ran out of graphics memory")
    w.root.turn(until=lambda: w.errors)
    assert w.writing and w.quit_after_save and w.errors


def failing_save(monkeypatch, **more):
    s = rig.photo(monkeypatch)
    s.info = {"file_name": "IMG_1.CR3"}

    def full():
        raise A.Fail("disk full")

    s.write_all = full
    w = rig.make_window(s, monkeypatch, **more)
    w.jobs.put(("save",))
    w.jobs.put(("exit",))
    w.writing = True
    w.on_close = lambda app: None
    w.worker()
    for kind, data in rig.events(w):
        if "error" in kind:
            getattr(w, "on_" + kind)(data)
    return w


def test_a_failed_save_closes_nothing_later(monkeypatch):
    w = failing_save(monkeypatch, quit_after_save=True, open_after_save="other.jpg")
    w.root.turn(until=lambda: w.errors)
    assert w.errors == ["disk full"] and not w.writing
    assert not w.quit_after_save and w.open_after_save is None


# ------------------------------------------------------------------------------------------------ saved or not
def test_a_variant_chosen_during_a_save_is_not_saved(monkeypatch, tmp_path):
    s = rig.photo(monkeypatch, standalone=True, path=tmp_path / "IMG_1.jpg")
    r = s.removals[0]
    s.ensure_area = s.working_cfa = lambda *a: None
    w = rig.make_window(s, monkeypatch)
    s.raw = rig.Raw(during=lambda: setattr(r, "chosen", 1))
    w.on_saved(s.write_all())
    assert w.dng_dirty
    s.raw = rig.Raw()
    w.on_saved(s.write_all())
    assert not w.dng_dirty


def test_the_panels_unsaved_variant_stays_so_through_the_window(pan, monkeypatch, tmp_path):
    s = pan.sessions[1] = rig.photo(monkeypatch, standalone=True, path=tmp_path / "IMG_1.jpg")
    s.ensure_area = s.working_cfa = lambda *a: None
    s.raw = rig.Raw()
    s.write_all()
    s.removals[0].chosen = 1  # in the panel, after its save
    w = rig.make_window(s, monkeypatch)
    pan.window = w
    for name in ("set_mode", "select_removal", "sync_cur", "bind_wheel"):
        setattr(pan, name, lambda *a: None)
    pan.mode, pan.models_for, pan.prompt_text, pan.prompt_mode = "remove", lambda m: [], {}, None
    pan.count = type("Count", (), {"set": lambda self, n: None})()
    w.tab, w.cur, w.prompt_text, w.prompt_mode, w.model_key = "remove", None, {}, None, lambda: "lama"
    w.count = type("Count", (), {"get": lambda self: "1"})()
    pan.window_closed(w)
    assert pan.unsaved() == [s]


def test_what_a_project_brought_back_is_not_unsaved(pan, monkeypatch):
    """Reopened, nothing changed: it is in the photo's project, the panel's closing loses nothing."""
    s = pan.sessions[1] = rig.photo(monkeypatch)
    s.remember_saved()
    assert pan.unsaved() == []
    s.removals[0].chosen = 1
    assert pan.unsaved() == [s]


