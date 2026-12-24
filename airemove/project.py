"""The AI Remove project of a photo: ONE file next to the raw (<raw name>.airemove, a zip) with every removal — its
selection, its area, all its variants and the chosen one. The raw itself is never modified; the DNG that LightCraft
shows (<stem>-AIRemove.dng) is rebuilt from the project on every save, always into the same file, so a removal can
be regenerated, changed or deleted later without creating a new photo each time.

Layout of the zip: project.json, r<id>/selection.png (1-bit, base.png frame), r<id>/area.png (1-bit, area frame),
r<id>/NN.png (each variant, render space of the area), r<id>/NN_hole.png (1-bit, area frame: only for a variant
that also removed the object's shadow — OSOR, ObjectClear — whose hole is larger than area.png).
A reflection removal ("Remove reflections", often the whole photo) has r<id>/light.npz instead of its variants'
pictures: the reflection's light as the model found it (Removal.light) — a few MB instead of tens per picture — and
in project.json its strength, how much of that light is taken away. A removal that draws something new ("Draw something
new") has "fill": true in project.json; its variants are pictures like any fill's ("Fill 1").
"""
import io
import json
import os
import time
import uuid
import zipfile

import numpy as np
from PIL import Image

import system
from errors import Fail
from i18n import _

VERSION = 1


def path_for(raw_path):
    return raw_path.with_name(raw_path.name + ".airemove")


def photo_for(project_path):
    """The photo a project belongs to (path_for's inverse): IMG_1.CR2.airemove -> IMG_1.CR2."""
    return project_path.with_name(project_path.name[:-len(".airemove")])


def png(im, mode=None):
    buf = io.BytesIO()
    (im.convert(mode) if mode else im).save(buf, "PNG", compress_level=1)
    return buf.getvalue()


def mask_png(m):
    return png(Image.fromarray(m.astype(np.uint8) * 255), "1")


def _variant_bytes(r, label, im):
    b = r.png.get(label)
    if b is None:
        b = r.png[label] = png(im)
    return b


def save(s):
    """Write the session's project (all live removals) next to the raw; atomic (temp file + replace). A project that
    is not the one this session read or wrote last (the photo open in another AI Remove too) is not written over: it
    is set aside first, and its new path returned (else None)."""
    p = path_for(s.src_path)
    rev = uuid.uuid4().hex  # each saved version has its own: how the next save knows the file is still this one
    meta = {"app": "AI Remove", "version": VERSION, "rev": rev,
            "raw": {"name": s.src_path.name, "size": s.src_path.stat().st_size},
            "base_size": list(s.base.size), "orientation": [int(s.t[0]), bool(s.t[1])],
            "dng": {"path": str(s.dng_path) if s.dng_path else None, "id": s.dng_id},
            "next_id": s.next_id, "saved": time.strftime("%Y-%m-%d %H:%M:%S"), "removals": []}
    files = {}
    for r in list(s.removals):
        if r.deleted:
            continue
        cands = list(r.candidates)
        e = {"id": r.id, "box": [int(v) for v in r.box], "gain": r.gain, "chosen": r.chosen, "user_picked": r.user_picked,
             "counts": dict(r.counts), "variants": []}
        if r.hints:  # what Describe found in it, for Qwen-Image's namer
            e["hints"] = list(r.hints)
        if r.fill:  # "Draw something new": only Fill variants are made for it
            e["fill"] = True
        if r.mask_name:  # the app's mask it was made from (the panel finds it again by it)
            e["mask_name"] = r.mask_name
        if "selection" not in r.png:
            r.png["selection"] = mask_png(r.mask_e)
            r.png["area"] = mask_png(r.reg_mask)
        files[f"r{r.id}/selection.png"] = r.png["selection"]
        files[f"r{r.id}/area.png"] = r.png["area"]
        if r.light is not None:  # a reflection removal: its light, its variants rebuilt from it
            if "light" not in r.png:
                buf = io.BytesIO()
                np.savez_compressed(buf, light=r.light)
                r.png["light"] = buf.getvalue()
            e["reflection"] = f"r{r.id}/light.npz"
            e["strength"] = r.strength  # how much of it is taken away (the window's slider)
            files[e["reflection"]] = r.png["light"]
            e["variants"] = [{"label": label} for label, __ in cands]
            meta["removals"].append(e)
            continue
        for i, (label, im) in enumerate(cands):
            name = f"r{r.id}/{i:02d}.png"
            files[name] = _variant_bytes(r, label, im)
            v = {"label": label, "file": name}
            hole = r.holes.get(label)
            if hole is not None:
                v["hole"] = f"r{r.id}/{i:02d}_hole.png"
                files[v["hole"]] = r.png.setdefault(label + "#hole", mask_png(hole))
            e["variants"].append(v)
        meta["removals"].append(e)
    tmp = p.with_name(f"{p.name}.{os.getpid()}.tmp")  # this process's: the window, the panel and --auto may all save
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_STORED) as z:  # PNGs are compressed already
            z.writestr("project.json", json.dumps(meta, indent=1))
            for name, data in files.items():
                z.writestr(name, data)
        other = None
        if _rev(p) not in (None, getattr(s, "project_rev", None)):
            other = _free_bak(p)
            system.replace_file(p, other)
        system.replace_file(tmp, p)
    finally:
        tmp.unlink(missing_ok=True)  # left only when the save failed
    s.project_rev = rev
    return other


