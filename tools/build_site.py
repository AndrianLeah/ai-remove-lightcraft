"""Build AI Remove's web page (site/) into dist/site/: English in index.html, Italian in it/index.html.

  python tools/build_site.py            a preview: what is still a stand-in carries a visible label, robots stay out
  python tools/build_site.py --serve    the same, then served on http://localhost:8765 (rebuilt at every start)
  python tools/build_site.py --publish  the page to put online; refuses while a stand-in is left

site/page.html is the page, site/texts/<language>.json its words, site/art/shapes.json where each drawn layer of the
opening goes (written by site/art/draw.py). Files go out with a piece of their content's hash in the name, so browsers
can keep them forever, and every address is relative: the page works in any folder. Only what search engines and shared
links read (the published page's canonical and og: tags) has the whole address, ADDRESS below. Any Python 3.8+, nothing
to install.

The page is online from the branch gh-pages, which holds what --publish builds and nothing else (GitHub Pages, "Deploy
from a branch"): it changes only when a new build is pushed there.

A picture with "Taken" still to be made carries data-stand-in in page.html. To replace it, save the photo as WebP in the
same widths over site/img/<name>-480, -800, -1200.webp (without its EXIF data), then take data-stand-in away.
"""
import argparse
import functools
import hashlib
import html
import http.server
import json
import random
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE, OUT = ROOT / "site", ROOT / "dist" / "site"
LANGUAGES = {"en": "", "it": "it/"}  # language -> its folder on the site
ADDRESS = "https://andrianleah.github.io/ai-remove-lightcraft/"  # where the published page is
SHARE = ("share-{}.jpg", 1200, 630)  # the picture of a shared link: site/img/share-en.jpg, width, height
PORT = 8765

PHOTO_H = 1600 / 3  # the opening's units: its photo is 800 wide, 0,0 is the photo's top-left corner
FRAME = {"frame": (-77.65, 955.3, 688.2), "frame-phone": (-112, 1024, 757.3)}  # x = y, width, height
CLOUDS = {"couple": (80, -138, 1), "man": (236, -92, 2)}  # who lands on it: x, y, which drawing
PAPER = {"couple": (253 / 420, 196), "man": (162 / 380, 186)}  # the visitors as cut-outs: width/height, height on a cloud
VISITORS = {"couple": (.33835, .44965, .41744, .63802), "man": (.52431, .45631, .58083, .61603)}  # in the whole photo
HERO = (.17, .27, .5)  # the opening's part of the whole photo: left, top, size


class Stop(SystemExit):
    pass


class Server(http.server.ThreadingHTTPServer):
    request_queue_size = 128  # a browser asks for the drawings all at once: the usual 5 turns some of them away


class Assets:
    """The files the page uses: each goes to assets/ under a name with its content's hash."""

    def __init__(self, out):
        self.out, self.names = out / "assets", {}
        self.out.mkdir(parents=True)

    def add(self, name, data):
        stem, dot, ext = name.rpartition(".")
        self.names[name] = f"{stem.replace('/', '-')}.{hashlib.sha256(data).hexdigest()[:8]}.{ext}"
        (self.out / self.names[name]).write_bytes(data)
        return self.names[name]

    def image(self, name):
        name = name if "." in name else name + ".webp"
        if name not in self.names:
            f = SITE / "img" / name
            if not f.is_file():
                raise Stop(f"build_site: site/img/{name} is not there")
            self.add(name, f.read_bytes())
        return self.names[name]

    def folder(self, name):
        """A folder of numbered files that a script asks for by number: one hash for all of them."""
        files = sorted((SITE / "img" / name).glob("*.webp"))
        h = hashlib.sha256(b"".join(f.read_bytes() for f in files)).hexdigest()[:8]
        to = self.out / f"{name}.{h}"
        if not to.exists():
            to.mkdir()
            for f in files:
                shutil.copyfile(f, to / f.name)
        return to.name


# ---- the opening: a paper theatre, in layers --------------------------------------------------------------------

def place(x, y, w, h):
    return f"--x:{x:g};--y:{y:g};--w:{w:g};--h:{h:g}"


