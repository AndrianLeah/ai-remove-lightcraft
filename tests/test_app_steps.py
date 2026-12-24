"""What is asked of the app after a save: the result found again however its path is written, its steps' answers
looked at; and the app's Layout Image, which is never left with AI Remove's picture in it."""
import copy
import os
import subprocess
import sys
import types
from pathlib import Path

import pytest
from PIL import Image

pytest.importorskip("tkinter")
import airemove as A  # noqa: E402
import rig  # noqa: E402


class App:
    """The app's library: photo id -> its path as the app writes it. `ran`: the commands; `fails`: those refused."""
    name = "LightCraft"

    def __init__(self, paths, fails=()):
        self.paths, self.ran, self.fails = paths, [], fails

    def run(self, cmds):
        self.ran += [c["command"] for c in cmds]
        return [{"ok": False, "error": "refused"} if c["command"] in self.fails else {"ok": True, "result": {}}
                for c in cmds]

    def one(self, command, params=None):
        self.ran.append(command)
        if command == "library.import":
            return {"imported": [{"id": 77}]}
        return {"source": {"path": self.paths.get((params or {}).get("id"), "")}, "develop": {"masks": []}}


@pytest.fixture
def linked(tmp_path):
    """(the photo's folder, the same folder through a link): a junction on Windows, as a mapped drive is."""
    real, link = tmp_path / "real", tmp_path / "link"
    real.mkdir()
    (real / "IMG_1-AIRemove.dng").write_bytes(b"x")
    if sys.platform == "win32":
        subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(real)], check=True, capture_output=True)
    else:
        link.symlink_to(real)
    yield real, link
    os.rmdir(link) if sys.platform == "win32" else link.unlink()


def session(lc, **more):
    return types.SimpleNamespace(lc=lc, dng_id=5, pid=1, info={"stack": {"photos": [5]}}, **more)


@pytest.mark.parametrize("app_says, saved_as", [(1, 1), (0, 1), (1, 0), (0, 0)])
def test_the_result_is_reloaded_however_its_folder_is_named(linked, app_says, saved_as):
    lc = App({5: str(linked[app_says] / "IMG_1-AIRemove.dng")})
    out = linked[saved_as] / "IMG_1-AIRemove.dng"
    assert A.Session._to_lightcraft(session(lc), out, True) == 5
    assert "photo.reload" in lc.ran and "library.import" not in lc.ran
    assert A.Session._photo_id(session(lc), out) == 5


def test_another_file_is_not_taken_for_the_result(linked):
    (linked[0] / "other.dng").write_bytes(b"x")
    lc = App({5: str(linked[0] / "other.dng")})
    assert A.Session._to_lightcraft(session(lc), linked[1] / "IMG_1-AIRemove.dng", True) == 77


def test_a_result_the_app_did_not_reload_is_said(linked):
    lc = App({5: str(linked[0] / "IMG_1-AIRemove.dng")}, fails=("photo.reload",))
    with pytest.raises(A.Fail) as e:
        A.Session._to_lightcraft(session(lc), linked[0] / "IMG_1-AIRemove.dng", True)
    assert "refused" in str(e.value)


@pytest.mark.parametrize("step", ["develop.copy", "develop.paste"])
def test_a_result_without_the_photos_development_is_said(tmp_path, step):
    with pytest.raises(A.Fail) as e:
        A.import_stacked(App({}, fails=(step,)), 1, {}, tmp_path / "IMG_1-AIRemove.dng")
    assert "refused" in str(e.value)


def test_an_album_that_refuses_the_result_stops_nothing(tmp_path):
    lc = App({}, fails=("album.addPhotos",))
    assert A.import_stacked(lc, 1, {"albums": [3]}, tmp_path / "IMG_1-AIRemove.dng") == 77


# ------------------------------------------------------------------------------------------------ LightCraft 0.24
class Newer:
    """The app as LightCraft 0.24 answers: copied Object and Describe masks are made again by SAM 3 when they are pasted
    (later, on the app's own time; one without a click cannot be), and an export never replaces a file unless it is told
    to (Chromaforge does the latter too). photos: id -> its development; an export is a grey picture, lighter each time."""
    name = "LightCraft"

    def __init__(self, photos):
        self.photos, self.selected, self.clip, self.exports = photos, None, {}, 0

    def run(self, cmds):
        out = []
        for c in cmds:
            try:
                out.append({"ok": True, "result": self.answer(c["command"], c.get("params") or {})})
            except ValueError as e:
                out.append({"ok": False, "error": str(e)})
        return out

    def one(self, command, params=None):
        r = self.run([{"command": command, "params": params}])[0]
        if not r["ok"]:
            raise A.Fail(r["error"])
        return r["result"]

    def answer(self, command, p):
        if command == "library.import":
            return {"restored": [{"id": 77}]}
        if command == "photo.inspect":
            return {"develop": copy.deepcopy(self.photos[p["id"]])}
        if command == "library.select":
            self.selected = p["active"]
        elif command == "develop.copy":
            self.clip = {k: copy.deepcopy(v) for k, v in self.photos[self.selected].items() if k in p["groups"]}
        elif command == "develop.paste":
            shapes = [c["shape"] for m in self.clip.get("masks", []) for c in m["components"]]
            if any(s["kind"] == "object" and not s["hint"] for s in shapes):
                raise ValueError("an Object mask needs an include point")
            if any(s["kind"] in ("object", "prompt") for s in shapes):
                return {"pending": True, "changed": 0}
            self.photos[self.selected].update(copy.deepcopy(self.clip))
        elif command == "develop.merge":
            self.photos[self.selected].update(copy.deepcopy(p["settings"]))
        elif command == "mask.delete":
            d = self.photos[self.selected]
            d["masks"] = [m for m in d["masks"] if m["id"] != p["id"]]
        elif command == "app.export":
            path, n = Path(p["path"]), 1
            while path.exists() and p.get("conflict") != "overwrite":
                n += 1
                path = Path(p["path"]).with_name(f"{Path(p['path']).stem}-{n}{Path(p['path']).suffix}")
            self.exports += 1
            Image.new("L", (8, 8), 10 * self.exports).save(path, "PNG")
        return {}


