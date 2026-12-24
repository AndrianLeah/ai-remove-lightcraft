"""Ordinary pictures: what cannot be opened is said in words, what the result will not have is said too, and a result
finds its own original."""
import importlib.util
import struct
import threading
import types
import zlib

import numpy as np
import pytest
import tifffile
from PIL import Image

import airemove as A
import exifcopy
import imagefile
import rawdng

PIX = np.random.default_rng(3).integers(0, 255, (24, 32, 3), dtype=np.uint8)


def jpeg(path, **k):
    Image.fromarray(PIX).save(path, "JPEG", quality=95, **k)
    return path


def png(path, w, h, bits, kind, data=b""):
    """A PNG by hand: Pillow writes neither a huge header nor 16-bit grey with transparency."""
    def chunk(tag, body):
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, bits, kind, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(data)) + chunk(b"IEND", b""))
    return path


# ------------------------------------------------------------------------------------------------ opened, or said why
@pytest.mark.parametrize("exif", [b"Exif\0\0not a tiff at all", b"Exif\0\0II*\0\xff\xff\xff\x7f",
                                  b"Exif\0\0II*\0\x08\0\0\0\x05\0\x12\x01"])
@pytest.mark.filterwarnings("ignore:Corrupt EXIF data")
def test_a_picture_with_damaged_exif_opens(tmp_path, exif):
    im = imagefile.ImageFile(jpeg(tmp_path / "a.jpg", exif=exif))
    assert im.cfa.shape == (24, 32, 3) and im.orientation == 1
    out = tmp_path / "out.jpg"
    im.write_cfa(str(out), im.cfa, [])
    assert Image.open(out).size == (32, 24)
    assert im.meta["exif"] or any("EXIF" in what for what in im.left_out)


def test_a_picture_with_good_exif_leaves_nothing_out(tmp_path):
    ex = Image.Exif()
    ex[274] = 6
    im = imagefile.ImageFile(jpeg(tmp_path / "a.jpg", exif=ex.tobytes()))
    assert im.orientation == 6 and im.left_out == []


def test_a_picture_too_big_is_said(tmp_path):
    with pytest.raises(imagefile.Unsupported) as e:
        imagefile.ImageFile(png(tmp_path / "a.png", 30000, 20000, 8, 2))
    assert "600" in str(e.value)


def test_a_panorama_is_not_taken_for_an_attack(tmp_path):
    """195 megapixels, more than Pillow opens by itself (its header only: reading its pixels is what fails here)."""
    with pytest.raises(OSError):
        imagefile.ImageFile(png(tmp_path / "a.png", 15000, 13000, 8, 2))


@pytest.mark.parametrize("kind, channels", [(2, 3), (4, 2), (6, 4)])
def test_a_16_bit_png_is_never_cut_to_8(tmp_path, kind, channels):
    row = b"\0" + b"\x12\x34" * (4 * channels)
    with pytest.raises(imagefile.Unsupported) as e:
        imagefile.ImageFile(png(tmp_path / "a.png", 4, 2, 16, kind, row * 2))
    assert "TIFF" in str(e.value)


def test_a_16_bit_grey_png_stays_16_bit(tmp_path):
    im = imagefile.ImageFile(png(tmp_path / "a.png", 4, 2, 16, 0, (b"\0" + b"\x12\x34" * 4) * 2))
    assert im.cfa.dtype == np.uint16 and im.cfa[0, 0, 0] == 0x1234


def test_a_compressed_tiff(tmp_path, monkeypatch):
    p = tmp_path / "a.tif"
    Image.fromarray(PIX).save(p, compression="tiff_lzw")
    if importlib.util.find_spec("imagecodecs"):  # an extra of the installer's, not on every test machine
        assert (imagefile.ImageFile(p).cfa == PIX).all()

    def without(self, *a, **k):
        raise ValueError("<COMPRESSION.LZW: 5> requires the 'imagecodecs' package")

    monkeypatch.setattr(imagefile.tifffile.TiffPage, "asarray", without)
    with pytest.raises(imagefile.Unsupported) as e:
        imagefile.ImageFile(p)
    assert "LZW" in str(e.value) and "installer" in str(e.value)


