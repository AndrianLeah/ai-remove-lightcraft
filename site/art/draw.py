"""Draws the landing page's raccoon, frame, clouds, glass, paw and moon: site/img/*.webp and site/art/shapes.json.

    pip install pillow numpy
    python site/art/draw.py [FOLDER]

It is needed only to change a drawing: the pictures are in the repository and the page is built from them. About a
minute, on eight processes. With FOLDER, everything is written there instead, to look at it first. The words on the
speech ribbon are measured with Georgia Bold, a font of Windows and macOS.

The opening is a paper theatre in layers: shoulders, chest, each pose of the arms, head, jaw, clouds, frame. site.css
puts them in place and site.js moves them; shapes.json tells tools/build_site.py where each one goes, in the kit's
coordinates (the photo is 800 wide, 0,0 is its top-left corner). A layer that follows the head has its box measured
from the head's centre. The photos themselves are not drawn here: they are the author's own, exported by hand.
"""
import json
import math
import random
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFont

import kit
from kit import (ART, GOLD, INK, IV, JAW, PINK, TREE, Art, Strip, arc, arm, chest, cloud, curl, flat, gallery, head,
                 hold, lerp, limb, paw, rot, sleeve, spline, stroke)

HERE = Path(__file__).resolve().parent
UP = 44 / .85 - 19.6        # how much higher the raccoon leans because of the carved frame
SCALE = 1.7                 # pixels of a layer for each unit of the page
HEAD = (560, -128 - UP)     # where the head is at rest
INKS = dict(ink=(11, 11, 12), ivory=(239, 233, 220), gold=(222, 160, 38), pink=(233, 160, 138), yellow=(245, 197, 24),
            shade=(200, 148, 20))
FONTS = ("C:/Windows/Fonts/georgiab.ttf", "/System/Library/Fonts/Supplemental/Georgia Bold.ttf")


# ---- saving: few inks, lossless

def inks(im, names, steps=4, alphas=4):
    """The drawing in its own few inks: a pixel between two of them takes one of a few steps. Lossless WebP then
    stores it in half the space of a lossy one."""
    colours = [INKS[n] for n in names]
    palette = set(colours)
    for i, a in enumerate(colours):
        for b in colours[:i]:
            if len(colours) == 2 or INKS["ink"] in (a, b):
                palette |= {tuple(round(lerp(x, y, k / (steps - 1))) for x, y in zip(a, b)) for k in range(steps)}
    palette = np.array(sorted(palette), int)
    a = np.asarray(im.convert("RGBA")).astype(int)
    rgb = a[..., :3].reshape(-1, 3)
    best = np.zeros(len(rgb), int)
    nearest = np.full(len(rgb), 1 << 30)
    for i, p in enumerate(palette):
        d = ((rgb - p) ** 2).sum(1)
        closer = d < nearest
        best[closer] = i
        nearest[closer] = d[closer]
    alpha = np.round(a[..., 3] / 255 * (alphas - 1)) * 255 / (alphas - 1)
    out = np.dstack([palette[best].reshape(a.shape[0], a.shape[1], 3), alpha]).astype(np.uint8)
    out[alpha == 0] = 0
    return Image.fromarray(out, "RGBA")


def save(folder, im, name, names=("ink", "ivory")):
    inks(im, names).save(folder / f"{name}.webp", lossless=True, quality=100, method=6)


def scaled(a, scale):
    return a.im.resize((round(a.im.width * scale / a.ss), round(a.im.height * scale / a.ss)), Image.LANCZOS)


def trimmed(a):
    """The drawing without its empty margins, at the layers' scale, and its box on the page."""
    im = a.im.resize((round(a.im.width * SCALE / a.ss), round(a.im.height * SCALE / a.ss)), Image.LANCZOS)
    b = im.getchannel("A").point(lambda v: 255 if v > 10 else 0).getbbox()
    box = [round(a.x0 + b[0] / SCALE, 2), round(a.y0 + b[1] / SCALE, 2), round((b[2] - b[0]) / SCALE, 2),
           round((b[3] - b[1]) / SCALE, 2)]
    return im.crop(b), box


# ---- the raccoon's layers

