"""A photo's removals: the area each is made in, rendered from the photo with the earlier ones applied, and the photo with
the chosen variants in place."""
import time

import numpy as np
from PIL import Image, ImageFilter

from geometry import apply_t, rect_t
from kept import log, measured
from modelspecs import reflection_variant
from rawdng import RawDNG
from removal import Removal, plan_region

SRGB16 = (RawDNG.oetf(np.arange(65536) / 65535) * 255).round().astype(np.uint8)  # 16-bit linear -> 8-bit sRGB


def tone_curve(xs, ys):
    """One channel's curve from a removal's render space to base.png's developed look (the window's preview), as a
    256-entry uint8 table, fitted on the pixels around the hole: xs their render values, ys the photo's (uint8).
    Each value's median, from values with at least 1 in 10,000 of the pixels (and 4): a handful of stray ones — 5
    pixels at red 0 that were 183 in the photo, beside a man at the edge of a Pompeii street — had taken the whole
    lower half of the red channel to 174 through the monotone step, and the fill showed red. Made monotone by pooling
    neighbours weighted by their pixel counts (isotonic regression), then smoothed. Too few pixels: the identity."""
    ident = np.arange(256, dtype=np.uint8)
    if xs.size < 500:
        return ident
    order = np.argsort(xs, kind="stable")  # the pixels of each value together: one pass, not 256 scans
    xs_s, ys_s = xs[order], ys[order]
    cuts = np.searchsorted(xs_s, np.arange(257))
    least = max(4, int(1e-4 * xs.size))
    known, vals, weights = [], [], []
    for v in range(256):
        sel = ys_s[cuts[v]:cuts[v + 1]]
        if sel.size >= least:
            known.append(v)
            vals.append(float(np.median(sel)))
            weights.append(sel.size)
    if len(known) < 8:
        return ident
    blocks = []  # pool adjacent violators: [value, weight, values pooled]
    for v, w in zip(vals, weights):
        blocks.append([v, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    vals = [b[0] for b in blocks for __ in range(b[2])]
    lut = np.interp(np.arange(256), known, vals)
    lut = np.convolve(np.pad(lut, 3, mode="edge"), np.ones(7) / 7, mode="valid")
    return np.clip(np.maximum.accumulate(lut), 0, 255).astype(np.uint8)


class Areas:
    """Part of airemove.Session: what it calls on self is there."""

    def working_cfa(self, upto=None):
        """The sensor data with the chosen fills of the removals before `upto` (all if None) applied. When only
        removals were added after the ones applied already (a project reopened area by area, a new removal), just
        those are applied: each fill once, not every earlier one again for each removal."""
        rs = self.removals
        if upto is not None and upto in rs:
            rs = rs[:rs.index(upto)]
        rs = [r for r in rs if not r.deleted and r.chosen is not None]
        key = tuple((r.id, r.chosen_label(), tuple(r.box), r.strength if r.reflects() else None) for r in rs)
        with self._area_lock:
            done = self._work_key
            if done is None or key[:len(done)] != done:
                self._work_cfa, self._work_key = self.raw.cfa.copy(), ()
            for i in range(len(self._work_key), len(rs)):
                r = rs[i]
                y0, y1, x0, x1 = r.box
                cfa = self._work_cfa
                if reflection_variant(r.chosen_label()):  # its strength of the reflection's light, where its
                    # selection is, off the raw's own values
                    light, alpha = self._reflection(r)
                    take = light * (r.strength * alpha[..., None])
                    cfa[y0:y1, x0:x1] = self.raw.subtract_region(r.box, take, r.gain, cfa=cfa)
                else:
                    fill = r.filled()  # may render r's own area first (Removal.src), from the data before it
                    cfa[y0:y1, x0:x1] = self.raw.fill_region(r.box, fill, r.gain, self.hole(r)[1], cfa=cfa,
                                                             rng_seed=r.id)
                self._work_key = key[:i + 1]
            return self._work_cfa

    def area_ready(self, r):
        """Whether r's area is rendered already (a reopened removal's is, at its first change; a reflection removal's
        is the half-size one the window shows, _reflection_area)."""
        return r.small is not None if r.reflects() else r._src is not None

    def ensure_area(self, r):
        return self._reflection_area(r) if r.reflects() else r.src

    def _load_area(self, r):
        """Removal.src of a reopened removal: its area rendered from the photo with the earlier removals applied."""
        with self._area_lock:
            if r._src is None:
                t0 = time.time()
                self._init_area(r, upto=r)
                log(f"#{r.id}: area rendered from the photo in {time.time() - t0:.1f}s")

    @staticmethod
    def leaks(r):
        """Whether part of r's selection lies outside its area (fit_area)."""
        Y0, Y1, X0, X1 = r.base_rect
        inside = np.zeros(r.mask_e.shape, bool)
        inside[Y0:Y1, X0:X1] = True
        return (r.mask_e & ~inside).sum() >= 20

    def fit_area(self, r):
        """A removal whose area leaves part of its selection out — made before areas could be longer than the photo's
        short side: those parts were never removed (a pole's base). Its area grows to hold all of the selection; its
        variants stay as they were (each keeps the old hole, in the larger area), new ones fill all of it. Returns
        whether it grew."""
        if not self.leaks(r):
            return False
        __, box, __ = plan_region(self.raw, r.mask_e, self.lum_e, self.t, square=False)
        oy0, oy1, ox0, ox1 = r.box
        box = (min(box[0], oy0), max(box[1], oy1), min(box[2], ox0), max(box[3], ox1))
        if box == tuple(r.box):
            return False
        __, __, reg = plan_region(self.raw, r.mask_e, self.lum_e, self.t, box=box)
        old_reg, old_cands = r.reg_mask, list(r.candidates)
        dy, dx = oy0 - box[0], ox0 - box[2]
        h, w = old_reg.shape

        def placed(a):  # an old area's bool array in the new area
            out = np.zeros(reg.shape, bool)
            out[dy:dy + h, dx:dx + w] = a
            return out
        old_holes = {label: placed(r.holes.get(label, old_reg)) for label, __ in old_cands}
        r.box, r.reg_mask = box, reg | placed(old_reg)
        self._init_area(r, upto=r)
        r.candidates = []
        for label, im in old_cands:
            a = np.asarray(r.src).copy()
            a[dy:dy + h, dx:dx + w] = np.asarray(im.convert("RGB"))
            r.candidates.append((label, Image.fromarray(a)))
            r.holes[label] = old_holes[label]
        r.png.clear()  # images, holes and the area changed: encoded again at the next save
        r.preview, r.hole_cache, r.plans, r.shape, r.flat = {}, {}, {}, None, False
        self._work_cfa, self._work_key = None, None
        log(f"#{r.id}: area grown to hold its whole selection, {box[3] - box[2]}x{box[1] - box[0]} px"
            f" ({len(old_cands)} variants kept)")
        return True

    def new_removal(self, mask_e, hints=None, reflection=False, draw=False):
        """A removal for mask_e (bool, base.png frame): its area, rendered from the photo as it is now (earlier
        removals applied). hints: what Describe found in it (Removal.hints). reflection: one that takes a reflection
        away ("Remove reflections"), the whole photo when mask_e is all of it. draw: one that draws something new
        ("Draw something new", DRAW_MODELS), in a square area: drawn in one pass, never in squares."""
        self.working_cfa()  # a reopened project's areas are rendered once, first: not part of this one's time
        t0 = time.time()
        r = Removal(self.next_id, mask_e)
        r.hints = list(hints or [])
        r.reflection, r.fill = reflection, draw
        self.next_id += 1
        _, r.box, r.reg_mask = plan_region(self.raw, mask_e, self.lum_e, self.t, square=draw)
        self._init_area(r)
        self.removals.append(r)
        measured("reflection_area" if reflection else "area", time.time() - t0)  # a reflection's: half size
        return r

    def plan_removal(self, mask_e, hints=None):
        """A removal for mask_e that waits for its model ("Split selection": one per part, split_selection): its area
        is planned now and rendered at its first variant, from the photo with the removals before it applied, as a
        reopened removal's is (_load_area)."""
        r = Removal(self.next_id, mask_e)
        r.hints = list(hints or [])
        self.next_id += 1
        __, r.box, r.reg_mask = plan_region(self.raw, mask_e, self.lum_e, self.t, square=False)
        self._masks(r)
        r._load = self._load_area
        self._place(r)
        self.removals.append(r)
        return r

    def _init_area(self, r, upto=None):
        """The area image (photo with the earlier removals applied: those before `upto`, else all), its masks and
        preview placement. Its blend solver is made at the first blend (Removal.membrane)."""
        with self._area_lock:
            if r.reflection:  # shown from a half-size area (_place: _reflection_area), the model gets its own render
                self._masks(r)
                self._place(r)
                return
            srgb, r.gain = self.raw.render(r.box, r.gain, cfa=self.working_cfa(upto))  # gain None: from this area
            r.src = Image.fromarray((srgb * 255).round().astype(np.uint8))
            self._masks(r)
            r.membrane = None
            self._place(r)
        # for adopting results made before projects existed (_work_areas); quick PNG: they are only read back
        try:
            r.src.save(self.work / f"r{r.id}_src.png", compress_level=1)
            r.mask_img.save(self.work / f"r{r.id}_mask.png", compress_level=1)
        except OSError as e:  # a full disk: the removal does not need them
            log(f"#{r.id}: its area not kept in the work folder ({e})")

    def _masks(self, r):
        """r's hole as an image and its feathered alpha (render space), and the chosen fill on its area."""
        r.mask_img = Image.fromarray((r.reg_mask * 255).astype(np.uint8))
        r.alpha = np.asarray(r.mask_img.filter(ImageFilter.GaussianBlur(3))).astype(np.float64) / 255.0
        r.hole_cache = {}
        r.flat = False
        r.filled = lambda r=r: np.asarray(Image.composite(r.candidates[r.chosen][1], r.src, self.hole(r)[0])
                                          ).astype(np.float64) / 255.0

    def _place(self, r):
        """Where the removal's area lands in base.png, and a per-channel tone curve from the render space to
        base.png's developed look (fitted on the pixels around the hole), for the window's preview."""
        y0, x0, h, w = self.raw.frame
        by0, by1, bx0, bx1 = r.box
        Y0, Y1, X0, X1 = rect_t((by0 - y0, by1 - y0, bx0 - x0, bx1 - x0), (h, w), self.t)
        s = self.base_scale
        Y0, Y1, X0, X1 = (int(round(v * s)) for v in (Y0, Y1, X0, X1))
        Y1, X1 = min(Y1, self.base.height), min(X1, self.base.width)
        r.base_rect = (Y0, Y1, X0, X1)
        size = (max(1, X1 - X0), max(1, Y1 - Y0))
        r.base_alpha = self._base_alpha(r, r.alpha)
        keep = r.base_alpha < 0.01
        if r.reflects():  # its area and curve, fitted on all of it (_reflection_area); placed again: rendered again,
            # from the data before it
            r.small = None
            self._reflection_area(r)
            return
        if r._src is None and not r.candidates:  # a part still waiting for its model (plan_removal): no preview yet,
            r.lut = [np.arange(256, dtype=np.uint8)] * 3  # this runs again when its area is rendered (_init_area)
            return
        if r._src is None and r.candidates:  # a reopened removal: outside its hole a variant IS the area
            label, im = r.candidates[r.chosen if r.chosen is not None else 0]  # (blend.seamless), no render needed
            area = np.asarray(im.convert("RGB"))
            if label in r.holes:  # a shadow variant changed more than the area's hole
                keep = keep & (self.hole(r, label)[2] < 0.01)
        else:
            area = np.asarray(r.src)
        src_o = np.asarray(Image.fromarray(np.ascontiguousarray(apply_t(area, self.t))).resize(size, Image.BILINEAR))
        base_c = self.base_arr[Y0:Y1, X0:X1]
        r.lut = [tone_curve(src_o[..., c][keep], base_c[..., c][keep]) for c in range(3)]

    def _base_alpha(self, r, alpha):
        """An area alpha (render space) in base.png's frame, over r.base_rect."""
        Y0, Y1, X0, X1 = r.base_rect
        return np.asarray(Image.fromarray(np.ascontiguousarray(apply_t((alpha * 255).astype(np.uint8), self.t))).resize(
            (max(1, X1 - X0), max(1, Y1 - Y0)), Image.BILINEAR)).astype(np.float32) / 255.0

    def hole(self, r, label=None):
        """(mask image, alpha, alpha in base.png) of a variant (default: the chosen one): the area's hole, or for a
        variant that also removed the object's shadow, that hole grown by what the model changed."""
        label = r.chosen_label() if label is None else label
        m = r.holes.get(label)
        if m is None:
            return r.mask_img, r.alpha, r.base_alpha
        if label not in r.hole_cache:
            mi = Image.fromarray((m * 255).astype(np.uint8))
            al = np.asarray(mi.filter(ImageFilter.GaussianBlur(3))).astype(np.float64) / 255.0
            r.hole_cache[label] = (mi, al, self._base_alpha(r, al))
        return r.hole_cache[label]

    def preview(self, r, idx=None):
        """(patch, alpha) of candidate idx (default: chosen) in base.png's frame and look."""
        idx = r.chosen if idx is None else idx
        label, im = r.candidates[idx]
        if label not in r.preview:
            mi, _al, base_al = self.hole(r, label)
            Y0, Y1, X0, X1 = r.base_rect
            size = (max(1, X1 - X0), max(1, Y1 - Y0))
            if reflection_variant(label):  # at its strength (set_strength clears this)
                r.preview[label] = (self._reflection_preview(r), base_al)
                return r.preview[label]
            # outside its hole a variant is the area itself (blend.seamless): a reopened removal needs no render
            a = np.asarray(Image.composite(im, r.src, mi)) if r._src is not None else np.asarray(im.convert("RGB"))
            a = np.stack([r.lut[c][a[..., c]] for c in range(3)], -1)
            patch = np.asarray(Image.fromarray(np.ascontiguousarray(apply_t(a, self.t))).resize(size, Image.LANCZOS))
            r.preview[label] = (patch, base_al)
        return r.preview[label]

    def composite(self, only=None):
        """base.png with the chosen fill of every removal (only=[removals] to limit), as uint8 HxWx3."""
        out = self.base_arr.astype(np.float32)
        for r in self.removals:
            if r.deleted or r.chosen is None or (only is not None and r not in only):
                continue
            patch, al = self.preview(r)
            Y0, Y1, X0, X1 = r.base_rect
            sub = out[Y0:Y1, X0:X1]
            ph, pw = sub.shape[:2]
            a = al[:ph, :pw, None]
            if r.reflects():  # light taken away: its change goes on what the removals before it made (its preview is
                # base.png with only its own change, computed from the photo with them: drawn over, it hid them)
                sub += (patch[:ph, :pw].astype(np.float32) - self.base_arr[Y0:Y0 + ph, X0:X0 + pw]) * a
            else:
                sub[:] = sub * (1 - a) + patch[:ph, :pw].astype(np.float32) * a
        return np.clip(out, 0, 255).astype(np.uint8)

    def variant_view(self, r, idx=None):
        """(patch, alpha) of candidate idx as the photo shows it (the window's tiles, the panel's thumbnails): a
        reflection removal's change on what the removals before it made, as composite draws it; a fill as it is."""
        patch, al = self.preview(r, idx)
        before = [x for x in self.removals[:self.removals.index(r)] if not x.deleted and x.chosen is not None]
        if not r.reflects() or not before:
            return patch, al
        Y0, Y1, X0, X1 = r.base_rect
        h, w = patch.shape[:2]
        under = self.composite(only=before)[Y0:Y0 + h, X0:X0 + w].astype(np.int16)
        return np.clip(under + patch.astype(np.int16) - self.base_arr[Y0:Y0 + h, X0:X0 + w], 0, 255).astype(
            np.uint8), al

    def add_candidate(self, r, label, im):
        r.candidates.append((label, im))
        try:
            if not reflection_variant(label):  # (a reflection's: its light is all there is to compare)
                im.save(self.work / f"r{r.id}_{label.replace(' ', '')}.png")  # for comparing / debugging
        except OSError:
            pass
        if not r.user_picked:
            r.chosen = len(r.candidates) - 1

    def delete_variant(self, r, idx):
        """Drop variant idx of r for good (the project keeps no copy of it). If it was the chosen one, the variant
        before it is chosen (none if it was the last). New variants keep counting (FLUX 5 after FLUX 4, even if FLUX
        4 was deleted): a label is never reused. Returns the label."""
        label = r.candidates[idx][0]
        del r.candidates[idx]
        for d in (r.png, r.preview, r.holes, r.hole_cache, r.scale):
            d.pop(label, None)
        r.png.pop(label + "#hole", None)
        if r.chosen is not None and r.chosen >= idx:
            r.chosen = max(0, r.chosen - 1) if r.candidates else None
        with self._area_lock:  # LaMa's and Full detail's labels come back with another picture: applied again
            self._work_key = None
        log(f"#{r.id}: deleted variant {label}" + (f", chosen {r.chosen_label()}" if r.chosen is not None else ""))
        return label
