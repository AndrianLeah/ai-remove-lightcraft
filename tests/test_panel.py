"""The panel's close: it asks before variants that no Save has written are lost, and only then."""
import types

import pytest

pytest.importorskip("tkinter")
import panel  # noqa: E402


class Removal:  # hashable, as the real one: the panel keys what each Save wrote by it
    def __init__(self, chosen, strength=None):
        self.deleted, self.chosen, self.strength = False, chosen, strength


class Session:
    def __init__(self, *removals):
        self.removals = list(removals)


removal, session = Removal, Session


@pytest.fixture
def pan(monkeypatch):
    destroyed, asked = [], []
    p = types.SimpleNamespace(sessions={}, saved={}, closing=False, window_app=None, chosen_removals=None,
                              host=types.SimpleNamespace(key="test", name="LightCraft"),
                              root=types.SimpleNamespace(destroy=lambda: destroyed.append(True)),
                              take_layout=lambda: None, destroyed=destroyed, asked=asked, answer=True)
    p.chosen_removals = panel.Panel.chosen_removals
    p.unsaved = lambda: panel.Panel.unsaved(p)
    monkeypatch.setattr(panel.messagebox, "askyesno", lambda *a, **k: asked.append(a[1]) or p.answer)
    monkeypatch.setattr(panel.A, "panel_link", lambda host: panel.Path("does-not-exist.json"))
    return p


def test_nothing_made_closes_without_a_question(pan):
    pan.sessions = {1: session(removal(None))}
    panel.Panel.close(pan)
    assert pan.asked == [] and pan.destroyed == [True]


def test_saved_variants_close_without_a_question(pan):
    r = removal(0)
    s = pan.sessions[1] = session(r)
    pan.saved = {s: {r: (0, None)}}
    panel.Panel.close(pan)
    assert pan.asked == [] and pan.destroyed == [True]


@pytest.mark.parametrize("answer", [False, True])
def test_unsaved_variants_ask_first(pan, answer):
    r = removal(1)
    s = pan.sessions[1] = session(r)
    pan.saved = {s: {r: (0, None)}}  # saved with another variant chosen
    pan.answer = answer
    panel.Panel.close(pan)
    assert len(pan.asked) == 1 and "LightCraft" in pan.asked[0]
    assert pan.destroyed == ([True] if answer else []) and pan.closing == answer


def test_the_test_driver_closes_without_a_question(pan):
    pan.sessions = {1: session(removal(0))}
    panel.Panel.close(pan, ask=False)
    assert pan.asked == [] and pan.destroyed == [True]
