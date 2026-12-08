"""Blending a fill into the photo: the photo outside the hole is never touched, and the correction field carries
the edge's difference into the hole (also on the coarse grid of a large hole)."""
import numpy as np
import pytest
from PIL import Image
from scipy import ndimage as ndi

import blend


def disc(H, W, cy, cx, r):
    yy, xx = np.mgrid[:H, :W]
    return (yy - cy) ** 2 + (xx - cx) ** 2 <= r * r


MASKS = {
    "inside": disc(80, 96, 40, 50, 18) | disc(80, 96, 12, 12, 6),
    "at the border": disc(80, 96, 0, 0, 20) | disc(80, 96, 79, 60, 10),
}


@pytest.mark.parametrize("texture", [True, False])
@pytest.mark.parametrize("name", MASKS)
def test_seamless_leaves_the_photo_outside_the_hole(name, texture):
    rng = np.random.default_rng(len(name))
    src = rng.integers(0, 256, (80, 96, 3), dtype=np.uint8)
    cand = rng.integers(0, 256, (80, 96, 3), dtype=np.uint8)
    mask = MASKS[name]
    out = np.asarray(blend.seamless(Image.fromarray(cand), Image.fromarray(src), mask, texture=texture))
    assert out.dtype == np.uint8 and out.shape == src.shape
    assert np.array_equal(out[~mask], src[~mask])


def test_seamless_corrects_a_colour_drift():
    """A fill that is the photo with a constant offset comes out as the photo again (flat photo: no texture)."""
    src = np.full((60, 70, 3), 120, np.uint8)
    cand = (src.astype(int) + 25).astype(np.uint8)
    mask = disc(60, 70, 30, 35, 14)
    out = np.asarray(blend.seamless(Image.fromarray(cand), Image.fromarray(src), mask, texture=False))
    assert np.abs(out.astype(int) - src).max() <= 1


def test_membrane_spreads_the_edge_difference():
    mask = disc(60, 60, 30, 30, 15)
    m = blend.Membrane(mask)
    assert m.f == 1
    assert np.allclose(m.solve(np.full(mask.shape, 7.0))[mask], 7.0, atol=1e-4)
    assert np.allclose(m.solve(np.zeros(mask.shape))[mask], 0.0)


def test_membrane_on_the_coarse_grid_of_a_large_hole(monkeypatch):
    """Solved f times coarser, then scaled up: the same field as on the full grid, also in the hole's outermost
    pixels (the cells outside the hole hold the edge's difference, not 0, when it is scaled up), and 0 outside."""
    mask = disc(60, 60, 30, 30, 15)
    ramp = np.tile(np.arange(60) * 0.2, (60, 1))
    fine = blend.Membrane(mask).solve(ramp)
    monkeypatch.setattr(blend.Membrane, "MAX_UNKNOWNS", 100)
    m = blend.Membrane(mask)
    assert m.f == 3
    f = m.solve(np.full(mask.shape, 7.0))
    assert np.allclose(f[mask], 7.0, atol=1e-6) and (f[~mask] == 0).all()
    assert np.abs(m.solve(ramp) - fine)[mask].max() < 0.25  # a 0.2-a-pixel slope, solved on cells 3 px wide
