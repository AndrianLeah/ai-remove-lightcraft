"""What is selected in the window (selection.py): steps one over the other, undo, and the clicks asked of SAM 3."""
import numpy as np
import pytest

from selection import Selection


def m(x0, x1):
    a = np.zeros((4, 10), bool)
    a[:, x0:x1] = True
    return a


def cols(sel):
    return [int(x) for x in np.flatnonzero(sel.paint((4, 10))[0].any(axis=0))]


@pytest.fixture
def sel():
    return Selection()


def obj(sel, mask, pts=((1, 1),)):
    assert sel.answer({"id": None, "mask": mask, "logit": "L", "pts": list(pts), "labels": [1] * len(pts)})
    return sel.ops[-1]["id"]


def test_steps_go_one_over_the_other(sel):
    sel.add(sel.op("add", m(0, 5)))
    sel.add(sel.op("erase", m(2, 9)))
    sel.add(sel.op("add", m(4, 6), shadow=True))
    whole, shadow = sel.paint((4, 10))
    assert cols(sel) == [0, 1, 4, 5] and (shadow == m(4, 6)).all() and sel.any()


def test_undo_takes_back_one_change_at_a_time(sel):
    assert not sel.undo()
    sel.add(sel.op("add", m(0, 1)), sel.op("add", m(1, 2)))  # "Select all": one step
    sel.change([])
    assert sel.undo() and cols(sel) == [0, 1] and sel.undo() and cols(sel) == [] and not sel.undo()


def test_undo_goes_back_so_far(sel):
    for __ in range(70):
        sel.add(sel.op("add", m(0, 1)))
    while sel.undo():
        pass
    assert len(sel.ops) == 70 - Selection.UNDO


def test_what_a_job_takes_is_selected_no_more(sel):
    sel.reset(m(0, 3))
    ops = sel.take()
    assert len(ops) == 1 and sel.ops == [] and not sel.undo()


def test_a_right_click_drops_the_last_thing_there(sel):
    sel.add(sel.op("add", m(0, 5)))
    sel.add(sel.op("add", m(3, 8)))
    sel.add(sel.op("erase", m(4, 5)))
    assert sel.drop_at(4, 0) and [o["kind"] for o in sel.ops] == ["add", "erase"] and cols(sel) == [0, 1, 2, 3]
    assert not sel.drop_at(9, 0)


def test_a_click_adds_to_its_object_or_takes_out(sel):
    assert sel.click(1, 1, True) == ("new", 1, 1) and sel.click(1, 1, False) is None
    a, b = obj(sel, m(0, 3)), obj(sel, m(5, 8))
    assert sel.click(1, 1, False) == ("refine", a, [(1, 1), (1, 1)], [1, 0], "L")
    assert sel.click(2, 1, True) == ("refine", a, [(1, 1), (1, 1), (2, 1)], [1, 0, 1], "L")  # before SAM 3 answered
    assert sel.click(9, 1, True)[1] == b  # nothing there: the last one's
    assert sel.click(9, 1, False) == ("outside",)


def test_an_answer_for_an_object_undone_meanwhile_changes_nothing(sel):
    a = obj(sel, m(0, 3))
    late = {"id": a, "mask": m(0, 2), "logit": "L", "pts": [(1, 1)], "labels": [1]}
    assert sel.answer(late) and cols(sel) == [0, 1]
    sel.undo(), sel.undo()
    assert not sel.answer(late) and sel.ops == []


def test_the_parts_and_what_described_them(sel):
    sel.add(sel.op("add", m(0, 1), describe="bag"), sel.op("add", m(2, 3)), sel.op("erase", m(5, 6)))
    units, described = sel.parts()
    assert len(units) == 2 and [t for __, t in described] == ["bag"]
