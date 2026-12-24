"""Which device the models run on: airemove.json says it before PyTorch is imported (seconds), PyTorch's own answer
corrects it once the window is there, also for the next start."""
import json
import threading
import types

import pytest

import airemove as A
import engines
import system


@pytest.fixture(autouse=True)
def not_asked(monkeypatch):
    monkeypatch.setattr(engines, "_DEVICE", None)
    monkeypatch.delenv("AIREMOVE_DEVICE", raising=False)


@pytest.fixture
def torch(monkeypatch):
    """PyTorch's answer (`sees`), and how many times it was asked."""
    t = types.SimpleNamespace(sees="cuda", asked=0)

    def summary():
        t.asked += 1
        if isinstance(t.sees, Exception):
            raise t.sees
        return t.sees, "a card"

    monkeypatch.setattr(system, "gpu_summary", summary)
    return t


def written(text):
    system.CONFIG_FILE.write_text(text if isinstance(text, str) else json.dumps(text), encoding="utf-8")


@pytest.mark.parametrize("dev", ["cuda", "xpu", "mps", "cpu"])
def test_the_recorded_device_is_taken_without_pytorch(torch, dev):
    written({"device": dev, "models": ["lama"]})
    assert engines.likely_device() == dev and torch.asked == 0 and not engines.asked()


@pytest.mark.parametrize("text", [None, "{}", '{"device": null}', '{"device": "RX 7800 XT"}', '{"device": ["cuda"]}',
                                  '{"device": 5}', '["cuda"]', '{"device": "cu'])
def test_pytorch_is_asked_when_nothing_useful_is_recorded(torch, text):
    if text is not None:
        written(text)
    torch.sees = "xpu"
    assert engines.likely_device() == "xpu" and torch.asked == 1 and engines.asked()


def test_a_device_forced_goes_first(torch, monkeypatch):
    written({"device": "cuda"})
    monkeypatch.setenv("AIREMOVE_DEVICE", "cpu")
    assert engines.likely_device() == engines.device() == "cpu" and torch.asked == 0
    assert system.config() == {"device": "cuda"}  # one run's choice: not the computer's


@pytest.mark.parametrize("said, sees", [("cuda", "cpu"), ("cpu", "cuda"), (None, "mps"), ("a card", "cuda")])
def test_pytorch_s_answer_is_recorded_for_the_next_start(torch, monkeypatch, said, sees):
    written({"models": ["lama"], **({"device": said} if said else {})})
    torch.sees = sees
    assert engines.device() == sees == engines.likely_device()
    assert system.config() == {"models": ["lama"], "device": sees}
    monkeypatch.setattr(engines, "_DEVICE", None)  # the next start
    assert engines.likely_device() == sees and torch.asked == 1


def test_nothing_is_written_when_it_was_right_or_there_is_no_install(torch, monkeypatch):
    monkeypatch.setattr(system, "save_config", lambda **k: pytest.fail("written"))
    engines.device()  # a clone, without airemove.json
    monkeypatch.setattr(engines, "_DEVICE", None)
    written({"device": "cuda"})
    engines.device()


@pytest.mark.parametrize("broken", ['{"device": "cu', "[1]"])
def test_a_file_that_cannot_be_read_stays_as_it_is(torch, broken):
    written(broken)
    assert engines.device() == "cuda" and system.CONFIG_FILE.read_text() == broken


def test_a_pytorch_that_does_not_start_changes_no_record(torch):
    written({"device": "cuda"})
    torch.sees = OSError("a DLL is missing")
    assert engines.device() == "cpu" and system.config() == {"device": "cuda"}


def test_pytorch_is_asked_once_by_threads_that_ask_together(torch, monkeypatch):
    here, first = threading.Barrier(4), system.gpu_summary

    def slow():
        threading.Event().wait(0.05)
        return first()

    monkeypatch.setattr(system, "gpu_summary", slow)
    got = []
    ts = [threading.Thread(target=lambda: (here.wait(), got.append(engines.device()))) for __ in range(4)]
    [t.start() for t in ts]
    [t.join(5) for t in ts]
    assert got == ["cuda"] * 4 and torch.asked == 1


