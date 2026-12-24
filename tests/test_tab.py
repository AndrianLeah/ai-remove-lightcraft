"""--tab: the tab AI Remove opens on, from an entry of the app's own menu ("Remove reflections…"): in the panel or the
window it opens, and in the ones open already."""
import sys
import threading
import types

import pytest

pytest.importorskip("tkinter")
import airemove as A  # noqa: E402
import rig  # noqa: E402
import system  # noqa: E402
import ui  # noqa: E402


@pytest.fixture
def pan(monkeypatch, tmp_path):
    p = rig.make_panel(monkeypatch)
    p.tabs = []
    p.set_mode = p.tabs.append
    p.scroller = types.SimpleNamespace(winfo_manager=lambda: "pack")
    p.root.lift = p.root.focus_force = lambda: None
    monkeypatch.setattr(A, "panel_link", lambda host: tmp_path / "panel.json")
    return p


@pytest.mark.parametrize("tab", ["reflect", None])
def test_a_second_launch_gives_the_open_panel_its_tab(pan, tab):
    threading.Thread(target=pan.listen, daemon=True).start()
    for __ in range(100):
        if A.show_panel(pan.host, tab):
            break
        threading.Event().wait(0.02)
    assert rig.events(pan) == [("show", tab)]
    pan.closing = True
    A.show_panel(pan.host)  # the loop ends


def test_an_open_panel_comes_forward_on_the_tab(pan):
    pan.come_forward("reflect")
    assert pan.tabs == ["reflect"]


@pytest.mark.parametrize("tab", [None, "another version's"])
def test_the_shortcut_leaves_the_open_panel_on_its_tab(pan, tab):
    pan.come_forward(tab)
    assert pan.tabs == []


def test_the_full_window_takes_the_tab_when_it_is_open(pan):
    tabs = []
    root = types.SimpleNamespace(deiconify=lambda: None, lift=lambda: None, focus_force=lambda: None)
    pan.window = types.SimpleNamespace(root=root, set_tab=tabs.append)
    pan.come_forward("reflect")
    assert tabs == ["reflect"] and pan.tabs == []


def window(tab, start):
    tabs = []
    w = types.SimpleNamespace(args=types.SimpleNamespace(tab=tab), start=start, prompt_text={}, prompt_mode=None,
                              model_labels={}, set_tab=tabs.append)
    ui.App.apply_start(w)
    return tabs


def test_the_window_opens_on_the_tab():
    assert window("reflect", {}) == ["reflect"] and window(None, {}) == []


def test_the_window_opened_from_the_panel_is_on_the_panels_tab():
    assert window("reflect", {"model": "rorem"}) == []


def test_the_launch_hands_its_tab_to_the_open_panel(monkeypatch):
    asked = []
    monkeypatch.setattr(sys, "argv", ["airemove", "--app", "chromaforge", "--tab", "reflect", "C:/a.CR3", "C:/b.CR3"])
    monkeypatch.setattr(A, "shortcut_panel_host", lambda args: asked.append(args.files) or system.CHROMAFORGE)
    monkeypatch.setattr(A, "show_panel", lambda host, tab=None: asked.append((host, tab)) or True)
    assert A.main() == 0
    assert asked == [["C:/a.CR3", "C:/b.CR3"], (system.CHROMAFORGE, "reflect")]
