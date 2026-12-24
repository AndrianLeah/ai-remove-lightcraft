"""The blend's solver is made beside the work before the first blend (the area's rendering, the model's drawing), only
where a variant is made, once per hole; the picture is the one it always was. SciPy's factorizations are made and let
go on the same thread: elsewhere their memory is lost."""
import gc
import subprocess
import sys
import threading
import types
from argparse import Namespace
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

import airemove as A
import areas
import blend
import engines
import tiles

SIDE = 96
HOLE = np.zeros((SIDE, SIDE), bool)
HOLE[30:66, 34:60] = True
WAIT = 10  # s: for what another thread does at once


@pytest.fixture
def solver(monkeypatch):
    """The holes solvers were made for, in order; `ready`: one is there."""
    s = types.SimpleNamespace(holes=[], ready=threading.Event(), fails=[])
    real = blend.Membrane

    def made(mask):
        s.holes.append(mask)
        if s.fails:
            raise s.fails.pop()
        m = real(mask)
        s.ready.set()
        return m

    monkeypatch.setattr(blend, "Membrane", made)
    s.real = real
    return s


def picture(seed):
    return Image.fromarray(np.random.default_rng(seed).integers(60, 200, (SIDE, SIDE, 3), dtype=np.uint8))


def session(tmp_path):
    s = A.Session(None, Namespace(), tmp_path / "photo.jpg")
    s.work, s.t, s.lum_e = tmp_path, (0, False), None
    return s


def removal(hole=HOLE):
    r = A.Removal(1, hole)
    r.reg_mask, r.src = hole, picture(1)
    r.mask_img, r.alpha, r.base_alpha = Image.fromarray(hole.astype(np.uint8) * 255), None, None
    return r


class Engine:
    """A model whose drawing lasts until the solver is there: it never is, when it is made after the drawing."""

    def __init__(self, solver):
        self.solver, self.beside = solver, []

    def embeddings(self, *a, **k):
        pass

    def fill(self, *a, **k):
        self.beside.append(self.solver.ready.wait(WAIT))
        return picture(2)


@pytest.mark.parametrize("model", ["rorem", "flux"])
def test_the_solver_is_made_while_the_model_draws(tmp_path, solver, model):
    s, r = session(tmp_path), removal()
    eng = Engine(solver)
    setattr(s.holder, model, eng)
    for __ in range(2):
        label, im = s._run_model(r, model, "", lambda *a: None)
        seed = s.seed + 97 * r.id + A.ENGINES[model].seed + r.counts[model]
        as_ever = blend.seamless(picture(2), r.src, HOLE, solver.real(HOLE), seed=seed)
        assert np.array_equal(np.asarray(im), np.asarray(as_ever)), label
    assert eng.beside == [True, True] and len(solver.holes) == 1  # once for all the variants


def test_lama_and_full_detail_too(tmp_path, solver, monkeypatch):
    s, r = session(tmp_path), removal()
    eng = Engine(solver)
    monkeypatch.setattr(engines, "lama", eng.fill)
    s.run_lama(r)
    r.reg_mask = HOLE.copy()  # its area grew: another solver
    solver.ready.clear()
    s.holder.flux, r.chosen = eng, 0
    monkeypatch.setattr(s, "_tiled", eng.fill)
    s._refine(r, "flux", "LaMa", (512, types.SimpleNamespace(T=SIDE)), "", None)
    assert eng.beside == [True, True] and [h is r.reg_mask for h in solver.holes] == [False, True]


def test_the_solver_is_made_while_the_area_is_rendered(tmp_path, solver, monkeypatch):
    s = session(tmp_path)
    beside = []

    def render(box, gain, cfa):
        beside.append(solver.ready.wait(WAIT))
        return np.zeros((SIDE, SIDE, 3)), 1.0

    s.raw = types.SimpleNamespace(render=render)
    s.working_cfa = s._place = lambda *a: None
    monkeypatch.setattr(areas, "plan_region", lambda *a, **k: (None, (0, SIDE, 0, SIDE), HOLE))
    r = s.new_removal(HOLE)
    assert beside == [True] and r.membrane is r.membrane and len(solver.holes) == 1


def test_no_solver_where_nothing_is_blended(tmp_path, solver, monkeypatch):
    """A reflection's removal, a part that waits for its model, an area rendered only to write the result."""
    s = session(tmp_path)
    s.raw = types.SimpleNamespace(render=lambda box, gain, cfa: (np.zeros((SIDE, SIDE, 3)), 1.0))
    s.working_cfa = s._place = lambda *a: None
    monkeypatch.setattr(areas, "plan_region", lambda *a, **k: (None, (0, SIDE, 0, SIDE), HOLE))
    s.new_removal(HOLE, reflection=True)
    r = s.plan_removal(HOLE)
    s.ensure_area(r)
    assert s.area_ready(r) and solver.holes == []


def test_a_solver_that_failed_is_tried_again(solver):
    r = removal()
    solver.fails.append(MemoryError())
    with pytest.raises(MemoryError):
        r.membrane
    assert r.membrane.edge.any() and len(solver.holes) == 2


def test_each_square_s_solver_is_made_while_it_is_drawn(solver):
    hole = np.zeros((64, 300), bool)
    hole[28:36, 10:290] = True
    src = Image.fromarray(np.random.default_rng(3).integers(60, 200, (64, 300, 3), dtype=np.uint8))
    plan = tiles.Plan(hole, 64)
    beside = []

    def draw(img, mask, k):
        beside.append(solver.ready.wait(WAIT))
        solver.ready.clear()
        return img

    first = plan.fill(src, draw)
    assert len(plan) > 2 and beside == [True] * len(plan) == [True] * len(solver.holes)
    again = plan.fill(src, lambda img, mask, k: img)
    assert np.array_equal(np.asarray(first), np.asarray(again)) and len(solver.holes) == len(plan)


def test_a_solver_is_let_go_on_the_thread_that_made_it(monkeypatch):
    made, gone, all_gone = [], [], threading.Event()
    real = blend._system

    class LU:
        def __init__(self, lu):
            self.solve = lu.solve
            made.append(threading.current_thread().name)

        def __del__(self):
            gone.append(threading.current_thread().name)
            if len(gone) == 6:
                all_gone.set()

    monkeypatch.setattr(blend, "_system", lambda *a: (lambda lu, *rest: (LU(lu), *rest))(*real(*a)))
    here, beside = blend.Membrane(HOLE), blend.start(HOLE)
    for m in (here, beside.result()):
        m.field(*np.ones((2, SIDE, SIDE, 3), np.float32))
    del here, beside, m
    gc.collect()
    assert all_gone.wait(10), "a solver nobody uses any more is still held"
    assert sorted(gone) == sorted(made) and threading.current_thread().name not in made


@pytest.mark.parametrize("last", ["m = blend.Membrane(hole)", "m = blend.start(hole)"], ids=["alive", "being made"])
def test_the_program_ends_well_with_a_solver(last):
    """Cut off by Python's end, SciPy leaves an error there: exit code 120."""
    code = f"import numpy as np, blend\nhole = np.zeros((300, 300), bool)\nhole[50:250, 50:250] = True\n{last}\nprint('done')"
    p = subprocess.run([sys.executable, "-c", code], cwd=Path(blend.__file__).parent, capture_output=True, text=True, timeout=60)
    assert (p.returncode, p.stdout.strip(), p.stderr) == (0, "done", "")