# ------------------------------------------------------------------------------------------------ what is left out
def test_the_other_pages_of_a_tiff_are_said(tmp_path):
    p = tmp_path / "a.tif"
    pages = [Image.fromarray(PIX) for __ in range(3)]
    pages[0].save(p, save_all=True, append_images=pages[1:])
    assert any("2" in what for what in imagefile.ImageFile(p).left_out)
    pages[0].save(p)
    assert imagefile.ImageFile(p).left_out == []


def test_what_is_left_out_is_told_with_the_save():
    s = types.SimpleNamespace(raw=types.SimpleNamespace(left_out=["its EXIF data"]))
    assert "its EXIF data" in A.Session.left_out_note(s)
    assert A.Session.left_out_note(types.SimpleNamespace(raw=object())) == ""


def test_the_second_picture_in_a_jpeg_is_said(tmp_path):
    """An iPhone's or a Pixel's HDR photo: the gain map is a second picture in the file."""
    p = tmp_path / "a.jpg"
    Image.fromarray(PIX).save(p, "MPO", save_all=True, append_images=[Image.fromarray(PIX[::2, ::2])])
    im = imagefile.ImageFile(p)
    assert im.cfa.shape == (24, 32, 3) and len(im.left_out) == 1 and "HDR" in im.left_out[0]


# ------------------------------------------------------------------------------------------------ RAWs
def test_a_raw_that_is_refused_is_closed(tmp_path, monkeypatch):
    p, closed = tmp_path / "a.dng", []
    Image.fromarray(PIX).save(p, "TIFF")
    close = rawdng.tifffile.TiffFile.close
    monkeypatch.setattr(rawdng.tifffile.TiffFile, "close", lambda tf: (closed.append(True), close(tf)))
    with pytest.raises(ValueError):
        rawdng.RawDNG(str(p))
    assert closed


@pytest.mark.parametrize("mark", [b"IIRO", b"IIRS", b"IIU\0"])
def test_exif_of_an_olympus_or_panasonic_raw(mark):
    ex = Image.Exif()
    ex.endian = "<"
    ex[271] = "OLYMPUS"
    ex.get_ifd(0x8769)[33437] = 2.8
    data = ex.tobytes().removeprefix(b"Exif\0\0")
    assert data[:4] == b"II*\0"
    found = exifcopy.read_exif(mark + data[4:])
    assert found and 33437 in found["exif"]


