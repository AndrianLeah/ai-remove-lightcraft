"""The models' files: a download cut short is never taken for a model, and a network error is tried again."""
import errno
import sys
import types

import pytest

import fetch_models as F
import model_files as mf
import system


def lama(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "lama_fp32.onnx").write_bytes(b"weights")
    return folder


@pytest.fixture
def hub(monkeypatch):
    """huggingface_hub with a snapshot_download that does what `hub.does` says, one item a call."""
    h = types.SimpleNamespace(calls=0, does=[], waits=[])

    def snapshot_download(repo, allow_patterns=None, local_dir=None, token=None):
        h.calls += 1
        step = h.does.pop(0)
        lama(mf.Path(local_dir))  # the big file came first
        if isinstance(step, BaseException):
            raise step

    monkeypatch.setitem(sys.modules, "huggingface_hub", types.SimpleNamespace(snapshot_download=snapshot_download))
    monkeypatch.setattr(F.time, "sleep", h.waits.append)
    return h


def refused(status):
    e = OSError(f"{status} Client Error")
    e.response = types.SimpleNamespace(status_code=status)
    return e


def test_a_download_cut_short_is_not_a_model(tmp_path, hub):
    """The big files were there and a small one missing: said "already there" at every later run, it never loaded."""
    hub.does = [KeyboardInterrupt()]
    with pytest.raises(KeyboardInterrupt):
        F.fetch(tmp_path, "lama", None, None, {})
    assert not mf.has("lama", tmp_path, {}) and not mf.part_ok("lama", tmp_path / "lama")
    hub.does = [None]
    F.fetch(tmp_path, "lama", None, None, {})
    assert mf.has("lama", tmp_path, {}) and hub.calls == 2
    F.fetch(tmp_path, "lama", None, None, {})
    assert hub.calls == 2 and [p.name for p in (tmp_path / "lama").iterdir()] == ["lama_fp32.onnx"]


def test_a_network_error_is_tried_again(tmp_path, hub):
    hub.does = [ConnectionError("reset"), refused(503), None]
    F.fetch(tmp_path, "lama", None, None, {})
    assert hub.calls == 3 and len(hub.waits) == 2 and mf.has("lama", tmp_path, {})


def test_a_network_that_stays_down_is_said(tmp_path, hub):
    hub.does = [ConnectionError("reset")] * 9
    with pytest.raises(ConnectionError):
        F.fetch(tmp_path, "lama", None, None, {})
    assert 2 <= hub.calls <= 4 and not mf.has("lama", tmp_path, {})


@pytest.mark.parametrize("error", [refused(401), refused(403), refused(404), OSError(errno.ENOSPC, "No space left"),
                                   TypeError("a bug")])
def test_what_will_not_change_is_not_tried_again(tmp_path, hub, error):
    hub.does = [error]
    with pytest.raises(type(error)):
        F.fetch(tmp_path, "lama", None, None, {})
    assert hub.calls == 1 and hub.waits == []


def test_a_copy_cut_short_leaves_no_file(tmp_path, monkeypatch):
    """Another install's model on another drive: copied, and a full disk half way left a file that looked whole."""
    def no_link(*a):
        raise OSError("another drive")

    def half(src, dst):
        with open(dst, "wb") as f:
            f.write(b"wei")
        raise OSError(errno.ENOSPC, "No space left")

    src = lama(tmp_path / "a") / "lama_fp32.onnx"
    monkeypatch.setattr(system.os, "link", no_link)
    monkeypatch.setattr(system.os, "symlink", no_link)
    monkeypatch.setattr(system.shutil, "copyfile", half)
    with pytest.raises(OSError):
        system.link_or_copy(src, tmp_path / "b" / "lama_fp32.onnx")
    assert list((tmp_path / "b").iterdir()) == []


def test_a_retired_name_has_one_list():
    import airemove
    import airemove_mcp
    assert airemove.RETIRED is airemove_mcp.RETIRED is mf.RETIRED and set(mf.RETIRED.values()) <= set(mf.MODELS)
