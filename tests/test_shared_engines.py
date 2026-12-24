"""The models on the graphics card are shared by the panel's photos: one of each, and a photo left for another keeps
working after the other changed model (it kept the engine the other had taken off the card)."""
import pytest

pytest.importorskip("tkinter")
import rig  # noqa: E402


@pytest.fixture
def pan(monkeypatch):
    p = rig.make_panel(monkeypatch)
    p.made = rig.fake_engines(monkeypatch)
    p.go = lambda pid, model: p.run_generate(pid, rig.MASK, "remove", model, "", 1)
    return p


def on_card(pan):
    return sorted(name for name, made in pan.made.items() if any(hasattr(e, "pipe") for e in made))


@pytest.mark.parametrize("model, engine", [("flux", "FLUX"), ("rorem", "RORem")])
def test_an_earlier_photo_works_after_another_changed_model(pan, model, engine):
    pan.go(1, "flux")
    pan.go(2, "rorem")
    pan.go(1, model)
    assert len(pan.sessions[1].removals[0].candidates) == 2
    assert on_card(pan) == [engine]


def test_a_model_is_loaded_once_for_two_photos(pan):
    pan.go(1, "lama")  # both photos read before any model is loaded
    pan.go(2, "lama")
    pan.go(1, "flux")
    pan.go(2, "flux")
    assert len(pan.made["FLUX"]) == 1


def test_out_of_memory_on_one_photo_frees_the_model_for_all(pan):
    pan.go(1, "flux")
    pan.go(2, "flux")
    pan.sessions[2].free_engines()
    assert on_card(pan) == []
    pan.go(1, "flux")
    assert on_card(pan) == ["FLUX"]


def test_sam_is_shared_and_analyses_the_photo_it_is_used_on(pan):
    pan.go(1, "lama")
    pan.go(2, "lama")
    one, two = pan.sessions[1], pan.sessions[2]
    assert one.get_sam().img is one.base
    assert two.get_sam().img is two.base
    assert one.get_sam().img is one.base  # back to the first photo: never the other photo's picture
    assert len(pan.made["SAM3"]) == 1
    analysed = one.get_sam().analysed
    assert one.get_sam().analysed == analysed  # the same photo again: not analysed twice
