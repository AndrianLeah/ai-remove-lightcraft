"""The photo's geometry: the eight orientations between the sensor's frame and the app's (transforms, apply_t,
invert_t, rect_t, match_orientation and its small view) and masks grown or feathered. Moved out of airemove.py,
which still offers every name."""
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

from errors import Fail
from i18n import _


# ------------------------------------------------------------------------------------------------ geometry helpers
def transforms():
    for flip in (False, True):
        for k in range(4):
            yield (k, flip)


def apply_t(a, t):
    k, flip = t
    return np.rot90(np.fliplr(a) if flip else a, k)


def invert_t(b, t):
    k, flip = t
    a = np.rot90(b, -k)
    return np.fliplr(a) if flip else a


def small(a, w=192):
    h = max(8, int(round(w * a.shape[0] / a.shape[1])))
    im = Image.fromarray(a.astype(np.float32), mode="F").resize((w, h), Image.BILINEAR)
    x = np.log1p(np.asarray(im) * 50.0)
    return (x - x.mean()) / (x.std() + 1e-9)


def match_orientation(sensor_lum, export_lum):
    """Which rotation/flip turns the sensor frame into LightCraft's (uncropped) export frame."""
    ex_aspect = export_lum.shape[1] / export_lum.shape[0]
    best = None
    for t in transforms():
        c = apply_t(sensor_lum, t)
        if abs(c.shape[1] / c.shape[0] - ex_aspect) > 0.03 * ex_aspect:
            continue
        score = float((small(c) * small(export_lum)).mean())
        if best is None or score > best[0]:
            best = (score, t)
    if best is None or best[0] < 0.5:
        raise Fail(_("cannot align the export with the sensor (correlation {score})",
                       score=f"{best[0]:.2f}" if best else "n/a"))
    return best[1], best[0]


def grow(mask_bool, px):
    """Round dilation by px pixels."""
    return ndi.distance_transform_edt(~mask_bool) <= px


def rect_t(r, shape, t):
    """Rectangle (y0, y1, x0, x1) of an array with `shape` -> the same rectangle after apply_t(array, t)."""
    y0, y1, x0, x1 = r
    H, W = shape
    k, flip = t
    if flip:
        x0, x1 = W - x1, W - x0
    for __ in range(k % 4):  # np.rot90: out[i, j] = a[j, W-1-i]
        y0, y1, x0, x1 = W - x1, W - x0, y0, y1
        H, W = W, H
    return y0, y1, x0, x1


def feathered(mask, sigma):
    """A selection (bool) fading out around it over a gaussian of sigma pixels, 0..1 float32: blurred on the mask made
    smaller when sigma is large (a whole photo's in ~0.1 s, not 4), all of it 1 for a mask that is all True."""
    if mask.all():
        return np.ones(mask.shape, np.float32)
    f = max(1, int(sigma // 6))  # blurred 6 pixels or more at the smaller size: within 1 % of the exact one
    h, w = mask.shape
    H, W = -(-h // f) * f, -(-w // f) * f  # a multiple of f: the smaller mask lies exactly on the pixels
    a = np.pad(mask.astype(np.float32), ((0, H - h), (0, W - w)), mode="edge")
    small = ndi.gaussian_filter(a.reshape(H // f, f, W // f, f).mean(axis=(1, 3)), sigma / f, mode="nearest")
    return np.clip(np.asarray(Image.fromarray(small).resize((W, H), Image.BILINEAR))[:h, :w], 0, 1)
