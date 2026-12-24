"""Seamless blending of a fill into the photo.

1. Gradient-domain (Poisson) correction: the fill keeps its own detail, but a correction field makes it meet the
   original pixels all around the edge — no brightness step, no outline. The fill's colour drift (a smooth offset
   along the edge) is spread through the whole hole; a stretch of edge where the fill shows other content than the
   photo just outside (wall where the photo has sky) is matched only within a few pixels, so the sky's colour does
   not leak into the fill.
2. Texture match: where the fill is smoother than similar-looking surroundings (diffusion and LaMa flatten fine
   mottling), add mid-frequency texture copied from patches of the surroundings with the same colour, scaled to the
   missing amount. Areas whose surroundings have no such patches (a dark doorway next to columns and plants, sky
   next to a stone wall) get none. Pixel-level sensor noise is not touched here: rawdng.write_filled adds that in
   the raw.

Works on the area image (render space, uint8 sRGB-encoded) with the grown removal mask.
"""
import atexit
import queue
import threading
import weakref
from concurrent.futures import Future, ThreadPoolExecutor

import numpy as np
from PIL import Image
from scipy import ndimage as ndi
from scipy.sparse import coo_matrix
from scipy.sparse.linalg import splu

LUMA = np.array([0.299, 0.587, 0.114], np.float32)
FOUR = ((-1, 0), (1, 0), (0, -1), (0, 1))
_CHANNELS = ThreadPoolExecutor(3, "blend")


def _each(f):
    """[f(0), f(1), f(2)]: the three colour channels at once, each computed as if alone. f waits for no other f."""
    return list(_CHANNELS.map(f, range(3)))


def blur(a, sigma):
    """Gaussian blur of an HxWx3 array, not across its channels."""
    return np.stack(_each(lambda c: ndi.gaussian_filter(np.ascontiguousarray(a[..., c]), sigma)), -1)


class _Thread:
    """A thread that does what it is given in turn, until it is given None."""

    def __init__(self, name):
        self.todo = queue.SimpleQueue()  # an executor's submit() may not be called while an object is let go, put() may
        self.thread = threading.Thread(target=self._work, name=name, daemon=True)
        self.thread.start()

    def _work(self):
        while do := self.todo.get():
            do()
            del do  # with all it holds: the next may be long in coming

    def submit(self, f, *args):
        done = Future()

        def do():
            try:
                done.set_result(f(*args))
            except BaseException as e:  # raised where the result is asked for
                done.set_exception(e)
        self.todo.put(do)
        return done


class _Factorized:
    """_system(...) made on `thread` and let go there: SciPy gives a factorization's memory back only on the thread that
    made it, let go on another it is lost until the app closes (0.9 GB for a hole of 196,000 px)."""

    def __init__(self, thread, *args):
        self.box = box = []
        self.made = thread.submit(lambda: box.append(_system(*args)))
        weakref.finalize(self, thread.todo.put, box.clear).atexit = False

    def get(self):
        self.made.result()
        return self.box[0]


def _system(mask, solve, screen=0.0):
    """Sparse 5-point Laplacian (+ screen on the diagonal) over the `solve` pixels, factorized. Neighbours outside
    `mask` are boundary values (returned as (row, y, x) per direction); neighbours inside `mask` but not in `solve`
    are held at 0; the image border has no neighbour (Neumann)."""
    H, W = mask.shape
    ys, xs = np.nonzero(solve)
    n = len(ys)
    idx = -np.ones((H, W), np.int64)
    idx[ys, xs] = np.arange(n)
    diag = np.full(n, screen)
    rows, cols, vals, bnd = [], [], [], []
    for dy, dx in FOUR:
        ny, nx = ys + dy, xs + dx
        ok = (ny >= 0) & (ny < H) & (nx >= 0) & (nx < W)
        diag += ok
        nyc, nxc = np.clip(ny, 0, H - 1), np.clip(nx, 0, W - 1)
        r = np.nonzero(ok & solve[nyc, nxc])[0]
        rows.append(r)
        cols.append(idx[nyc[r], nxc[r]])
        vals.append(-np.ones(len(r)))
        b = np.nonzero(ok & ~mask[nyc, nxc])[0]
        bnd.append((b, nyc[b], nxc[b]))
    rows.append(np.arange(n))
    cols.append(np.arange(n))
    vals.append(diag)
    A = coo_matrix((np.concatenate(vals), (np.concatenate(rows), np.concatenate(cols))), shape=(n, n))
    return splu(A.tocsc()), bnd, ys, xs, n