def one_arm(a, A):
    paw(a, A["H"], A["spread"], A["seed"], A["side"] * A["H"].m, A["thumb"])
    sleeve(a, A["S"], A["seed"])


def poses():
    """Each pose: its arms, and where the head is while they do it."""
    def open_paws(arms):
        return [arm(*a["p"][:6], spread=1.0, over=a["p"][7]) for a in arms]

    def throw(arms):
        up = []
        for a in arms:
            side, wrist, turn, shoulder, elbow, k = a["p"][:6]
            up.append(arm(side, (wrist[0], wrist[1] - 70), side * 1.75, shoulder, (elbow[0], elbow[1] - 20), k))
        return open_paws(up)

    def rest(side, x):
        y = 8 - UP
        return [arm(side, (x, y), -.05 * side, (x - side * 92, y - 54), (x - side * 26, y - 74), spread=.12)]

    couple, man = (392, -34), (588, -40)                        # the head, low over each visitor
    couple_up, man_up = (478, -92 - UP * .4), (566, -92 - UP * .4)
    holds = hold(472, 176 - UP * .4, 125, *couple_up, dy=18)
    return {
        "rest-l": (rest(-1, 560 - 196), HEAD),
        "rest-r": (rest(1, 560 + 172), HEAD),
        "open": (open_paws(hold(338, 262, 190, *couple, dy=14)), couple),
        "grab": (hold(338, 272, 125, *couple, dy=14), couple),
        "hold": (holds, couple_up),
        "throw": (throw(holds), couple_up),
        "open2": (open_paws(hold(563, 260, 170, *man, dy=14)), man),
        "grab2": (hold(563, 268, 96, *man, dy=14), man),
        "hold2": (hold(556, 176 - UP * .4, 96, *man_up, dy=18), man_up),
    }


def front(A):
    """The part of an arm that passes over what it holds."""
    m = Image.new("L", (920, 960), 0)
    d = ImageDraw.Draw(m)
    d.polygon([(x + 20, y + 400) for x, y in A["S"].outline(26, t0=A["over"])], fill=255)
    x, y = A["H"](0, 50)
    w = 95 * A["H"].k
    d.ellipse([x - w + 20, y - w + 400, x + w + 20, y + w + 400], fill=255)
    return m


def outline(m):
    """A mask's outline as a few points, by angle around its centre: enough for these shapes."""
    a = np.asarray(m) > 0
    ys, xs = np.nonzero(a)
    cx, cy = xs.mean(), ys.mean()
    points = []
    for i in range(40):
        g = 2 * math.pi * i / 40
        r = 0
        while True:
            x, y = int(cx + math.cos(g) * (r + 2)), int(cy + math.sin(g) * (r + 2))
            inside = 0 <= x < a.shape[1] and 0 <= y < a.shape[0]
            if not inside or not a[max(0, y - 3):y + 4, max(0, x - 3):x + 4].any():
                break
            r += 2
        points.append((cx + math.cos(g) * r - 20, cy + math.sin(g) * r - 400))
    return points


def layer_pose(name):
    arms, at = poses()[name]
    a = Art(-20, -400, 900, 560, 5)
    for A in arms:
        one = Art(-20, -400, 900, 560, 5)
        one_arm(one, A)
        a.im.alpha_composite(one.im)
    im, box = trimmed(a)
    shape = dict(box=box, head=at)
    if arms[0]["over"]:
        shape["front"] = [[(round((x - box[0]) / box[2] * 100, 1), round((y - box[1]) / box[3] * 100, 1))
                           for x, y in outline(front(A))] for A in arms]
    return im, shape


def layer_chest(_):
    a = Art(-20, -400, 900, 560, 5)
    chest(a, 392, -34, 196, 360)
    im, box = trimmed(a)
    return im, dict(box=box, head=(392, -34))


def layer_shoulders(_):
    a = Art(-20, -400, 900, 560, 5)
    x, y = HEAD
    spine = spline([(x + 18, y - 62), (x + 14, y + 48), (x + 10, max(70 - UP, y + 140))])
    limb(a, Strip(spine, [(0, 96), (.35, 168), (.6, 200), (1, 226)]), 21, shade=0, bare=2, dark0=.9, floor=.42)
    im, box = trimmed(a)
    return im, dict(box=box, head=HEAD)


