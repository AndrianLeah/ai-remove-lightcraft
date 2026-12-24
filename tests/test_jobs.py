"""What Stop, an error or a full graphics card leave behind: nothing asked for is lost without a word, and nothing
stays blocked."""

import types

import numpy as np
import pytest

pytest.importorskip("tkinter")
import airemove as A  # noqa: E402
import panel  # noqa: E402
import rig  # noqa: E402
import ui  # noqa: E402


@pytest.fixture
def made(monkeypatch):
    return rig.fake_engines(monkeypatch)


@pytest.fixture
def photo(monkeypatch, made):
    s = rig.photo(monkeypatch, removals=0)
    monkeypatch.setattr(ui.engines, "available", lambda: {"sam3": True})
    return s


class OutOfMemory(RuntimeError):
    def __init__(self):
        super().__init__("CUDA out of memory. Tried to allocate 2 GiB")


# ------------------------------------------------------------------------------------------------ the counters
@pytest.mark.parametrize("had", [0, 2])
@pytest.mark.parametrize("error, told", [(A.Stopped, A.Stopped), (OutOfMemory, A.Fail), (ValueError, ValueError)])
def test_a_variant_that_was_not_made_is_not_counted(photo, error, told, had):
    r = photo.new_removal(photo.init_mask)
    if had:
        r.counts["flux"] = had

    def fails(r, model, prompt, step):
        r.counts[model] = r.counts.get(model, 0) + 1
        r.holes[f"{A.MODELS[model]} {r.counts[model]}"] = "its hole"
        raise error()

    photo._run_model = fails
    with pytest.raises(told):
        photo.run_model(r, "flux", "")
    assert r.counts == ({"flux": had} if had else {}) and r.holes == {}


@pytest.mark.parametrize("step", ["refine", "find_shadow"])
def test_a_full_card_is_said_and_freed_in_every_step(photo, monkeypatch, step):
    freed = []

    def full(*a, **k):
        raise OutOfMemory()

    photo.free_engines, photo.get_engine = lambda *a: freed.append(True), full
    photo.refine_model, photo.shadow_model = lambda: "flux", lambda: "osor"
    photo.can_refine, photo.tile_plan = lambda r: True, lambda *a, **k: "a plan"
    with pytest.raises(A.Fail) as e:
        getattr(photo, step)(photo.new_removal(photo.init_mask) if step == "refine" else photo.init_mask)
    assert freed and "memory" in str(e.value)


def test_a_full_disk_does_not_stop_a_removal(photo, monkeypatch, tmp_path):
    """The two pictures of an area in the work folder are only for comparing."""
    r = photo.new_removal(photo.init_mask)
    r.box, r.reg_mask, r.reflection = (0, 1, 0, 1), np.ones((1, 1), bool), False
    photo.work = tmp_path
    photo.raw = types.SimpleNamespace(render=lambda box, gain, cfa: (np.zeros((1, 1, 3)), 1.0))
    photo.working_cfa = photo._masks = photo._place = lambda *a: None

    def full(*a, **k):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(A.Image.Image, "save", full)
    r.mask_img = A.Image.new("L", (1, 1))
    A.Session._init_area(photo, r)
    assert r.src.size == (1, 1)


# ------------------------------------------------------------------------------------------------ the window
def work(w, *jobs):
    """The window's worker on these jobs, then its thread ends; what it posted."""
    for j in jobs:
        w.jobs.put(j)
    w.jobs.put(("exit",))
    w.on_close = lambda app: None
    ui.App.worker(w)
    return rig.events(w)


def two_parts(photo, monkeypatch):
    a, b = np.zeros_like(photo.init_mask), np.zeros_like(photo.init_mask)
    a[2:5, 2:5], b[20:24, 30:34] = True, True
    monkeypatch.setattr(A, "split_selection", lambda mask, scale, units=None: [a, b])
    return a | b


@pytest.mark.parametrize("error", [A.Stopped, ValueError])
def test_the_parts_not_reached_wait_for_their_model(photo, monkeypatch, error):
    both = two_parts(photo, monkeypatch)
    w = rig.make_window(photo, monkeypatch)

    def fails(*a):
        raise error()

    photo._run_model = fails
    work(w, ("new", both, [], [], 1, "flux", "", []))
    assert len(photo.removals) == 2 and all(w.waiting(r) for r in photo.removals)
    assert (np.logical_or(*[r.mask_e for r in photo.removals]) == both).all()


def test_the_parts_of_a_selection_are_all_made(photo, monkeypatch):
    w = rig.make_window(photo, monkeypatch)
    work(w, ("new", two_parts(photo, monkeypatch), [], [], 2, "flux", "", []))
    assert [[c[0] for c in r.candidates] for r in photo.removals] == [["FLUX 1", "FLUX 2"]] * 2


