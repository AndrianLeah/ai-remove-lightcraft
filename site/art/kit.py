"""The gouge: fur, paws, clouds and the carved frame of the landing page, drawn in the woodcut style of the raccoon.

The head is the brand's engraving (assets/marketing/raccoon.webp); arms, paws, clouds and frame are drawn here, stroke
by stroke, with random numbers from fixed seeds: the same code always gives the same picture. Coordinates are the
page's: the opening's photo is 800 wide and its top-left corner is 0,0. Used by draw.py.
"""
import math
import random
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

INK = (11, 11, 12, 255)
IV = (239, 233, 220, 255)
PINK = (233, 160, 138, 255)
GOLD = (222, 160, 38, 255)
ART = Path(__file__).resolve().parents[2] / 'assets' / 'marketing' / 'raccoon.webp'


def lerp(a, b, t):
    return a + (b - a) * t


def bez(P, n):
    out = []
    for i in range(n + 1):
        t = i / n
        Q = [tuple(p) for p in P]
        while len(Q) > 1:
            Q = [(lerp(a[0], b[0], t), lerp(a[1], b[1], t)) for a, b in zip(Q, Q[1:])]
        out.append(Q[0])
    return out


def spline(P, n=24):
    """Catmull-Rom through the points."""
    first = (2 * P[0][0] - P[1][0], 2 * P[0][1] - P[1][1])
    last = (2 * P[-1][0] - P[-2][0], 2 * P[-1][1] - P[-2][1])
    P = [first] + list(P) + [last]
    out = []
    for a, b, c, d in zip(P, P[1:], P[2:], P[3:]):
        for i in range(n):
            t = i / n
            out.append(tuple(
                0.5 * ((2 * b[k]) + (-a[k] + c[k]) * t + (2 * a[k] - 5 * b[k] + 4 * c[k] - d[k]) * t * t
                       + (-a[k] + 3 * b[k] - 3 * c[k] + d[k]) * t ** 3)
                for k in (0, 1)))
    out.append(P[-2])
    return out


def interp(W, t):
    for (a, x), (b, y) in zip(W, W[1:]):
        if t <= b:
            return lerp(x, y, (t - a) / (b - a) if b > a else 0)
    return W[-1][1]


class Strip:
    """A limb: a spine and its half-width along it."""
    def __init__(self, pts, widths):
        self.p = pts
        d = [0]
        for a, b in zip(pts, pts[1:]):
            d.append(d[-1] + math.dist(a, b))
        self.L = d[-1]
        self.d = d
        self.w = widths

    def at(self, t, u=0):
        q = max(0, min(1, t)) * self.L
        i = 0
        lo, hi = (0, len(self.d) - 1)
        while hi - lo > 1:
            m = (lo + hi) // 2
            if self.d[m] <= q:
                lo = m
            else:
                hi = m
        i = lo
        a, b = (self.p[i], self.p[i + 1])
        k = (q - self.d[i]) / max(1e-06, self.d[i + 1] - self.d[i])
        i0, i1 = (max(0, i - 3), min(len(self.p) - 1, i + 4))
        ang = math.atan2(self.p[i1][1] - self.p[i0][1], self.p[i1][0] - self.p[i0][0])
        w = interp(self.w, t)
        return (lerp(a[0], b[0], k) - math.sin(ang) * w * u, lerp(a[1], b[1], k) + math.cos(ang) * w * u, ang)

    def outline(self, grow=0, n=90, t0=0, t1=1):
        L = []
        Rr = []
        for i in range(n + 1):
            t = lerp(t0, t1, i / n)
            w = interp(self.w, t)
            u = (w + grow) / w
            L.append(self.at(t, -u)[:2])
            Rr.append(self.at(t, u)[:2])
        return L + Rr[::-1]