def layer_head(_):
    a = Art(-560 * .375, -470 * .375, (1120 - 560) * .375, (940 - 470) * .375, 1 / .375)
    a.im = head(None, 0)                    # without pupils: they move, so the page draws them
    im, box = trimmed(a)
    return im, dict(box=box)


def layer_jaw(_):
    """The chin of a puppet, cut out of the head."""
    h = head(None, 0)
    m = Image.new("L", h.size, 0)
    ImageDraw.Draw(m).polygon(JAW, fill=255)
    chin = h.copy()
    chin.putalpha(ImageChops.darker(h.getchannel("A"), m))
    o = Image.new("RGBA", h.size, (0, 0, 0, 0))
    ink = flat(chin, INK, 1)
    for dx in (-7, -4, 4, 7):
        o.alpha_composite(ink.crop((max(0, -dx), 0, ink.width, ink.height)), (max(0, dx), 0))
    o.alpha_composite(chin)
    ImageDraw.Draw(o).line(JAW[:7], fill=INK, width=7)
    a = Art(-560 * .375, -470 * .375, 1, 1, 1 / .375)
    a.im = o
    im, box = trimmed(a)
    return im, dict(box=box)


def layer_cloud(name):
    part, mirrored = name.split("-")[1:]
    im = cloud(part, 1, 2, PINK, 1 if mirrored == "1" else -1)
    b = im.getchannel("A").getbbox()
    box = [round(v, 2) for v in (-140 + b[0] / 2, -90 + b[1] / 2, (b[2] - b[0]) / 2, (b[3] - b[1]) / 2)]
    return im.crop(b), dict(box=box)


LAYERS = {**{n: layer_pose for n in ("rest-l", "rest-r", "open", "grab", "hold", "throw", "open2", "grab2", "hold2")},
          "chest": layer_chest, "shoulders": layer_shoulders, "head": layer_head, "jaw": layer_jaw,
          **{f"cloud-{part}-{m}": layer_cloud for part in ("back", "front") for m in "12"}}


def draw_layer(name, folder):
    im, shape = LAYERS[name](name)
    save(folder, im, name, ("ink", "ivory", "pink") if name.startswith("cloud") else ("ink", "ivory"))
    return name, shape


# ---- the pieces around the opening

class Loop(Art):
    """An Art that repeats sideways: what goes out on one side comes in on the other."""
    period = None

    def poly(self, pts, c):
        for k in (-1, 0, 1):
            self.d.polygon(self.P([(x + k * self.period, y) for x, y in pts]), fill=c)


def shadow(im, dx, dy, op):
    o = Image.new("RGBA", im.size, (0, 0, 0, 0))
    o.alpha_composite(flat(im, INK, op), (dx, dy))
    return o


def soft_sleeve(a, S, seed):
    """sleeve(), with the same shade at the shoulder as the piece that repeats after it."""
    plain = kit.limb
    kit.limb = lambda *q, **w: plain(*q, **{**w, "dark0": .10, "floor": .20})
    try:
        sleeve(a, S, seed)
    finally:
        kit.limb = plain