def test_a_model_that_needs_the_card_is_refused_without_it(torch, monkeypatch):
    """Picked in the first seconds from a menu made for the card that is gone: said, and what is loaded stays."""
    import rig
    made = rig.fake_engines(monkeypatch)
    written({"device": "cuda"})
    monkeypatch.setattr(engines, "_DEVICE", None)
    torch.sees = "cpu"
    h = A.engine_holder()
    rorem = h.get("rorem")  # slow on the processor, but it works
    for model in engines.NEED_CARD:
        with pytest.raises(A.Fail, match="does not run on this computer"):
            h.get(model)
    assert h.rorem is rorem and not made["FLUX"] and not made["Qwen"]


# ------------------------------------------------------------------------------------------------ the window's menu
@pytest.fixture
def window(monkeypatch, torch):
    """refresh_models of the window, without the window: `start()` as it opens, `answer()` once PyTorch has answered."""
    pytest.importorskip("tkinter")
    import ui
    monkeypatch.setattr(engines, "installed", lambda m: True)
    w = types.SimpleNamespace(drawn=threading.Event(), chosen="", posted=[])
    before = set(threading.enumerate())
    var = types.SimpleNamespace(get=lambda: w.chosen, set=lambda v: setattr(w, "chosen", v))
    w.model_var = var

    def set_tab(tab, model):  # as the window's: the model chosen is remembered
        var.set(w.model_labels[model])
        A.remember("model", model)

    w.set_tab, w.show_model_info = set_tab, lambda: None
    w.post = lambda kind, data=None: w.posted.append((kind, data))
    for name in ("refresh_models", "model_keys", "model_key", "ask_device", "on_device"):
        setattr(w, name, types.MethodType(getattr(ui.App, name), w))

    def answer():
        w.drawn.set()
        [t.join(5) for t in set(threading.enumerate()) - before]
        for kind, data in w.posted:
            getattr(w, "on_" + kind)(data)
        w.posted.clear()

    w.answer = answer
    return w


CARD = {"flux", "qwen", "fill"}


def test_the_menu_is_there_before_pytorch(window, torch):
    written({"device": "cuda"})
    window.refresh_models()
    assert CARD < set(window.model_keys()) and torch.asked == 0
    window.answer()
    assert CARD < set(window.model_keys()) and torch.asked == 1


def test_pytorch_known_already_is_not_asked_again(window, torch):
    """The window opened from the panel, and the menu again after a job."""
    engines.device()
    before = threading.active_count()
    window.refresh_models()
    assert threading.active_count() == before and torch.asked == 1


def test_the_card_is_gone(window, torch):
    written({"device": "cuda"})
    A.remember("model", "flux")
    torch.sees = "cpu"
    window.refresh_models()
    assert window.model_key() == "flux"
    window.answer()
    assert not CARD & set(window.model_keys()) and window.model_key() == "rorem"


def test_the_card_is_new_and_the_model_chosen_last_time_comes_back(window, torch):
    written({"device": "cpu"})
    A.remember("model", "flux")
    window.refresh_models()
    assert window.model_key() == "rorem"
    window.answer()
    assert CARD < set(window.model_keys()) and window.model_key() == "flux" == A.setting("model")


def test_a_model_picked_meanwhile_stays(window, torch):
    written({"device": "cpu"})
    A.remember("model", "flux")
    window.refresh_models()
    window.set_tab("remove", "lama")
    window.answer()
    assert window.model_key() == "lama"


# ------------------------------------------------------------------------------------------------- the panel's menu
class Widget:
    """Any widget: `packed` says whether it is shown, `models` what a menu was given."""
    packed, models = False, ()

    def pack(self, **k):
        self.packed = True

    def pack_forget(self):
        self.packed = False

    def winfo_manager(self):
        return "pack" if self.packed else ""

    def set_models(self, meta, models):
        self.models = models

    def configure(self, *a, **k):
        pass

    show = configure