def layer(img, name, box, cls="", late=False, extra=""):
    """One drawing, in its place. late: it is asked for only when the raccoon is about to move."""
    src = f'data-src="{img(name)}"' if late else f'src="{img(name)}"'
    return f'<img class="p {cls}" {src} alt="" style="{place(*box)}{extra}">'


def shoulders(img, shapes):
    """Behind the frame: seen only above it, wherever the raccoon leans."""
    return f'<div class="above"><div class="g head-at">{layer(img, "shoulders", shapes["sprites"]["shoulders"]["box"])}</div></div>'


def raccoon(img, shapes, copy):
    """The raccoon, back to front. copy: "back" (its shadow on the wall), "frame" (its shadow on the frame) or
    "real". The shadows are the same layers in black, so they follow every move by themselves."""
    s = shapes["sprites"]
    real, out = copy == "real", []
    if copy == "back":
        out.append(shoulders(img, shapes))
    out.append(f'<div class="g chest-at">{layer(img, "chest", s["chest"]["box"], "chest", late=True)}</div>')
    poses = ["open", "grab", "hold", "throw", "open2", "grab2", "hold2"]
    out.append('<div class="g arms-at">'
               + "".join(layer(img, n, s[n]["box"], f"arm {n}", late=n not in ("rest-l", "rest-r"))
                         for n in ["rest-l", "rest-r"] + poses) + "</div>")
    held = "".join(f'<div class="g held-at {w}">{paper(img, w, "held")}</div>' for w in VISITORS)
    head = layer(img, "head", s["head"]["box"])
    if real:
        mask = f"-webkit-mask-image:url({img('head')});mask-image:url({img('head')});{place(*s['head']['box'])}"
        head += EYES + MOUTH + layer(img, "jaw", s["jaw"]["box"], "jaw", late=True) + \
            f'<div class="p on-head" style="{mask}">{held}</div>'
    out.append(f'<div class="g head-at"><div class="g turn">{head}</div></div>')
    out.append(held)
    if real:  # the paws again, over what they hold
        fronts = []
        for n in poses:
            for side in s[n].get("front", []):
                cut = ",".join(f"{x}% {y}%" for x, y in side)
                fronts.append(layer(img, n, s[n]["box"], f"arm front {n}", late=True,
                                    extra=f";clip-path:polygon({cut})"))
        out.append(f'<div class="g arms-at">{"".join(fronts)}</div>')
    return "".join(out)


def paper(img, who, cls, late=True):
    ratio, h = PAPER[who]
    return layer(img, f"{who}-paper", (-h * ratio / 2, -h / 2, h * ratio, h), f"{cls} {who}", late=late)


# the head's own pixels: 560,470 is the point it turns around, .375 of a unit each
EYES = ('<svg class="p eyes" viewBox="370 396 392 92" style="' + place(-71.25, -27.75, 147, 34.5) + '" aria-hidden="true">'
        + "".join(f'<clipPath id="eye{i}"><ellipse cx="{x}" cy="441" rx="43" ry="35"/></clipPath>'
                  f'<g clip-path="url(#eye{i})"><path d="M{x - 43} 400h86v80h-86z" fill="#0b0b0c"/>'
                  f'<ellipse cx="{x}" cy="441" rx="33" ry="24" fill="#efe9dc"/>'
                  f'<g class="pupil" transform="translate(-10 9)"><circle cx="{x}" cy="440" r="25" fill="#0b0b0c"/>'
                  f'<ellipse cx="{x - 8.5}" cy="430.5" rx="5.5" ry="5.5" fill="#efe9dc"/></g>'
                  f'<path class="lid" transform="translate(0 12.48)" d="M{x - 48} 340h96V{417 + 7 * s}L{x - 48} {417 - 7 * s}z" fill="#0b0b0c"/></g>'
                  for i, (x, s) in enumerate(((426, 1), (706, -1)))) + "</svg>")
