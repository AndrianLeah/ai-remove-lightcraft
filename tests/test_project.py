"""The .airemove project: saved and reopened as it was; one that does not fit its photo is set aside, never
overwritten; a failed save leaves no temp file."""
import json
import types
import zipfile

import numpy as np
import pytest
from PIL import Image

import airemove as A
import project


@pytest.fixture
def photo(tmp_path):
    p = tmp_path / "IMG_1.jpg"
    p.write_bytes(b"the photo")
    return p


def session(photo, removals=()):
    return types.SimpleNamespace(src_path=photo, base=Image.new("RGB", (40, 30)), t=(1, True), dng_path=None,
                                 dng_id=None, next_id=3, removals=list(removals))


def removal(rng):
    sel = np.zeros((30, 40), bool)
    sel[10:20, 12:25] = True
    r = A.Removal(2, sel)
    r.box, r.gain = (4, 28, 6, 36), 1.25
    r.reg_mask = np.zeros((24, 30), bool)
    r.reg_mask[5:18, 7:22] = True
    variant = Image.fromarray(rng.integers(0, 256, (24, 30, 3), dtype=np.uint8))
    r.candidates = [("LaMa 1", variant), ("OSOR 1", variant.transpose(Image.Transpose.FLIP_LEFT_RIGHT))]
    r.holes = {"OSOR 1": r.reg_mask | np.roll(r.reg_mask, 3, axis=1)}
    r.chosen, r.user_picked, r.counts, r.hints = 1, True, {"lama": 1, "osor": 1}, ["bag"]
    r.mask_name = "Remove: bag"
    return r


def test_round_trip(photo):
    r = removal(np.random.default_rng(1))
    project.save(session(photo, [r]))
    meta, items = project.load(photo, lambda *a: None)
    assert meta["raw"] == {"name": "IMG_1.jpg", "size": photo.stat().st_size}
    assert meta["next_id"] == 3 and meta["orientation"] == [1, True]
    (e, sel, area, variants, light), = items
    assert e["id"] == 2 and e["box"] == [4, 28, 6, 36] and e["chosen"] == 1 and e["user_picked"]
    assert e["hints"] == ["bag"] and e["mask_name"] == "Remove: bag" and e["counts"] == {"lama": 1, "osor": 1}
    assert light is None
    assert np.array_equal(sel, r.mask_e) and np.array_equal(area, r.reg_mask)
    assert [v[0] for v in variants] == ["LaMa 1", "OSOR 1"]
    for (label, im), (__, back, data, hole) in zip(r.candidates, variants):
        assert np.array_equal(np.asarray(back), np.asarray(im)) and data
        assert (hole is None) == (label not in r.holes)
    assert np.array_equal(variants[1][3], r.holes["OSOR 1"])


def test_deleted_removal_not_saved(photo):
    r = removal(np.random.default_rng(2))
    r.deleted = True
    project.save(session(photo, [r]))
    assert project.load(photo, lambda *a: None)[1] == []


def zipped(path, meta):
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("project.json", json.dumps(meta))


def test_other_photos_project_is_set_aside(photo):
    p = project.path_for(photo)
    zipped(p, {"raw": {"name": "IMG_1.jpg", "size": 999}, "removals": []})
    assert project.load(photo, lambda *a: None) is None
    assert not p.exists() and (photo.parent / "IMG_1.jpg.airemove.bak").exists()


@pytest.mark.parametrize("content", [b"not a zip", b""])
def test_broken_project_is_set_aside(photo, content):
    p = project.path_for(photo)
    (photo.parent / "IMG_1.jpg.airemove.bak").write_bytes(b"an earlier one")
    p.write_bytes(content)
    assert project.load(photo, lambda *a: None) is None
    assert (photo.parent / "IMG_1.jpg.airemove.bak").read_bytes() == b"an earlier one"
    assert (photo.parent / "IMG_1.jpg.airemove.bak-2").read_bytes() == content


@pytest.mark.parametrize("meta", [["a list"], {"raw": "a string"}, {"raw": {"name": "IMG_1.jpg"}}])
def test_malformed_project_does_not_stop_the_photo(photo, meta):
    zipped(project.path_for(photo), meta)
    assert project.load(photo, lambda *a: None) is None
    assert (photo.parent / "IMG_1.jpg.airemove.bak").exists()


def test_no_project(photo):
    assert project.load(photo, lambda *a: None) is None
    assert list(photo.parent.iterdir()) == [photo]