@pytest.fixture
def panel(monkeypatch, torch):
    """The panel's menu, without the panel: `start()` as it opens, `answer()` once PyTorch has answered."""
    pytest.importorskip("tkinter")
    import rig
    from panel import Panel
    monkeypatch.setattr(engines, "installed", lambda m: True)
    p = rig.make_panel(monkeypatch)
    p.tab_btns, p.tabs, p.chosen = {}, Widget(), ""  # the tabs: buttons, or one widget in the new look
    p.picker, p.model_line, p.info_lbl = Widget(), Widget(), Widget()
    for name in ("refresh_masks", "sync_cur", "apply_prompt_mode", "show_model_info", "update_buttons"):
        setattr(p, name, lambda: None)

    def choose(label):
        p.chosen = label
        p.on_model_change()

    p.model_var = types.SimpleNamespace(get=lambda: p.chosen, set=choose)

    def start():
        last = A.setting("model_remove", "rorem")
        p.set_mode("remove")
        p.first = p.model_key()
        p.said = engines.likely_device(), A.setting("model_remove", "rorem"), last

    def answer():
        before = set(threading.enumerate())
        Panel.ask_device(p, *p.said)
        [t.join(5) for t in set(threading.enumerate()) - before]
        told = rig.events(p)
        for kind, data in told:
            assert kind == "device"
            p.on_device(*data)
        return len(told)

    p.start, p.answer = start, answer
    return p


@pytest.mark.parametrize("dev", ["cuda", "cpu"])
def test_the_panel_opens_before_pytorch(panel, torch, dev):
    written({"device": dev})
    torch.sees = dev
    panel.start()
    menu = panel.picker.models
    assert ("flux" in menu) == (dev == "cuda") and "rorem" in menu and torch.asked == 0
    assert panel.answer() == 0 and torch.asked == 1 and panel.picker.models is menu  # right: nothing changes


@pytest.mark.parametrize("text", [None, "{}", '{"device": "RX 7800 XT"}', '{"device": "cu'])
def test_the_panel_asks_pytorch_first_when_nothing_useful_is_recorded(panel, torch, text):
    if text is not None:
        written(text)
    torch.sees = "cpu"
    panel.start()
    assert "flux" not in panel.picker.models and torch.asked == 1 and panel.answer() == 0


def test_the_panel_when_the_card_is_gone(panel, torch):
    written({"device": "cuda"})
    A.remember("model_remove", "flux")
    torch.sees = "cpu"
    panel.start()
    assert panel.first == "flux"
    assert panel.answer() == 1 and "flux" not in panel.picker.models and panel.model_key() == "rorem"
    assert system.config()["device"] == "cpu"


def test_the_panel_when_there_is_a_card_now(panel, torch):
    """The model chosen last time was not in the first menu: it comes back, unless another was picked meanwhile."""
    for picked, then in ((None, "flux"), ("lama", "lama")):
        engines._DEVICE = None
        written({"device": "cpu"})
        A.remember("model_remove", "flux")
        panel.start()
        assert panel.first == "rorem"
        if picked:
            panel.model_var.set(panel.model_labels[picked])
        assert panel.answer() == 1 and "flux" in panel.picker.models
        assert panel.model_key() == then == A.setting("model_remove")


def test_the_panel_stays_on_the_tab_it_is_on(panel, torch):
    """Fill needs the card: its tab says so until PyTorch has seen it, and the model of Remove is not lost."""
    written({"device": "cpu"})
    A.remember("model_remove", "flux")
    panel.start()
    panel.set_mode("fill")
    assert panel.model_key() is None
    assert panel.answer() == 1 and panel.mode == "fill" and panel.model_key() == "fill"
    assert A.setting("model_remove") == "flux"
