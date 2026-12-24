"""A generation's parts are the same from the window and from the panel (generation.py): a removal made before areas
could be long grows first, a cable gets LaMa too, a reopened one has its area rendered, Qwen-Image's name is shown."""
import pytest

pytest.importorskip("tkinter")
import airemove as A  # noqa: E402
import rig  # noqa: E402

KEY = (1, 1, "remove")


@pytest.fixture(params=["window", "panel"])
def generate(request, monkeypatch):
    """generate(model, n, **photo) -> the parts told, for a new removal or, with had=, more variants of one."""
    rig.fake_engines(monkeypatch)

    def go(model, n=1, had=None, prompt="", **photo):
        s = rig.photo(monkeypatch, removals=0)
        for k, v in photo.items():
            setattr(s, k, v)
        r = None
        if had is not None:
            r = s.new_removal(s.init_mask)
            r.candidates = [(label, s.base) for label in had]
        if request.param == "window":
            w = rig.make_window(s, monkeypatch)
            w.run_job(r, None if r else s.init_mask, n, model, prompt)
        else:
            w = rig.make_panel(monkeypatch)
            monkeypatch.setattr(A, "mask_selection", lambda lc, pid, mask, work, size: s.init_mask)
            s.holder = w.held
            w.sessions[1] = s
            w.run_generate(1, rig.MASK, "remove", model, prompt, n, target=r)
        go.s, go.r = s, s.removals[0]
        return rig.events(w)
    return go


def parts(posted):
    return [d[0].split(" · ")[-1] for k, d in posted if k == "job_part" and "mask" not in d[0]]


def test_a_cable_gets_lama_too(generate):
    told = generate("flux", 2, thin_ones=(1,))
    assert parts(told) == ["Preparing the area", "LaMa", "Loading FLUX", "FLUX 1/2", "FLUX 2/2"]
    assert [c[0] for c in generate.r.candidates] == ["LaMa", "FLUX 1", "FLUX 2"]


def test_an_area_that_leaves_part_of_the_selection_out_grows_first(generate):
    told = generate("flux", had=["FLUX 1"], leaking=(1,))
    assert parts(told) == ["Preparing the area", "Loading FLUX", "FLUX 1/1"] and generate.s.leaking == ()


def test_a_reopened_removal_has_its_area_rendered_first(generate):
    ready = []
    told = generate("flux", had=["FLUX 1"], area_ready=lambda r: bool(ready), ensure_area=ready.append)
    assert parts(told) == ["Preparing the area", "Loading FLUX", "FLUX 1/1"] and len(ready) == 1


def test_lama_runs_once(generate):
    assert parts(generate("lama", had=["LaMa"])) == []
    assert parts(generate("lama", had=["FLUX 1"])) == ["LaMa"]


def test_what_qwen_recognised_is_shown(generate, monkeypatch):
    run = rig.Photo._run_model

    def recognises(s, r, model, prompt, progress):
        s.qwen.what = "a bag"
        run(s, r, model, prompt, progress)
    monkeypatch.setattr(rig.Photo, "_run_model", recognises)
    assert any("a bag" in d[0] for k, d in generate("qwen") if k == "job_exact")


def test_the_progress_ends_where_its_total_is(generate):
    told = generate("flux", 3, thin_ones=(1,))
    total = [d if k == "job_total" else d[1] for k, d in told if k in ("job_start", "job_total")][-1]
    last = [d for k, d in told if k == "job_part"][-1]
    assert last[1] + last[2] == pytest.approx(total)
