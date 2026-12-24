"""What a photo's file name says: a RAW or an ordinary picture, a result of AI Remove and the original it was made from.
Standard library only: the MCP server uses it too."""
import re
from pathlib import Path

# raw files a photo opened on its own can be (what LightCraft reads; Bayer and X-Trans RAF work, linear DNGs fail later, clearly)
RAW_EXTS = (".dng", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".raf", ".orf", ".rw2", ".rwl",
            ".pef", ".srw", ".3fr", ".fff", ".iiq", ".erf", ".mef", ".mos", ".kdc", ".dcr", ".x3f", ".raw")
FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".jpe": "JPEG", ".png": "PNG", ".tif": "TIFF", ".tiff": "TIFF",
           ".webp": "WebP", ".heic": "HEIC", ".heif": "HEIC", ".avif": "AVIF"}
EXTS = tuple(FORMATS)
PHOTO_EXTS = RAW_EXTS + EXTS


def format_of(path):
    """'JPEG', 'PNG', 'TIFF', 'WebP', 'HEIC', 'AVIF', or None (a RAW, or something else)."""
    return FORMATS.get(Path(path).suffix.lower())


def original_stem(path):
    """The original's name without its extension when path is named as a result (<stem>-AIRemove[-N]), else None."""
    m = re.match(r"(.+)-AIRemove(?:-\d+)?$", Path(path).stem)
    return m and m.group(1)


def original_of(result, paths):
    """Of paths, the original of a result, or None: the photo of that stem — of several, the one whose own result it
    is: a picture's has its extension, a RAW's is a .dng (IMG_9.heic, .jpg and .png side by side, a RAW with its
    JPEG)."""
    stem, result = original_stem(result), Path(result)
    if not stem:
        return None
    exts = EXTS if format_of(result) else RAW_EXTS
    found = [p for p in paths if Path(p).stem == stem and Path(p).suffix.lower() in exts]
    own = [p for p in found if Path(p).suffix.lower() == result.suffix.lower()]
    return (own or found or [None])[0]
