"""The look: which button is yellow, the next step (uitheme.next_step), in the window and in the panel."""
import ast
import types
from pathlib import Path

import numpy as np
import pytest

import rig
import ui
import uiicons
import uitheme


@pytest.mark.parametrize("act, waiting, unsaved, busy, step", [
    (True, True, True, False, "act"),  # one at a time, the first that can be taken
    (True, False, False, True, "act"),  # a selection made while variants are being made: queued after them
    (False, True, True, False, "part"),
    (False, False, True, False, "save"),
    (False, False, True, True, None),  # at work: nothing to press but Stop
    (False, False, False, False, None)])
def test_one_next_step(act, waiting, unsaved, busy, step):
    assert uitheme.next_step(act, waiting, unsaved, busy) == step


class Btn:
    def __init__(self, state="normal"):
        self.state, self.kind = state, None

    def __getitem__(self, key):
        return self.state

    def configure(self, **k):
        self.state = k.get("state", self.state)

    def look(self, kind, height=None):
        self.kind = kind


def window(monkeypatch, removals=1, model="rorem", unsaved=True):
    s = rig.photo(monkeypatch, removals=removals)
    w = rig.make_window(s, monkeypatch, model_key=lambda: model, f_bold=None, f_small=None)
    s.unsaved = lambda: unsaved
    w.gen_btn, w.more_btn, w.save_btn = Btn("disabled"), Btn(), Btn()
    return w


def yellow(w, waiting=False):
    w.show_next(waiting)
    return [n for n in ("gen_btn", "more_btn", "save_btn") if getattr(w, n).kind == "accent"]


def test_the_window_shows_the_next_step(monkeypatch):
    w = window(monkeypatch)
    assert yellow(w) == ["save_btn"]  # a variant chosen, not saved yet
    w.gen_btn.state = "normal"  # something selected
    assert yellow(w) == ["gen_btn"]
    w.gen_btn.state = "disabled"
    assert yellow(w, waiting=True) == ["more_btn"]  # a part that waits: "Generate #1"
    w.busy = True
    assert yellow(w) == []


def test_nothing_to_save_is_grey(monkeypatch):
    w = window(monkeypatch, unsaved=False)
    assert yellow(w) == [] and w.save_btn.kind == "grey"  # it can be pressed all the same
    w.save_btn.state, w.s.unsaved = "disabled", lambda: True
    assert yellow(w) == []


def test_the_whole_photos_reflections_are_a_step_once(monkeypatch):
    """With nothing selected "Remove reflections" always runs (the whole photo): yellow until they are taken off."""
    w = window(monkeypatch, removals=0, model="dai", unsaved=False)
    w.gen_btn.state = "normal"
    assert yellow(w) == ["gen_btn"]
    r = w.s.new_removal(w.s.init_mask, reflection=True)
    assert yellow(w) == []
    r.deleted = True
    assert yellow(w) == ["gen_btn"]


def test_the_colours_are_the_brands():
    assert uitheme.ACCENT == "#f5c518" and ui.ACCENT_RGB == (0xf5, 0xc5, 0x18)
    assert not [n for n in vars(uitheme) if n.startswith("GREEN")]


def test_dark_title_only_where_it_is_windows(monkeypatch):
    bound = []
    top = types.SimpleNamespace(bind=lambda *a, **k: bound.append(a[0]))
    monkeypatch.setattr(uitheme, "WIN", False)
    uitheme.dark_title(top)
    assert not bound
    monkeypatch.setattr(uitheme, "WIN", True)
    uitheme.dark_title(top)
    assert bound == ["<Map>"]  # and at each: Tk's new window after overrideredirect is white


# ---- the drawn icons (uiicons)
@pytest.mark.parametrize("name", sorted(uiicons.ICONS))
def test_an_icon_is_drawn_whole_at_every_scale(name):
    for px in (12, 16, 20, 24, 32):
        a = np.asarray(uiicons.mask(name, px))
        assert a.shape == (px, px) and a.max() > 128  # there
        if name not in uiicons.FILLED:
            edge = np.concatenate([a[0], a[-1], a[:, 0], a[:, -1]])
            assert edge.max() < 128, "cut by its picture's edge"


def test_an_icon_has_its_texts_colour():
    im = uiicons.picture("plus", 16, "#f5c518", after=6)
    assert im.size == (22, 16) and im.getpixel((8, 8))[:3] == (0xf5, 0xc5, 0x18)
    assert im.getpixel((8, 8))[3] > 128 and im.getpixel((21, 8))[3] == 0


