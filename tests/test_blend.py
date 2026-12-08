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
    """Solved f times coarser, then scaled up: right inside the hole. In its outermost f px the scaling mixes in the
    zeros outside the hole: there the field is lower (about 5/6 of the edge's difference at f = 3); it also reaches a
    little past the hole, which seamless and the tiled fill do not use."""
    monkeypatch.setattr(blend.Membrane, "MAX_UNKNOWNS", 100)
    mask = disc(60, 60, 30, 30, 15)
    m = blend.Membrane(mask)
    assert m.f == 3
    f = m.solve(np.full(mask.shape, 7.0))
    inner = ndi.binary_erosion(mask, iterations=2 * m.f)
    assert np.allclose(f[inner], 7.0, atol=1e-4)
    assert (f[mask] > 0.8 * 7.0).all() and (f[mask] <= 7.0 + 1e-6).all()
