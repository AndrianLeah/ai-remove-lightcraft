"""A removal, and the area of the photo it is made in."""
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

import blend
import engines
from geometry import apply_t, grow, invert_t, match_orientation
from kept import log
from modelspecs import DRAW_MODELS, LABEL_MODELS, reflection_variant

# a split selection's parts (split_selection): pieces that see each other are joined while the part's area stays
# within this many sensor px — 1.5 times the generative models' 1024 px: no part is drawn much smaller than the photo
PART_MOST = 1536


def pattern_size(raw):
    """The side of the raw's colour-pattern tile: 2 (Bayer; also a picture's, which has none), 6 (Fuji X-Trans)."""
    return getattr(raw, "pdim", (2, 2))[0]


def plan_region(raw, mask_e, lum_e, t=None, margin=1.35, square=True, box=None):
    """The sensor area around mask_e (side = margin x the object's extent) and the object's hole in it: a square, at
    most the photo's short side. square=False: an object longer than that (a pole as tall as a portrait photo, from
    its lamp to its base) gets an area as long as it needs along that axis — in a square its ends were left out, and
    never removed. Such an area is filled in squares (Session.tile_plan). box: the hole in that area instead."""
    if t is None:
        t, __ = match_orientation(raw.preview_lum(), lum_e)
    y0, x0, h, w = raw.frame
    oriented_shape = apply_t(np.zeros((h, w), bool), t).shape
    m = Image.fromarray((mask_e * 255).astype(np.uint8)).resize((oriented_shape[1], oriented_shape[0]), Image.BILINEAR)
    sensor = invert_t(np.asarray(m) > 64, t)
    ys, xs = np.nonzero(sensor)
    long_edge = max(h, w)
    g = max(6, int(round(0.004 * long_edge)))  # cover the object's soft edge pixels, nothing more
    by0, by1, bx0, bx1 = ys.min() - g, ys.max() + g, xs.min() - g, xs.max() + g
    side = int(max(by1 - by0, bx1 - bx0) * margin)
    side = int(np.clip(max(side, 384), 0, min(h, w)))
    q = pattern_size(raw)  # the area sits on the colour pattern's tile (2: Bayer, 6: X-Trans)
    side -= side % q
    H = W = side
    if not square:  # longer than the square can be: as long as it needs (and the photo allows) along that axis
        if by1 - by0 > side:
            H = int(np.clip((by1 - by0) * margin, side, h)) // q * q
        if bx1 - bx0 > side:
            W = int(np.clip((bx1 - bx0) * margin, side, w)) // q * q
    cy, cx = (by0 + by1) // 2, (bx0 + bx1) // 2
    ry0 = int(np.clip(cy - H // 2, 0, h - H)); rx0 = int(np.clip(cx - W // 2, 0, w - W))
    ry0 -= ry0 % q; rx0 -= rx0 % q
    if box is not None:
        ry0, rx0, H, W = box[0] - y0, box[2] - x0, box[1] - box[0], box[3] - box[2]
    reg_mask = grow(sensor[ry0:ry0 + H, rx0:rx0 + W], g)
    box = (y0 + ry0, y0 + ry0 + H, x0 + rx0, x0 + rx0 + W)
    log(f"area {W}x{H} px | mask {int(reg_mask.sum())} px")
    return t, box, reg_mask


def split_selection(mask, scale, margin=1.35, units=None, most=PART_MOST):
    """The selection (bool, base.png's frame) as the parts to remove one after another, each in its own area. In one
    area, a person far on the left and a sign far on the right make that area as wide as the photo, which a model sees
    at about its own size (~1 Mpx): every part of it filled soft. Apart, each is filled near the model's size.
    - Pieces: each of `units` (the objects selected: a Describe instance, a SAM click, a brush stroke), its bits
      closer than plan_region's edge cover joined; without units, the selection's own pieces.
    - What a piece's fill sees: its area (plan_region's: margin x the extent, at least 384 sensor px). A long piece
      filled in squares along it (tiles.py) sees less, but not with every model (SDXL fills a square area in one
      pass): its whole area is the safe reckoning, which only makes it come after the pieces that area holds.
    - Two pieces that each see some of the other are one part (a person and their shadow, a person and their bag):
      neither could be filled with the other still there, in sight — while that part's area stays within `most`
      sensor px (or within what one of them takes already). A crowd shoulder to shoulder made one part half the
      photo wide (a street in Pompeii), which every model drew soft; now it is several, filled one after another.
    - The order lets an area hold only parts filled before it, when it can: the window fills them one after another,
      each from the photo with the earlier ones applied (Session.new_removal). A part that holds no other comes in
      reading order; parts that see each other (a crowd), the one that sees the fewest still to remove first.
    scale: base.png px per sensor px (Session.base_scale). Returns bool masks in that order, whose union is mask."""
    H, W = mask.shape
    if not mask.any():
        return []
    g = max(6 * scale, 0.004 * max(H, W))  # plan_region's cover of the object's soft edge, in base.png px
    lab = np.zeros((H, W), np.int32)
    n = 0
    for u in list(units or []) + [mask]:  # the selection itself last: what no unit covers (an erased unit's rest)
        own = u & mask & (lab == 0)
        if not own.any():
            continue
        ys, xs = np.nonzero(own)
        pad = int(np.ceil(g)) + 1
        sl = (slice(max(0, ys.min() - pad), ys.max() + pad + 1), slice(max(0, xs.min() - pad), xs.max() + pad + 1))
        sub = own[sl]
        ul, k = ndi.label(ndi.distance_transform_edt(~sub) <= g)
        ul[~sub] = 0
        lab[sl][sub] = ul[sub] + n
        n += k
    comps = [(i + 1, sl, lab[sl] == i + 1) for i, sl in enumerate(ndi.find_objects(lab)) if sl is not None]
    cap = most * scale  # in base.png px

    def bbox(group):
        return (min(comps[c][1][0].start for c in group), max(comps[c][1][0].stop for c in group),
                min(comps[c][1][1].start for c in group), max(comps[c][1][1].stop for c in group))

    def area(group):  # plan_region's area, in base.png px: (y0, y1, x0, x1)
        by0, by1, bx0, bx1 = bbox(group)
        by0, by1, bx0, bx1 = by0 - g, by1 + g, bx0 - g, bx1 + g
        side = min(max(max(by1 - by0, bx1 - bx0) * margin, 384 * scale), min(H, W))
        h = min(max((by1 - by0) * margin, side), H) if by1 - by0 > side else side
        w = min(max((bx1 - bx0) * margin, side), W) if bx1 - bx0 > side else side
        y0 = int(np.clip((by0 + by1 - h) / 2, 0, H - h))
        x0 = int(np.clip((bx0 + bx1 - w) / 2, 0, W - w))
        return y0, int(np.ceil(y0 + h)), x0, int(np.ceil(x0 + w))

    def holds(a, group):  # whether area a has a pixel of the group's parts
        for c in group:
            __, (ys, xs), m = comps[c]
            y0, y1, x0, x1 = max(a[0], ys.start), min(a[1], ys.stop), max(a[2], xs.start), min(a[3], xs.stop)
            if y0 < y1 and x0 < x1 and m[y0 - ys.start:y1 - ys.start, x0 - xs.start:x1 - xs.start].any():
                return True
        return False

    def side(a):
        return max(a[1] - a[0], a[3] - a[2])

    groups = [[c] for c in range(len(comps))]
    areas = [area(gr) for gr in groups]
    h = [[i != j and holds(areas[i], groups[j]) for j in range(len(groups))] for i in range(len(groups))]
    tried = set()  # pairs whose part would be too large: kept apart
    while True:  # join two parts that see each other, while the joined one stays small enough; one at a time
        k = len(groups)
        pair = None
        for i in range(k):
            for j in range(i + 1, k):
                if h[i][j] and h[j][i] and (id(groups[i]), id(groups[j])) not in tried:
                    a = area(groups[i] + groups[j])
                    if side(a) <= max(cap, 1.05 * max(side(areas[i]), side(areas[j]))):
                        pair = (i, j, a)
                        break
                    tried.add((id(groups[i]), id(groups[j])))
            if pair:
                break
        if pair is None:
            break
        i, j, a = pair
        groups[i] = groups[i] + groups.pop(j)  # a new list: pairs tried with the old one are tried again
        areas.pop(j)
        areas[i] = a
        h.pop(j)
        for row in h:
            row.pop(j)
        for x in range(len(groups)):  # only the joined part's row and column change
            h[i][x] = x != i and holds(areas[i], groups[x])
            h[x][i] = x != i and holds(areas[x], groups[i])
    order, left = [], set(range(len(groups)))
    while left:  # each part after those its area holds; among the free ones, in reading order
        free = [i for i in left if not any(h[i][j] for j in left)]
        if free:
            i = min(free, key=lambda i: (areas[i][0] // max(1, H // 8), areas[i][2]))
        else:  # parts that see each other (too large to be one): the one that sees the fewest still to remove
            i = min(left, key=lambda i: (sum(h[i][j] for j in left), areas[i][0] // max(1, H // 8), areas[i][2]))
        order.append(i)
        left.discard(i)
    return [np.isin(lab, [comps[c][0] for c in groups[i]]) for i in order]


def shadows_touching(found, mask, scale, most=4.0):
    """Of the shadows SAM 3 finds in the photo (Describe "shadow": bool masks, base.png's frame), those of the
    selection: touching one of its parts (within plan_region's edge cover), and at most `most` times the size of the
    parts they touch — a person's long shadow at a low sun, not a building's shade a person stands in. Their union
    outside the selection, or None."""
    if not found or not mask.any():
        return None
    g = max(6 * scale, 0.006 * max(mask.shape))
    lab, n = ndi.label(mask)
    sizes = np.bincount(lab.ravel(), minlength=n + 1)
    near = ndi.distance_transform_edt(~mask, return_indices=True)
    dist, (iy, ix) = near
    out = np.zeros_like(mask)
    for m in found:
        touch = m & (dist <= g)
        if not touch.any():
            continue
        parts = np.unique(lab[iy[touch], ix[touch]])
        if m.sum() <= most * sizes[parts[parts > 0]].sum():
            out |= m
    out &= ~mask
    return out if out.any() else None


class Removal:
    """One removal: its own area of the photo, its own variants and the chosen one. Removals are applied in order;
    each sees the chosen fills of the earlier ones."""

    def __init__(self, rid, mask_e):
        self.id, self.mask_e = rid, mask_e
        self.candidates = []  # (label, PIL area image, already blended into the photo)
        self.chosen = None  # index into candidates
        self.user_picked = False
        self.counts = {}  # model -> variants made so far
        self.hints = []  # what Describe found in its selection ("person", "bag"): told to Qwen-Image's namer
        self.prefill = None
        self.deleted = False
        self.preview = {}  # label -> (patch uint8 HxWx3, alpha float HxW) in base.png's look and frame
        self.png = {}  # encoded images for the project file (label / "selection" / "area" -> PNG bytes)
        self.mask_name = None  # the app's mask it was made from (the panel): not carried to the result
        self.gain = None  # render gain of this area (set once, stored in the project: variants depend on it)
        # label -> bool hole of a variant that also removed the object's shadow/reflection (OSOR; ObjectClear's in
        # projects made before 1.5):
        # the area's own hole grown by what the model changed. Other variants use reg_mask.
        self.holes = {}
        self.hole_cache = {}  # label -> (mask image, alpha, alpha in base.png's frame)
        self.flat = False  # (region, colours) of the sky its hole continues (blend.flat_region), None: none, False: not yet
        self.plans = {}  # (model, refine?, variant whose hole it is or None) -> (engine size, tiles.Plan) or None
        self.shape = None  # (width, length) of its hole (tiles.shape), once
        self.scale = {}  # label -> how enlarged that variant's fill is (Session.enlarged), for those made here
        self.reflection = False  # made by "Remove reflections" (REFLECTION_MODELS); reopened: its labels say it
        self.fill = False  # made by "Draw something new" (DRAW_MODELS): stored in the project
        # its reflection's light as the model found it (engines.reflection_light: float16, at the model's size,
        # upright): the project keeps it instead of a picture, and how much of it is taken away is its strength
        self.light = None
        self.strength = engines.mf.REFLECTION_STRENGTH
        self.small = None  # its area as the window needs it (Session._reflection_area): no full-size render
        # the area image (render space, earlier removals applied) and its blend solver are made when first needed:
        # a reopened project shows its removals at once, and an area is rendered from the RAW only to change it or
        # to write the DNG (_load: Session._load_area), which needs no solver. _membrane: (the hole it is for, Future)
        self._src, self._load, self._membrane = None, None, (None, None)

    @property
    def src(self):
        if self._src is None and self._load is not None:
            self._load(self)
        return self._src

    @src.setter
    def src(self, im):
        self._src = im

    def start_solver(self):
        """The blend's solver for the hole as it is now, made from here on beside what comes before the first blend
        (the area's rendering, the model): called where a variant will be made, and only there."""
        mask, made = self._membrane
        self._membrane = self.reg_mask, blend.start(self.reg_mask, made if mask is self.reg_mask else None)

    @property
    def membrane(self):
        """blend.Membrane of the area's hole (sparse factorizations, 1-2 s for a large area), waited for if it is still
        being made (start_solver)."""
        self.start_solver()
        return self._membrane[1].result()

    def chosen_label(self):
        return None if self.chosen is None else self.candidates[self.chosen][0]

    def reflects(self):
        """Whether it takes a reflection away ("Remove reflections") rather than filling a hole."""
        return self.reflection or any(reflection_variant(label) for label, __ in self.candidates)

    def draws(self):
        """Whether it draws something new where the selection is ("Draw something new") rather than removing it."""
        return self.fill or any(LABEL_MODELS.get(label.split()[0]) in DRAW_MODELS for label, __ in self.candidates)

    def kind(self):
        """What it does, as model_kind says of a model: only models of its kind make its variants."""
        return "reflect" if self.reflects() else "draw" if self.draws() else "remove"


def picks_of(removals):
    return {r.id: (r.chosen_label(), getattr(r, "strength", None)) for r in removals
            if not r.deleted and r.chosen is not None}
