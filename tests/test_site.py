"""The web page (site/, built by tools/build_site.py): both languages whole, every address there, the models' sizes and
licences as the app has them, light enough, a preview told from the published page, and never in the release packages."""
import html.parser
import re
import sys
from pathlib import Path

import pytest
from PIL import Image

import model_files

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_site  # noqa: E402

LANGUAGES = list(build_site.LANGUAGES)
MODELS = {"lama": ["lama"], "rorem": ["rorem"], "dai": ["dai"], "sam3": ["sam3"], "flux": ["flux", "osor"],
          "qwen": ["qwen"]}  # a line of the page -> the app's models
LICENCES = ["Qwen Research License", "Apache-2.0", "CreativeML Open RAIL++-M", "SAM License (Meta)",
            "FLUX.1 [dev] Non-Commercial"]  # qwen: the first one; the other is its text encoder's


class Page(html.parser.HTMLParser):
    """The page's tags, and the text inside each element that has a data- attribute of the page's own."""

    def __init__(self, file):
        super().__init__()
        self.file, self.tags, self.open, self.text = file, [], [], {}
        self.source = file.read_text(encoding="utf-8")
        self.feed(self.source)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        self.tags.append((tag, attrs))
        if tag not in ("img", "meta", "link", "source", "br", "input", "hr"):
            self.open.append((tag, attrs))

    def handle_endtag(self, tag):
        while self.open and self.open.pop()[0] != tag:
            pass

    def handle_data(self, data):
        for __, attrs in self.open:
            for k in ("data-model", "data-licence"):
                if k in attrs:
                    self.text[k, attrs[k]] = self.text.get((k, attrs[k]), "") + data

    def files(self):
        """Every file of the site that the page can ask for, the glass's tiles apart."""
        out = set()
        for tag, a in self.tags:
            links = [a.get("src")] + ([a.get("href")] if tag == "link" else [])
            links += [s.split()[0] for k in ("srcset", "data-before-set") for s in a.get(k, "").split(",") if s.strip()]
            links += [a.get("data-src"), a.get("data-before")] + re.findall(r"url\(([^)#]+)\)", a.get("style", ""))
            out |= {(self.file.parent / x).resolve() for x in links if x}
        return out


@pytest.fixture(scope="module")
def site(tmp_path_factory):
    out = tmp_path_factory.mktemp("web") / "site"
    build_site.build(out)
    return out


@pytest.fixture(params=LANGUAGES)
def page(request, site):
    return Page(site / build_site.LANGUAGES[request.param] / "index.html")


def test_the_languages_have_the_same_texts():
    en, it = build_site.TEXTS["en"], build_site.TEXTS["it"]
    assert list(en) == list(it)  # the same order too: easier to compare
    assert all(v.strip() for t in (en, it) for v in t.values())


def test_every_address_leads_somewhere(page, site):
    missing = [f.name for f in page.files() if not f.is_file()]
    assert not missing
    ids = [a["id"] for __, a in page.tags if "id" in a]
    assert len(ids) == len(set(ids))
    for tag, a in page.tags:
        href = a.get("href", "")
        if href.startswith("#"):
            assert href[1:] in ids, href
        elif tag == "a" and not href.startswith("https://"):
            assert (page.file.parent / href / "index.html").is_file(), href
        for k in ("aria-controls", "aria-labelledby", "aria-describedby", "for"):
            assert all(i in ids for i in a.get(k, "").split()), a[k]
    css = next(site.glob("assets/site.*.css"))
    urls = [u.strip("\"'") for u in re.findall(r"url\(([^)]+)\)", css.read_text(encoding="utf-8"))]
    urls = [u for u in urls if not u.startswith(("#", "data:"))]
    assert urls and all((css.parent / u).is_file() for u in urls)


def test_nothing_comes_from_other_sites(page, site):
    """No font, script or picture from elsewhere: opening the page tells nobody else."""
    assert all(site in f.parents for f in page.files())
    outside = r"(?:url\(|import |fetch\(|src\s*=)\s*[\"']?(?:https?:)?//"
    for f in site.glob("assets/site.*"):
        assert not re.search(outside, f.read_text(encoding="utf-8")), f.name


def test_the_opening_says_unofficial(page):
    opening = page.source[:page.source.index("</header>")]
    lang = next(a["lang"] for tag, a in page.tags if tag == "html")
    t = build_site.TEXTS[lang]
    assert re.search("unofficial|non ufficiale", t["kicker_unofficial"], re.I)
    assert t["kicker_unofficial"] in opening and build_site.html.escape(t["unofficial"]) in opening


def test_every_picture_has_its_words(page):
    images = [a for tag, a in page.tags if tag == "img"]
    assert images and all("alt" in a for a in images)
    assert all(a["alt"] for a in images if a.get("loading") == "lazy" and a.get("width") == "1200")  # the photos