class Art:
    def __init__(self, x0, y0, x1, y1, ss=4):
        self.x0, self.y0, self.ss = (x0, y0, ss)
        self.im = Image.new('RGBA', (round((x1 - x0) * ss), round((y1 - y0) * ss)), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    def P(self, pts):
        return [((x - self.x0) * self.ss, (y - self.y0) * self.ss) for x, y in pts]

    def poly(self, pts, c):
        self.d.polygon(self.P(pts), fill=c)

    def dash(self, x, y, ang, l, w, c=INK, bend=0):
        """A cut of the gouge: thick in the middle or at the root, pointed at the end."""
        a = []
        b = []
        for i in range(7):
            t = i / 6
            q = ang + bend * (t - 0.3)
            px = x + math.cos(q) * l * t
            py = y + math.sin(q) * l * t
            h = w / 2 * math.sin(math.pi * min(1, t * 0.86 + 0.12)) ** 0.8
            a.append((px - math.sin(q) * h, py + math.cos(q) * h))
            b.append((px + math.sin(q) * h, py - math.cos(q) * h))
        self.poly(a + b[::-1], c)

    def out(self, scale=2):
        return self.im.resize(
            (round(self.im.width * scale / self.ss), round(self.im.height * scale / self.ss)), Image.LANCZOS
        )


def limb(a, S, seed, t0=0, t1=1, shade=1, bare=0.78, dark0=0.62, spikes=True, floor=0.05, hl=1.0):
    """Fur along a strip, as fine as the head's: jagged contour, gouge cuts denser on the shaded side and at the
    shoulder."""
    rnd = random.Random(seed)
    step = 2.3 / S.L

    def edge(u, l, w, c, lo, hi, sp):
        t = 0
        while t < 1:
            for side in (-1, 1):
                if not t0 <= t <= t1:
                    for _ in range(3):  # keeps the rest of the fur as it is
                        rnd.random()
                    continue
                v = side * (1 - u / interp(S.w, t))
                x, y, g = S.at(t, v)
                x2, y2, _ = S.at(min(1, t + 3 / S.L), v)
                g = math.atan2(y2 - y, x2 - x) if t < 0.97 else g
                k = 1 if t < bare else max(0.38, 1 - (t - bare) * 3.4)
                a.dash(
                    x, y, g + side * rnd.uniform(lo, hi), rnd.uniform(l * 0.6, l * 1.25) * k,
                    rnd.uniform(w * 0.7, w * 1.2) * k, c
                )
            t += step * rnd.uniform(0.8, 1.5) * sp

    if spikes:
        edge(1.6, 12.5, 4.0, INK, 0.2, 0.58, 1)
    a.poly(S.outline(1.2, t0=t0, t1=t1), INK)
    a.poly(S.outline(-0.9, t0=t0, t1=t1), IV)
    if spikes:
        edge(5.2, 9.5, 2.8, IV, 0.16, 0.42, 1.15)
    area = S.L * 2 * sum((interp(S.w, i / 20) for i in range(21))) / 21
    n = int(area / 13)
    for _ in range(n):
        t = rnd.random()
        u = rnd.uniform(-0.94, 0.94)
        us = u * shade
        dark = dark0 * max(0, 1 - t / 0.52) ** 1.15 + max(0, abs(u) - 0.66) * 1.0 + max(0, us - 0.18) * (
            0.95 if t < bare else 0.45
        ) + floor
        if t > bare:
            dark *= 0.55
        if rnd.random() > dark or not t0 <= t <= t1:
            continue
        x, y, g = S.at(t, u)
        k = lerp(1.15, 0.72, t)
        a.dash(
            x, y, g + u * 0.34 + rnd.uniform(-0.14, 0.14), rnd.uniform(4.5, 12.5) * k * hl,
            rnd.uniform(1.0, 2.7) * k * (1.2 if us > 0.35 else 1), INK, rnd.uniform(-0.3, 0.3)
        )


def rot(p, o, g):
    c, s = (math.cos(g), math.sin(g))
    return (o[0] + p[0] * c - p[1] * s, o[1] + p[0] * s + p[1] * c)


class Hand:
    """Local axes: origin at the wrist, y towards the fingers. g: turn; m: -1 mirrors."""
    def __init__(self, o, g, k=1.0, m=1):
        self.o, self.g, self.k, self.m = (o, g, k, m)

    def __call__(self, x, y):
        return rot((x * self.k * self.m, y * self.k), self.o, self.g)


def paw(a, H, spread=0.0, seed=5, shade=1, thumb=True, f=1.0):
    """A raccoon's forepaw from the back, after photographs: a small furry mitten, slim toes side by side, furred
    down to the claws, dark between them. No knuckles."""
    rnd = random.Random(seed)
    k = H.k
    sp = spread
    toes = [
        ((-26, 40), (-31 - 7 * sp, 64), (-29 - 15 * sp, 87 - 3 * sp)),
        ((-9, 47), (-11 - 2 * sp, 76), (-10 - 5 * sp, 103)), ((9, 47), (11 + 2 * sp, 76), (10 + 5 * sp, 103)),
        ((26, 40), (31 + 7 * sp, 64), (29 + 15 * sp, 87 - 3 * sp))
    ]
    if thumb:
        toes = [((-32, 16), (-42 - 5 * sp, 34), (-41 - 10 * sp, 56))] + toes
    S = [
        Strip(
            bez([H(*b), H(*m), H(*t)], 20),
            [(0, 8.4 * k), (0.35, 8.6 * k), (0.74, 8.2 * k), (0.92, 7.0 * k), (1, 5.4 * k)]
        )
        for b, m, t in toes
    ]
    # claws: thin, dark, short
    for q in S:
        x, y, g = q.at(0.96)
        a.dash(x, y, g, 19 * k, 9.5 * k)
        a.dash(
            x + math.cos(g) * 8 * k - math.sin(g) * 1.2 * k, y + math.sin(g) * 8 * k + math.cos(g) * 1.2 * k, g,
            7 * k, 1.5 * k, IV
        )
    w = [
        (-33, -16), (-39, 14), (-40 - 3 * sp, 44), (-31 - 6 * sp, 76 - 6 * sp), (-11, 92 - 12 * sp),
        (11, 92 - 12 * sp), (31 + 6 * sp, 76 - 6 * sp), (40 + 3 * sp, 44), (39, 14), (33, -16)
    ]
    a.poly(spline([H(*p) for p in w], 8), INK)

    def tip(q, gr, c):
        x, y, _ = q.at(1)
        w = 5.4 * k + gr
        a.d.ellipse([*a.P([(x - w, y - w)])[0], *a.P([(x + w, y + w)])[0]], fill=c)

    for q in S:
        a.poly(q.outline(2.3 * k, n=24), INK)
        tip(q, 2.3 * k, INK)
    b = [(-31, -18), (-36.5, 12), (-36, 36), (-25, 50), (0, 55), (25, 50), (36, 36), (36.5, 12), (31, -18)]
    a.poly(spline([H(*p) for p in b], 8), IV)
    for q in S:
        a.poly(q.outline(-0.6 * k, n=24), IV)
        tip(q, -0.6 * k, IV)
        kk = k
        k = kk * f
        mm = round(1 / f)
        # short hairs over both edges of the toe, and off its tip
        for i in range(16 * mm):
            t = rnd.uniform(0.25, 0.86)
            sd = rnd.choice((-1, 1))
            x, y, g = q.at(t, sd * 0.74)
            a.dash(
                x, y, g + sd * rnd.uniform(0.1, 0.28), rnd.uniform(4, 7.5) * k, rnd.uniform(1.4, 2.3) * k,
                IV if rnd.random() < 0.6 else INK
            )
        for i in range(3 * mm):
            x, y, g = q.at(0.97, rnd.uniform(-0.5, 0.5))
            a.dash(x, y, g + rnd.uniform(-0.15, 0.15), rnd.uniform(5, 7.5) * k, 1.6 * k, IV)
        for i in range(round(7 / f ** 1.6)):
            x, y, g = q.at(rnd.uniform(0.12, 0.8), shade * rnd.uniform(0.0, 0.7))
            a.dash(x, y, g + rnd.uniform(-0.1, 0.1), rnd.uniform(4, 8) * k, rnd.uniform(0.9, 1.6) * k)
        k = kk
    k *= f
    # the back: fine hair that fans out from the wrist to the toes
    for i in range(round(230 / f ** 1.7)):
        x = rnd.uniform(-35, 35)
        y = rnd.uniform(-14, 50)
        e = abs(x) / 35
        d = 0.2 + 0.55 * e ** 2.2 + 0.42 * max(0, (8 - y) / 22) + (0.22 if x * shade * H.m > 9 else 0)
        if y > 50 - e * 14 or rnd.random() > d:
            continue
        a.dash(
            *H(x, y), H.g + math.pi / 2 - x * H.m * 0.009 + rnd.uniform(-0.16, 0.16), rnd.uniform(4, 9) * k,
            rnd.uniform(0.9, 1.9) * k
        )


def chest(a, hx, hy, low, bx):
    """The body that follows the head over the edge: dark long fur, as under the chin of the engraving."""
    S = Strip(
        spline([(hx, hy + 40), ((hx * 2 + bx) / 3, (hy + 40 + low) / 2), (bx, low)]),
        [(0, 128), (0.45, 122), (0.8, 96), (1, 62)]
    )
    rnd = random.Random(31)
    limb(a, S, 31, shade=0, bare=2, dark0=1.0, floor=0.4, hl=1.7)
    for c, n, l, wd in ((INK, 90, (26, 44), (6, 10)), (IV, 110, (20, 38), (4, 7.5)), (INK, 120, (14, 34), (2.5, 6))):
        for i in range(n):
            u = rnd.uniform(-1, 1) * (0.74 if c == IV else 1)
            t = 1 - abs(rnd.gauss(0, 0.09)) - u * u * 0.1 - (0.03 if c == IV else 0)
            x, y, g = S.at(t, u)
            a.dash(x, y, g - u * 0.42 + rnd.uniform(-0.18, 0.18), rnd.uniform(*l), rnd.uniform(*wd), c)


def sleeve(a, S, seed, shade=1, t0=0):
    """The arm: a thick fluffy sleeve that ends in a cuff of long hair, over the wrist."""
    rnd = random.Random(seed + 99)
    limb(a, S, seed, t0=t0, shade=shade, bare=2, dark0=0.55, floor=0.17, hl=1.45)
    for c, n, l, wd, back in (
        (INK, 44, (20, 33), (5, 8), 3), (IV, 60, (15, 28), (4, 7), 6), (INK, 26, (9, 20), (1.2, 2.4), 4),
        (IV, 20, (8, 16), (2, 4), -3)
    ):
        for i in range(n):
            u = rnd.uniform(-1, 1) * (1.0 if c == INK else 0.93)
            x, y, g = S.at(1 - rnd.uniform(0, back + 4) / S.L if back > 0 else 1, u)
            a.dash(
                x, y, g - u * 0.1 + rnd.uniform(-0.16, 0.16), rnd.uniform(*l) * (1 - 0.25 * abs(u)),
                rnd.uniform(*wd), c
            )


def head(gaze=(-9, 7), lid=0.3):
    """The head of the engraving, with new eyes and closed below with its own fur."""
    r = Image.open(ART).convert('RGBA')
    w0, h0 = (1120, 900)
    r = r.crop((460, 0, 460 + w0, h0))
    d = ImageDraw.Draw(r)
    # eyes, in the crop's pixels
    for ex, s in ((426, 1), (706, -1)):
        ey = 440
        d.ellipse((ex - 43, ey - 34, ex + 43, ey + 36), fill=INK)
        if gaze is None:
            continue
        d.ellipse((ex - 33, ey - 23, ex + 33, ey + 25), fill=IV)
        gx, gy = (ex + gaze[0], ey + gaze[1])
        pr = gaze[2] if len(gaze) > 2 else 25
        d.ellipse((gx - pr, gy - pr, gx + pr, gy + pr), fill=INK)
        d.ellipse((gx - 14, gy - 15, gx - 3, gy - 4), fill=IV)
        t = ey - 23 + 48 * lid
        d.polygon([(ex - 48, ey - 44), (ex + 48, ey - 44), (ex + 48, t + 7 * s), (ex - 48, t - 7 * s)], fill=INK)
    J = spline(
        [
            (112, 590), (122, 644), (160, 704), (228, 752), (330, 786), (450, 806), (565, 812), (680, 806),
            (800, 786), (904, 752), (972, 704), (1012, 644), (1022, 590)
        ],
        16
    )
    m = Image.new('L', r.size, 0)
    ImageDraw.Draw(m).polygon([(0, 0), (w0, 0), (w0, 590)] + J[::-1] + [(0, 590)], fill=255)
    r.putalpha(ImageChops.darker(r.getchannel('A'), m))
    A = Image.new('RGBA', (w0, h0 + 40), (0, 0, 0, 0))
    hair = Art(0, 0, w0, h0 + 40, 1)
    rnd = random.Random(3)
    cx = 565
    for i in range(6, len(J) - 6):
        x, y = J[i]
        lean = (x - cx) / 520
        for _ in range(3):
            q = math.pi / 2 - lean * 0.75 + rnd.uniform(-0.22, 0.22)
            hair.dash(x + rnd.uniform(-6, 6), y - 16 + rnd.uniform(-8, 4), q, rnd.uniform(34, 62), rnd.uniform(9, 15))
    A.alpha_composite(hair.im)
    A.alpha_composite(r)
    hair = Art(0, 0, w0, h0 + 40, 1)
    for i in range(6, len(J) - 6):
        x, y = J[i]
        lean = (x - cx) / 520
        for _ in range(2):
            q = math.pi / 2 - lean * 0.75 + rnd.uniform(-0.25, 0.25)
            side = abs(lean)
            hair.dash(
                x + rnd.uniform(-8, 8), y - 34 + rnd.uniform(-16, 8), q, rnd.uniform(26, 48), rnd.uniform(6, 11),
                IV if rnd.random() < 0.35 + side * 0.6 else INK
            )
    A.alpha_composite(hair.im)
    return A


def flat(layer, c, op):
    o = Image.new('RGBA', layer.size, c[:3] + (0,))
    o.putalpha(layer.getchannel('A').point(lambda v: int(v * op)))
    return o


def arm(side, wrist, g, sho, elbow, k=0.92, spread=0.0, over=0, thumb=True):
    """side: -1 the arm on the left of the picture. g: where the paw points (0: down, negative: towards the right)."""
    x, y = wrist
    d = (-math.sin(g), math.cos(g))
    pre = (x - d[0] * 34, y - d[1] * 34)
    S = Strip(spline([sho, elbow, pre, (x + d[0] * 4, y + d[1] * 4)]), [(0, 54), (0.45, 52), (0.8, 45), (1, 37)])
    return dict(
        S=S, H=Hand((x, y), g, k, -side), spread=spread, over=over, seed=7 if side < 0 else 12, side=side,
        thumb=thumb, p=(side, wrist, g, sho, elbow, k, spread, over)
    )


def hold(cx, cy, w, hx, hy, g=0.98, inn=30, dy=6, over=0.52):
    """Both paws around something, the way a raccoon holds its food."""
    out = []
    for side in (-1, 1):
        q = side * g
        d = (-math.sin(q), math.cos(q))
        tip = (cx + side * (w / 2 - inn), cy + dy)
        wr = (tip[0] - d[0] * 100, tip[1] - d[1] * 100)
        sh = (hx + side * 92, hy + 70)
        el = (max(abs(wr[0] - cx) + 34, abs(sh[0] - cx) + 48) * side + cx, sh[1] * 0.45 + wr[1] * 0.55 - 6)
        out.append(arm(side, wr, q, sh, el, over=over))
    return out


def stroke(a, pts, w, c=INK):
    """A line that swells in the middle."""
    n = len(pts) - 1
    L = []
    Q = []
    for i, (x, y) in enumerate(pts):
        p, q = (pts[max(0, i - 1)], pts[min(n, i + 1)])
        g = math.atan2(q[1] - p[1], q[0] - p[0])
        h = w / 2 * math.sin(math.pi * (i / n * 0.94 + 0.03)) ** 0.7
        L.append((x - math.sin(g) * h, y + math.cos(g) * h))
        Q.append((x + math.sin(g) * h, y - math.cos(g) * h))
    a.poly(L + Q[::-1], c)


def arc(x, y, r, a0, a1, n=22):
    return [(x + r * math.cos(lerp(a0, a1, i / n)), y + r * math.sin(lerp(a0, a1, i / n))) for i in range(n + 1)]


CL = dict(
    back=[(-58, -14, 29), (-22, -34, 33), (22, -38, 37), (62, -16, 30)],
    front=[(-98, 10, 19), (-70, 2, 24), (84, 2, 23), (106, 12, 16), (-36, 8, 30), (44, 6, 31), (4, 12, 33)]
)


def curl(a, x, y, r, m, rnd, i, part):
    """The engraver's cloud: a short lit edge, a spiral on some puffs, and hatching that follows the
    round only near the next puff."""
    def f(q):
        return x + (q[0] - x) * m, q[1]

    a0, a1 = (1.06, 1.9) if i % 3 else (1.0, 1.8)
    stroke(a, [f(q) for q in arc(x, y, r, math.pi * a0, math.pi * a1, 30)], 2.7)
    if i % 3 == 0:
        stroke(
            a,
            [
                f(
                    (
                        x + r * lerp(0.96, 0.12, t) * math.cos(math.pi * (1.78 + t * 2.1)) + r * 0.1 * t,
                        y + r * lerp(0.96, 0.12, t) * math.sin(math.pi * (1.78 + t * 2.1)) - r * 0.12 * t
                    )
                ) for t in [j / 34 for j in range(35)]
            ],
            2.4
        )
    else:
        for j in range(7):
            q = math.pi * (1.88 + j * 0.052)
            L = r * lerp(0.44, 0.16, j / 6) * rnd.uniform(0.85, 1.1)
            stroke(
                a,
                [
                    f((x + (r - 1) * math.cos(q), y + (r - 1) * math.sin(q))),
                    f((x + (r - L * 0.55) * math.cos(q + 0.09), y + (r - L * 0.55) * math.sin(q + 0.09))),
                    f((x + (r - L) * math.cos(q + 0.22), y + (r - L) * math.sin(q + 0.22)))
                ],
                1.5
            )


@lru_cache(None)
def cloud(part, k, o, tint, m=1):
    a = Art(-140, -90, 140, 60, 6)
    rnd = random.Random(4 + m)
    P = [(x * m, y, r) for x, y, r in CL[part]]
    for x, y, r in P:
        a.poly(arc(x, y, r + 1.8, 0, 2 * math.pi, 56), INK)
    for i, (x, y, r) in enumerate(P):
        a.poly(arc(x, y, r - 0.6, 0, 2 * math.pi, 56), IV)
        if tint:
            a.poly(arc(x, y, r - 0.6, 0.18, 2.62, 30) + arc(x - r * 0.08, y - r * 0.4, r * 1.02, 2.2, 0.58, 30), tint)
        curl(a, x, y, r - 0.6, m, rnd, i, part)
    # long level strokes under the belly
    if part == 'front':
        for j in range(6):
            y = 17 + j * 4.3
            w = (98, 96, 88, 66, 46, 30)[j]
            x = -w + rnd.uniform(0, 10)
            while x < w - 8:
                L = rnd.uniform(12, 30)
                if j > 1 or rnd.random() < 0.45:
                    stroke(a, [(x * m, y), ((x + L / 2) * m, y + 1.2), (min(w, x + L) * m, y)], rnd.uniform(1.1, 1.9))
                x += L + rnd.uniform(4, 11)
        m2 = Image.new('L', a.im.size, 0)
        d = ImageDraw.Draw(m2)
        for x, y, r in P:
            d.polygon(a.P(arc(x, y, r + 1.8, 0, 2 * math.pi, 56)), fill=255)
        a.im.putalpha(ImageChops.darker(a.im.getchannel('A'), m2))
    return a.im.resize((round(280 * k * o), round(150 * k * o)), Image.LANCZOS)


@lru_cache(None)
def gallery(w, h, b, o, colour):
    """A carved frame: rope, leaves, beads; a shell on each corner. w, h: the picture; b: the band."""
    g = 22
    a = Art(-b - g, -b - g, w + b + g, h + b + g, o * 2)
    gold = GOLD if colour else IV
    a.poly([(-b, -b), (w + b, -b), (w + b, h + b), (-b, h + b)], INK)
    e = 2.6
    a.poly([(-b + e, -b + e), (w + b - e, -b + e), (w + b - e, h + b - e), (-b + e, h + b - e)], IV)

    def side(L, P):
        """One side, drawn flat: x along it, y from the outer edge (0) to the picture (b)."""
        def pl(pts, c):
            a.poly([P(*p) for p in pts], c)

        pl([(0, b * 0.27), (L, b * 0.27), (L, b * 0.78), (0, b * 0.78)], INK)
        pl([(0, b * 0.27 + 1.8), (L, b * 0.27 + 1.8), (L, b * 0.78 - 1.8), (0, b * 0.78 - 1.8)], gold)
        # rope
        n = round(L / 9)
        u = L / n
        for i in range(n):
            x = i * u
            stroke(a, [P(x + u * (0.05 + 0.9 * t / 8), b * 0.07 + b * 0.17 * (t / 8)) for t in range(9)], 2.0)
        n = round(L / (b * 0.62))
        u = L / n
        y0, y1 = (b * 0.31, b * 0.74)
        # leaves
        for i in range(n):
            x = (i + 0.5) * u
            q = u * 0.4
            m = (y0 + y1) / 2
            lf = [
                P(*p) for p in bez(
                    [(x, y0), (x + q * 1.7, lerp(y0, y1, 0.42)), (x, y1)], 14
                ) + bez([(x, y1), (x - q * 1.7, lerp(y0, y1, 0.42)), (x, y0)], 14)
            ]
            a.poly(lf, INK)
            lf = [
                P(*p) for p in bez(
                    [(x, y0 + 2), (x + q * 1.42, lerp(y0, y1, 0.42)), (x, y1 - 3)], 14
                ) + bez([(x, y1 - 3), (x - q * 1.42, lerp(y0, y1, 0.42)), (x, y0 + 2)], 14)
            ]
            a.poly(lf, IV)
            stroke(a, [P(x, y0 + 2), P(x, m), P(x, y1 - 2)], 1.8)
            for s in (-1, 1):
                for t in (0.34, 0.52, 0.7):
                    yy = lerp(y0, y1, t)
                    stroke(
                        a,
                        [P(x, yy + 3), P(x + s * q * 0.3, yy + 0.5), P(x + s * q * 0.56 * (1.15 - t * 0.6), yy - 3)],
                        1.3
                    )
            z = x + u / 2
            if i < n - 1:
                stroke(a, [P(z, y0), P(z, m), P(z, y1)], 2.6)
                a.poly([P(*p) for p in arc(z, y0 + 3, 2.8, 0, 6.3, 12)], INK)
        # beads
        n = round(L / 8.4)
        u = L / n
        for i in range(n):
            x = (i + 0.5) * u
            a.poly([P(*p) for p in arc(x, b * 0.885, 3.0, 0, 6.3, 14)], INK)
            a.poly([P(*p) for p in arc(x - 0.5, b * 0.885 - 0.5, 1.7, 0, 6.3, 12)], IV)
    side(w, lambda x, y: (x, -b + y))
    side(w, lambda x, y: (w - x, h + b - y))
    side(h, lambda x, y: (-b + y, h - x))
    side(h, lambda x, y: (w + b - y, x))
    a.poly([(-2.4, -2.4), (w + 2.4, -2.4), (w + 2.4, h + 2.4), (-2.4, h + 2.4)], INK)
    for cx, cy, g0 in (
        (-b / 2, -b / 2, math.pi * 1.25), (w + b / 2, -b / 2, math.pi * 1.75),
        (w + b / 2, h + b / 2, math.pi * 0.25), (-b / 2, h + b / 2, math.pi * 0.75)
    ):
        c = (cx - math.cos(g0) * b * 0.42, cy - math.sin(g0) * b * 0.42)
        n = 7
        R0 = b * 1.06
        a.poly(
            [
                (cx - b / 2 - 1, cy - b / 2 - 1), (cx + b / 2 + 1, cy - b / 2 - 1), (cx + b / 2 + 1, cy + b / 2 + 1),
                (cx - b / 2 - 1, cy + b / 2 + 1)
            ],
            INK
        )
        a.poly(
            [
                (cx - b / 2 + 2, cy - b / 2 + 2), (cx + b / 2 - 2, cy - b / 2 + 2), (cx + b / 2 - 2, cy + b / 2 - 2),
                (cx - b / 2 + 2, cy + b / 2 - 2)
            ],
            gold
        )
        for grow, col in ((2.2, INK), (0, IV)):
            for i in range(n):
                q = g0 + (i - (n - 1) / 2) * 0.36
                R = R0 * (1 - 0.07 * abs(i - (n - 1) / 2))
                f = [c] + [
                    (c[0] + math.cos(q + s) * (R * z), c[1] + math.sin(q + s) * (R * z))
                    for s, z in (
                        (-0.16, 0.72), (-0.17, 0.88), (-0.08, 0.99), (0, 1.02), (0.08, 0.99), (0.17, 0.88),
                        (0.16, 0.72)
                    )
                ]
                if grow:
                    a.d.line(a.P(f + [f[0]]), fill=INK, width=round(grow * 2 * a.ss), joint='curve')
                a.poly(f, col)
            if col == IV:
                for i in range(n):
                    q = g0 + (i - (n - 1) / 2) * 0.36
                    if i:
                        z = q - 0.18
                        stroke(
                            a,
                            [
                                c, (c[0] + math.cos(z) * R0 * 0.45, c[1] + math.sin(z) * R0 * 0.45),
                                (c[0] + math.cos(z) * R0 * 0.86, c[1] + math.sin(z) * R0 * 0.86)
                            ],
                            2.0
                        )
                    for s in (-0.06, 0.06):
                        stroke(
                            a,
                            [
                                (
                                    c[0] + math.cos(q + s) * R0 * z, c[1] + math.sin(q + s) * R0 * z
                                ) for z in (0.42, 0.62, 0.86)
                            ],
                            1.1
                        )
        a.poly(arc(*c, b * 0.2, 0, 6.3, 24), INK)
        a.poly(arc(*c, b * 0.2 - 2, 0, 6.3, 24), gold)
        a.poly(arc(c[0] - 1.5, c[1] - 1.5, b * 0.07, 0, 6.3, 16), INK)
    return a.im.resize((a.im.width // 2, a.im.height // 2), Image.LANCZOS)


# the hinged jaw of a puppet, in the head's own pixels
JAW = [
    (452, 694), (478, 690), (505, 693), (565, 697), (628, 693), (655, 690), (680, 694), (700, 740), (704, 800),
    (690, 868), (440, 868), (428, 800), (432, 740)
]
# the little tree of the photo: what the man hides behind
TREE = [
    (480 + x / 4, 180 + y / 4)
    for x, y in (
        (332, 104), (358, 150), (364, 215), (388, 265), (392, 330), (408, 390), (438, 470), (458, 560), (494, 640),
        (504, 720), (524, 830), (562, 930), (604, 1040), (642, 1150), (655, 1200), (80, 1200), (108, 1080),
        (138, 960), (166, 850), (182, 740), (202, 620), (220, 520), (238, 440), (256, 380), (284, 320), (290, 250),
        (310, 205), (320, 150)
    )
]