def _rev(p):
    """The version of the project saved at p; None without one (no file, not a project, saved by AI Remove 1.9 or
    earlier)."""
    try:
        with zipfile.ZipFile(p) as z:
            return json.loads(z.read("project.json")).get("rev")
    except (FileNotFoundError, zipfile.BadZipFile, KeyError, ValueError, AttributeError):
        return None


def load(raw_path, log=print, frame=None):
    """(meta, [(entry, selection, area, [(label, PIL image, png bytes, hole or None)], light)]) or None if there is no
    usable project. light: a reflection removal's (its variants' picture and bytes are None: the session rebuilds
    them), else None. frame: the height and width of the photo's data, which every area must be inside (another app may
    read the same photo with other borders). A project another program holds is waited for, a second at most, then said
    (Fail): taken for none, the photo's next save would write over it."""
    for i in range(20):
        try:
            return _load(raw_path, log, frame)
        except PermissionError as e:
            err = e
            time.sleep(0.05)
    raise Fail(_("{file} holds this photo's removals and could not be opened ({error}): close the program that uses "
                 "it, then open the photo again.", file=path_for(raw_path).name, error=err))


def _load(raw_path, log, frame):
    p = path_for(raw_path)
    if not p.exists():
        return None
    try:
        with zipfile.ZipFile(p) as z:
            meta = json.loads(z.read("project.json"))
            if meta.get("raw", {}).get("name") != raw_path.name or meta["raw"].get("size") != raw_path.stat().st_size:
                z.close()  # set aside below: Windows renames no open file
                return _set_aside(p, "belongs to another file", log)
            out = []
            for e in meta["removals"]:
                sel = np.asarray(Image.open(io.BytesIO(z.read(f"r{e['id']}/selection.png"))).convert("L")) > 127
                area = np.asarray(Image.open(io.BytesIO(z.read(f"r{e['id']}/area.png"))).convert("L")) > 127
                y0, y1, x0, x1 = e["box"]
                if frame and not (0 <= y0 < y1 <= frame[0] and 0 <= x0 < x1 <= frame[1]
                                  and area.shape == (y1 - y0, x1 - x0)):
                    raise ValueError(f"area {e['box']} is not in this photo, {frame}")
                light = None
                if e.get("reflection"):
                    with np.load(io.BytesIO(z.read(e["reflection"]))) as f:
                        light = f["light"]
                vs = []
                for v in e["variants"]:
                    if light is not None:
                        vs.append((v["label"], None, None, None))
                        continue
                    b = z.read(v["file"])
                    hole = (np.asarray(Image.open(io.BytesIO(z.read(v["hole"]))).convert("L")) > 127
                            if v.get("hole") else None)
                    vs.append((v["label"], Image.open(io.BytesIO(b)).convert("RGB"), b, hole))
                out.append((e, sel, area, vs, light))
        return meta, out
    except PermissionError:  # in use this moment (another AI Remove replacing it): load tries again
        raise
    except Exception as err:  # broken, cut short or not a project: never a crash on opening the photo
        return _set_aside(p, f"unreadable ({type(err).__name__}: {err})", log)


def _free_bak(p):
    """The first name free for a project set aside: IMG_1.CR3.airemove -> IMG_1.CR3.airemove.bak, then .bak-2..."""
    return next(b for b in (p.with_name(p.name + (".bak" if n == 1 else f".bak-{n}")) for n in range(1, 1000))
                if not b.exists())


def _set_aside(p, why, log):
    """A project that cannot be used here is kept under another name, never written over by the next save: its
    removals are not lost. None, as load's answer; where it cannot be renamed, the photo does not open (Fail)."""
    bak = _free_bak(p)
    try:
        system.replace_file(p, bak)
    except OSError as e:
        log(f"project {p.name} {why}, not set aside: {e!r}")
        raise Fail(_("{file} is not a project AI Remove can use for this photo, and it could not be renamed "
                     "({error}): move it elsewhere, then open the photo again.", file=p.name, error=e)) from e
    log(f"project {p.name} {why}: kept as {bak.name}, a new one starts")
    return None