@pytest.mark.parametrize("kind, black", [("H", (512, 513, 514, 515)), ("2I", (512, 1, 513, 1, 514, 1, 515, 1))])
def test_the_black_level_is_read_as_the_file_types_it(tmp_path, kind, black):
    """Four whole numbers are four levels, not two fractions."""
    p, unit = tmp_path / "a.dng", 1 if kind == "H" else 2
    one = np.eye(3, dtype=int).ravel()
    tifffile.imwrite(p, np.full((8, 8), 900, np.uint16), photometric=32803, metadata=None, extratags=[
        (33421, "H", 2, (2, 2), True), (33422, "B", 4, bytes([0, 1, 1, 2]), True), (50713, "H", 2, (2, 2), True),
        (50714, kind, len(black) // unit, black, True), (50717, "I", 1, 4000, True),
        (50721, "2i", 9, [int(v) for x in one for v in (x, 1)], True), (50728, "2I", 3, (1, 1, 1, 1, 1, 1), True)])
    raw = rawdng.RawDNG(str(p))
    raw.close()
    assert raw.black.tolist() == [[512, 513], [514, 515]] and raw.cm.tolist() == np.eye(3).tolist()


# ------------------------------------------------------------------------------------------------ a result's original
def names(folder, *files):
    for f in files:
        (folder / f).write_bytes(b"x")


@pytest.mark.parametrize("result, original", [("IMG_9-AIRemove.png", "IMG_9.png"), ("IMG_9-AIRemove.jpg", "IMG_9.jpg"),
                                              ("IMG_9-AIRemove-2.heic", "IMG_9.heic"),
                                              ("IMG_9-AIRemove.dng", "IMG_9.cr3")])
def test_a_result_opens_its_own_original(tmp_path, result, original):
    names(tmp_path, "IMG_9.heic", "IMG_9.jpg", "IMG_9.png", "IMG_9.cr3", result)
    assert A.standalone_info(tmp_path / result)["file_name"] == original


def test_a_result_whose_original_was_renamed_to_another_extension(tmp_path):
    names(tmp_path, "IMG_9.jpeg", "IMG_9-AIRemove.jpg")
    assert A.standalone_info(tmp_path / "IMG_9-AIRemove.jpg")["file_name"] == "IMG_9.jpeg"


def test_the_app_opens_a_results_own_original():
    """A RAW and its JPEG in one stack with the JPEG's result."""
    paths = {1: ("C:/p/IMG_9.CR3", "raw"), 2: ("C:/p/IMG_9.jpg", "image"), 3: ("C:/p/IMG_9-AIRemove.jpg", "image")}

    def one(command, params=None):
        path, kind = paths[params["id"]]
        return {"source": {"path": path}, "kind": kind, "file_name": path[5:], "stack": {"photos": [1, 2, 3]},
                "develop": {"masks": []}}

    lc = types.SimpleNamespace(one=one, name="LightCraft")
    found = A.find_photo(lc, types.SimpleNamespace(id=3, raw=None))
    assert found[0] == 2


def test_brackets_in_a_name_are_not_a_pattern(tmp_path, monkeypatch):
    monkeypatch.setattr(A, "ROOT", tmp_path)
    d = tmp_path / "work" / "IMG [1]-20260101-101010"
    d.mkdir(parents=True)
    names(d, "r1_src.png", "r1_mask.png", "r1_LaMa.png")
    s = types.SimpleNamespace(src_path=tmp_path / "IMG [1].dng")
    assert len(A.Session._work_areas(s)) == 1


# ------------------------------------------------------------------------------------------------ files written
def test_two_threads_remembering_lose_nothing(tmp_path, monkeypatch):
    errors = []
    write = A.system.write_json

    def slowly(path, data, **k):
        import time
        time.sleep(0.002)
        write(path, data, **k)

    monkeypatch.setattr(A.system, "write_json", slowly)

    def run(i):
        try:
            for k in range(5):
                A.remember(f"{i}-{k}", k)
        except Exception as e:
            errors.append(e)

    ts = [threading.Thread(target=run, args=(i,)) for i in range(4)]
    [t.start() for t in ts], [t.join() for t in ts]
    assert not errors and all(A.setting(f"{i}-{k}") == k for i in range(4) for k in range(5))


def test_an_unexpected_error_is_an_answer_too(monkeypatch, capsys, tmp_path):
    """--auto and the MCP server read one JSON line, whatever went wrong."""
    codes = []
    monkeypatch.setattr(A, "ROOT", tmp_path)
    monkeypatch.setattr(A.system, "hard_exit", codes.append)
    monkeypatch.setattr(A, "_quiet_streams", lambda: None)
    monkeypatch.setattr(A.sys, "argv", ["airemove", "--auto", "lama"])

    def fails():
        raise ZeroDivisionError("by zero")

    monkeypatch.setattr(A, "main", fails)
    A.run()
    line = capsys.readouterr().out.strip().splitlines()[-1]
    answer = A.json.loads(line)
    assert codes == [1] and answer["ok"] is False and "ZeroDivisionError: by zero" in answer["error"]