def app_mask(i, name, kind="object", **shape):
    return {"id": i, "name": name, "adjust": {"exposure": i},
            "components": [{"op": "add", "shape": {"kind": kind, **shape}}]}


SEG = {"side": 288, "data": "c2Vn"}


@pytest.mark.parametrize("theirs", [
    app_mask(1, "Sky", "prompt", text="sky", seg=SEG), app_mask(1, "Car", hint=[[0.5, 0.5]], seg=SEG),
    app_mask(1, "People 1", hint=[], seg=SEG), app_mask(1, "Shade", "linear")],
    ids=["described", "clicked", "split into masks", "gradient"])
def test_the_result_has_the_photos_masks_but_the_selections(tmp_path, theirs):
    photo = {"light": {"exposure": 0.7}, "masks": [theirs, app_mask(2, "Remove 1", hint=[[0.1, 0.1]], seg=SEG),
                                                    app_mask(3, "Bin", hint=[], seg=SEG)]}
    was = copy.deepcopy(photo)
    lc = Newer({1: photo, 77: {"light": {}, "masks": [app_mask(9, "from an earlier result", "linear")]}})
    assert A.import_stacked(lc, 1, {}, tmp_path / "IMG_1-AIRemove.dng", drop=["Bin"]) == 77
    assert lc.photos[77] == {"light": {"exposure": 0.7}, "masks": [theirs]}
    assert lc.photos[1] == was


def test_a_result_without_the_photos_masks_is_said(tmp_path):
    with pytest.raises(A.Fail) as e:
        A.import_stacked(App({}, fails=("develop.merge",)), 1, {}, tmp_path / "IMG_1-AIRemove.dng")
    assert "refused" in str(e.value)


def test_a_photo_read_again_is_read_from_its_new_exports(tmp_path):
    dev = {"crop": {}, "optics": {}, "geometry": {}, "masks": [app_mask(1, "Shade", "linear")]}
    lc, info = Newer({1: dev}), {"develop": dev, "kind": "raw"}
    masked, lens = tmp_path / "mask1.png", tmp_path / "lens.png"

    def read():
        A.extract(lc, 1, info, (), tmp_path, str(lens))  # lens.png, base.png, source.dng
        A.render_neutral(lc, 1, info, str(tmp_path / "base.png"), dev["masks"], str(masked))  # base.png, mask1.png
        return [Image.open(tmp_path / f).getpixel((0, 0)) for f in ("lens.png", "source.dng", "base.png", "mask1.png")]

    assert read() == [10, 30, 40, 50] and read() == [60, 80, 90, 100]
    assert len(list(tmp_path.iterdir())) == 4


# ------------------------------------------------------------------------------------------------ the Layout Image
class Overlay:
    """The app's interface settings, kept by the app after the panel is gone."""

    def __init__(self, image):
        self.image = image

    def call(self, method, params=None):
        if method == "ui.set":
            self.image = params["layoutImage"]
        return {"ui": {"layoutImage": self.image}}


THEIRS = {"path": "C:/grids/thirds.png", "show": True, "opacity": 0.5, "matte": 0}
LEFT = {"path": "C:/AIRemove/work/IMG_1-20261201-101010/on-photo-3.png", "show": True, "opacity": 1, "matte": 0}


@pytest.fixture
def pan(monkeypatch):
    return rig.make_panel(monkeypatch)


def test_the_users_layout_image_comes_back(pan):
    pan.lc = Overlay(THEIRS)
    pan.put_layout("on-photo-1.png")
    pan.take_layout()
    assert pan.lc.image == THEIRS


def test_a_picture_left_by_an_earlier_panel_is_not_the_users(pan):
    pan.lc = Overlay(LEFT)
    pan.put_layout("on-photo-1.png")
    pan.take_layout()
    assert pan.lc.image["path"] == "" and not pan.lc.image["show"]


def test_a_picture_left_by_an_earlier_panel_is_taken_away_at_once(pan):
    pan.lc = Overlay(LEFT)
    pan.clear_leftover()
    assert pan.lc.image["path"] == "" and not pan.lc.image["show"]
    pan.lc = Overlay(THEIRS)
    pan.clear_leftover()
    assert pan.lc.image == THEIRS


def test_a_split_that_cannot_be_taken_back_is_in_the_log(monkeypatch):
    """The app refuses a part's mask, then to cancel what was begun: the photo keeps half of it, and the log says so."""
    said = []
    monkeypatch.setattr(A, "log", lambda *a: said.append(" ".join(map(str, a))))
    monkeypatch.setattr(A, "seg_of", lambda part: {})
    no = {"mask.add": "no room", "develop.cancelInteraction": "nothing to cancel"}
    lc = types.SimpleNamespace(name="LightCraft", run=lambda steps: [
        {"ok": s["command"] not in no, "error": no.get(s["command"]), "result": {}} for s in steps])
    with pytest.raises(A.Fail, match="no room"):
        A.split_into_masks(lc, 1, {"id": 7, "name": "Remove"}, [None, None])
    assert any("develop.cancelInteraction" in line and "nothing to cancel" in line for line in said)
