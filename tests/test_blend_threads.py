"""The blend's colour channels and solvers run on threads: every pixel is the one the same maths gives in turn."""
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import pytest
from PIL import Image
from scipy import ndimage as ndi

import blend
import tiles

H, W = 170, 200
YY, XX = np.mgrid[:H, :W]


def disc(cy, cx, r):
    return (YY - cy) ** 2 + (XX - cx) ** 2 <= r * r


HOLES = {
    "inside": disc(85, 100, 34),
    "two parts at the border": disc(0, 50, 40) | disc(160, 198, 25),
    "long and thin": np.abs(YY - 75 - XX // 8) < 5,
    "the whole area": np.ones((H, W), bool),
}


def picture(seed, detail):
    """A sky over a wall, with mottling of `detail` levels."""
    rng = np.random.default_rng(seed)
    a = np.where(YY[..., None] < 70 + XX[..., None] // 9, (120, 150, 200), (150, 130, 110)).astype(np.float64)
    for sigma, level in ((2.0, 6 * detail), (0.5, detail)):
        a += ndi.gaussian_filter(rng.standard_normal((H, W, 3)), (sigma, sigma, 0)) * level * sigma * 3
    return np.clip(a, 0, 255).round().astype(np.uint8)


PHOTO = picture(1, 1.5)
FILL = np.clip(picture(2, 0.1).astype(int) + (9, -6, 14), 0, 255).astype(np.uint8)


def everything(hole):
    """All that a removal takes from the blend, as arrays."""
    m = blend.Membrane(hole)
    s, f = PHOTO.astype(np.float32), FILL.astype(np.float32)
    out = np.asarray(blend.seamless(Image.fromarray(FILL), Image.fromarray(PHOTO), hole, m, seed=5))
    region, colours = blend.flat_region(PHOTO, hole, m, flat=20)
    squares = tiles.Plan(hole, 128).fill(Image.fromarray(PHOTO), lambda im, mask, k: Image.fromarray(255 - np.asarray(im)))
    texture = blend.texture_field(s, f, hole, np.random.default_rng(5))
    flat = np.asarray(blend.match_flat(Image.fromarray(out), colours, region))
    return dict(field=m.field(s - f, s), blended=out, region=region, colours=colours, flat=flat, squares=np.asarray(squares),
                texture=np.zeros(0) if texture is None else texture)


class InTurn:
    def __init__(self, thread, *args):
        self.system = blend._system(*args)

    def get(self):
        return self.system


@pytest.fixture
def in_turn(monkeypatch):
    """everything() with no thread at all: the blend as it was before them."""
    def run(hole):
        with monkeypatch.context() as m:
            m.setattr(blend, "_each", lambda f: [f(c) for c in range(3)])
            m.setattr(blend, "blur", lambda a, sigma: ndi.gaussian_filter(a, (sigma, sigma, 0)))
            m.setattr(blend, "_Factorized", InTurn)
            m.setattr(blend, "start", lambda mask, made=None: made or ThreadPoolExecutor(1).submit(blend.Membrane, mask))
            return everything(hole)
    return run


def assert_same(a, b):
    for k in a:
        assert a[k].dtype == b[k].dtype and np.array_equal(a[k], b[k]), k


@pytest.mark.parametrize("unknowns", [blend.Membrane.MAX_UNKNOWNS, 900], ids=["full grid", "coarse grid"])
@pytest.mark.parametrize("name", HOLES)
def test_every_pixel_is_the_same_as_in_turn(in_turn, monkeypatch, name, unknowns):
    monkeypatch.setattr(blend.Membrane, "MAX_UNKNOWNS", unknowns)
    was = in_turn(HOLES[name])
    if name == "inside":  # each step has something to do
        assert was["texture"].any() and was["region"].any() and not np.array_equal(was["flat"], was["blended"])
    for __ in range(2):
        assert_same(everything(HOLES[name]), was)


def test_blends_at_the_same_time_do_not_mix(in_turn):
    was = {name: in_turn(HOLES[name]) for name in [*HOLES][:3]}
    with ThreadPoolExecutor(3) as ex:
        for name, now in [(n, ex.submit(everything, HOLES[n])) for n in was]:
            assert_same(now.result(), was[name])