def draw_glass(folder):
    """The magnifier's handle and the arm that holds it: origin at the glass's centre, for a glass 420 wide. The arm
    ends level, where glass-sleeve goes on and repeats up to the edge of the window."""
    a = Art(-20, -190, 960, 360, 5)
    c = math.cos(math.pi / 4)

    def f(t, u):                            # t along the handle, u across
        return t * c - u * c, t * c + u * c

    profile = [(214, 9), (232, 9), (236, 14), (244, 14), (248, 10), (262, 10), (268, 15), (300, 17), (360, 19),
               (410, 17), (424, 12), (430, 16), (442, 16), (448, 9)]
    for grow, colour in ((3.2, INK), (0, GOLD)):
        longer = [(t + (grow if t > 400 else 0), w + grow) for t, w in profile]
        a.poly([f(t, -w) for t, w in longer] + [f(t, w) for t, w in longer[::-1]], colour)
    for t in (236, 244, 268, 424, 430, 442):
        stroke(a, [f(t, u) for u in (-14, -5, 5, 14)], 1.8)
    for j in range(7):
        u = -4 + j * 3.0
        line = [f(t, u * (.9 + .1 * math.sin((t - 268) / 150 * math.pi))) for t in range(272, 421, 12)]
        stroke(a, line, 1.0 + j * .34)
    for j in range(12):
        t = 274 + j * 12
        stroke(a, [f(t, -15), f(t + 3, -10), f(t + 4, -6)], 1.3)

    k = 1.35
    b = Art(-20 / k, -190 / k, 960 / k, 360 / k, 5 * k)
    x, y = 305 / k, 188 / k
    A = arm(1, (x, y), .92, (1040 / k, -60 / k), (560 / k, -30 / k), k=.92, spread=.2, thumb=False)
    d = (-math.sin(.92), math.cos(.92))
    spine = spline([(1010 / k, -62 / k), (800 / k, -62 / k), (560 / k, -26 / k), (x - d[0] * 34, y - d[1] * 34),
                    (x + d[0] * 4, y + d[1] * 4)])
    A["S"] = Strip(spine, [(0, 54), (.45, 52), (.8, 45), (1, 37)])
    paw(b, A["H"], A["spread"], A["seed"], A["side"] * A["H"].m, False)
    soft_sleeve(b, A["S"], A["seed"])
    a.im.alpha_composite(b.im.resize(a.im.size, Image.LANCZOS))
    under = shadow(a.im, 60, 80, .34)
    under.alpha_composite(a.im)
    a.im = under
    save(folder, scaled(a, 1.5), "glass-arm", ("ink", "ivory", "gold"))

    wide = 360
    t = Loop(0, -190 / k, wide / k, 360 / k, 5 * k)
    t.period = wide / k
    level = [(wide / k * (1 - i / 40), -62 / k) for i in range(41)]
    limb(t, Strip(level, [(0, 54), (1, 54)]), 8, shade=1, bare=2, dark0=.0, floor=.29, hl=1.45)
    im = t.im.resize((wide * 5, 550 * 5), Image.LANCZOS)
    dark = flat(im, INK, .34)
    o = Image.new("RGBA", im.size, (0, 0, 0, 0))
    for dx in (60, 60 - im.width):          # its shadow comes round too
        o.alpha_composite(dark, (max(0, dx), 80), (max(0, -dx), 0))
    o.alpha_composite(im)
    save(folder, o.resize((round(wide * 1.5), round(550 * 1.5)), Image.LANCZOS), "glass-sleeve")


def draw_frames(folder):
    save(folder, gallery(680, 453, 44, 2, True), "frame", ("ink", "ivory", "gold"))
    save(folder, gallery(300, 200, 20, 3, True), "frame-phone", ("ink", "ivory", "gold"))


def draw_moulding(folder):
    """A plain rope moulding for the other photos: a small one, that border-image stretches."""
    w = h = 72
    b = 18
    a = Art(-b - 2, -b - 2, w + b + 2, h + b + 2, 4)

    def box(grow, colour):
        a.poly([(-grow, -grow), (w + grow, -grow), (w + grow, h + grow), (-grow, h + grow)], colour)

    def side(length, P):
        n = round((length + 2 * b) / 9)
        u = (length + 2 * b) / n
        for i in range(n):
            x = -b + i * u
            stroke(a, [P(x + u * (1.1 * t / 8), lerp(b * .10, b * .62, t / 8)) for t in range(9)], 2.2)

    box(b + 2, INK)
    box(b, GOLD)
    side(w, lambda x, y: (x, -b + y))
    side(w, lambda x, y: (w - x, h + b - y))
    side(h, lambda x, y: (-b + y, h - x))
    side(h, lambda x, y: (w + b - y, x))
    for x, y in ((-b, -b), (w, -b), (w, h), (-b, h)):
        a.poly([(x, y), (x + b, y), (x + b, y + b), (x, y + b)], INK)
        a.poly([(x + 1.6, y + 1.6), (x + b - 1.6, y + 1.6), (x + b - 1.6, y + b - 1.6), (x + 1.6, y + b - 1.6)], IV)
        a.poly(arc(x + b / 2, y + b / 2, b * .26, 0, 6.3, 20), INK)
        a.poly(arc(x + b / 2, y + b / 2, b * .13, 0, 6.3, 16), GOLD)
    box(b * .30 + 1.6, INK)
    box(b * .30, IV)
    box(1.6, INK)
    m = Image.new("L", a.im.size, 255)
    ImageDraw.Draw(m).rectangle([*a.P([(0, 0)])[0], *a.P([(w, h)])[0]], fill=0)
    a.im.putalpha(ImageChops.darker(a.im.getchannel("A"), m))
    save(folder, scaled(a, 4), "moulding", ("ink", "ivory", "gold"))


