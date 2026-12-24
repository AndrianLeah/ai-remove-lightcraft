"""The pictures AI Remove's windows are drawn with: the icons, round corners, the raccoon.

The icons are one set, drawn on a 16 × 16 grid with one line of 1.4, round ends. Pillow makes the
picture of each at the size the screen's scale asks for, in the colour of the text beside it, so they look the same on
Windows, macOS and Linux: a typed symbol comes from whatever font has it, each of its own size and weight, and where Tk
draws with the X server's fonts (Linux) most of them are missing (#69)."""
import functools
import math
import re

from PIL import Image, ImageDraw, ImageTk

import system

GRID, LINE_W = 16, 1.4
# SVG paths (absolute M L H V C A Z only), from the design file's icons
ICONS = {
    "click": "M6.6 6.6 L13.8 9 L10.6 10.6 L9 13.8 Z M3.4 3.4 L4.5 4.5 M6.6 1.8 V3.4 M1.8 6.6 H3.4",
    "brush": "M13.6 2.4 L7.9 8.1 M7.2 8 C5.3 8 4.4 9.2 4.3 10.7 C4.2 12 3.4 12.8 2.3 13.1 C4.4 14.2 8.2 13.8 8.6 10.6 "
             "C8.7 9.4 8.2 8.4 7.2 8 Z",
    "eraser": "M9.4 2.6 L13.4 6.6 L7 13 H4.8 L2.6 10.8 Z M6 6 L10 10 M7 13 H13.6",
    "undo": "M5.5 3 L2.5 6 L5.5 9 M2.5 6 H9.7 A3.7 3.7 0 0 1 9.7 13.4 H6",
    "shadow": "M8 5.2 A2.8 2.8 0 1 1 7.99 5.2 Z M8 1.6 V2.8 M8 13.2 V14.4 M1.6 8 H2.8 M13.2 8 H14.4 M3.5 3.5 L4.3 4.3 "
              "M11.7 11.7 L12.5 12.5 M3.5 12.5 L4.3 11.7 M11.7 4.3 L12.5 3.5",
    "split": "M6 4.4 A1.9 1.9 0 1 1 2.2 4.4 A1.9 1.9 0 1 1 6 4.4 Z M6 11.6 A1.9 1.9 0 1 1 2.2 11.6 "
             "A1.9 1.9 0 1 1 6 11.6 Z M5.6 5.6 L13.8 12.6 M5.6 10.4 L13.8 3.4",
    "original": "M8 2.4 A5.6 5.6 0 1 1 7.99 2.4 Z M8 2.4 V13.6 M8 5 H12.6 M8 8 H13.6 M8 11 H12.6",
    "settings": "M8 4 A4 4 0 1 1 7.99 4 Z M8 6.6 A1.4 1.4 0 1 1 7.99 6.6 Z M8 1.8 V4 M8 12 V14.2 M1.8 8 H4 M12 8 H14.2 "
                "M3.6 3.6 L5.2 5.2 M10.8 10.8 L12.4 12.4 M3.6 12.4 L5.2 10.8 M10.8 5.2 L12.4 3.6",
    "chevron": "M4 6.2 L8 10.2 L12 6.2",
    "return": "M13.2 3.6 V8.4 H3 M6.2 5.2 L3 8.4 L6.2 11.6",
    "info": "M8 2.4 A5.6 5.6 0 1 1 7.99 2.4 Z M8 7.4 V11 M8 5 V5.2",
    "warning": "M8 2.4 L14.4 13.4 H1.6 Z M8 6.6 V9.6 M8 11.3 V11.5",
    "check": "M3 8.6 L6.4 12 L13 4.6",
    "plus": "M8 3 V13 M3 8 H13",
    "minus": "M3 8 H13",
    "stop": "M4 4 H12 V12 H4 Z",
    "detail": "M8 1.8 C8.5 6 10 7.5 14.2 8 C10 8.5 8.5 10 8 14.2 C7.5 10 6 8.5 1.8 8 C6 7.5 7.5 6 8 1.8 Z",
    "refresh": "M13 8.2 A5 5 0 1 1 11.4 4.3 M11.6 1.8 V4.7 H8.7",
    "close": "M3.8 3.8 L12.2 12.2 M12.2 3.8 L3.8 12.2",
    "play": "M5 3.4 L12.4 8 L5 12.6 Z",
    "update": "M8 13.2 V3 M3.8 7.2 L8 3 L12.2 7.2",
    "dot": "M8 0 A8 8 0 1 1 7.99 0 Z",  # filled: an app's or the panel's state
}
FILLED = {"dot"}


def _arc(x0, y0, r, large, sweep, x1, y1):
    """The points of an SVG circle arc from (x0, y0) to (x1, y1)."""
    dx, dy = (x0 - x1) / 2, (y0 - y1) / 2
    d2 = dx * dx + dy * dy
    r = max(r, math.sqrt(d2))  # too small to reach: as SVG says, as large as it takes
    q = math.sqrt(max(0.0, r * r / d2 - 1)) * (-1 if large == sweep else 1)
    cx, cy = q * dy + (x0 + x1) / 2, -q * dx + (y0 + y1) / 2
    a0, a1 = math.atan2(y0 - cy, x0 - cx), math.atan2(y1 - cy, x1 - cx)
    if sweep and a1 < a0:
        a1 += 2 * math.pi
    elif not sweep and a1 > a0:
        a1 -= 2 * math.pi
    n = max(2, math.ceil(abs(a1 - a0) / 0.12))
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / n), cy + r * math.sin(a0 + (a1 - a0) * i / n))
            for i in range(1, n + 1)]