MOUTH = ('<svg class="p mouth" viewBox="428 688 276 112" style="' + place(-49.5, 81.75, 103.5, 42) + '" aria-hidden="true">'
         '<path class="gap" fill="#0b0b0c"/><ellipse class="tongue" cx="565" rx="75" fill="#c8422c"/>'
         + "".join(f'<path d="M{x} 692h17l-8 {13 if i not in (1, 6) else 22}z" fill="#efe9dc"/>'
                   for i, x in enumerate(range(486, 645, 20))) + "</svg>")


def cloud(img, shapes, who, copy):
    x, y, n = CLOUDS[who]
    back, front = (layer(img, f"cloud-{p}-{n}", shapes["sprites"][f"cloud-{p}-{n}"]["box"]) for p in ("back", "front"))
    strings = "".join(f'<i class="string" style="--x:{d}"></i>' for d in (-52, 40)) if copy == "real" else ""
    ratio, h = PAPER[who]
    rider = layer(img, f"{who}-paper", (-h * ratio / 2 + (4 if who == "man" else 0), 4 - h, h * ratio, h),
                  f"rider {who}", late=True)
    return f'<div class="g cloud {who}" style="--tx:{x};--ty:{y}">{strings}{back}{rider}{front}</div>'


def ribbon(shapes, lang, phone):
    r = shapes["ribbon"][lang + ("-phone" if phone else "")]
    ident = "line-phone" if phone else "line"
    marks = [f'<polyline points="{m}"/>' for m in r["marks"]]
    tail, band = "".join(marks[:9]), "".join(marks[9:])  # the engraver's strokes, on each half
    line = "M" + r["line"].replace(" ", "L")
    words = html.escape(TEXTS[lang]["ribbon"])
    shape = (f'<g class="tail"><polygon points="{r["tail"]}" fill="#d6cdba"/>{tail}</g>'
             f'<g class="band"><polygon points="{r["band"]}" fill="#efe9dc"/>{band}'
             f'<path id="{ident}" d="{line}" fill="none"/>'
             f'<text font-size="{r["size"]}" textLength="{r["width"]}" lengthAdjust="spacingAndGlyphs">'
             f'<textPath href="#{ident}">{words}</textPath></text></g>')
    return (f'<svg class="p ribbon {"phone" if phone else "wide"}" viewBox="0 -100 900 400" '
            f'style="{place(0, -100, 900, 400)}" aria-hidden="true">{shape}</svg>')


def stage(img, lang):
    """The opening's picture. Every layer is placed in the photo's units, so one length (--u) sizes them all."""
    t, shapes = TEXTS[lang], json.loads((SITE / "art" / "shapes.json").read_text(encoding="utf-8"))
    box = {}
    for who, (x0, y0, x1, y1) in VISITORS.items():
        x, y = (x0 - HERO[0]) / HERO[2] * 800, (y0 - HERO[1]) / HERO[2] * PHOTO_H
        box[who] = (round(x, 1), round(y, 1), round((x1 - x0) / HERO[2] * 800, 1), round((y1 - y0) / HERO[2] * PHOTO_H, 1))
    fx, fw, fh = FRAME["frame"]
    px, pw, ph = FRAME["frame-phone"]
    frame = (f'<picture><source media="(max-width:1079px)" srcset="{img("frame-phone")}">'
             f'<img class="p frame" src="{img("frame")}" alt="" '
             f'style="{place(fx, fx, fw, fh)};--px:{px};--pw:{pw};--ph:{ph}"></picture>')
    tree = ",".join(f"calc({x}*var(--u)) calc({y}*var(--u))" for x, y in shapes["tree"])
    wall = "0 0,calc(800*var(--u)) 0,calc(800*var(--u)) calc(352*var(--u)),0 calc(352*var(--u)),0 0"
    photo = (f'<img class="p photo" src="{img("courtyard-1020")}" srcset="{srcset(img, "courtyard")}" '
             f'sizes="(min-width:1440px) 680px, (min-width:1080px) 47.3vw, min(77vw, 554px)" '
             f'alt="{html.escape(t["stage_alt"])}" fetchpriority="high" style="{place(0, 0, 800, round(PHOTO_H, 1))}">')
    parts = [
        f'<div class="shadow back">{raccoon(img, shapes, "back")}</div>',
        shoulders(img, shapes),
        f'<div class="shadow frame-shadow">{frame}</div>',
        '<div class="base">' + frame + photo
        + "".join(layer(img, w, box[w], f"patch {w}") for w in VISITORS)
        + "".join(layer(img, f"{w}-red", box[w], f"red {w}") for w in VISITORS)
        + f'<div class="behind" style="clip-path:polygon(evenodd,{wall},{tree},0 0)">'
        + f'<div class="g puppet-at">{paper(img, "man", "puppet")}</div></div></div>',
        '<div class="on-frame"><div class="shadow raccoon-on-frame">' + raccoon(img, shapes, "frame") + "</div>"
        '<div class="shadow clouds-on-frame">' + "".join(cloud(img, shapes, w, "shadow") for w in CLOUDS) + "</div></div>",
        '<div class="clouds">' + "".join(cloud(img, shapes, w, "real") for w in CLOUDS) + "</div>",
        f'<div class="raccoon real">{raccoon(img, shapes, "real")}</div>',
        "".join(f'<div class="g fly-at {w}">{paper(img, w, "fly")}</div>' for w in VISITORS),
        ribbon(shapes, lang, False) + ribbon(shapes, lang, True),
        "".join(f'<button type="button" class="p visitor {w}" data-who="{w}" style="{place(*box[w])}" hidden>'
                f'<span class="unseen">{html.escape(t["take_" + w])}</span></button>' for w in VISITORS),
    ]
    return '<div class="o">' + "\n".join(parts) + "</div>"


