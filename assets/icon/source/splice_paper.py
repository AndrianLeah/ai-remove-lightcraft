"""Put the paper marks of one artboard, exported from airemove.vectorcraft as SVG, into an app SVG in place of its
paper group. The app SVG keeps its tile, field and ink silhouette; the paper follows in 512 units, rounded to 2
decimals and written with relative commands.

splice_paper.py APP.svg ARTBOARD_EXPORT.svg [OUT.svg]   (OUT defaults to APP)
"""
import re
import sys
import xml.etree.ElementTree as ET

PAPER = "#efe9dc"
NS = "{http://www.w3.org/2000/svg}"
app_p, export_p = sys.argv[1], sys.argv[2]
out_p = sys.argv[3] if len(sys.argv) > 3 else app_p

root = ET.parse(export_p).getroot()
ox, oy = (float(v) for v in re.split(r"[ ,]+", root.get("viewBox").strip())[:2])


def num(v):
    s = f"{v:.2f}".rstrip("0").rstrip(".")
    s = "0" if s in ("", "-0") else s
    return s[1:] if s.startswith("0.") else "-" + s[2:] if s.startswith("-0.") else s


def nums(vals):
    out = ""
    for v in vals:
        s = num(v)
        out += ("," if out and not s.startswith("-") else "") + s
    return out


def parse(d):
    """absolute M/L/C/Z path data -> subpaths of (command, coordinates relative to the artboard)"""
    subs, cmd, toks, i = [], None, re.findall(r"[MLCZ]|-?\d*\.?\d+(?:e-?\d+)?", d), 0
    while i < len(toks):
        if toks[i] in "MLCZ":
            cmd = toks[i]
            i += 1
            if cmd == "Z":
                subs[-1].append(("Z", []))
                continue
            if cmd == "M":
                subs.append([])
        n = {"M": 2, "L": 2, "C": 6}[cmd]
        vals = [float(v) - (ox if k % 2 == 0 else oy) for k, v in enumerate(toks[i:i + n])]
        i += n
        subs[-1].append((cmd, vals))
        cmd = "L" if cmd == "M" else cmd
    return subs


def compact(subs):
    d = []
    for sub in subs:
        cx = cy = 0.0
        for cmd, pts in sub:
            pts = [round(p * 100) / 100 for p in pts]
            if cmd == "M":
                d.append("M" + nums(pts))
            elif cmd == "L":
                d.append("l" + nums([pts[0] - cx, pts[1] - cy]))
            elif cmd == "C":
                d.append("c" + nums([p - (cx if k % 2 == 0 else cy) for k, p in enumerate(pts)]))
            else:
                d.append("Z")
            if pts:
                cx, cy = pts[-2], pts[-1]
    return "".join(d)


paths = []
for el in root.iter():
    if el.get("fill", "").lower() != PAPER:
        continue
    tag = el.tag.replace(NS, "")
    if tag == "path":
        d = el.get("d")
    elif tag == "polygon":
        p = re.split(r"[ ,]+", el.get("points").strip())
        d = "M" + " L".join(f"{p[k]} {p[k + 1]}" for k in range(0, len(p), 2)) + " Z"
    elif tag == "rect":
        x, y, w, h = (float(el.get(a)) for a in ("x", "y", "width", "height"))
        d = f"M{x} {y} L{x + w} {y} L{x + w} {y + h} L{x} {y + h} Z"
    else:
        raise SystemExit(f"unexpected paper element <{tag}>")
    paths.append(compact(parse(d)))

app = open(app_p, encoding="utf-8").read()
head = app[:app.index(f'<g fill="{PAPER}"')]  # the tile, the field and the ink, scaled from its 1254-px trace
out = head +f'<g fill="{PAPER}">\n' + "".join(f'<path d="{d}"/>\n' for d in paths) + "</g>\n</g>\n</svg>\n"
open(out_p, "w", encoding="utf-8", newline="\n").write(out)
print(f"{out_p}: {len(paths)} paper paths, {len(out)} bytes")