def test_every_photo_has_its_before(page):
    """A click puts one over the other: the same widths, and the same size to the pixel."""
    def sizes(files):
        return [Image.open(page.file.parent / f.split()[0]).size for f in files.split(",")]

    photos = [a for tag, a in page.tags if tag == "img" and "data-before-set" in a]
    assert len(photos) == 5
    for a in photos:
        assert sizes(a["data-before-set"]) == sizes(a["srcset"]), a["alt"]
        assert a["data-before"] in a["data-before-set"]


def test_the_models_are_the_apps(page):
    """Sizes and licences are written twice, here and in airemove/model_files.py: they must not drift apart."""
    for name, models in MODELS.items():
        licence = page.text["data-licence", name].split("\n")[0]
        for m in models:
            theirs = [w for w in LICENCES if w in model_files.MODELS[m].licence]
            assert theirs and [w for w in LICENCES if w in licence] == theirs[:1 if m == "qwen" else None], name
        if ("data-model", name) in page.text:
            size = sum(model_files.PARTS[p].gb for p in model_files.MODELS[models[0]].parts)
            shown = re.search(r"(\d+[.,]\d) GB", page.text["data-model", name])
            assert float(shown[1].replace(",", ".")) == pytest.approx(size, abs=.06), name


def test_a_visit_is_light(page):
    """On a computer, 1440 wide: the opening under 0.7 MB, the page read to the end with the raccoon's drawings under
    1.5. That leaves half a megabyte for the glass, whose tiles (some 30 KB each) come as it moves: 2 MB in all. The
    photos before the removals (data-before) are not in it: they come when somebody is about to click one."""
    def weight(late):
        files = {page.file}
        for tag, a in page.tags:
            if tag in ("link", "script") or tag == "img" and (late or a.get("loading") != "lazy"):
                link = a.get("href") or a.get("src") or (a.get("data-src") if late else None)
                if "srcset" in a:  # the width the browser picks: the first that fills the picture's place
                    place = int(re.match(r"\(min-width:\s*1440px\)\s*(\d+)px", a["sizes"])[1])
                    widths = [s.split() for s in a["srcset"].split(",")]
                    link = next((f for f, w in widths if int(w[:-1]) >= place), widths[-1][0])
                files |= {(page.file.parent / link).resolve()} if link else set()
        return sum(f.stat().st_size for f in files)

    assert weight(late=False) < 0.7e6
    assert weight(late=True) < 1.5e6


@pytest.fixture(scope="module")
def published(tmp_path_factory):
    """The page to put online."""
    out = tmp_path_factory.mktemp("online") / "site"
    build_site.build(out, publish=True)
    return out


def test_search_engines_read_the_published_page_only(published, page):
    assert '<meta name="robots" content="noindex">' in page.source
    for folder in build_site.LANGUAGES.values():
        assert "noindex" not in (published / folder / "index.html").read_text(encoding="utf-8")
    assert (published / ".nojekyll").is_file()  # GitHub Pages serves the files as they are


def test_the_published_page_knows_its_address(published):
    """Its own address, the other language's, and a picture for shared links, all whole; a preview has none of them."""
    assert re.fullmatch(r"https://[a-z.]+/(?:[a-z-]+/)?", build_site.ADDRESS)
    address = {lang: build_site.ADDRESS + folder for lang, folder in build_site.LANGUAGES.items()}
    for lang, folder in build_site.LANGUAGES.items():
        page = Page(published / folder / "index.html")
        links = [a for tag, a in page.tags if tag == "link"]
        assert [a["href"] for a in links if a["rel"] == "canonical"] == [address[lang]]
        assert {a["hreflang"]: a["href"] for a in links if a["rel"] == "alternate"} == \
            {**address, "x-default": address["en"]}
        said = {a["property"]: a["content"] for tag, a in page.tags if tag == "meta" and "property" in a}
        assert said["og:url"] == address[lang] and said["og:title"] == build_site.TEXTS[lang]["title"]
        assert "unofficial" in said["og:title"] or "non ufficiale" in said["og:title"]
        picture = published / said["og:image"].removeprefix(build_site.ADDRESS)
        with Image.open(picture) as im:
            assert (im.format, im.size) == ("JPEG", (1200, 630)) and not im.getexif()
            assert (said["og:image:width"], said["og:image:height"]) == ("1200", "630")
        assert picture.stat().st_size < 3e5


def test_a_preview_has_no_address(page):
    assert "canonical" not in page.source and "og:" not in page.source and build_site.ADDRESS not in page.source


def test_the_page_and_its_design_are_not_in_the_releases():
    import build_dist
    names = [rel.as_posix() for __, rel in build_dist.files("all")]
    assert names and not [n for n in names if n.startswith(("site/", "design/")) or n == "tools/build_site.py"]