def test_failed_save_leaves_no_temp_file(photo, monkeypatch):
    project.save(session(photo))
    before = project.path_for(photo).read_bytes()

    def locked(a, b):
        raise PermissionError("in use")

    monkeypatch.setattr(project.os, "replace", locked)
    with pytest.raises(PermissionError):
        project.save(session(photo, [removal(np.random.default_rng(3))]))
    assert sorted(p.name for p in photo.parent.iterdir()) == ["IMG_1.jpg", "IMG_1.jpg.airemove"]
    assert project.path_for(photo).read_bytes() == before


# ------------------------------------------------------------------------------------------------ never lost
def locked_reads(monkeypatch, times):
    """The project held by another program for its next `times` reads."""
    left, real = [times], zipfile.ZipFile

    def open_zip(file, *a, **k):
        if left[0] and not a and str(file).endswith(".airemove"):
            left[0] -= 1
            raise PermissionError(13, "in use")
        return real(file, *a, **k)

    monkeypatch.setattr(project.zipfile, "ZipFile", open_zip)
    monkeypatch.setattr(project.time, "sleep", lambda s: None)


def test_a_project_whose_areas_are_not_this_photos_is_set_aside(photo):
    """The same photo read by another app may come with other borders: its areas would land elsewhere, or fall."""
    r = removal(np.random.default_rng(1))
    s = session(photo, [r])
    project.save(s)
    y0, y1, x0, x1 = r.box
    assert len(project.load(photo, frame=(y1, x1))[1]) == 1
    assert project.load(photo, frame=(y1 - 1, x1)) is None
    assert project.path_for(photo).with_name(photo.name + ".airemove.bak").exists()


def test_a_project_in_use_for_a_moment_is_read(photo, monkeypatch):
    project.save(session(photo, [removal(np.random.default_rng(4))]))
    locked_reads(monkeypatch, 2)
    assert len(project.load(photo, lambda *a: None)[1]) == 1


def test_a_project_that_stays_in_use_is_never_taken_for_none(photo, monkeypatch):
    """None would start a new project, and its first save would write over this one."""
    project.save(session(photo, [removal(np.random.default_rng(4))]))
    before = project.path_for(photo).read_bytes()
    locked_reads(monkeypatch, 10 ** 6)
    with pytest.raises(A.Fail) as e:
        project.load(photo, lambda *a: None)
    monkeypatch.undo()
    assert "IMG_1.jpg.airemove" in str(e.value) and project.path_for(photo).read_bytes() == before


def test_a_project_that_cannot_be_set_aside_is_never_taken_for_none(photo, monkeypatch):
    p = project.path_for(photo)
    p.write_bytes(b"not a zip")

    def locked(a, b):
        raise PermissionError("in use")

    monkeypatch.setattr(project.os, "replace", locked)
    with pytest.raises(A.Fail):
        project.load(photo, lambda *a: None)


def ids(path):
    with zipfile.ZipFile(path) as z:
        return [e["id"] for e in json.loads(z.read("project.json"))["removals"]]


def test_what_another_window_saved_is_kept_aside(photo):
    rng = np.random.default_rng(5)
    first, second = removal(rng), removal(rng)
    first.id, second.id = 1, 2
    one, two = session(photo), session(photo)  # the same photo open twice, with no project yet
    one.removals.append(first)
    assert project.save(one) is None
    two.removals.append(second)
    kept = project.save(two)
    assert ids(project.path_for(photo)) == [2] and ids(kept) == [1]
    assert project.save(two) is None  # its own from now on
    assert len(list(photo.parent.glob("*.bak*"))) == 1


def test_a_reopened_project_is_its_own(photo):
    project.save(session(photo, [removal(np.random.default_rng(6))]))
    meta, __ = project.load(photo, lambda *a: None)
    again = session(photo, [removal(np.random.default_rng(7))])
    again.project_rev = meta["rev"]
    assert project.save(again) is None


def test_a_project_of_an_earlier_version_is_its_own(photo):
    """Saved before projects had a number of their own: reopened and saved again, nothing is set aside."""
    zipped(project.path_for(photo), {"raw": {"name": photo.name, "size": photo.stat().st_size}, "removals": []})
    s = session(photo, [removal(np.random.default_rng(8))])
    s.project_rev = project.load(photo, lambda *a: None)[0].get("rev")
    assert project.save(s) is None