# ---- the page ---------------------------------------------------------------------------------------------------

PAPERS = {"yellow": "#f5c518", "ivory": "#efe9dc", "ink": "#0b0b0c"}


def edge(above, seed, below=None):
    """The cut edge of the sheet of paper that lies over the one before, and its shadow. It is drawn from the sheet
    above, so what hangs from the edge goes on behind it; with below, from the lower sheet (over the sun's rays)."""
    rnd, x, line = random.Random(int(seed)), -9.0, [(-9, 14.0)]
    while x < 2889:
        x += rnd.uniform(28, 120)
        line.append((min(2889, x), 14 + rnd.uniform(-4.2, 3.4)))
    to = " ".join(f"{x:.0f},{y:.1f}" for x, y in line)
    back = " ".join(f"{x:.0f},{y - 6:.1f}" for x, y in reversed(line))
    fill = (f'<polygon points="{to} 2889,25 -9,25" fill="{PAPERS[below]}"/>' if below else
            f'<polygon points="{to} 2889,-1 -9,-1" fill="{PAPERS[above]}"/>')
    return (f'<svg class="edge" viewBox="0 0 2880 24" width="2880" height="24" aria-hidden="true">{fill}'
            f'<polygon points="{to} {back}" fill="#0b0b0c" fill-opacity=".18"/></svg>')


def srcset(img, name):
    """Every width a picture was saved in: "queue" -> queue-480, queue-800, queue-1200."""
    have = sorted(int(m[1]) for m in (re.fullmatch(re.escape(name) + r"-(\d+)", f.stem)
                                      for f in (SITE / "img").glob(f"{name}-*.webp")) if m)
    if not have:
        raise Stop(f"build_site: no picture {name}-<width>.webp in site/img")
    return ", ".join("{} {}w".format(img(f"{name}-{w}"), w) for w in have)


TEXTS = {lang: json.loads((SITE / "texts" / f"{lang}.json").read_text(encoding="utf-8")) for lang in LANGUAGES}


def stand_ins(page):
    return re.findall(r'data-stand-in="([^"]+)"', page)


