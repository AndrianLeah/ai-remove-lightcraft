"""The panel's close: it asks before variants that no Save has written are lost, and only then."""
import pytest

pytest.importorskip("tkinter")
import panel  # noqa: E402
import rig  # noqa: E402


@pytest.fixture
def pan(monkeypatch, tmp_path):
    p = rig.make_panel(monkeypatch)
    p.asked, p.answer = [], True
    monkeypatch.setattr(panel.messagebox, "askyesno", lambda *a, **k: p.asked.append(a[1]) or p.answer)
    monkeypatch.setattr(panel.A, "panel_link", lambda host: tmp_path / "no-panel.json")
    return p


def closed(pan, **k):
    pan.close(**k)
    pan.root.turn(1, until=None if pan.closing else lambda: True)
    return pan.root.destroyed


def test_nothing_made_closes_without_a_question(pan, monkeypatch):
    pan.sessions[1] = rig.photo(monkeypatch)
    pan.sessions[1].removals[0].chosen = None
    assert closed(pan) and pan.asked == []


def test_saved_variants_close_without_a_question(pan, monkeypatch):
    pan.sessions[1] = rig.photo(monkeypatch)
    pan.sessions[1].remember_saved()
    assert closed(pan) and pan.asked == []


@pytest.mark.parametrize("answer", [False, True])
def test_unsaved_variants_ask_first(pan, monkeypatch, answer):
    pan.sessions[1] = rig.photo(monkeypatch)
    pan.sessions[1].remember_saved()
    pan.sessions[1].removals[0].chosen = 1  # saved with another variant chosen
    pan.answer = answer
    assert closed(pan) == answer
    assert len(pan.asked) == 1 and "LightCraft" in pan.asked[0] and pan.closing == answer


def test_the_test_driver_closes_without_a_question(pan, monkeypatch):
    pan.sessions[1] = rig.photo(monkeypatch)
    assert closed(pan, ask=False) and pan.asked == []