def draw_paw(folder):
    """The paw that comes down on the download button: 480 × 690, its claws near the lower edge."""
    k = 2.15
    a = Art(0, -130 / k, 480 / k, 560 / k, 5 * k)
    one_arm(a, arm(-1, (110, 146), .0, (118, -70), (116, 36), k=.92, spread=.3))
    save(folder, a.im.resize((960, 1380), Image.LANCZOS), "paw")


def draw_dust(folder):
    for m in (1, -1):
        a = Art(0, 0, 120, 70, 8)
        rnd = random.Random(3)
        puffs = [(20, 48, 13), (42, 40, 18), (68, 44, 15), (92, 52, 10), (54, 54, 12)]
        puffs = [(x if m > 0 else 120 - x, y, r) for x, y, r in puffs]
        for x, y, r in puffs:
            a.poly(arc(x, y, r + 1.6, 0, 6.3, 40), INK)
        for i, (x, y, r) in enumerate(puffs):
            a.poly(arc(x, y, r - .5, 0, 6.3, 40), IV)
            curl(a, x, y, r - .5, m, rnd, i, "front")
        save(folder, scaled(a, 2), f"dust-{'r' if m > 0 else 'l'}")


def draw_moon(folder):
    """Moon and stars on strings, for the night section: 620 × 330, and 30 more of string on top."""
    a = Art(0, 0, 620, 330, 6)
    yellow = INKS["yellow"] + (255,)

    def string(x, y):
        a.poly([(x - .8, 0), (x + .8, 0), (x + .8, y), (x - .8, y)], IV)

    def star(x, y, r, tilt):
        string(x, y - r)
        tips = []
        for i in range(10):
            q, g = (r if i % 2 == 0 else r * .42), i * math.pi / 5 + tilt
            tips.append((x + q * math.sin(g), y - q * math.cos(g)))
        a.poly(tips, yellow)
        for i in range(0, 10, 2):
            tip, dent = tips[i], tips[(i + 1) % 10]
            a.poly([(x, y), tip, dent], INKS["shade"] + (255,))
            for t in (.3, .45, .6, .75, .9):
                stroke(a, [(lerp(x, tip[0], t), lerp(y, tip[1], t)), (lerp(x, dent[0], t), lerp(y, dent[1], t))], 1.1)

    for x, y, r, tilt in ((40, 96, 17, .1), (250, 52, 13, -.12), (345, 120, 20, .06), (520, 62, 15, .1),
                          (590, 150, 18, -.08)):
        star(x, y, r, tilt)
    cx, cy, R = 140, 142, 62
    string(cx + 2, cy - R + 2)
    out = arc(cx, cy, R, math.radians(-62), math.radians(-298), 70)
    ix, iy = cx + 26, cy                    # the inner edge: a circle through the two tips
    b0, b1 = (math.atan2(y - iy, x - ix) % (2 * math.pi) for x, y in (out[-1], out[0]))
    a.poly(out + arc(ix, iy, math.dist((ix, iy), out[0]), b0, b1, 60), yellow)
    for j in range(16):                     # engraved from the back towards the light
        e = lerp(1.02, .34, j / 16)
        stroke(a, arc(cx, cy, R - 3 - j * 2.5, math.pi - e, math.pi + e * .9, 30), lerp(2.3, .9, j / 16))
    im = scaled(a, 2)
    o = Image.new("RGBA", (im.width, im.height + 60), (0, 0, 0, 0))
    o.paste(im, (0, 60))
    o.paste(im.crop((0, 2, im.width, 3)).resize((im.width, 63)), (0, 0))
    save(folder, o, "moon", ("ink", "ivory", "yellow", "shade"))


