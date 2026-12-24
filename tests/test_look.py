"""The look: which button is yellow, the next step (uitheme.next_step), in the window and in the panel."""
import types

import pytest

import rig
import ui
import uitheme


@pytest.mark.parametrize("act, waiting, unsaved, busy, step", [
    (True, True, True, False, "act"),  # one at a time, the first that can be taken
    (True, False, False, True, "act"),  # a selection made while variants are being made: queued after them
    (False, True, True, False, "part"),
    (False, False, True, False, "save"),
    (False, False, True, True, None),  # at work: nothing to press but Stop
    (False, False, False, False, None)])
def test_one_next_step(act, waiting, unsaved, busy, step):
    assert uitheme.next_step(act, waiting, unsaved, busy) == step


class Btn:
    def __init__(self, state="normal"):
        self.state, self.kind = state, None

    def __getitem__(self, key):
        return self.state

    def configure(self, **k):
        self.state = k.get("state", self.state)

    def look(self, kind):
        self.kind = kind


def window(monkeypatch, removals=1, model="rorem", unsaved=True):
    s = rig.photo(monkeypatch, removals=removals)
    w = rig.make_window(s, monkeypatch, model_key=lambda: model, f_bold=None, f_small=None)
    s.unsaved = lambda: unsaved
    w.gen_btn, w.more_btn, w.save_btn = Btn("disabled"), Btn(), Btn()
    return w


def yellow(w, waiting=False):
    w.show_next(waiting)
    return [n for n in ("gen_btn", "more_btn", "save_btn") if getattr(w, n).kind == "accent"]


def test_the_window_shows_the_next_step(monkeypatch):
    w = window(monkeypatch)
    assert yellow(w) == ["save_btn"]  # a variant chosen, not saved yet
    w.gen_btn.state = "normal"  # something selected
    assert yellow(w) == ["gen_btn"]
    w.gen_btn.state = "disabled"
    assert yellow(w, waiting=True) == ["more_btn"]  # a part that waits: "Generate #1"
    w.busy = True
    assert yellow(w) == []


def test_nothing_to_save_is_grey(monkeypatch):
    w = window(monkeypatch, unsaved=False)
    assert yellow(w) == [] and w.save_btn.kind == "grey"  # it can be pressed all the same
    w.save_btn.state, w.s.unsaved = "disabled", lambda: True
    assert yellow(w) == []


def test_the_whole_photos_reflections_are_a_step_once(monkeypatch):
    """With nothing selected "Remove reflections" always runs (the whole photo): yellow until they are taken off."""
    w = window(monkeypatch, removals=0, model="dai", unsaved=False)
    w.gen_btn.state = "normal"
    assert yellow(w) == ["gen_btn"]
    r = w.s.new_removal(w.s.init_mask, reflection=True)
    assert yellow(w) == []
    r.deleted = True
    assert yellow(w) == ["gen_btn"]


def test_the_colours_are_the_brands():
    assert uitheme.ACCENT == "#f5c518" and ui.ACCENT_RGB == (0xf5, 0xc5, 0x18)
    assert not [n for n in vars(uitheme) if n.startswith("GREEN")]


def test_dark_title_only_where_it_is_windows(monkeypatch):
    bound = []
    top = types.SimpleNamespace(bind=lambda *a, **k: bound.append(a[0]))
    monkeypatch.setattr(uitheme, "WIN", False)
    uitheme.dark_title(top)
    assert not bound
    monkeypatch.setattr(uitheme, "WIN", True)
    uitheme.dark_title(top)
    assert bound == ["<Map>"]  # and at each: Tk's new window after overrideredirect is white
