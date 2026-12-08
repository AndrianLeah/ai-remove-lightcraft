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