def draw_raccoon(folder):
    save(folder, Image.open(ART).convert("RGBA").resize((1020, 1024), Image.LANCZOS), "raccoon")


PIECES = (draw_glass, draw_frames, draw_moulding, draw_paw, draw_dust, draw_moon, draw_raccoon)


# ---- shapes.json

def points(P):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in P)


def ribbon(text, big, mouth):
    """The speech ribbon out of the mouth: down to the left, a fold, then the words."""
    size = 33 * big
    half = 22 * big
    font = ImageFont.truetype(next(f for f in FONTS if Path(f).exists()), 400)
    width = font.getlength(text) / 400 * size
    L = width / 2 + 34
    x, y = mouth
    tail = Strip(spline([(x, y), (x - 24, y + 30 * big), (x - L * .62, y + 42 * big), (x - L - 2, y + 64 * big)]),
                 [(0, 7), (.3, 13), (.8, half), (1, half)])
    band = Strip(spline([(x - L - 2, y + 66 * big), (x - L * .5, y + 92 * big), (x, y + 88 * big),
                         (x + L * .5, y + 80 * big), (x + L + 8, y + 92 * big)]), [(0, half), (1, half)])
    n = 20
    edge = band.outline(0, n)
    ex, ey, g = band.at(1)
    edge = edge[:n + 1] + [(ex - math.cos(g) * 16, ey - math.sin(g) * 16)] + edge[n + 1:]       # the notch at its end
    marks = [[tail.at(.35 + i * .07, u)[:2] for u in (-.9, -.3, .35)] for i in range(9)]
    marks += [[band.at(.012 + i * .012, u)[:2] for u in (-.92, -.92 + .9 * (1 - i / 7))] for i in range(6)]
    start = (band.L - width) / 2
    line = [band.at((start + width * i / 16) / band.L, .32 * size / half)[:2] for i in range(17)]
    return dict(tail=points(tail.outline(0, 16)), band=points(edge), marks=[points(m) for m in marks],
                line=points(line), size=round(size, 1), width=round(width, 1))


def tree():
    """The tree above the low wall."""
    out = []
    for (x0, y0), (x1, y1) in zip(TREE, TREE[1:] + TREE[:1]):
        if y0 <= 352:
            out.append((x0, y0))
        if (y0 <= 352) != (y1 <= 352):
            out.append((x0 + (x1 - x0) * (352 - y0) / (y1 - y0), 352))
    return [(round(x, 1), round(y, 1)) for x, y in out]


def shapes(layers):
    mouth = rot((0, .375 * 230), HEAD, math.radians(-1))
    said = (("en", "What visitors?"), ("it", "Quali visitatori?"))
    sprites = {}
    for n, v in layers.items():
        x, y = v.get("head", (0, 0))
        left, top, w, h = v["box"]
        sprites[n] = {"box": [round(q, 1) for q in (left - x, top - y, w, h)]}
        if "front" in v:
            sprites[n]["front"] = v["front"]
    ribbons = {lang + size: ribbon(text, big, mouth) for lang, text in said for size, big in (("", 1), ("-phone", 1.5))}
    return {"ribbon": ribbons, "tree": tree(), "sprites": sprites,
            "mouth": [round(v, 1) for v in mouth]}


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE.parent / "img"
    folder.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(8) as pool:
        pieces = [pool.submit(piece, folder) for piece in PIECES]
        layers = dict(pool.map(draw_layer, LAYERS, [folder] * len(LAYERS)))
        for piece in pieces:
            piece.result()
    file = (folder if len(sys.argv) > 1 else HERE) / "shapes.json"
    file.write_text(json.dumps(shapes(layers), indent=1) + "\n", encoding="utf-8", newline="\n")
    print("drawn:", folder, "and", file)


if __name__ == "__main__":
    main()