def test_a_selection_dropped_from_the_queue_comes_back(photo, monkeypatch):
    """Two selections removed one after the other, Stop while the first is made: the second is a selection again."""
    w = rig.make_window(photo, monkeypatch, model_key=lambda: "flux", n_variants=lambda: 1, busy=True)
    w.sel.reset(photo.init_mask)
    w.sel.paint(photo.init_mask.shape)
    ops, photo.raw = w.sel.ops, rig.Raw()
    w.remove_selection()
    assert w.sel.ops == []
    w.stop_jobs()
    assert w.jobs.empty() and w.sel.ops == ops


def test_a_shadow_search_dropped_from_the_queue_is_answered(photo, monkeypatch):
    w = rig.make_window(photo, monkeypatch, busy=True, shadow_wait=1)
    w.jobs.put(("shadow", photo.init_mask))
    w.jobs.put(("save",))
    w.stop_jobs()
    assert ("shadow", None) in rig.events(w) and w.jobs.get_nowait() == ("save",)


@pytest.mark.parametrize("error", [OutOfMemory, ValueError])
def test_a_shadow_search_that_sam_cannot_do_is_answered(photo, monkeypatch, error):
    w = rig.make_window(photo, monkeypatch)
    w.base_ready.set()
    photo.load_sam = lambda: None
    ready = []

    def get_sam():
        if ready:
            raise error()
        ready.append(True)

    photo.get_sam = get_sam
    w.clicks.put(("shadows", photo.init_mask))
    w.clicks.put(("exit",))
    ui.App.sam_worker(w)
    assert [d for k, d in rig.events(w) if k == "shadow"] == [None]


def test_the_key_of_a_tool_that_is_off_does_nothing(photo, monkeypatch):
    chosen = []
    w = rig.make_window(photo, monkeypatch, typing=lambda: False, set_tool=chosen.append, sam_ready=False,
                        tool_btns={n: rig.Label() for n in ("sam", "brush")}, describe_entry=rig.Label(),
                        describe_btn=rig.Label())
    w.on_tool_key("sam")  # it is still loading: the clicks wait for it
    w.on_no_sam("SAM 3 did not start")
    w.on_tool_key("sam")
    assert chosen == ["sam", "brush"]


def test_generate_all_asks_what_to_draw_first(photo, monkeypatch):
    w = rig.make_window(photo, monkeypatch, model_key=lambda: "fill", n_variants=lambda: 1, prompt_mode="draw")
    w.prompt.get = lambda: "  "
    photo.new_removal(photo.init_mask, draw=True)
    w.generate_waiting()
    assert w.jobs.empty() and not w.busy and "what to draw" in w.status.told["text"]


# ------------------------------------------------------------------------------------------------ the panel
@pytest.fixture
def pan(monkeypatch, made):
    return rig.make_panel(monkeypatch)


def test_stop_while_the_photo_is_read_is_kept(pan, monkeypatch):
    read = pan.read
    monkeypatch.setattr(A, "mask_selection", lambda lc, pid, mask, work, size: pan.sessions[1].init_mask)

    def slowly(*a):
        s = read(*a)
        pan.busy = True
        pan.stop_jobs()  # pressed before the photo has a Session
        return s

    pan.read = slowly
    with pytest.raises(A.Stopped):
        pan.run_generate(1, rig.MASK, "remove", "flux", "", 2)
    assert pan.sessions[1].removals == []
    pan.read = read
    pan.run_generate(1, rig.MASK, "remove", "flux", "", 1)  # the next one is not stopped
    assert len(pan.sessions[1].removals) == 1


def obj(mid, name="Remove", seg="A"):
    return {"id": mid, "name": name, "components": [{"shape": {"kind": "object", "seg": {"side": 4, "data": seg}}}]}


def test_two_masks_with_one_name_can_both_be_chosen(pan):
    pan.mode, pan.photo = "remove", (1, "IMG_1.CR3", [obj(4), obj(7), obj(9, "Sky")], None, True)
    pan.mask_var = rig.Label()
    chosen = []
    for label, __ in pan.mask_options():
        pan.mask_var.get = lambda label=label: label
        chosen.append(pan.chosen_mask())
    assert chosen == [4, 7, 9]


def test_a_mask_drawn_again_is_another_selection(pan, monkeypatch):
    """The app keeps a mask's id when a part is added to it, and gives a deleted one's to the next."""
    first, wider = obj(4), obj(4, seg="B")
    first_named = dict(first, name="Remove 2", adjust={"exposure": 1})
    pan.run_generate(1, first, "remove", "flux", "", 1)
    s = pan.sessions[1]
    monkeypatch.setattr(A, "mask_selection", lambda lc, pid, mask, work, size: s.init_mask)
    pan.run_generate(1, first_named, "remove", "flux", "", 1)
    assert len(s.removals) == 1  # renamed, adjusted: the same selection
    pan.run_generate(1, wider, "remove", "flux", "", 1)
    assert len(s.removals) == 2


