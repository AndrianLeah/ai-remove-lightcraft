"""Long removals in tiles: the squares cover the whole hole, each hole pixel belongs to a square it is in, and a
tiled fill leaves the photo outside the hole as it was."""
import numpy as np
import pytest
from PIL import Image

import tiles


def band(H, W, a, b, width=6):
    """A straight band from point a to point b (y, x), `width` px wide: a pole, a cable."""
    p = np.stack(np.mgrid[:H, :W], -1).astype(float)
    a, b = np.asarray(a, float), np.asarray(b, float)
    t = np.clip(((p - a) @ (b - a)) / ((b - a) @ (b - a)), 0, 1)
    return np.linalg.norm(p - (a + t[..., None] * (b - a)), axis=-1) <= width / 2


HOLES = {
    "pole": band(600, 120, (10, 60), (590, 60)),
    "cable": band(100, 700, (50, 5), (50, 695)),
    "slanted": band(500, 500, (20, 30), (480, 470), 9),
}


@pytest.mark.parametrize("T", [64, 128, 256])
@pytest.mark.parametrize("name", HOLES)
def test_squares_cover_the_hole(name, T):
    hole = HOLES[name]
    covered = np.zeros_like(hole)
    for y, x in tiles.squares(hole, T):
        assert 0 <= y <= max(0, hole.shape[0] - T) and 0 <= x <= max(0, hole.shape[1] - T)
        covered[y:y + T, x:x + T] = True
    assert not (hole & ~covered).any()


@pytest.mark.parametrize("name", HOLES)
def test_each_hole_pixel_belongs_to_a_square_it_is_in(name):
    hole, T = HOLES[name], 128
    sq = tiles.squares(hole, T)
    own = tiles.owners(hole, sq, T)
    assert (own[~hole] == -1).all() and (own[hole] >= 0).all()
    for k, (y, x) in enumerate(sq):
        ys, xs = np.nonzero(own == k)
        assert ((ys >= y) & (ys < y + T) & (xs >= x) & (xs < x + T)).all()


def test_shape_tells_a_pole_from_a_person():
    """What shape() is for (when to tile, Session.tile_plan): a pole 10-100 times longer than wide, a person 3-5."""
    w, length = tiles.shape(HOLES["pole"])
    assert length / w > 10
    yy, xx = np.mgrid[:200, :200]
    person = (yy - 100) ** 2 / 80 ** 2 + (xx - 100) ** 2 / 40 ** 2 <= 1
    w, length = tiles.shape(person)
    assert length / w < 5
    assert tiles.shape(np.zeros((5, 5), bool)) == (0.0, 0.0)


def test_tiled_fill_keeps_the_photo_outside_the_hole():
    hole = HOLES["pole"]
    src = np.random.default_rng(0).integers(0, 256, hole.shape + (3,), dtype=np.uint8)
    plan = tiles.Plan(hole, 128)
    seen, progress = [], []

    def fill_one(im, mask, k):
        seen.append(k)
        return Image.new("RGB", im.size, (40, 90, 160))

    out = np.asarray(plan.fill(Image.fromarray(src), fill_one, lambda done, n: progress.append((done, n))))
    assert len(plan) >= 2 and len(seen) == len(plan) and progress[-1] == (len(plan), len(plan))
    assert out.shape == src.shape and np.array_equal(out[~hole], src[~hole])
    assert not np.array_equal(out[hole], src[hole])