def _apply(system, d):
    lu, bnd, ys, xs, n = system.get()
    rhs = np.zeros(n)
    for b, by, bx in bnd:
        np.add.at(rhs, b, d[by, bx])
    o = np.zeros(d.shape, np.float64)
    o[ys, xs] = lu.solve(rhs)
    return o


def _box(mask, margin):
    """Slices of mask's bounding box grown by margin (clipped to the image): the filters only need that part."""
    ys, xs = np.nonzero(mask)
    H, W = mask.shape
    return (slice(max(0, ys.min() - margin), min(H, ys.max() + margin + 1)),
            slice(max(0, xs.min() - margin), min(W, xs.max() + margin + 1)))


class Membrane:
    """Correction field inside `mask` from the edge differences just outside it. Three parts, each factorized once
    per mask so every variant only costs a few back-substitutions:
    - harmonic interpolation of the fill's colour drift (the smooth offset along the edge), over the whole hole.
      Large masks are solved on a coarser grid (the field is smooth anyway) and upsampled, so a huge area does not
      take minutes;
    - a screened membrane along the edge (full resolution) for pixel-level mismatches, fading within ~REACH px;
    - the same with a short reach for stretches of edge where the fill shows something else than the photo (wall
      under the edge where the photo has sky, a doorway where it has a column): matched there, but not spread."""

    MAX_UNKNOWNS = 300_000
    REACH = (6.0, 2.5)  # px: decay length of the pixel-level part, of the "other content" part
    # "other content": the edge's colour ratio photo/fill departs from the typical one by more than this much
    # (natural log) in brightness or in hue. Exposure and white-balance drift stay well inside.
    OTHER = (0.5, 0.25)

    def __init__(self, mask):
        self.full_shape, self.hole = mask.shape, mask
        H0, W0 = mask.shape
        self.edge = ndi.binary_dilation(mask, ndi.generate_binary_structure(2, 1)) & ~mask
        self.f = int(np.ceil(np.sqrt(mask.sum() / self.MAX_UNKNOWNS))) if mask.sum() > self.MAX_UNKNOWNS else 1
        cm = mask
        if self.f > 1:
            f = self.f
            Hc, Wc = -(-H0 // f), -(-W0 // f)
            pad = np.zeros((Hc * f, Wc * f), bool)
            pad[:H0, :W0] = mask
            cm = pad.reshape(Hc, f, Wc, f).any(axis=(1, 3))
        self.mask = cm
        self.harmonic = _Factorized(_SOLVERS[0], cm, cm)
        depth = ndi.distance_transform_edt(mask)
        self.local = [_Factorized(t, mask, mask & (depth <= 5 * r), 1.0 / r ** 2)  # ~0 beyond
                      for t, r in zip(_SOLVERS[1:], self.REACH)]
        for system in (self.harmonic, *self.local):
            system.get()

    def solve(self, d):
        """d: HxW (only the pixels just outside the mask matter) -> HxW field, harmonic inside, 0 outside."""
        f = self.f
        if f > 1:  # boundary values on the coarse grid: block means of d
            H0, W0 = d.shape
            Hc, Wc = self.mask.shape
            pad = np.zeros((Hc * f, Wc * f))
            pad[:H0, :W0] = d
            d = pad.reshape(Hc, f, Wc, f).mean(axis=(1, 3))
        o = _apply(self.harmonic, d)
        if f > 1:  # outside the hole the edge's own difference: scaled up, the hole's rim leans toward it, not toward 0
            o = np.where(self.mask, o, d)
            o = ndi.zoom(o, f, order=1)[:self.full_shape[0], :self.full_shape[1]] * self.hole
        return o

    def solve_local(self, d, which=0):
        """d: HxW -> HxW field equal to d at the edge, fading to 0 within a few REACH[which] inside."""
        return _apply(self.local[which], d)

    def drift(self, d, src):
        """Per edge pixel: 1 where the edge difference is the fill's colour drift, -> 0 where the fill shows other
        content than the photo there; and the smoothed difference and its typical value. d, src: HxWx3."""
        b = _box(self.edge, 20)
        edge = self.edge[b]
        e = edge.astype(np.float32)
        den = np.maximum(ndi.gaussian_filter(e, 4.0), 1e-6)[..., None]
        lo = blur(d[b] * e[..., None], 4.0) / den  # difference along the edge, smoothed
        ph = blur(src[b] * e[..., None], 4.0) / den  # the photo there, and the fill
        q = np.log((ph + 10.0) / (np.maximum(ph - lo, 0.0) + 10.0))  # colour ratio photo/fill
        q -= np.median(q[edge], axis=0)
        lum = q.mean(-1)
        hue = np.linalg.norm(q - lum[..., None], axis=-1)
        w = np.ones(d.shape[:2], np.float32)
        w[b] = 1.0 / (1.0 + ((lum / self.OTHER[0]) ** 2 + (hue / self.OTHER[1]) ** 2) ** 2)
        lo_full = np.zeros(d.shape, np.float32)
        lo_full[b] = lo
        return w, lo_full, np.median(lo[edge], axis=0)

    def field(self, d, src):
        """d: HxWx3 edge differences (photo - fill), src: HxWx3 photo -> HxWx3 correction (0 outside the mask).
        The fill's colour drift is spread over the whole hole, pixel-level differences fade within a few pixels,
        stretches of edge with other content in the fill are matched there and not spread."""
        if not self.edge.any():  # the hole is the whole area: nothing to match
            return np.zeros(d.shape, np.float32)
        w, lo, typ = self.drift(d, src)
        other = (lo - typ) * (1.0 - w)[..., None]
        smooth = lo - other
        out = np.empty(d.shape, np.float32)

        def channel(ch):
            out[..., ch] = (self.solve(smooth[..., ch]) + self.solve_local(d[..., ch] - lo[..., ch])
                            + self.solve_local(other[..., ch], 1))
        _each(channel)
        return out


_SOLVERS = [_Thread(f"solver {k}") for k in range(3)]  # a Membrane's three parts
_STARTED = _Thread("solvers")  # start(): one Membrane after the other


@atexit.register
def _end():
    """The threads with factorizations end before Python does: cut off by it, one leaves an error that would become the
    program's exit code (SciPy's, as it clears what the thread still has)."""
    for t in _SOLVERS:
        t.todo.put(None)
    for t in _SOLVERS:
        t.thread.join()


def start(mask, made=None):
    """Membrane(mask) made on a thread of its own: its Future. A second or two of work that needs only the hole, so it
    is done while the area is rendered and the model draws. made: the one started before, kept unless it failed (no
    memory: tried again)."""
    if made is None or made.done() and made.exception() is not None:
        return _STARTED.submit(Membrane, mask)
    return made


def _texture_outside(src, mask, win=9):
    """Local standard deviation of luminance, from the pixels outside `mask` only (the object does not count)."""
    w = (~mask).astype(np.float32)
    lum = src.astype(np.float32) @ LUMA
    n = np.maximum(ndi.uniform_filter(w, win), 1e-6)
    m1 = ndi.uniform_filter(lum * w, win) / n
    m2 = ndi.uniform_filter(lum * lum * w, win) / n
    return np.sqrt(np.maximum(m2 - m1 * m1, 0.0))


def flat_region(src, mask, membrane, flat=4.5, share=0.8, level=0.7):
    """The part of the hole that continues flat surroundings — sky above all, also a plain wall — and their colours
    spread into it. Which stretches of the edge are flat (the photo just outside is smooth: under `flat` levels of
    local deviation over `share` of a small neighbourhood) is spread into the hole harmonically, like the membrane's
    colour drift: where the edge turns from sky to wall, the line between them inside the hole runs straight across.
    src: HxWx3 uint8 area, mask: bool hole. Returns (bool HxW region inside the hole, HxWx3 uint8: the photo with
    the flat colours spread into the hole)."""
    if not membrane.edge.any():
        return np.zeros_like(mask), src
    r = max(8, mask.shape[0] // 60)
    out = ~mask
    smooth = (_texture_outside(src, mask) < flat) & out
    den = np.maximum(ndi.uniform_filter(out.astype(np.float32), 2 * r + 1), 1e-6)
    f = ndi.uniform_filter(smooth.astype(np.float32), 2 * r + 1) / den
    f = np.clip((f - share) / (1 - share), 0, 1) * out
    if not f[membrane.edge].any():
        return np.zeros_like(mask), src
    weight = membrane.solve(f)
    region = mask & (weight > level)
    col = np.stack(_each(lambda c: membrane.solve(src[..., c].astype(np.float64) * f)), -1)
    col /= np.maximum(weight, 1e-3)[..., None]
    return region, np.where(mask[..., None], np.clip(col, 0, 255), src).round().astype(np.uint8)


def match_flat(blended, field, region, other=40.0):
    """The colour of a held flat region (flat_region), after seamless(). SDXL renders the whole area in its own
    colours (a blue sky comes out grey) and seamless() takes that drift out of the fill as a whole — but a held sky
    did not drift, so it comes out over-corrected (a saturated silhouette of the object, 15–45 levels off, measured).
    Its low frequencies are brought back to the field's, its fine detail kept; so are the fill's sky pixels just
    beyond the region. Pixels the fill turned into something else (SDXL may put the wall back where the region went
    too far) are left alone. blended: PIL area image; field: HxWx3 uint8; region: bool. Returns a PIL image (pixels
    outside the hole may change too: they are the photo's in every use of a fill)."""
    out = np.asarray(blended).astype(np.float32)
    if not region.any():
        return blended
    side = region.shape[0]
    sig = max(4.0, side / 200)
    reach = max(8, side // 25)  # SDXL continues the held sky's colour a little beyond it: that is over-corrected too
    b = _box(region, reach + int(3 * sig) + 4)
    c, reg = out[b], region[b]
    diff = field[b].astype(np.float32) - c
    near = blur(diff, 2.0)
    over = np.median(near[reg], axis=0)  # the over-correction can be large: what is near it is over-corrected sky
    to_over = np.linalg.norm(near - over, axis=-1)
    # beyond the region only smooth pixels (sky, not a stone of a similar colour) that look over-corrected rather
    # than right (seamless() got the sky SDXL drew itself right)
    beyond = (_texture_outside(c, np.zeros(reg.shape, bool)) < 6.0) & (to_over < np.linalg.norm(near, axis=-1))
    zone = ndi.binary_dilation(reg, iterations=reach) & (np.abs(near - over).max(-1) < other) & (reg | beyond)
    w = zone.astype(np.float32)
    den = np.maximum(ndi.gaussian_filter(w, sig), 1e-3)
    low = blur(diff * w[..., None], sig) / den[..., None]
    a = ndi.gaussian_filter(w, 1.5) * zone
    out[b] = c + a[..., None] * low
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8))


def _band(x, s1=1.2, s2=5.0):
    """Mid-frequency detail (surface mottling), above the scale of single-pixel noise."""
    return ndi.gaussian_filter(x, s1) - ndi.gaussian_filter(x, s2)


def _robust_std(v, axis=None):
    med = np.median(v, axis=axis, keepdims=True)
    return 1.4826 * np.median(np.abs(v - med), axis=axis)


def texture_field(src, out, mask, rng, block=32, nearest=12):
    """src, out: HxWx3 float (photo, blended fill). Mid-frequency luminance texture for the hole, made of patches
    from around it. Each place in the hole gets one of the `nearest` patches whose colour matches the fill there;
    the patch only lands on the pixels of that colour, scaled to the texture the fill is missing compared to it.
    Nothing where the fill already has enough, or where no patch around has its colour (a dark doorway next to a
    column and a plant, sky next to a stone wall). Patch levels are robust (median-based): a few dark gaps between
    stones do not count as texture."""
    H, W = mask.shape
    ring_w = max(24, block * 1.5)
    box = _box(mask, int(ring_w) + 2 * block)  # the ring, its patches and the filters' reach
    src, out, mask = src[box], out[box], mask[box]
    h, w = mask.shape
    ring = (ndi.distance_transform_edt(~mask) <= ring_w) & ~mask
    inner = ndi.binary_erosion(mask, iterations=4)
    if ring.sum() < 4 * block * block or inner.sum() < 200:
        return None
    s, h2 = block / 4, block // 2
    bs, bo = _band(src @ LUMA), _band(out @ LUMA)
    # source patches (on a grid, for variety): blocks fully in the ring without a colour step (door or column
    # edges, the skyline…)
    low = blur(src, s)
    step = np.max(_each(lambda ch: ndi.maximum_filter(low[..., ch], block) - ndi.minimum_filter(low[..., ch], block)),
                  axis=0)
    ok = ndi.binary_erosion(ring, structure=np.ones((block, block), bool)) & (step < 12 + 0.25 * (low @ LUMA))
    grid = np.zeros_like(ok)
    grid[::block // 4, ::block // 4] = True
    cy, cx = np.nonzero(ok & grid)
    if len(cy) < 8:
        return None
    patches = np.stack([bs[y - h2:y + h2, x - h2:x + h2] for y, x in zip(cy, cx)])
    p_std = np.maximum(_robust_std(patches.reshape(len(cy), -1), axis=1), 1e-3)
    p_col = low[cy, cx]
    # the fill's own colour (around a place, and per pixel) and texture level, from hole pixels only
    m = mask.astype(np.float32)

    def in_hole(a, sigma):
        den = np.maximum(ndi.gaussian_filter(m, sigma), 1e-3)
        if a.ndim == 3:
            return blur(a * m[..., None], sigma) / den[..., None]
        return ndi.gaussian_filter(a * m, sigma) / den

    f_col, f_pix = in_hole(out, s), in_hole(out, s / 2)
    f_lev = np.sqrt(in_hole(bo ** 2, 4.0))

    win = np.outer(np.hanning(block), np.hanning(block)).astype(np.float32) + 1e-3
    T, Wt, W2, P = (np.zeros((h, w), np.float32) for _ in range(4))
    ys, xs = np.nonzero(mask)
    for y0 in range(max(0, ys.min() - h2), ys.max() + 1, h2):
        for x0 in range(max(0, xs.min() - h2), xs.max() + 1, h2):
            cell = (slice(y0, y0 + block), slice(x0, x0 + block))  # cut at the image border
            if not mask[cell].any():
                continue
            yc, xc = min(y0 + h2, h - 1), min(x0 + h2, w - 1)
            c = f_col[yc, xc]
            tol = 8 + 0.12 * float(c @ LUMA)
            match = np.nonzero(np.sum((p_col - c) ** 2, axis=1) < tol * tol)[0]
            if not len(match):
                continue  # nothing around looks like the fill here: no texture
            near = match[np.argsort((cy[match] - yc) ** 2 + (cx[match] - xc) ** 2)[:nearest]]
            k = near[rng.integers(len(near))]
            fp = f_pix[cell]
            ch, cw = fp.shape[:2]
            gate = np.exp(-np.sum((fp - p_col[k]) ** 2, axis=-1) / (2 * tol * tol))  # only on pixels of its colour
            ww = win[:ch, :cw] * gate
            T[cell] += patches[k][:ch, :cw] / p_std[k] * ww
            Wt[cell] += ww
            W2[cell] += ww * ww
            P[cell] += ww * p_std[k]
    T = T / np.sqrt(np.maximum(W2, 1e-9))  # unit level where patches overlap (not averaged down)
    P = P / np.maximum(Wt, 1e-9)
    add = np.sqrt(np.maximum(P ** 2 - f_lev ** 2, 0.0)) * np.clip(Wt, 0, 1)
    if add[inner].max(initial=0) < 0.25:
        return None
    full = np.zeros((H, W), np.float32)
    full[box] = T * add
    return full


def seamless(cand, src, mask, membrane=None, seed=0, texture=True):
    """cand, src: PIL RGB area images; mask: bool hole (the grown removal mask). Returns the blended PIL image
    (equal to src outside the mask). texture=False: no texture match (a fill drawn near the photo's resolution has
    its own; the copied patches can carry an edge next to the hole into it as streaks)."""
    c = np.asarray(cand).astype(np.float32)
    s = np.asarray(src).astype(np.float32)
    membrane = membrane or Membrane(mask)
    d = blur(s - c, 1.2)  # edge differences, lightly denoised
    out = c + membrane.field(d, s)
    out = np.where(mask[..., None], out, s)
    tex = texture_field(s, out, mask, np.random.default_rng(seed)) if texture else None
    if tex is not None:
        fade = ndi.gaussian_filter(mask.astype(np.float32), 2.0) * mask  # no texture step at the very edge
        out += (tex * fade)[..., None]
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8))
