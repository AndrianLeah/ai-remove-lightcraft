"""The eight orientations of a photo (the sensor's frame against the app's): each one undone by invert_t, and
rect_t moving a rectangle as apply_t moves the array."""
import numpy as np
import pytest

import airemove as A

TRANSFORMS = list(A.transforms())


def test_eight_different_transforms():
    a = np.arange(12).reshape(3, 4)
    assert len({(A.apply_t(a, t).shape, A.apply_t(a, t).tobytes()) for t in TRANSFORMS}) == 8


@pytest.mark.parametrize("t", TRANSFORMS)
def test_invert_undoes_apply(t):
    a = np.arange(5 * 7).reshape(5, 7)
    assert np.array_equal(A.invert_t(A.apply_t(a, t), t), a)


@pytest.mark.parametrize("t", TRANSFORMS)
@pytest.mark.parametrize("rect", [(1, 3, 2, 6), (0, 5, 0, 1), (4, 5, 6, 7)])
def test_rect_follows_the_array(t, rect):
    a = np.zeros((5, 7), bool)
    a[rect[0]:rect[1], rect[2]:rect[3]] = True
    b = A.apply_t(a, t)
    y0, y1, x0, x1 = A.rect_t(rect, a.shape, t)
    want = np.zeros(b.shape, bool)
    want[y0:y1, x0:x1] = True
    assert np.array_equal(b, want)
