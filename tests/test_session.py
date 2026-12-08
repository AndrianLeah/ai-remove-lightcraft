"""The Session's bookkeeping around its result: which file a project's result can be, the result kept when the app
step fails, a failed project save told once."""
import threading
import types
from pathlib import Path

import pytest

import airemove as A


@pytest.fixture
def shoot(tmp_path):
    d = tmp_path / "copied shoot"
    d.mkdir()
    for name in ("IMG_1.jpg", "IMG_1-AIRemove.jpg", "IMG_1-AIRemove-2.jpg", "other.jpg", "IMG_2.CR3",
                 "IMG_2-AIRemove.dng"):
        (d / name).write_bytes(b"x")
    return d


def named(photo, path, raw=None):
    s = types.SimpleNamespace(src_path=photo, raw=raw if raw is not None else object())
    return A.Session.result_named(s, path)


@pytest.mark.parametrize("saved, found", [
    (r"D:\old shoot\IMG_1-AIRemove.jpg", "IMG_1-AIRemove.jpg"),  # a copied folder: its own result
    ("/Volumes/card/IMG_1-AIRemove-2.jpg", "IMG_1-AIRemove-2.jpg"),
    ("IMG_1-AIRemove.jpg", "IMG_1-AIRemove.jpg"),
])
def test_result_found_next_to_the_photo(shoot, saved, found):
    assert named(shoot / "IMG_1.jpg", saved) == shoot / found


@pytest.mark.parametrize("saved", [
    "IMG_1.jpg",  # the original
    "other.jpg", "C:/Windows/win.ini", "/etc/passwd", "../IMG_1-AIRemove.jpg/..",
    "IMG_1-AIRemove-3.jpg",  # no such file
    "IMG_1-AIRemove-x.jpg", "IMG_1-AIRemove.dng", "IMG_1-AIRemove.jpg.exe",
    "", None, 42, ["IMG_1-AIRemove.jpg"],
])
def test_no_other_file_can_be_the_result(shoot, saved):
    assert named(shoot / "IMG_1.jpg", saved) is None


def test_a_raws_result_is_a_dng(shoot):
    raw = A.RawDNG.__new__(A.RawDNG)
    assert named(shoot / "IMG_2.CR3", r"E:\IMG_2-AIRemove.dng", raw) == shoot / "IMG_2-AIRemove.dng"
    assert named(shoot / "IMG_2.CR3", r"E:\IMG_2-AIRemove.CR3", raw) is None


class WrittenRaw:
    def write_cfa(self, path, cfa, boxes):
        Path(path).write_bytes(b"the result")


def saving(photo):
    r = types.SimpleNamespace(deleted=False, chosen=0, box=(0, 1, 0, 1), id=1, chosen_label=lambda: "LaMa 1",
                              mask_name=None)
    s = types.SimpleNamespace(removals=[r], ensure_area=lambda r: None, working_cfa=lambda: None, dng_path=None,
                              dng_id=None, raw=WrittenRaw(), src_path=photo, standalone=False, saved=[])
    s.save_project = lambda: s.saved.append(s.dng_path)
    return s


def test_result_kept_when_the_app_step_fails(tmp_path):
    photo = tmp_path / "IMG_1.jpg"
    photo.write_bytes(b"x")
    s = saving(photo)

    def app_closed(out, update, drop=()):
        raise A.Fail("the app was closed")

    s._to_lightcraft = app_closed
    with pytest.raises(A.Fail):
        A.Session.write_all(s)
    result = tmp_path / "IMG_1-AIRemove.jpg"
    assert s.dng_path == result and s.saved == [result] and result.read_bytes() == b"the result"
    s._to_lightcraft = lambda out, update, drop=(): 42
    assert A.Session.write_all(s) == (result, 42, True)
    assert sorted(p.name for p in tmp_path.iterdir() if "AIRemove" in p.name) == ["IMG_1-AIRemove.jpg"]


def test_failed_project_save_told_once(tmp_path, monkeypatch):
    told = []
    s = types.SimpleNamespace(_proj_lock=threading.Lock(), project_error=None, on_project_error=told.append,
                              src_path=tmp_path / "IMG_1.jpg")

    def full(session):
        raise OSError("disk full")

    monkeypatch.setattr(A.project, "save", full)
    A.Session.save_project(s)
    A.Session.save_project(s)
    assert len(told) == 1 and "IMG_1.jpg.airemove" in told[0] and "disk full" in told[0]
    monkeypatch.setattr(A.project, "save", lambda session: None)
    A.Session.save_project(s)
    assert s.project_error is None
    monkeypatch.setattr(A.project, "save", full)
    A.Session.save_project(s)
    assert len(told) == 2  # again after a save that worked