def address_tags(lang, assets):
    """What search engines and shared links read: whole addresses, so only the published page has them."""
    t, (share, width, height) = TEXTS[lang], SHARE
    links = [("canonical", None, LANGUAGES[lang])] + [("alternate", n, f) for n, f in LANGUAGES.items()]
    links.append(("alternate", "x-default", LANGUAGES["en"]))
    said = {"og:type": "website", "og:locale": {"en": "en_US", "it": "it_IT"}[lang], "og:url": ADDRESS + LANGUAGES[lang],
            "og:title": t["title"], "og:description": t["description"],
            "og:image": f"{ADDRESS}assets/{assets.image(share.format(lang))}", "og:image:width": width, "og:image:height": height}
    out = [f'<link rel="{rel}"' + (f' hreflang="{n}"' if n else "") + f' href="{ADDRESS}{f}">' for rel, n, f in links]
    out += [f'<meta property="{k}" content="{html.escape(str(v), quote=True)}">' for k, v in said.items()]
    return "\n".join(out + ['<meta name="twitter:card" content="summary_large_image">'])


def render(lang, assets, publish, css, js):
    up = "../" * LANGUAGES[lang].count("/")
    t, used = TEXTS[lang], set()

    def img(name):
        return f"{up}assets/{assets.image(name)}"

    words = {"lang": lang, "up": up, "css": f"{up}assets/{css}", "js": f"{up}assets/{js}",
             "tiles": f"{up}assets/{assets.folder('wall')}", "preview": "" if publish else " preview",
             "address": address_tags(lang, assets) if publish else '<meta name="robots" content="noindex">'}

    def fill(m):
        kind, _, rest = m[1].partition(":")
        if kind == "t":
            used.add(rest)
            if rest not in t:
                raise Stop(f"build_site: site/texts/{lang}.json has no {rest!r}")
            return html.escape(t[rest], quote=True)
        if kind == "img":
            return img(rest.replace("LANG", lang))
        if kind == "srcset":
            return srcset(img, rest.replace("LANG", lang))
        if kind == "gb":  # a size, as each language writes it
            return f"{rest.replace('.', ',') if lang == 'it' else rest} GB"
        if kind == "edge":
            return edge(*rest.split(":"))
        return stage(img, lang) if kind == "stage" else words[kind]

    page = re.sub(r"\{\{([^{}]+)\}\}", fill, (SITE / "page.html").read_text(encoding="utf-8"))
    used |= {"ribbon", "stage_alt", "take_couple", "take_man"}
    if set(t) - used:
        raise Stop(f"build_site: site/texts/{lang}.json has texts the page does not use: {sorted(set(t) - used)}")
    return page


def build(out=OUT, publish=False):
    """The page in every language, in out. Returns {language: what is still a stand-in}."""
    left = stand_ins((SITE / "page.html").read_text(encoding="utf-8"))
    if publish and left:
        raise Stop("build_site: not to be published yet, still stand-ins: " + ", ".join(left))
    if out.exists():
        shutil.rmtree(out)
    assets = Assets(out)
    css = re.sub(r"url\(([\w-]+)\)", lambda m: f"url({assets.image(m[1])})",
                 (SITE / "site.css").read_text(encoding="utf-8"))
    css, js = assets.add("site.css", css.encode()), assets.add("site.js", (SITE / "site.js").read_text(encoding="utf-8").encode())
    for lang, folder in LANGUAGES.items():
        (out / folder).mkdir(exist_ok=True)
        (out / folder / "index.html").write_text(render(lang, assets, publish, css, js), encoding="utf-8", newline="\n")
    if publish:
        (out / ".nojekyll").touch()  # GitHub Pages: the files as they are, no Jekyll
    return left


def main():
    a = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    a.add_argument("--publish", action="store_true", help="the page to put online; refuses while a stand-in is left")
    a.add_argument("--serve", action="store_true", help=f"then serve it on http://localhost:{PORT}")
    a = a.parse_args()
    left = build(publish=a.publish)
    files = [f for f in OUT.rglob("*") if f.is_file()]
    print(f"{OUT}: {len(files)} files, {sum(f.stat().st_size for f in files) / 1e6:.1f} MB")
    if left:
        print("still stand-ins:", ", ".join(left))
    if a.serve:
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(OUT))
        print(f"http://localhost:{PORT}  (Ctrl+C stops it)", flush=True)
        Server(("127.0.0.1", PORT), handler).serve_forever()


if __name__ == "__main__":
    sys.exit(main())