def test_the_panel_docks_to_the_app_opened_again(pan):
    class Tether:
        hwnd, there, owned, looked = 5, False, None, 0

        def alive(self):
            return self.hwnd != 0 and self.there

        def find(self):
            self.looked += 1
            self.hwnd = 9 if self.there else 0
            return self.hwnd

        def own(self, hwnd):
            self.owned = self.hwnd

        def minimized(self):
            return True

    pan.tether, pan._drag, pan.window, pan._placed = Tether(), None, None, True
    pan.root_hwnd = lambda: 1
    pan.root.overrideredirect = lambda on=None: True
    pan.root.update_idletasks = lambda: None
    pan._follow()  # the app was closed
    assert pan.tether.hwnd == 0
    pan.tether.there = True  # and opened again
    for __ in range(20):
        pan._follow()
    assert pan.tether.owned == 9 and pan.tether.looked < 6


def pump(pan, *events):
    for name in ("refresh_masks", "sync_cur", "update_buttons", "update_progress"):
        setattr(pan, name, lambda *a: None)
    pan.photo_lbl, pan.scroller = rig.Label(), rig.Label()
    for e in events:
        pan.events.put(e)
    pan._pump()


def test_the_app_answering_again_takes_its_message_away(pan):
    pan.photo, pan.msg = None, ("Choose a variant", "grey")
    pump(pan, ("down", "LightCraft does not answer"))
    assert pan.status.told["text"] == "LightCraft does not answer"
    pump(pan, ("photo", (1, "IMG_1.CR3", [], None, True)))
    assert pan.status.told["text"] == "Choose a variant"


# ------------------------------------------------------------------------------------------------ a deleted removal
@pytest.fixture
def saved(monkeypatch, tmp_path):
    s = rig.photo(monkeypatch, standalone=True, path=tmp_path / "IMG_1.jpg")
    s.ensure_area = s.working_cfa = lambda *a: None
    s.raw = rig.Raw()
    s.write_all()
    return s


def test_a_removal_deleted_after_the_save_leaves_the_result_too(saved):
    assert not saved.unsaved()
    saved.removals[0].deleted = True
    assert saved.unsaved() and saved.can_save()
    boxes = []
    saved.raw.write_cfa = lambda path, cfa, b: (boxes.append(b), open(path, "wb").close())
    saved.write_all()  # the photo as it was, in the same file
    assert boxes == [[]] and not saved.unsaved() and not saved.can_save()


def test_a_removal_never_saved_and_deleted_needs_no_save(monkeypatch):
    s = rig.photo(monkeypatch)
    s.removals[0].deleted = True
    assert not s.unsaved() and not s.can_save()
    with pytest.raises(A.Fail):
        A.Session.write_all(s)


# ------------------------------------------------------------------------------------------------ the photos kept
def test_photos_seen_before_do_not_stay_in_memory(pan, monkeypatch):
    closed = []
    monkeypatch.setattr(rig.Photo, "close", lambda s: closed.append(s.pid))
    for pid in (1, 2, 3):
        pan.run_generate(pid, rig.MASK, "remove", "lama", "", 1)
        if pid != 2:  # 2 is never saved
            pan.sessions[pid].remember_project()
    for pid in range(4, 4 + panel.KEPT_PHOTOS):
        pan.run_generate(pid, rig.MASK, "remove", "lama", "", 1)
    assert closed == [1, 3] and 2 in pan.sessions and not {1, 3} & set(pan.sessions)
    assert {k[0] for k in pan.gens} == set(pan.sessions)




# ------------------------------------------------------------------------------------------------ what is said
def test_an_unforeseen_error_is_said_in_words(photo, monkeypatch):
    """One line, with where the details are: a traceback says nothing to who reads it."""
    w = rig.make_window(photo, monkeypatch, busy=True)
    w.plan_parts = lambda *a: 1 / 0
    said = [d for k, d in work(w, ("split", photo.init_mask, None, None, [])) if k == "error"]
    assert len(said) == 1 and "ZeroDivisionError" in said[0]
    assert "Traceback" not in said[0] and str(A.LOG_FILE) in said[0]


def test_the_window_goes_on_behind_an_error(photo, monkeypatch):
    """The message is a loop of its own: events and progress wait for nobody."""
    w = rig.make_window(photo, monkeypatch, update_progress=lambda: None, fit_status=lambda: None,
                        panel=types.SimpleNamespace(fit=lambda: None))
    w.post("error", "something")
    w.poll()
    assert w.errors == [] and w.poll in w.root.later  # the next events are already on their way
    w.root.turn(until=lambda: w.errors)
    assert w.errors == ["something"]