@functools.lru_cache(maxsize=None)
def lines(name):
    """The icon as lines of points, on the grid."""
    out, at = [], (0.0, 0.0)
    for op, args in re.findall(r"([MLHVCAZ])([^MLHVCAZ]*)", ICONS[name]):
        v = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", args)]
        if op == "M":
            out.append([(v[0], v[1])])
        elif op == "L":
            out[-1].append((v[0], v[1]))
        elif op == "H":
            out[-1].append((v[0], at[1]))
        elif op == "V":
            out[-1].append((at[0], v[0]))
        elif op == "C":
            (ax, ay), (bx, by, cx, cy, dx, dy) = at, v
            out[-1] += [((1 - t) ** 3 * ax + 3 * (1 - t) ** 2 * t * bx + 3 * (1 - t) * t * t * cx + t ** 3 * dx,
                         (1 - t) ** 3 * ay + 3 * (1 - t) ** 2 * t * by + 3 * (1 - t) * t * t * cy + t ** 3 * dy)
                        for t in (i / 12 for i in range(1, 13))]
        elif op == "A":
            out[-1] += _arc(*at, v[0], bool(v[3]), bool(v[4]), v[5], v[6])
        else:
            out[-1].append(out[-1][0])
        at = out[-1][-1]
    return out


@functools.lru_cache(maxsize=None)
def mask(name, px):
    """The icon px × px, as an "L" picture: how much of each pixel it covers."""
    over = 8
    s = px * over / GRID
    im = Image.new("L", (px * over, px * over), 0)
    d = ImageDraw.Draw(im)
    r = LINE_W * s / 2
    for pts in lines(name):
        pts = [(x * s, y * s) for x, y in pts]
        if name in FILLED:
            d.polygon(pts, fill=255)
            continue
        for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
            n = math.hypot(x1 - x0, y1 - y0)
            if n:
                nx, ny = (y0 - y1) / n * r, (x1 - x0) / n * r
                d.polygon([(x0 + nx, y0 + ny), (x1 + nx, y1 + ny), (x1 - nx, y1 - ny), (x0 - nx, y0 - ny)], fill=255)
        for x, y in pts:  # round ends and joints
            d.ellipse([x - r, y - r, x + r, y + r], fill=255)
    return im.reduce(over)


def picture(name, px, colour, after=0):
    """The icon in a colour ("#rrggbb") on nothing; after: empty columns at its right, before a label's text."""
    im = Image.new("RGBA", (px + after, px), colour + "00")
    im.paste(Image.new("RGBA", (px, px), colour), (0, 0))
    a = Image.new("L", im.size, 0)
    a.paste(mask(name, px), (0, 0))
    im.putalpha(a)
    return im


def box(w, h, r, face, edge=None, thick=0):
    """A box with round corners (radius r) on nothing, w × h px; edge: the colour of its outline, thick px inside it."""
    over = 8
    a = Image.new("L", (w * over, h * over), 0)
    ImageDraw.Draw(a).rounded_rectangle([0, 0, w * over - 1, h * over - 1], r * over, fill=255)
    im = Image.new("RGBA", (w, h), edge or face)
    im.putalpha(a.reduce(over))
    if edge:
        im.alpha_composite(box(w - 2 * thick, h - 2 * thick, max(0, r - thick), face), (thick, thick))
    return im


def corner(w, which, r, under, face, edge=None, thick=0):
    """One corner ("nw", "ne", "sw", "se") of such a box on the colour under it, r × r px, as a Tk picture: over the
    square corner of a flat one it makes it round."""
    under, face = ("#%02x%02x%02x" % tuple(v >> 8 for v in w.winfo_rgb(c)) for c in (under, face))  # a system's names

    def make():
        side = 4 * r
        im = Image.new("RGBA", (side, side), under)
        im.alpha_composite(box(side, side, r, face, edge, thick))
        x, y = side - r if "e" in which else 0, side - r if "s" in which else 0
        return im.crop((x, y, x + r, y + r)).convert("RGB")
    return kept(w, ("corner", which, r, under, face, edge, thick), make)


def rounded(im, r):
    """A photo's picture with round corners (radius r)."""
    im = im.convert("RGBA")
    im.putalpha(box(*im.size, r, "#ffffff").getchannel("A"))
    return im


def raccoon(w, px):
    """AI Remove's raccoon, px wide, a little dimmed: shown only where there is no photo to judge. None without its
    file."""
    def make():
        im = Image.open(system.ROOT / "assets" / "icon" / "raccoon-680.webp").convert("RGBA")
        im = im.resize((px, round(px * im.height / im.width)), Image.LANCZOS)
        im.putalpha(im.getchannel("A").point(lambda a: round(a * 0.9)))
        return im
    try:
        return kept(w, ("raccoon", px), make)
    except OSError:
        return None


def kept(w, key, make):
    """A Tk picture made once for each key and kept as long as w's Tk: make() gives it, a Pillow picture."""
    root = w.nametowidget(".")
    have = root.__dict__.setdefault("_look_pictures", {})
    if key not in have:
        have[key] = ImageTk.PhotoImage(make(), master=root)
    return have[key]


def icon(w, name, px, colour, after=0):
    """The icon as a Tk picture, for a widget w."""
    return kept(w, (name, px, colour, after), lambda: picture(name, px, colour, after))