def test_no_symbol_is_typed_where_an_icon_is_drawn():
    """A typed symbol comes from whatever font has it, or is a dotted box (#69): only sentences keep some, and those
    have a stand-in (uitheme.CORE_GLYPHS)."""
    typed = set("▶↶☀✦▾⚙⚠ⓘ◎✎⌫◐✂⏎⟳●■")
    for f in ("ui", "panel", "settings", "uiwidgets"):
        tree = ast.parse(Path(uitheme.__file__).with_name(f"{f}.py").read_text(encoding="utf-8"))
        docs = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Expr)}
        found = [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str)
                 and id(n) not in docs and typed & set(n.value)]
        assert not found


# ---- the boxes, the raccoon
def light(colour):
    """A colour's relative luminance (WCAG)."""
    c = [int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    c = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c]
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]


def test_a_button_that_cannot_be_used_is_fainter_and_still_read():
    assert light(uitheme.SIDE) < light(uitheme.BTN_OFF) < light(uitheme.BTN)
    assert (light(uitheme.OFF) + 0.05) / (light(uitheme.BTN_OFF) + 0.05) >= 4.5
    b = types.SimpleNamespace(own={"state": "disabled"}, _over=True, _under=uitheme.SIDE)
    for kind in ui.FlatButton.LOOKS:
        b.LOOKS, b.kind = ui.FlatButton.LOOKS, kind
        face, ink = ui.FlatButton.colours(b)
        assert ink == uitheme.OFF and face == (uitheme.SIDE if b.LOOKS[kind][0] is None else uitheme.BTN_OFF)


def test_a_box_has_round_corners_and_its_outline():
    im = uiicons.box(20, 12, 4, "#2c2c2c", "#f5c518", 1)
    assert im.size == (20, 12) and im.getpixel((0, 0))[3] < 64 and im.getpixel((19, 11))[3] < 64
    assert im.getpixel((10, 0)) == (0xf5, 0xc5, 0x18, 255) and im.getpixel((10, 6)) == (0x2c, 0x2c, 0x2c, 255)
    photo = uiicons.rounded(uiicons.Image.new("RGB", (48, 48), "#808080"), 4)
    assert photo.getpixel((0, 47))[3] < 64 and photo.getpixel((24, 24)) == (128, 128, 128, 255)


def test_two_tiles_fill_the_width():
    for width, k in ((344, 1.0), (308, 1.0), (516, 1.5), (301, 1.25)):
        across = 2 * (ui.tile_side(width, k) + 2 * round(4 * k)) + round(8 * k)
        assert width - 1 <= across <= width


def test_a_long_name_is_shortened_in_the_middle_a_sentence_at_its_end():
    font = types.SimpleNamespace(measure=len)
    assert uitheme.elide("IMG_3646-holiday-in-Pompeii.CR2", font, 15) == "IMG_364…eii.CR2"
    assert uitheme.elide("No active photo in LightCraft", font, 17, end=True) == "No active photo…"
    assert uitheme.elide("IMG_1.CR2", font, 15) == "IMG_1.CR2" and uitheme.elide("IMG_3646.CR2", font, 3) == ""


def test_the_raccoon_is_in_the_releases_and_only_where_there_is_no_photo(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(uitheme.__file__).parent.parent / "tools"))
    import build_dist
    assert any(rel.as_posix() == "assets/icon/raccoon-680.webp" for __, rel in build_dist.files("all"))
    import panel
    p, packed = rig.make_panel(monkeypatch), []
    names = ("tabs", "sel_box", "whole_box", "model_box", "prompt_box", "n_box", "gen_btn", "split_btn", "prog_box",
             "no_photo", "var_box", "photo_box", "list_box", "bottom")
    for n in names:
        setattr(p, n, types.SimpleNamespace(pack=lambda n=n, **k: packed.append(n), pack_forget=packed.clear))
    p.parts, p._shown, p.k, p.job, p.cur = [getattr(p, n) for n in names], None, 1.0, None, None
    p.mode, p.prompt_mode = "remove", None
    p.status.cget = lambda key: ""
    p.chosen_mask, p.model_key, p.session_for = lambda: None, lambda: "rorem", lambda pid: (pid, None)
    for photo, there in ((None, True), ((1, "IMG_1.CR3", [], None, True), False)):
        p.photo = photo
        panel.Panel.layout(p)
        assert ("no_photo" in packed) is there and packed[0] == "tabs" and packed[-1] == "bottom"
