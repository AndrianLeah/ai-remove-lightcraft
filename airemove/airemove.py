"""AI Remove for LightCraft and Chromaforge — remove objects with LaMa / SDXL / FLUX and write the result into the RAW
(DNG), or into a copy of an ordinary picture (JPEG, PNG, TIFF, WebP, HEIC, AVIF: imagefile.py) in its own format.

How to use:
  1. In LightCraft select a photo and press Ctrl+Shift+X (Cmd+Shift+X on a Mac) = Photo > Edit In > "Open Original
     in Other Editor (RAW, no copy)": the installer makes AI Remove LightCraft's external editor. That opens the
     panel next to LightCraft's window (panel.py: one per app, a second Ctrl+Shift+X brings it forward), whose "Full
     window" is the window below; with "Ctrl+Shift+X opens the panel" turned off in the window's menu, the window.
     It also works on its own, on a photo file (open_session): started from the Start menu / Applications / app menu
     (LightCraft's active photo when LightCraft answers, else a file to pick), on a file given to it (a path; on a
     Mac, dropped on its icon; a double-clicked .airemove project: its photo), or with "Open photo…" in its window.
     A RAW is then read through lightcraft-cli, without LightCraft's window (extract_headless: LightCraft must be
     installed, not open), a picture as it is; the result is written next to it.
  2. The AI Remove window (ui.py) shows the whole photo: select what to remove (SAM 3 clicks on the GPU, refine
     with Alt/Shift+click, brush/eraser). Masks named "Rimuovi..." made in LightCraft start the selection.
  3. "Rimuovi selezione" makes a removal with its own area and variants
     (LaMa + SDXL or FLUX; optional prompt IN ENGLISH). Each removal can get more variants, a different choice or
     be deleted without touching the others; fills are blended seamlessly (blend.py).
     The objects' shadows and reflections: "Includi l'ombra" adds the shadows SAM 3 finds touching the selection
     and what OSOR removes with each object to the selection (Session.find_shadow); headless, OSOR variants (--auto
     osor) remove it by themselves (their hole grows with it).
     A long, thin object across a large area (a pole as tall as the photo, a cable) is filled in squares along it,
     near the engine's own size (tiles.py, Session.tile_plan); "Dettaglio pieno" redraws such a removal's chosen
     variant that way at the photo's resolution (Session.refine).
  4. Everything is kept in ONE project file next to the raw (<raw name>.airemove, see project.py), saved after every
     change; reopening AI Remove on the photo (or on its -AIRemove.dng) brings all removals back.
     "Salva in LightCraft" writes the chosen fills into <name>-AIRemove.dng — created and stacked the first time,
     then always the same file, rewritten and reloaded in LightCraft (on its own: just written next to the raw).
     A picture's result is <name>-AIRemove.jpg (.png…), in the same way. The original is never modified.

It talks to the running LightCraft through LightCraft's control channel (JSON lines on 127.0.0.1, see system.py):
LightCraft must be started with it on — the installer sets LIGHTCRAFT_CONTROL_PORT for it on every OS.
Chromaforge (once LightCraft Classic, a fork of LightCraft: system.Host) works the same way, on its own port
(CHROMAFORGE_CONTROL_PORT, 7981; LIGHTCRAFT_CLASSIC_CONTROL_PORT for its builds from before the rename) and with the
token its channel asks for; the app that has the photo selected is the one used, --app picks one. Where each app's
program, command line and AI Remove's models are can be changed after the installation in the Settings window
(settings.py, airemove --settings): airemove.json, which system.Host and model_files read at every use.

usage: airemove.py [PHOTO…] [--app A] [--id PHOTO_ID] [--variants N]   a photo no app has selected opens on its own
       airemove.py --panel [--app A]                         the panel next to the app's window
       airemove.py --auto lama|rorem|flux|qwen|sdxl|osor[N] [--shadow] [--app A] [--id PHOTO_ID]
                                                             no window: the "Rimuovi" masks removed with that
                                                             model (far-apart parts each in a removal of its own),
                                                             variant N used, written into the DNG;
                                                             --shadow: the object's shadow too (as the button)
       airemove.py --check                                   JSON report: GPU, models, LightCraft and Chromaforge
                                                             connections
       airemove.py --settings                                the Settings window: the apps' programs, ports and
                                                             set-up, the models' folders
A: lightcraft | chromaforge
"""
import argparse, base64, functools, glob, json, os, re, shutil, socket, subprocess, sys, threading, time
import traceback, zlib
from pathlib import Path
import numpy as np
from PIL import Image
from scipy import ndimage as ndi

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from rawdng import RawDNG  # noqa: E402
import exifcopy  # noqa: E402
import imagefile  # noqa: E402
import engines  # noqa: E402
import holder  # noqa: E402
from names import PHOTO_EXTS, original_of, original_stem  # noqa: E402
import project  # noqa: E402
import system  # noqa: E402
from i18n import _  # noqa: E402
# in modules of their own, every name still airemove's: the app's errors (one class each, also when this file
# runs as a script), the running app's control channel, the photo's orientations and masks, the log and the times,
# the models, a removal, and the two halves of a Session's work on them
from errors import Fail, Stopped  # noqa: E402,F401
from lc import LC  # noqa: E402
from unfinished import UNFINISHED  # noqa: E402
from geometry import apply_t, invert_t, match_orientation, rect_t, transforms  # noqa: E402,F401
from kept import LOG_FILE, expected, log, measured, remember, setting  # noqa: E402,F401
from modelspecs import (DRAW_MODELS, DRAW_SOFT, ENGINE_ATTRS, ENGINES, MODELS,  # noqa: E402,F401
                        OLD_REFLECTION_STRENGTHS, REFLECTION_MODELS, RETIRED, TILE_BUDGET, model_kind,
                        reflection_variant, variant_text)
from removal import (PART_MOST, Removal, pattern_size, picks_of, plan_region, shadows_touching,  # noqa: E402,F401
                     split_selection)
from areas import Areas, tone_curve  # noqa: E402,F401
from fills import Fills  # noqa: E402

SHORTCUT = "Cmd+Shift+X" if system.system() == "macos" else "Ctrl+Shift+X"
MASK_PREFIXES = ("rimuovi", "remove")
# what a result takes from its photo by copy and paste; its masks go by themselves (import_stacked)
PASTED_GROUPS = ["profile", "treatment", "whiteBalance", "light", "toneCurve", "color", "colorMixer", "colorGrading",
                 "effects", "vignette", "grain", "detail", "optics", "geometry", "crop", "spots", "redEye",
                 "lensBlur", "calibration"]
NEUTRAL_GEOMETRY = {"upright": "off", "vertical": 0, "horizontal": 0, "rotate": 0, "aspect": 0, "scale": 100,
                    "offset_x": 0, "offset_y": 0}


def srgb_to_lin(x8):
    x = x8.astype(np.float64) / 255.0
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def lin_to_srgb8(x):
    x = np.clip(x, 0.0, 1.0)
    return (np.where(x <= 0.0031308, x * 12.92, 1.055 * x ** (1 / 2.4) - 0.055) * 255 + 0.5).astype(np.uint8)


def mask_from_renders(base_png, dim_png):
    """Binary mask from a normal render and one with the Rimuovi masks at exposure -4.
    Only pixels the mask darkens strongly count (weight ~> 0.5); the faint soft fringe of LightCraft masks
    and colour-only changes (no saturation trick: it lit up every orange berry) stay out."""
    a8 = np.asarray(Image.open(base_png).convert("RGB")).astype(np.int16)
    b8 = np.asarray(Image.open(dim_png).convert("RGB")).astype(np.int16)
    wl = np.array([0.2126, 0.7152, 0.0722])
    la, lb = srgb_to_lin(a8) @ wl, srgb_to_lin(b8) @ wl
    drop8 = (a8 - b8).max(axis=2)
    m = (lb < 0.55 * la) & (drop8 >= 4)
    m = ndi.binary_closing(m, structure=np.ones((3, 3)), iterations=2)
    m = ndi.binary_fill_holes(m)
    lab, n = ndi.label(m)
    if n:
        sizes = ndi.sum(m, lab, range(1, n + 1))
        keep = np.zeros(n + 1, bool)
        keep[1:] = sizes >= 12
        m = keep[lab]
    return m


def _seg_logits(d, size):
    """A stored SAM 3 segmentation (raw-deflate int8 logits, side x side) resized to size=(w, h)."""
    s = int(d["side"])
    a = np.frombuffer(zlib.decompress(base64.b64decode(d["data"]), -15), np.int8).reshape(s, s).astype(np.float32)
    return np.array(Image.fromarray(a, mode="F").resize(size, Image.BILINEAR))


def sam_mask(targets, w, h):
    """The Rimuovi masks straight from LightCraft's SAM 3 selections (Object / Describe components), in the
    uncropped image frame, at w x h. None if a component is something else (brush, gradient...)."""
    total = np.zeros((h, w), bool)
    for m in targets:
        acc = None
        for c in m.get("components", []):
            sh = c.get("shape", {})
            if sh.get("kind") not in ("object", "prompt") or not isinstance(sh.get("seg"), dict):
                return None
            lg = _seg_logits(sh["seg"], (w, h))
            for d in sh.get("detail") or []:  # zoomed-in refinement passes
                x0, y0, x1, y1 = d["rect"]
                px0, py0 = int(round(x0 * w)), int(round(y0 * h))
                px1, py1 = int(round(x1 * w)), int(round(y1 * h))
                if px1 - px0 > 1 and py1 - py0 > 1:
                    lg[py0:py1, px0:px1] = _seg_logits(d, (px1 - px0, py1 - py0))
            sel = (lg > 0) ^ bool(c.get("invert"))
            op = c.get("op", "add")
            if acc is None:
                acc = sel if op != "subtract" else np.zeros_like(sel)
            elif op == "add":
                acc |= sel
            elif op == "subtract":
                acc &= ~sel
            elif op == "intersect":
                acc &= sel
        if acc is not None:
            total |= acc ^ bool(m.get("invert"))
    return total


SEG_SIDE = 1024  # a segmentation written for the app (seg_of): its own SAM 3 ones are 288; at 1024 it reads back exact


def seg_of(mask):
    """A selection (bool, base.png's frame: the uncropped photo) as the stored SAM 3 segmentation an Object mask of the
    app takes (mask.add {kind: object, seg}), _seg_logits's format: int8 logits, SEG_SIDE x SEG_SIDE over the whole
    photo, raw-deflated, base64. Logits from the distance to the edge, so the edge comes back where it was (read back:
    IoU 1.0 on test shapes; the app draws it, as its own SAM 3 masks, a pixel or two softer)."""
    h, w = mask.shape
    sd = np.where(mask, ndi.distance_transform_edt(mask), -ndi.distance_transform_edt(~mask)).astype(np.float32)
    small = np.asarray(Image.fromarray(sd, mode="F").resize((SEG_SIDE, SEG_SIDE), Image.BILINEAR))
    lg = np.clip(np.round(small * (SEG_SIDE / w) * 16), -127, 127).astype(np.int8)
    z = zlib.compressobj(9, zlib.DEFLATED, -15)
    return {"side": SEG_SIDE, "data": base64.b64encode(z.compress(lg.tobytes()) + z.flush()).decode()}


def mask_units(mask, w, h):
    """The pieces an app mask was made of, at w x h: each of its added SAM 3 components (an Object click, a Describe
    instance), for split_selection as the window's units; None when it is made of anything else (a brush, a
    gradient) or of one piece only."""
    comps = mask.get("components") or []
    if len(comps) < 2 or mask.get("invert"):
        return None
    units = []
    for c in comps:
        sh = c.get("shape", {})
        if sh.get("kind") not in ("object", "prompt") or not isinstance(sh.get("seg"), dict) or c.get("invert"):
            return None
        if c.get("op", "add") == "add":
            units.append(sam_mask([{"components": [dict(c, op="add")]}], w, h))
    return units if len(units) > 1 else None


def not_cut(f):
    """f runs to its end once started: the window and the panel wait for it before the process ends (unfinished.py)."""
    @functools.wraps(f)
    def whole(*a, **k):
        with UNFINISHED.step():
            return f(*a, **k)
    return whole


@not_cut
def split_into_masks(lc, pid, mask, parts):
    """The app's mask replaced by one Object mask per part (the panel's "Split into masks"): "<name> 1", "<name> 2"…,
    each with the mask's adjustments; the mask itself deleted, the first part selected in the app. All of it one step
    of the app's history (an interaction), so one Undo takes it back; on a failure the interaction is cancelled.
    Returns the new masks' ids."""
    name = mask.get("name") or _("Mask {id}", id=mask["id"])
    segs = [seg_of(part) for part in parts]  # before the interaction opens: it stays open as briefly as it can

    def check(r):
        bad = [x for x in r if not x.get("ok")]
        if bad:
            raise Fail(f"{lc.name}: " + str(bad[0].get("error")))
        return r

    check(lc.run([{"command": "library.select", "params": {"ids": [pid], "active": pid}},
                  {"command": "develop.beginInteraction", "params": {"label": _("AI Remove: split into masks")}}]))
    try:
        ids = [check(lc.run([{"command": "mask.add", "params": {"kind": "object", "seg": seg,
                                                                "name": f"{name} {i}"}}]))[0]["result"]["activeMask"]
               for i, seg in enumerate(segs, 1)]
        adjust = mask.get("adjust") or {}
        steps = [{"command": "mask.adjust", "params": {"id": i, "values": adjust}} for i in ids] if adjust else []
        check(lc.run(steps + [{"command": "mask.delete", "params": {"id": mask["id"]}},
                              {"command": "mask.select", "params": {"id": ids[0]}}]))
    except BaseException:
        refused(lc, [{"command": "develop.cancelInteraction", "params": {}}])
        raise
    check(lc.run([{"command": "develop.endInteraction", "params": {}}]))
    log(f"{name}: split into {len(parts)} masks in {lc.name} ({', '.join(map(str, ids))})")
    return ids


def same_file(a, b):
    """Whether two paths name one file, also through a mapped drive, a junction or a symbolic link (the app may write
    the folder one way and AI Remove the other)."""
    if not a or not b:
        return False
    if os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b)):
        return True
    try:
        return os.path.samefile(a, b)
    except OSError:  # one of them is not there
        return False


def refused(lc, steps):
    """The steps run in the app; those it refused, as (command, error), in the log too."""
    bad = [(c["command"], r.get("error")) for c, r in zip(steps, lc.run(steps)) if not r.get("ok")]
    for command, error in bad:
        log(f"{lc.name} refused {command}: {error}")
    return bad


def must(lc, steps, *needed):
    """The steps run in the app; Fail when it refuses one of the commands `needed` (any other refusal is only
    logged)."""
    for command, error in refused(lc, steps):
        if command in needed:
            raise Fail(f"{lc.name}: {command}: {error}")


def in_words(e):
    """What to tell of an error, in a line or two: a Fail's own words, else what it is and where its details are."""
    if isinstance(e, Fail):
        return str(e)
    return _("Something went wrong: {error}\nThe details are in {log}", error=f"{type(e).__name__}: {e}", log=LOG_FILE)


# ------------------------------------------------------------------------------------------------ main steps
def find_photo(lc, args):
    pid = args.id
    raw_arg = getattr(args, "raw", None)
    if pid is None:
        sel = lc.state().get("selection") or {}
        cands = [sel.get("active")] + [i for i in (sel.get("ids") or []) if i != sel.get("active")]
        cands = [i for i in cands if i]
        pid = cands[0] if cands else None
        if raw_arg and len(cands) > 1:  # launched by LightCraft on a file: take the selected photo with that path
            for i in cands[:50]:
                if same_file((lc.one("photo.inspect", {"id": i}).get("source") or {}).get("path"), raw_arg):
                    pid = i
                    break
    if not pid:
        raise Fail(_("No active photo in {app}: select a photo and press {shortcut} again.", app=lc.name,
                     shortcut=SHORTCUT))
    info = lc.one("photo.inspect", {"id": pid})
    src = Path((info.get("source") or {}).get("path", ""))
    if (raw_arg and Path(raw_arg).suffix.lower() in (".tif", ".tiff", ".psd")
            and not same_file(raw_arg, src)):
        # a copy LightCraft made for "Edit In" (a TIFF original is the photo's own file, and opens)
        raise Fail(_("{app} passed a TIFF/PSD copy: for AI Remove use\nPhoto > Edit In > \"Open Original in Other "
                     "Editor (RAW, no copy)\".\n(The copy {file} can be deleted from the library.)", app=lc.name,
                     file=Path(raw_arg).name))
    if original_stem(src) and (src.suffix.lower() == ".dng" or imagefile.format_of(src)):
        # launched on a result: work on its original (the project lives there)
        stack = {}
        for i in ((info.get("stack") or {}).get("photos") or []):
            oi = lc.one("photo.inspect", {"id": i}) if i != pid else {}
            if oi.get("kind") in ("raw", "image"):
                stack[(oi.get("source") or {}).get("path", "")] = (i, oi)
        found = stack.get(original_of(src, stack))
        if found is None:
            raise Fail(_("{file} is an AI Remove result but its stack has no original ({stem}): open AI Remove "
                         "on the original photo.", file=src.name, stem=original_stem(src)))
        log(f"{src.name} is an AI Remove result: opening its original {found[1].get('file_name')}")
        pid, info = found
    src = Path((info.get("source") or {}).get("path", ""))
    if not (info.get("kind") == "raw" or (info.get("kind") == "image" and imagefile.format_of(src))):
        raise Fail(_("{file} is not a photo AI Remove can open: a RAW, JPEG, PNG, TIFF, WebP, HEIC or AVIF.",
                     file=info.get("file_name")))
    # optional: masks named "Remove..." (or "Rimuovi...") made in LightCraft become the starting selection
    targets = [m for m in info["develop"]["masks"] if m.get("name", "").strip().lower().startswith(MASK_PREFIXES)]
    prompt = ""
    for m in targets:
        if ":" in m["name"]:
            prompt = m["name"].split(":", 1)[1].strip()
    return pid, info, targets, prompt


def wait_sam(lc):
    for __ in range(90):
        st = lc.one("segment.model.status")
        if not st.get("busy") and not st.get("analyzing"):
            return
        time.sleep(2)


def put_back(lc, steps):
    """The photo's own development, given back to the app: tried twice, and a failure is said (the photo would stay
    without its crop and its lens corrections, its masks darker)."""
    for __ in range(2):
        try:
            bad = [error for command, error in refused(lc, steps) if command in ("develop.merge", "mask.adjust")]
        except Fail as e:
            bad = [str(e).splitlines()[0]]
        if not bad:
            return
    raise Fail(_("{app} did not put the photo back as it was ({error}). Undo the steps named \"AI Remove\" in its "
                 "History.", app=lc.name, error=bad[0]))


def export_step(path, **options):
    """The step that exports the selected photo to that very file. "conflict": Chromaforge, and LightCraft from 0.24,
    otherwise leave a file that is there alone and write "<name>-2" beside it, and the old one would be read."""
    return {"command": "app.export", "params": {"path": str(path), "conflict": "overwrite", **options}}


@not_cut
def render_neutral(lc, pid, info, base_png, targets=(), mask_png=None, lens_png=None):
    """base_png: the whole uncropped photo as developed, without lens corrections and geometry, 2400 px long; with
    targets, mask_png too: the same with those masks 4 stops darker (mask_from_renders tells them apart); with
    lens_png, first the same with the photo's own lens corrections (LensWarp measures them against base_png; base_png
    None: that one alone). The photo's crop, lens, geometry and masks are put back afterwards."""
    dev = info["develop"]
    saved = {"crop": dev["crop"], "optics": dev["optics"], "geometry": dev["geometry"]}
    sel = {"command": "library.select", "params": {"ids": [pid], "active": pid}}
    steps = [sel, {"command": "crop.set", "params": {"rect": [0, 0, 1, 1], "angle": 0}}]
    if lens_png:
        steps += [{"command": "develop.merge", "params": {"settings": {"geometry": NEUTRAL_GEOMETRY},
                                                          "label": "AI Remove (temporaneo)"}},
                  export_step(lens_png, longEdge=2400)]
    if base_png:
        steps += [{"command": "develop.merge", "params": {"settings": {"optics": {"lens_profile": False, "distortion": 0},
                                                                      "geometry": NEUTRAL_GEOMETRY}, "label": "AI Remove (temporaneo)"}},
                  export_step(base_png, longEdge=2400)]
    try:
        r = lc.run(steps
                   + ([] if not targets else
                      [{"command": "mask.adjust", "params": {"id": m["id"], "values": {"exposure": -4}}} for m in targets]
                      + [export_step(mask_png, longEdge=2400)]))
        bad = [x for x in r if not x.get("ok")]
        if bad:
            raise Fail(f"{lc.name}: " + str(bad[0].get("error")))
    finally:
        restore = [sel] + [{"command": "mask.adjust", "params": {"id": m["id"], "values": {k: v for k, v in m["adjust"].items()}}}
                           for m in targets]
        restore += [{"command": "develop.merge", "params": {"settings": saved, "label": "AI Remove (ripristino)"}},
                    {"command": "mask.select", "params": {"id": None}}]
        put_back(lc, restore)


def lens_moves(optics):
    """Whether the app's lens corrections (its optics section) move or brighten the photo against base.png, which is
    read without them (render_neutral): its profile, or its manual Distortion. The RAW write-back stays in base.png's
    frame (the app corrects the DNG as it does the original); only what is drawn over the app's view follows them."""
    return bool(optics.get("lens_profile")) or bool(optics.get("distortion"))


class LensWarp:
    """How the app's lens corrections move and brighten the photo, from base.png (without them) to the app's view (with
    them). The app tells neither, and its corrections are many (the camera's own, embedded in the file; its lens
    profiles; the manual Distortion), so they are measured: the photo exported both ways (render_neutral's lens_png)
    and compared tile by tile (phase correlation), coarse to fine, each pass on base.png already warped by the model
    so far (a tile compared with an unwarped one differs in scale too, which biases its shift). The model is radial
    about the centre, as the app's own are (DNG WarpRectilinear, the manual k1·r²): for a point u of the corrected
    photo, from its centre in half diagonals, source = u·(a0 + a1 r² [+ a2 r⁴ + a3 r⁶]) + tangential terms, a higher
    power only when it explains the photo clearly better (where it has no texture, the sky, its outer radii go
    unmeasured and a high power would invent them). The gain (profile vignetting): log2 g = b0 + b1 r² + b2 r⁴ + b3 r⁶
    along the source radius, from the two exports' ratio. On lightcraft-cli renders, manual Distortion −100…+100
    with Vignetting: 95 % of the photo within 0.05 px at 2400 px, the worst 0.16 px; tone within ~1 level."""

    TERMS = ([0, 1, 4, 5], [0, 1, 2, 4, 5], [0, 1, 2, 3, 4, 5])  # r², then r⁴, then r⁶ (the tangential pair always)

    def __init__(self, coef, gain, optics):
        self.coef, self.gain_coef, self.optics = coef, gain, dict(optics)

    @staticmethod
    def basis(u):
        x, y = u[:, 0], u[:, 1]
        r2 = x * x + y * y
        return (np.stack([x, x * r2, x * r2 ** 2, x * r2 ** 3, 2 * x * y, r2 + 2 * x * x], 1),
                np.stack([y, y * r2, y * r2 ** 2, y * r2 ** 3, r2 + 2 * y * y, 2 * x * y], 1))

    @classmethod
    def apply(cls, coef, u):
        bx, by = cls.basis(u)
        return np.stack([bx @ coef, by @ coef], 1)

    def source(self, x, y, w, h):
        """Positions in the corrected photo (px of a w × h frame, a pixel's centre at i + 0.5) → base.png's."""
        c, hd = np.array([w / 2, h / 2]), np.hypot(w, h) / 2
        u = np.stack([(np.ravel(x) - c[0]) / hd, (np.ravel(y) - c[1]) / hd], 1)
        s = c + hd * self.apply(self.coef, u)
        return s[:, 0].reshape(np.shape(x)), s[:, 1].reshape(np.shape(x))

    def gain(self, sx, sy, w, h):
        """The corrections' brightening (linear light) at base.png positions."""
        r2 = ((sx - w / 2) ** 2 + (sy - h / 2) ** 2) / (np.hypot(w, h) / 2) ** 2
        b = self.gain_coef
        return 2.0 ** (b[0] + r2 * (b[1] + r2 * (b[2] + r2 * b[3])))

    @staticmethod
    def _gray(path, side):
        """The export's luminance (linear light), side px long."""
        im = Image.open(path).convert("RGB")
        s = side / max(im.size)
        a8 = np.asarray(im.resize((max(1, round(im.width * s)), max(1, round(im.height * s))), Image.LANCZOS))
        return (srgb_to_lin(a8) @ np.array([0.2126, 0.7152, 0.0722])).astype(np.float32)

    @staticmethod
    def _shift(a, b, win):
        """d with a(x) ~ b(x + d), and the correlation peak's height (how sure)."""
        a, b = (a - a.mean()) * win, (b - b.mean()) * win
        R = np.fft.rfft2(a) * np.conj(np.fft.rfft2(b))
        R /= np.abs(R) + 1e-12
        r = np.fft.irfft2(R, s=a.shape)
        h, w = r.shape
        iy, ix = np.unravel_index(np.argmax(r), r.shape)

        def peak(lo, mid, hi):  # parabolic: the peak between pixels
            den = lo - 2 * mid + hi
            return 0.5 * (lo - hi) / den if abs(den) > 1e-12 else 0.0
        py = iy + peak(r[(iy - 1) % h, ix], r[iy, ix], r[(iy + 1) % h, ix])
        px = ix + peak(r[iy, (ix - 1) % w], r[iy, ix], r[iy, (ix + 1) % w])
        return np.array([-(px - w if px > w / 2 else px), -(py - h if py > h / 2 else py)]), float(r[iy, ix])

    @classmethod
    def _fit(cls, uc, un, cols):
        bx, by = cls.basis(uc)
        A = np.concatenate([bx[:, cols], by[:, cols]])
        y = np.concatenate([un[:, 0], un[:, 1]])
        keep = np.ones(len(uc), bool)
        for __ in range(4):  # robust: tiles far off (a moving thing, a repeated pattern) left out
            k2 = np.concatenate([keep, keep])
            sol = np.linalg.lstsq(A[k2], y[k2], rcond=None)[0]
            coef = np.zeros(6)
            coef[cols] = sol
            res = np.linalg.norm(cls.apply(coef, uc) - un, axis=1)
            keep = res <= max(3 * 1.4826 * np.median(res[keep]), 1e-4)
        return coef, res, keep

    @classmethod
    def measure(cls, base_png, lens_png, optics, tile=64):
        """The LensWarp from base_png to lens_png, or None when the photo has too little texture to tell."""
        coef, half = np.array([1.0, 0, 0, 0, 0, 0]), tile // 2
        win = np.outer(np.hanning(tile), np.hanning(tile)).astype(np.float32)
        for side, step in ((300, 24), (600, 24), (1200, 40)):  # at 300 px a corner's shift is within a tile's reach
            N, C = cls._gray(base_png, side), cls._gray(lens_png, side)
            if N.shape != C.shape:
                return None
            h, w = C.shape
            c, hd = np.array([w / 2, h / 2]), np.hypot(w, h) / 2
            yy, xx = np.mgrid[0:h, 0:w] + 0.5
            for __ in range(3):
                warp = cls(coef, np.zeros(4), optics)
                sx, sy = warp.source(xx, yy, w, h)
                Nw = ndi.map_coordinates(N, [sy - 0.5, sx - 0.5], order=1, mode="constant", cval=np.nan)
                pc, q = [], []
                for cy in range(half, h - half, step):
                    for cx in range(half, w - half, step):
                        a, b = C[cy - half:cy + half, cx - half:cx + half], Nw[cy - half:cy + half, cx - half:cx + half]
                        if a.std() < 0.004 or not np.isfinite(b).all():
                            continue
                        d, pk = cls._shift(a, b, win)
                        if pk >= 0.15 and np.abs(d).max() <= half / 2:
                            pc.append([cx, cy])
                            q.append([cx + d[0], cy + d[1]])
                if len(pc) < 30:
                    return None
                # C(q) ~ Nw(q + d) = N(source(q + d)): corrected q comes from source(q + d)
                q = np.array(q)
                pn = np.stack(warp.source(q[:, 0], q[:, 1], w, h), 1)
                uc, un = (np.array(pc, float) - c) / hd, (pn - c) / hd
                fits = [cls._fit(uc, un, cols) for cols in cls.TERMS]
                keep = fits[-1][2]
                rms = [np.sqrt((np.linalg.norm(cls.apply(f[0], uc) - un, axis=1)[keep] ** 2).mean()) for f in fits]
                coef, e = next((f[0], e) for f, e in zip(fits, rms) if e <= rms[-1] * 1.15 + 2e-5)
        err = e * hd * 2400 / max(w, h)
        if err > 2.0:  # px at base.png's size: not a lens's smooth warp (a different photo, a moving subject)
            log(f"lens corrections not measured: {err:.1f} px apart")
            return None
        # the gain: the corrected export over base.png warped onto it, block by block, along the source radius
        sx, sy = cls(coef, np.zeros(4), optics).source(xx, yy, w, h)
        Nw = ndi.map_coordinates(N, [sy - 0.5, sx - 0.5], order=1, mode="constant", cval=np.nan)
        rs2 = ((sx - w / 2) ** 2 + (sy - h / 2) ** 2) / hd ** 2
        ok = np.isfinite(Nw) & (Nw > 0.02) & (Nw < 0.9) & (C > 0.02) & (C < 0.9)
        rows, ratio, B = [], [], 12
        for y in range(0, h - B + 1, B):
            for x in range(0, w - B + 1, B):
                m = ok[y:y + B, x:x + B]
                if m.sum() > B * B * 0.6:
                    rows.append(rs2[y:y + B, x:x + B][m].mean())
                    ratio.append(np.median(C[y:y + B, x:x + B][m] / Nw[y:y + B, x:x + B][m]))
        gain = np.zeros(4)
        if len(rows) >= 30:
            r2, lg = np.array(rows), np.log2(np.array(ratio))
            A = np.stack([np.ones_like(r2), r2, r2 ** 2, r2 ** 3], 1)
            keep = np.ones(len(lg), bool)
            for __ in range(4):
                gain = np.linalg.lstsq(A[keep], lg[keep], rcond=None)[0]
                res = np.abs(A @ gain - lg)
                keep = res <= max(3 * 1.4826 * np.median(res[keep]), 0.01)
        log(f"lens corrections measured: {err:.2f} px rms at 2400 px, scale {coef[0]:.4f}, "
            f"corners {2 ** (gain @ [1, 1, 1, 1]):.2f}x brighter")
        return cls(coef, gain, optics)


def crop_view(rgba, crop, lens=None, size=None):
    """rgba (base.png's frame) as the app shows the photo: through its lens corrections (lens: a LensWarp), turned and
    cut as its crop, flipped, at most size (the view's pixels); one resampling for all of it. The app's crop, as
    lightcraft-cli renders it (measured): the whole photo turned about its centre by the angle (clockwise when
    positive) on the same canvas, the rect cut from that, then the flips."""
    h, w = rgba.shape[:2]
    g = crop["geometry"]
    c = g["rect"]
    x0, y0 = round(c["x0"] * w), round(c["y0"] * h)
    cw, ch = round(c["x1"] * w) - x0, round(c["y1"] * h) - y0
    ow, oh = size if size and size[0] < cw else (cw, ch)
    key = (h, w, repr(crop), (ow, oh), None if lens is None else (lens.coef.tobytes(), lens.gain_coef.tobytes()))
    if _VIEW_MAP[0] == key:  # the same view as last time (another variant of the photo): the same map
        x, y = _VIEW_MAP[1]
    else:
        v, u = np.mgrid[0:oh, 0:ow] + 0.5  # each output pixel's centre, back to where it comes from
        x, y = u * cw / ow, v * ch / oh
        if crop.get("flip_h"):
            x = cw - x
        if crop.get("flip_v"):
            y = ch - y
        x, y = x + x0 - w / 2, y + y0 - h / 2
        a = np.radians(g.get("angle") or 0.0)
        x, y = np.cos(a) * x + np.sin(a) * y + w / 2, -np.sin(a) * x + np.cos(a) * y + h / 2
        if lens is not None:
            x, y = lens.source(x, y, w, h)
        x, y = (x - 0.5).astype(np.float32), (y - 0.5).astype(np.float32)  # map_coordinates' pixel indices
        _VIEW_MAP[:] = [key, (x, y)]
    planes = [ndi.map_coordinates(rgba[..., k], [y, x], order=1, mode="constant", cval=0.0, output=np.float32)
              for k in range(4)]
    rgb8 = np.clip(np.stack(planes[:3], -1) + 0.5, 0, 255).astype(np.uint8)
    alpha8 = np.clip(planes[3] + 0.5, 0, 255).astype(np.uint8)
    if lens is not None and np.any(lens.gain_coef):  # the profile's vignetting: as bright as the app shows it
        m = alpha8 > 0
        rgb8[m] = lin_to_srgb8(srgb_to_lin(rgb8[m]) * lens.gain(x[m] + 0.5, y[m] + 0.5, w, h)[:, None])
    return Image.fromarray(np.dstack([rgb8, alpha8]), "RGBA")


_VIEW_MAP = [None, None]  # crop_view's last (view, coordinate map): the panel draws one view again for each variant


def mask_selection(lc, pid, mask, work, size):
    """One LightCraft mask of photo pid as a selection in base.png's frame (size: base.png's), or None if it selects
    nothing: a SAM 3 mask read from its segmentation, another rendered as extract does. For a selection after the
    Session's first (the panel: one Session per photo, a removal per mask)."""
    w, h = size
    m = sam_mask([mask], w, h)
    if m is None:
        info = lc.one("photo.inspect", {"id": pid})
        mask = next((x for x in info["develop"]["masks"] if x["id"] == mask["id"]), mask)  # its settings now
        base_png, mask_png = str(work / f"mask{mask['id']}-base.png"), str(work / f"mask{mask['id']}.png")
        render_neutral(lc, pid, info, base_png, [mask], mask_png)
        m = mask_from_renders(base_png, mask_png)
        if m is not None and m.shape != (h, w):  # the same frame: another size only if the export rounded otherwise
            m = np.asarray(Image.fromarray(m.astype(np.uint8) * 255).resize((w, h), Image.NEAREST)) > 127
    return m if m is not None and m.sum() >= 20 else None


def extract(lc, pid, info, targets, work, lens_png=None):
    """base.png = the whole uncropped photo as developed (selection happens on it; it is also the frame LightCraft's
    masks live in), the raw DNG export (an ordinary picture: its own file), and — if there are Rimuovi masks — their
    union in that frame (else None). lens_png: the photo with its lens corrections too (render_neutral)."""
    sel = {"command": "library.select", "params": {"ids": [pid], "active": pid}}
    base_png, mask_png, dng = str(work / "base.png"), str(work / "masked.png"), str(work / "source.dng")
    use_sam = not targets or sam_mask(targets, 4, 4) is not None  # SAM 3 selections are read, not rendered
    render_neutral(lc, pid, info, base_png, () if use_sam else targets, mask_png, lens_png)
    if info.get("kind") == "image":  # its pixels are the file's: nothing to export
        dng = info["source"]["path"]
    else:
        r = lc.run([sel, export_step(dng, dngCompression="uncompressed")])
        if not r[-1].get("ok"):
            raise Fail("export DNG: " + str(r[-1].get("error")))
    mask_e = None
    if targets and use_sam:
        bw, bh = Image.open(base_png).size
        mask_e = sam_mask(targets, bw, bh)
        log("starting mask: LightCraft's SAM 3 selection")
    elif targets:
        mask_e = mask_from_renders(base_png, mask_png)
        log("starting mask: from the renders (brush/gradient)")
    if mask_e is not None and mask_e.sum() < 20:
        mask_e = None
    return mask_e, base_luminance(base_png), dng


def base_luminance(base_png):
    """base.png's linear luminance, for matching it to the sensor (match_orientation)."""
    lum_e = np.asarray(Image.open(base_png).convert("L")).astype(np.float64) / 255.0
    return np.where(lum_e <= 0.04045, lum_e / 12.92, ((lum_e + 0.055) / 1.055) ** 2.4)


# ------------------------------------------------------------------------------------------------ a photo on its own
def standalone_info(path):
    """What find_photo learns from LightCraft, for a photo opened on its own: a RAW, or an ordinary picture (kind
    "image", as LightCraft calls it). A result (<stem>-AIRemove.dng, or .jpg… for a picture) opens its original next
    to it, whose project it belongs to."""
    path = Path(path)
    if not path.is_file():
        raise Fail(_("{file} does not exist.", file=str(path)))
    stem = original_stem(path)
    picture = imagefile.format_of(path) is not None
    if stem and (path.suffix.lower() == ".dng" or picture):
        orig = original_of(path, [p for p in sorted(path.parent.iterdir()) if p.is_file()])
        if orig is None:
            raise Fail(_("{file} is an AI Remove result, but its original ({stem}) is not next to it: open the "
                         "original photo.", file=path.name, stem=stem))
        log(f"{path.name} is an AI Remove result: opening its original {orig.name}")
        path = orig
    if path.suffix.lower() not in PHOTO_EXTS:
        raise Fail(_("{file} is not a photo AI Remove can open: a RAW, JPEG, PNG, TIFF, WebP, HEIC or AVIF.",
                     file=path.name))
    return {"file_name": path.name, "source": {"path": str(path)}, "develop": {},
            "kind": "image" if imagefile.format_of(path) else "raw"}


def extract_headless(path, work):
    """base.png and the photo's data, for a photo opened on its own:
    - an ordinary picture: base.png is the picture as it is shown (upright), its data is its own file;
    - a RAW: from lightcraft-cli (LightCraft installed, its window not needed; else Chromaforge's
      chromaforge-cli), the photo with that app's default development, uncropped and without lens and geometry
      corrections — the frame extract() makes from the running app — and the raw DNG."""
    if imagefile.format_of(path):
        open_source(path).upright(2400).save(work / "base.png")
        return None, base_luminance(work / "base.png"), str(path)
    host, cli = system.host_cli()
    if cli is None:
        raise Fail(_("LightCraft's command line (lightcraft-cli) was not found, nor Chromaforge's: AI Remove reads RAW "
                     "files through it, also with the app closed. Install LightCraft or Chromaforge, choose where it "
                     "is in AI Remove's Settings, or open AI Remove from the app."))
    neutral = work / "neutral.json"
    neutral.write_text(json.dumps({"crop": {"geometry": {"angle": 0.0, "rect": {"x0": 0.0, "y0": 0.0, "x1": 1.0,
                                                                                 "y1": 1.0}}},
                                   "optics": {"lens_profile": False, "distortion": 0}, "geometry": NEUTRAL_GEOMETRY}),
                       encoding="utf-8")
    base_png, dng = work / "base.png", work / "source.dng"
    no_window = {"creationflags": 0x08000000} if system.system() == "windows" else {}  # CREATE_NO_WINDOW
    for out, extra in ((base_png, ["--size", "2400", "--settings", str(neutral)]),
                       (dng, ["--opt", "dngCompression=uncompressed"])):
        t0 = time.time()
        try:
            p = subprocess.run(cli + ["render", str(path), "-o", str(out)] + extra, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=300, **no_window)
        except (OSError, subprocess.SubprocessError) as e:
            raise Fail(_("{app} could not read {file}:\n{error}", app=host.name, file=path.name, error=e)) from e
        if p.returncode or not out.exists():
            raise Fail(_("{app} could not read {file}:\n{error}", app=host.name, file=path.name,
                         error=(p.stderr or p.stdout).strip()[-400:]))
        log(f"{Path(cli[-1]).name}: {out.name} in {time.time() - t0:.1f}s")
    return None, base_luminance(base_png), str(dng)


def open_source(path):
    """The photo's data, with the same calls either way: a RAW's sensor data (its uncompressed DNG), or an ordinary
    picture's pixels (imagefile.ImageFile)."""
    if imagefile.format_of(path):
        try:
            return imagefile.ImageFile(path)
        except imagefile.Unsupported as e:
            raise Fail(str(e)) from e
        except (OSError, ValueError) as e:  # damaged, or not what its extension says
            raise Fail(_("{file} could not be read:\n{error}", file=Path(path).name, error=e)) from e
    try:
        return RawDNG(path)
    except (ValueError, KeyError, IndexError) as e:  # a linear (demosaiced) DNG, another pattern size...
        raise Fail(_("AI Remove cannot work on this RAW: it needs a sensor with a 2x2 (Bayer) or 6x6 (Fuji "
                     "X-Trans) colour pattern. Already demosaiced (linear) DNGs are not supported.")) from e


def selected_file(lc, paths):
    """The one of paths the app has selected, its active photo's first, else None. The app passes the selected photos'
    files to its external editor: LightCraft one, Chromaforge all of them in one command."""
    sel = lc.state().get("selection") or {}
    for i in ([sel.get("active")] + list(sel.get("ids") or []))[:50]:
        if i:
            p = (lc.one("photo.inspect", {"id": i}).get("source") or {}).get("path", "")
            found = next((want for want in paths if same_file(p, want)), None)
            if found is not None:
                return found
    return None


def answering_hosts(args):
    """The apps to look for the photo in: the one --app names, else every one answering on its control port (two on
    one port, system.Host.clash: the one that is there, Host.answers)."""
    named = system.host_named(getattr(args, "app", None))
    return [named] if named else [h for h in system.HOSTS if h.answers()]


def host_for(args):
    """The app --id / --auto work in: the one --app names, else the one answering (with both open: the first with an
    active photo), else the first installed (its "does not answer" says what to do)."""
    hosts = answering_hosts(args)
    for h in hosts if len(hosts) > 1 else ():
        lc = LC(host=h)
        try:
            if (lc.state().get("selection") or {}).get("active"):
                return h
        except Fail as e:
            log(f"{h.name}: {e}")
        finally:
            lc.close()
    return (hosts or system.installed_hosts() or [system.LIGHTCRAFT])[0]


def ask_photo(parent=None):
    """A photo chosen in the system's file dialog (None if cancelled); parent: the window's Tk root, else its own."""
    import tkinter as tk
    from tkinter import filedialog
    root = parent or tk.Tk()
    if parent is None:
        root.withdraw()
    pats = " ".join(f"*{e} *{e.upper()}" for e in PHOTO_EXTS + (".airemove",))
    f = filedialog.askopenfilename(parent=root, title=_("Open a photo"), initialdir=setting("last_dir") or None,
                                   filetypes=[(_("Photos and AI Remove projects"), pats), (_("All files"), "*")])
    if parent is None:
        root.destroy()
    if not f:
        return None
    remember("last_dir", str(Path(f).parent))
    return Path(f)


def project_photo(path):
    """The file to open for a path given or picked: a project (<photo>.airemove) stands for its photo, next to it."""
    path = Path(path)
    if path.suffix.lower() != ".airemove":
        return path
    photo = project.photo_for(path)
    if not photo.is_file():
        raise Fail(_("{file} is the AI Remove project of {photo}, which is no longer next to it: put the photo back in "
                     "that folder and open it again.", file=path.name, photo=photo.name))
    return photo


def open_session(args):
    """The window's session, or None when no photo was chosen:
    - the photo of the app (LightCraft or Chromaforge) that answers and passes it (its external editor: the file is
      its selection) or, started without a file, has one active: its development shown, the result stacked there;
    - else a photo on its own (a file given or picked): a RAW read through lightcraft-cli, a picture as it is; the
      result written next to it. Also when the app is open but its control channel does not answer: the photo opens
      anyway.
    A project (<photo>.airemove: double-clicked, picked) opens its photo. Several files (Chromaforge passes its whole
    selection): the app's active one, else the first."""
    if args.id is not None:
        return Session(LC(host=host_for(args)), args)
    paths = [project_photo(p) for p in (getattr(args, "files", None) or ([args.raw] if args.raw else []))]
    args.raw = str(paths[0]) if paths else None  # what find_photo looks for in the app's selection
    hosts = answering_hosts(args)
    for h in hosts:
        lc = LC(host=h)
        try:
            if not paths:
                if (lc.state().get("selection") or {}).get("active"):
                    return Session(lc, args)
            else:
                f = selected_file(lc, paths)
                if f is not None:
                    args.raw = str(f)
                    return Session(lc, args)
        except Fail as e:
            log(f"{h.name}: {e}")
        lc.close()
    path = paths[0] if paths else None
    if path is None:
        path = ask_photo()
        if path is None:
            return None
        path = project_photo(path)
    elif len(paths) > 1:
        log(f"{len(paths)} files given, none selected in an app that answers: the first one opens")
    log(f"on its own: {path} (answering: {', '.join(h.name for h in hosts) or 'neither LightCraft nor Chromaforge'})")
    return Session(None, args, path)


def shortcut_opens_panel():
    """Whether the app's Ctrl+Shift+X opens the panel, else the window: "Ctrl+Shift+X opens the panel" in the window's
    menu. On by default on Windows, where the panel is attached to the app's window; elsewhere it is an ordinary
    window beside it, so the window stays the default there."""
    return bool(setting("shortcut_panel", system.system() == "windows"))


def shortcut_panel_host(args):
    """The app that started AI Remove on its selection (its external editor: Ctrl+Shift+X), whose panel opens next to
    it — when shortcut_opens_panel. None for a file opened on its own (no app has it selected) or without a file (the
    Start menu): the window, as before."""
    if not args.files or not shortcut_opens_panel():
        return None
    paths = [project_photo(p) for p in args.files]
    for h in answering_hosts(args):
        lc = LC(host=h)
        try:
            if selected_file(lc, paths) is not None:
                return h
        except Fail as e:
            log(f"{h.name}: {e}")
        finally:
            lc.close()
    return None


def panel_link(host):
    """Where the panel open next to that app says how to reach it: its port and token (panel.Panel.listen)."""
    return ROOT / "work" / f"panel-{host.key}.json"


def show_panel(host, tab=None):
    """The panel already open next to that app, asked to come forward, on that tab if one is given: True when it said
    yes (this launch then ends, and the models stay loaded once), else False (none open, or one that went away without
    removing its file)."""
    try:
        d = json.loads(panel_link(host).read_text(encoding="utf-8"))
        # a panel that is open accepts at once; a refused port takes Windows 2 s to say so (a panel that went away)
        with socket.create_connection(("127.0.0.1", int(d["port"])), timeout=0.5) as c:
            c.settimeout(2)
            c.sendall((json.dumps({"token": d["token"], "do": "show", "tab": tab}) + "\n").encode())
            return c.makefile(encoding="utf-8").readline().strip() == "ok"
    except (OSError, ValueError, KeyError, TypeError):
        return False


def reopen(path):
    """AI Remove again, on another photo (the window's "Open photo…"): a new process, so the models and the GPU
    memory of this one go with it."""
    exe = Path(sys.executable)
    if system.system() == "windows" and exe.name.lower() == "python.exe" and exe.with_name("pythonw.exe").exists():
        exe = exe.with_name("pythonw.exe")  # no console window
    flags = {"creationflags": 0x00000008 | 0x00000200} if system.system() == "windows" else {"start_new_session": True}
    subprocess.Popen([str(exe), str(Path(__file__).resolve()), str(path)], close_fds=True, **flags)


# ------------------------------------------------------------------------------------------------ import into LightCraft
def import_stacked(lc, pid, info, out_path, drop=()):
    """The result imported, stacked on the original with its development, without the masks that were only the
    selection ("Remove…", and `drop`: the names of the masks the panel used). The other masks are given to it as they
    are, not pasted: LightCraft from 0.24 makes pasted Object and Describe masks again with SAM 3, later, and refuses
    the ones without a click ("Split into masks" makes those)."""
    res = lc.one("library.import", {"paths": [str(out_path)], "mode": "add"})
    # a file at a path that was deleted from the library before comes back from Recently Deleted as "restored"
    ids = (res.get("imported") or []) + (res.get("restored") or []) + (res.get("duplicates") or [])
    ids = [(i.get("id") or i.get("existing")) if isinstance(i, dict) else i for i in ids]
    if not ids:
        raise Fail(_("import failed: {result}", result=res))
    nid = ids[0]
    masks = [m for m in lc.one("photo.inspect", {"id": pid})["develop"].get("masks") or []
             if not (m.get("name", "").strip().lower().startswith(MASK_PREFIXES) or m.get("name") in drop)]
    steps = [{"command": "photo.reload", "params": {"ids": [nid]}},
             {"command": "library.select", "params": {"ids": [pid], "active": pid}},
             {"command": "develop.copy", "params": {"groups": PASTED_GROUPS}},
             {"command": "library.select", "params": {"ids": [nid], "active": nid}},
             {"command": "develop.paste", "params": {}},
             {"command": "develop.merge", "params": {"settings": {"masks": masks}, "label": "AI Remove"}}]
    # else the result would show the photo undeveloped, or without its masks' adjustments
    must(lc, steps, "develop.copy", "develop.paste", "develop.merge")
    # same albums as the original, so the new version shows up where the user is looking (smart albums refuse
    # additions and fill themselves; --keep-going lets those fail quietly)
    meta = [{"command": "album.addPhotos", "params": {"id": a, "ids": [nid]}} for a in info.get("albums") or []]
    if info.get("rating"):
        meta.append({"command": "photo.rate", "params": {"rating": info["rating"], "ids": [nid]}})
    if info.get("flag") == "pick":
        meta.append({"command": "photo.pick", "params": {"ids": [nid]}})
    refused(lc, [{"command": "library.select", "params": {"ids": [nid], "active": nid}}] + meta +
            [{"command": "stack.group", "params": {"ids": [pid, nid], "top": nid, "collapsed": False}},
             {"command": "library.select", "params": {"ids": [nid], "active": nid}}])
    return nid


def unique_path(p):
    p = Path(p)
    if not p.exists():
        return p
    for n in range(2, 100):
        q = p.with_name(f"{p.stem}-{n}{p.suffix}")
        if not q.exists():
            return q
    raise Fail(_("too many AIRemove files for this photo"))


# ------------------------------------------------------------------------------------------------ timings
WORK_DAYS = 14  # a session's folder in work/ (a full-size copy of its photo, its areas, its variants) is kept this long


def clean_work(folder, keep=None, days=WORK_DAYS):
    """The session folders in `folder` (work/: <photo>-YYYYMMDD-HHMMSS) not changed for `days` removed; `keep`, the
    session's own, never. What matters of them is in the project next to each photo; an old one only lets a result
    made before projects existed be adopted with its exact variants (Session._work_areas)."""
    cutoff = time.time() - days * 86400
    for d in sorted(folder.iterdir()) if folder.is_dir() else []:
        try:
            if (d != keep and d.is_dir() and re.fullmatch(r".+-\d{8}-\d{6}", d.name)
                    and d.stat().st_mtime < cutoff):
                shutil.rmtree(d)
                log(f"work: {d.name} removed (not used for {days} days)")
        except OSError as e:  # in use (another AI Remove on that photo), or half removed: next time
            log(f"work: {d.name} not removed ({e})")


UPDATE_EVERY = 24 * 3600  # s: GitHub is asked about a new version at most this often


def update_available():
    """(version, release page) when GitHub has a newer AI Remove than this one, else None. Asked at most once a day
    (the answer is remembered in work/settings.json); off with "update_check": false there, or AIREMOVE_NO_UPDATE_CHECK
    in the environment."""
    if os.environ.get("AIREMOVE_NO_UPDATE_CHECK") or setting("update_check", True) is False:
        return None
    seen = setting("update_seen") or {}
    if time.time() - float(seen.get("t", 0)) > UPDATE_EVERY:
        got = system.latest_release()
        seen = {"t": time.time(), "version": got[0], "url": got[1]} if got else dict(seen, t=time.time())
        remember("update_seen", seen)
    v = seen.get("version")
    if v and system.version_tuple(v) > system.version_tuple(system.VERSION):
        return v, seen.get("url") or system.RELEASES
    return None


# ------------------------------------------------------------------------------------------------ removals


def engine_holder():
    """Where the models are kept once loaded: one for all the photos a process works on."""
    return holder.EngineHolder(ENGINES, log, measured)


def _held(attr):
    """A Session's attribute that is its holder's: self.flux, self.sam..."""
    return property(lambda s: getattr(s.holder, attr), lambda s, engine: setattr(s.holder, attr, engine))


class Session(Areas, Fills):
    """Everything for one photo: the export from LightCraft (or Chromaforge: self.lc.host), the removals, the
    engines, writing the result. self.raw is the photo's data, a RAW's or a picture's (open_source); dng_path /
    dng_id: the result, a DNG for a RAW, a picture in the original's format for a picture."""

    def __init__(self, lc, args, path=None, held=None):
        """lc None: a photo on its own (path), read through lightcraft-cli or as it is; the result is written next to
        it only. held: the models loaded (holder.EngineHolder), shared with other photos' Sessions; None: its own."""
        self.lc, self.args = lc, args
        self.standalone, self.file = lc is None, path
        # the app's name in the window: the one the photo is in, or (on its own) the one whose command line reads RAWs
        self.app = lc.name if lc is not None else (system.host_cli()[0] or system.LIGHTCRAFT).name
        self.raw = self.info = None
        self.holder = held if held is not None else engine_holder()
        self.removals, self.next_id = [], 1
        self.seed = int(time.time()) % 100000
        self.stop = threading.Event()  # set by the window's Stop: generations end at their next step (Stopped)
        self._proj_lock = threading.Lock()
        # a project file that cannot be saved: said once per new error, where the user is (the window, the panel)
        self.on_project_error, self.project_error = None, None
        self._area_lock = threading.RLock()  # the working sensor data and the areas rendered from it
        self._work_cfa, self._work_key = None, None
        self.dng_path, self.dng_id, self.restored = None, None, None
        self.project_rev = None  # the project's version this Session read or wrote last (project.save)
        self.safe, self.written = {}, {}  # picks(): when the photo was read or last saved; in the result written here
        self.kept = ()  # state(): in the project
        # the panel draws over the app's view, which has the photo's lens corrections: the photo is exported with them
        # too (work/lens.png, for the optics in lens_optics) and the warp measured from it (LensWarp, kept in lens)
        self.want_lens, self.lens_optics, self.lens = False, None, None

    # -------------------------------------------------------------- photo
    def find(self):
        """Which photo (and any "Rimuovi" masks made in LightCraft). Quick; fails early with a clear message."""
        if self.standalone:
            self.pid, self.info, self.targets, self.prompt = None, standalone_info(self.file), [], ""
        else:
            self.pid, self.info, self.targets, self.prompt = find_photo(self.lc, self.args)
        self.src_path = Path(self.info["source"]["path"])
        log(f"{self.info['file_name']} (id {self.pid}) | maschere: {', '.join(m['name'] for m in self.targets)}"
            + (f" | prompt: {self.prompt}" if self.prompt else ""))

    def prepare(self):
        """From LightCraft (or, on its own, lightcraft-cli or the picture itself): base.png (whole uncropped photo as
        developed: what the window shows and where the selection is made), the photo's data (open_source), the
        Rimuovi masks if any (self.init_mask)."""
        lc = self.lc
        if self.info is None:
            self.find()
        self.work = ROOT / "work" / f"{self.src_path.stem}-{time.strftime('%Y%m%d-%H%M%S')}"
        self.work.mkdir(parents=True, exist_ok=True)
        threading.Thread(target=clean_work, args=(ROOT / "work", self.work), daemon=True).start()
        if self.standalone:
            self.init_mask, self.lum_e, dng = extract_headless(self.src_path, self.work)
        else:
            if self.targets:
                wait_sam(lc)
            optics = self.info["develop"].get("optics") or {}
            lens_png = str(self.work / "lens.png") if self.want_lens and lens_moves(optics) else None
            self.init_mask, self.lum_e, dng = extract(lc, self.pid, self.info, self.targets, self.work, lens_png)
            self.lens_optics = dict(optics) if lens_png else None
        self.base = Image.open(self.work / "base.png").convert("RGB")
        self.base_arr = np.asarray(self.base)
        self.raw = open_source(dng)
        self.t, score = match_orientation(self.raw.preview_lum(), self.lum_e)
        self.gain = self.raw.global_gain()  # one render space for every removal
        __, __, h, w = self.raw.frame
        __, ow = apply_t(np.zeros((h, w), bool), self.t).shape
        self.base_scale = self.base.width / ow
        log(f"orientation {self.t} (corr {score:.2f}) | gain {self.gain:.2f}")
        self.restore()
        self.remember_saved()
        self.remember_project()

    # -------------------------------------------------------------- project file (all patches, next to the raw)
    def restore(self):
        """Reopen the photo's project: every removal with its variants and choice, as it was left. Without a project,
        a result made before projects existed (<stem>-AIRemove*.dng) is adopted."""
        res = project.load(self.src_path, log, self.raw.cfa.shape[:2])
        if res is None:
            self.adopt_legacy()
            return
        meta, items = res
        self.project_rev = meta.get("rev")
        bw, bh = self.base.size
        for e, sel, area, variants, light in items:
            if sel.shape != (bh, bw):  # base.png came out at another size: same frame, rescale the selection
                sel = np.asarray(Image.fromarray(sel.astype(np.uint8) * 255).resize((bw, bh), Image.NEAREST)) > 127
            r = Removal(e["id"], sel)
            r.box, r.reg_mask = tuple(e["box"]), area
            r.counts = {m: n for m, n in (e.get("counts") or {}).items() if n}  # 1.9 kept a 0 for one stopped
            r.user_picked = bool(e.get("user_picked"))
            r.hints = [str(h) for h in e.get("hints") or []]
            r.gain = e.get("gain") or self.gain
            r.light, r.reflection = light, light is not None
            r.fill = bool(e.get("fill"))
            r.mask_name = e.get("mask_name")
            for label, im, data, hole in variants:
                r.candidates.append((label, im))
                if data is not None:
                    r.png[label] = data
                if hole is not None and hole.shape == area.shape:
                    r.holes[label] = hole
            r.chosen = e.get("chosen") if variants else None
            if r.chosen is not None and not 0 <= r.chosen < len(r.candidates):
                r.chosen = len(r.candidates) - 1
            if light is not None:  # a reflection removal: its one result, at its strength — a project saved before
                # the slider has a variant per strength (OLD_REFLECTION_STRENGTHS), the chosen one's is its strength
                k = reflection_variant(r.chosen_label()) or 1
                r.strength = float(e.get("strength", OLD_REFLECTION_STRENGTHS[(k - 1) % len(OLD_REFLECTION_STRENGTHS)]))
                r.candidates = [(label, im) for label, im in r.candidates if reflection_variant(label)][:1]
                r.chosen = 0 if r.candidates else None
            # shown from its variants; its area is rendered (with the earlier removals applied, as when it was made)
            # only when it is needed: more variants, Full detail, the DNG (Removal.src) — a reflection removal's never
            # at full size: it is shown from a half-size one (_reflection_area) and its light, the DNG gets its light
            self._masks(r)
            r._load = self._load_area
            self._place(r)
            if light is not None and r.candidates:
                r.candidates = [(r.candidates[0][0], self._reflection_result(r, r.candidates[0][0]))]
            self.removals.append(r)
        self.next_id = max([meta.get("next_id", 1)] + [r.id + 1 for r in self.removals])
        d = meta.get("dng") or {}
        self.dng_path = self.result_named(d.get("path"))
        if self.dng_path is not None:  # its id in the app only for the file it was made from (not a copied folder's)
            self.dng_id = d.get("id") if same_file(d["path"], self.dng_path) else None
        self.restored = meta
        log(f"project reopened: {len(self.removals)} removals, saved {meta.get('saved')}"
            + (f", result {self.dng_path.name}" if self.dng_path else ""))

    # -------------------------------------------------------------- saved or not
    def picks(self):
        """What the photo shows now: {removal's id: (its chosen variant's label, its strength)}."""
        return picks_of(self.removals)

    def remember_saved(self):
        """What the photo shows now is safe, in its project or its result."""
        self.safe = self.picks()

    def unsaved(self):
        """Whether the photo shows something its last save (or its project, reopened) does not have — or no longer
        shows a removal the saved result still has."""
        now = self.picks()
        return now != self.safe and (bool(now) or self.dng_path is not None and self.dng_path.exists())

    def can_save(self):
        """Whether a save has something to write: a chosen variant, or a result to bring back to the photo as it was."""
        return bool(self.picks()) or self.unsaved()

    def state(self):
        """All that the project holds of the removals, to tell whether they changed."""
        return tuple((r.id, tuple(c[0] for c in r.candidates), r.chosen, getattr(r, "strength", None))
                     for r in self.removals if not r.deleted)

    def remember_project(self):
        """The project has everything made here: the photo can be let go and read again (Panel.let_go)."""
        self.kept = self.state()

    def in_project(self):
        return self.kept == self.state()

    def result_named(self, path):
        """The project's result, by its name, next to the photo, as write_all names it (<stem>-AIRemove[-N] and the
        result's extension); None when there is no such file. A folder copied elsewhere with its project saves into
        its own result, and a project can never send a save to another file."""
        name = re.split(r"[\\/]", path)[-1] if isinstance(path, str) else ""
        suffix = ".dng" if isinstance(self.raw, RawDNG) else self.src_path.suffix
        if not re.fullmatch(rf"{re.escape(self.src_path.stem)}-AIRemove(-\d+)?{re.escape(suffix)}", name, re.I):
            return None
        p = self.src_path.with_name(name)
        return p if p.is_file() else None

    # -------------------------------------------------------------- results made before projects existed
    def adopt_legacy(self):
        """The newest <stem>-AIRemove*.dng next to the raw becomes this project's result: each changed area of its
        sensor data becomes a removal. Its variants are recovered from the work folder when they are still there
        (and the chosen one recognised), otherwise the area as saved in the DNG is the variant "Previous".
        RAWs only: pictures came after projects."""
        if not isinstance(self.raw, RawDNG):
            return
        cands = sorted(self.src_path.parent.glob(f"{glob.escape(self.src_path.stem)}-AIRemove*.dng"),
                       key=lambda p: p.stat().st_mtime, reverse=True)
        cands = [p for p in cands if re.fullmatch(rf"{re.escape(self.src_path.stem)}-AIRemove(-\d+)?", p.stem)]
        if not cands:
            return
        path = cands[0]
        try:
            old = RawDNG(str(path))
        except Exception as e:
            log(f"{path.name}: unreadable ({e}), not adopted")
            return
        try:
            if old.cfa.shape != self.raw.cfa.shape:
                return
            y0, x0, h, w = self.raw.frame
            diff = np.zeros(self.raw.cfa.shape, bool)
            diff[y0:y0 + h, x0:x0 + w] = old.cfa[y0:y0 + h, x0:x0 + w] != self.raw.cfa[y0:y0 + h, x0:x0 + w]
            if diff.sum() < 50 or diff.sum() > 0.2 * h * w:  # nothing changed / not a result of this photo
                return
            # one removal per group of changes: parts closer than ~60 px (one old area) stay together
            f = 8
            H0, W0 = diff.shape
            small = np.zeros((-(-H0 // f), -(-W0 // f)), bool)
            pad = np.zeros((small.shape[0] * f, small.shape[1] * f), bool)
            pad[:H0, :W0] = diff
            small = pad.reshape(small.shape[0], f, small.shape[1], f).any(axis=(1, 3))
            lab_s, n = ndi.label(ndi.binary_dilation(small, iterations=8))
            lab = np.repeat(np.repeat(lab_s, f, axis=0), f, axis=1)[:H0, :W0]
            work_areas = self._work_areas()
            for k in range(1, n + 1):
                part = diff & (lab == k)
                if part.sum() < 50:
                    continue
                r = self._adopt_area(part, old, work_areas)
                self.removals.append(r)
                self._work_cfa, self._work_key = None, None
        finally:
            old.close()
        if not self.removals:
            return
        self.dng_path, self.dng_id = path, self._photo_id(path)
        self.save_project()
        log(f"adopted {path.name}: {len(self.removals)} removals ("
            + ", ".join(f"#{r.id} {len(r.candidates)} variant(s)"
                        for r in self.removals) + ")")

    def _work_areas(self):
        """Areas saved by earlier runs on this photo: (src path, mask path, [(label, variant path)])."""
        out = []
        for d in sorted((ROOT / "work").glob(f"{glob.escape(self.src_path.stem)}-*"), key=lambda p: p.stat().st_mtime,
                        reverse=True):
            for srcp in sorted(d.glob("r*_src.png")):
                rid = srcp.name.split("_")[0]
                maskp = d / f"{rid}_mask.png"
                vs = []
                for f in sorted(d.glob(f"{rid}_*.png"), key=lambda p: p.stat().st_mtime):
                    tag = f.stem.split("_", 1)[1]
                    if tag in ("src", "mask", "chosen"):
                        continue
                    m = re.fullmatch(r"(LaMa|SDXL|FLUX)(\d*)", tag)
                    if m:
                        vs.append((m.group(1) + (f" {m.group(2)}" if m.group(2) else ""), f))
                if maskp.exists() and vs:
                    out.append((srcp, maskp, vs))
        return out

    def _adopt_area(self, part, old, work_areas):
        """A removal for the changed sensor pixels `part` of the old result."""
        y0, x0, h, w = self.raw.frame
        ys, xs = np.nonzero(part)
        cy, cx = (ys.min() + ys.max()) // 2, (xs.min() + xs.max()) // 2
        for srcp, maskp, vs in work_areas:  # the exact area of an earlier run, found by matching its image
            src = np.asarray(Image.open(srcp).convert("RGB")).astype(np.int16)
            side = src.shape[0]
            if side < ys.max() - ys.min() or side < xs.max() - xs.min():
                continue
            q = pattern_size(self.raw)
            pad = 8 * q  # a multiple of q: the search steps by q and must hit offset `pad`
            by0 = int(np.clip(cy - side // 2 - pad, y0, y0 + h - side - 2 * pad)) // q * q
            bx0 = int(np.clip(cx - side // 2 - pad, x0, x0 + w - side - 2 * pad)) // q * q
            big, _ = self.raw.render((by0, by0 + side + 2 * pad, bx0, bx0 + side + 2 * pad), self.gain)
            big = (big * 255).round().astype(np.int16)
            area = np.asarray(Image.open(maskp).convert("L")) > 127
            keep = ~ndi.binary_dilation(area, iterations=6)
            best = None
            for dy in range(0, 2 * pad + 1, q):
                for dx in range(0, 2 * pad + 1, q):
                    pt = big[dy:dy + side:6, dx:dx + side:6]
                    k = keep[::6, ::6]
                    mad = float(np.abs(pt - src[::6, ::6])[k].mean())
                    if best is None or mad < best[0]:
                        best = (mad, dy, dx)
            if best is None or best[0] > 3.0:
                continue
            box = (by0 + best[1], by0 + best[1] + side, bx0 + best[2], bx0 + best[2] + side)
            # the old DNG must be one of this run's variants (same place is not enough: another run may have
            # worked on the same object); compared lightly blurred, past the sensor noise
            saved, _ = old.render(box, self.gain)
            saved = ndi.gaussian_filter((saved * 255).astype(np.float32), (1.5, 1.5, 0))
            src_im = Image.fromarray(src.astype(np.uint8))
            mask_im = Image.fromarray((area * 255).astype(np.uint8))
            ims = [Image.open(fp).convert("RGB") for _, fp in vs]
            errs = [float(np.abs(ndi.gaussian_filter(np.asarray(Image.composite(im, src_im, mask_im), np.float32),
                                                     (1.5, 1.5, 0)) - saved)[area].mean()) for im in ims]
            if min(errs) > 4.0:
                continue
            r = Removal(self.next_id, self._sensor_to_base(part))
            self.next_id += 1
            r.box, r.reg_mask, r.gain = box, area, self.gain  # those runs rendered with the global gain
            for (label, _), im in zip(vs, ims):
                r.candidates.append((label, im))
                kind = label.split()[0].lower()
                if len(label.split()) > 1:
                    r.counts[kind] = max(r.counts.get(kind, 0), int(label.split()[1]))
            r.chosen, r.user_picked = int(np.argmin(errs)), True
            self._init_area(r)
            log(f"  #{r.id}: area found in {srcp.parent.name} ({len(vs)} variants, chosen {r.chosen_label()}, "
                f"error {min(errs):.1f})")
            return r
        # no earlier area: the result itself is the only variant
        r = Removal(self.next_id, self._sensor_to_base(ndi.binary_dilation(part, iterations=2)))
        self.next_id += 1
        _, r.box, r.reg_mask = plan_region(self.raw, r.mask_e, self.lum_e, self.t)
        _, r.gain = self.raw.render(r.box)  # this area's own gain (no clipped highlights)
        saved, _ = old.render(r.box, r.gain)
        r.candidates.append(("Previous", Image.fromarray((saved * 255).round().astype(np.uint8))))
        r.chosen, r.user_picked = 0, True
        self._init_area(r)
        log(f"  #{r.id}: previous result (its variants are gone)")
        return r

    def _sensor_to_base(self, m):
        """Bool mask over the CFA array -> the same pixels in base.png."""
        y0, x0, h, w = self.raw.frame
        o = apply_t(m[y0:y0 + h, x0:x0 + w], self.t)
        im = Image.fromarray(np.ascontiguousarray(o).astype(np.uint8) * 255).resize(self.base.size, Image.BILINEAR)
        return np.asarray(im) > 64

    def _photo_id(self, path):
        """LightCraft's id for a file: looked for in the original's stack."""
        for i in ((self.info.get("stack") or {}).get("photos") or []):
            try:
                p = self.lc.one("photo.inspect", {"id": i}).get("source", {}).get("path", "")
            except Fail:
                continue
            if same_file(p, path):
                return i
        return None

    def save_soon(self):
        """save_project in the background; the process does not end before it is written."""
        UNFINISHED.begin()

        def run():
            try:
                self.save_project()
            finally:
                UNFINISHED.end()
        threading.Thread(target=run, daemon=True).start()

    @not_cut
    def save_project(self):
        with self._proj_lock:
            try:
                state = self.state()
                other = project.save(self)
                self.project_error, self.kept = None, state
                if other is not None:  # the photo is open in another window or panel too, which saved meanwhile
                    log(f"project changed by another AI Remove: that version kept as {other.name}")
                    if self.on_project_error is not None:
                        self.on_project_error(_("This photo's removals were changed in another AI Remove window too: "
                                                "that version is kept as {file}", file=other.name))
            except Exception as e:  # the removals stay in memory, and the next change saves again
                log(f"ERROR saving the project: {e!r}")
                if repr(e) != self.project_error and self.on_project_error is not None:
                    self.on_project_error(_("{file} could not be saved ({error}): the removals stay here, and it is "
                                            "saved again at the next change",
                                            file=project.path_for(self.src_path).name, error=e))
                self.project_error = repr(e)

    # -------------------------------------------------------------- output
    def left_out_note(self):
        """What the photo's file has and its result does not (ImageFile.left_out), to add to "saved"; "" if nothing."""
        lost = getattr(self.raw, "left_out", None)
        return " · " + _("without {what}", what=", ".join(lost)) if lost else ""

    @property
    def out_format(self):
        """What the result is: 'DNG' for a RAW, else the picture's own format ('JPEG', 'PNG', ...)."""
        path = getattr(self, "src_path", None) or self.file
        return (imagefile.format_of(path) if path else None) or "DNG"

    @not_cut
    def write_all(self):
        """The photo with every removal's chosen fill, always into the same <stem>-AIRemove.dng (a picture: .jpg,
        .png… as the original): created, stacked and given the original's development the first time; afterwards
        rewritten and reloaded in LightCraft (its own edits kept). A photo opened on its own: only written next to it.
        The project file is saved with it. Returns (path, photo id, updated?)."""
        rs = [r for r in self.removals if not r.deleted and r.chosen is not None]
        if not rs and not self.unsaved():
            raise Fail(_("No removal to save."))
        for r in rs:  # the areas of a reopened project, rendered now: not part of the save's time
            self.ensure_area(r)
        t0 = time.time()
        picks = picks_of(rs)  # what is written: a variant chosen while it is, is not saved
        cfa = self.working_cfa()
        update = self.dng_path is not None and self.dng_path.exists()
        suffix = ".dng" if isinstance(self.raw, RawDNG) else self.src_path.suffix
        out = (self.dng_path if update else
               unique_path(self.src_path.with_name(f"{self.src_path.stem}-AIRemove{suffix}")))
        tmp = out.with_name(f"{out.stem}.{os.getpid()}.tmp{out.suffix}")  # this process's, as the project's
        try:
            self.raw.write_cfa(str(tmp), cfa, [r.box for r in rs])
            if isinstance(self.raw, RawDNG):  # the app's DNG export has no EXIF: the original's, back in (exifcopy)
                try:
                    log(f"EXIF from {self.src_path.name}: " + exifcopy.copy_exif(self.src_path, tmp))
                except Exception as e:  # the metadata never costs the save
                    log(f"EXIF not copied from {self.src_path.name}: {e!r}")
            try:
                system.replace_file(tmp, out)
            except PermissionError:
                raise Fail(_("{file} is locked by another program: close it and save again.", file=out.name))
        finally:
            tmp.unlink(missing_ok=True)  # left only when the save failed
        noise = (f" | rumore sensore var={self.raw.cached_noise()[0]:.2f}*S+{self.raw.cached_noise()[1]:.0f}"
                 if isinstance(self.raw, RawDNG) else "")
        log(f"{'updated' if update else 'written'} {out} | removals: "
            + ", ".join(f"#{r.id} {r.chosen_label()}" for r in rs) + noise)
        if self.standalone:  # on its own: the file only; a LightCraft id from an earlier save stays for the next one
            nid = self.dng_id
            log("saved next to the original (opened on its own: not imported into an app)")
        else:
            try:
                nid = self._to_lightcraft(out, update, [r.mask_name for r in rs if r.mask_name])
            except BaseException:  # the file is written: still the photo's result, rewritten and imported next save
                self.dng_path = out
                self.save_project()
                raise
        self.dng_path, self.dng_id = out, nid
        self.safe = self.written = picks
        self.save_project()
        measured("save", time.time() - t0)
        return out, nid, update

    def _to_lightcraft(self, out, update, drop=()):
        """The result just written, in LightCraft: reloaded where it already is, else imported and stacked (without
        the masks named in drop: the panel's selections). Its id."""
        nid = None
        if update and self.dng_id:
            try:
                inf = self.lc.one("photo.inspect", {"id": self.dng_id})
                nid = self.dng_id if same_file(inf["source"]["path"], out) and not inf.get("deleted") else None
            except Fail:
                nid = None
        if nid is not None:
            must(self.lc, [{"command": "photo.reload", "params": {"ids": [nid]}},
                           {"command": "library.select", "params": {"ids": [nid], "active": nid}}], "photo.reload")
            log(f"reloaded in {self.lc.name} (id {nid})")
        else:
            nid = import_stacked(self.lc, self.pid, self.info, out, drop=drop)
            log(f"imported into {self.lc.name} (id {nid}), stacked with the original, same development")
        return nid

    def close(self):
        if self.raw is not None:
            self.raw.close()
            self.raw = None


for _a in ["sam", *ENGINE_ATTRS.values()]:
    setattr(Session, _a, _held(_a))
del _a


def check():
    """--check: what this install has and whether it can reach LightCraft and Chromaforge, as JSON (the installer and
    the MCP server read it). The top-level port / lightcraft_* / lightcraft keys are LightCraft's, as before
    Chromaforge; "apps" has both."""
    __, cli = system.host_cli()
    rep = {"version": system.VERSION, "os": system.system(), "python": sys.version.split()[0], "root": str(ROOT),
           "port": system.LIGHTCRAFT.port(), "lightcraft_settings": str(system.LIGHTCRAFT.config_dir()),
           "lightcraft_cli": " ".join(cli or []) or None,  # RAWs opened on their own: read with it
           "heic": imagefile.heif_available(), "apps": {}}  # HEIC pictures: pillow-heif
    for h in system.HOSTS:
        cli_h = h.cli()
        a = rep["apps"][h.key] = {"name": h.name, "app": h.app(), "cli": " ".join(cli_h or []) or None,
                                  "program": h.names_now().exe, "chosen": h.chosen() or None,
                                  "running": h.running(), "port": h.port(), "variable": h.var("CONTROL_PORT"),
                                  "settings": str(h.config_dir())}
        if h.clash():  # Chromaforge 26.45 on LightCraft's port: set it up again (installer, Settings window)
            a["clash"] = h.clash().key
        if not h.answers():
            a["connected"] = False
            continue
        lc = LC(host=h)
        try:
            sel = lc.state().get("selection") or {}
            a.update(connected=True, active_photo=sel.get("active"), selected=len(sel.get("ids") or []))
        except Fail as e:
            a.update(connected=False, error=str(e).splitlines()[0])
        finally:
            lc.close()
    lc_rep = rep["apps"]["lightcraft"]
    rep["lightcraft"] = ({k: lc_rep[k] for k in ("connected", "active_photo", "selected")} if lc_rep.get("connected")
                         else {"connected": False,
                               "error": lc_rep.get("error") or str(LC()._not_running(OSError())).splitlines()[0]})
    try:
        import torch
        rep["torch"] = torch.__version__
        rep["device"], rep["gpu"] = system.gpu_summary()
    except Exception as e:
        rep["torch_error"] = f"{type(e).__name__}: {e}"
    rep["models"] = engines.available()
    rep["model_folders"] = engines.model_folders()  # parts used from the user's own folders (the rest: models/)
    rep["usable_models"] = [m for m in ENGINES if engines.usable(m, rep.get("device", "cpu"))]
    print(json.dumps(rep, indent=1))  # ASCII (a path's accent as è): read back right whatever the code page
    return 0


def auto(args):
    """--auto MODEL[N]: no window. The photo's "Rimuovi" masks removed with MODEL, as the window's "Remove selection":
    far-apart parts each in a removal of its own (split_selection); variant N (default 1) of each is the one used; the
    result is written and stacked like "Salva in LightCraft". --shadow: the object's shadow and reflection are added to
    the selection first ("Includi l'ombra"). A reflection model (dai) takes the reflection away from the masks as one
    removal, or from the whole photo when it has none; its N is the strength in percent, 0 to 150 (default 75: dai100
    takes all of what DAI found away). "fill" draws the mask's prompt ("Remove: a wooden bench") into the masks, as one
    removal ("Draw something new"). Prints a JSON line."""
    m = re.fullmatch(rf"({'|'.join(list(ENGINES) + list(RETIRED))})(\d*)", args.auto.strip().lower())
    if not m:
        raise Fail(_("--auto: {models}, optionally the number of the variant to use (e.g. sdxl2)",
                     models=" | ".join(ENGINES)))
    model, pick = RETIRED.get(m.group(1), m.group(1)), max(1, int(m.group(2) or 1))
    strength = None
    if model in REFLECTION_MODELS:  # dai75: the strength, in percent
        strength = int(m.group(2)) / 100 if m.group(2) else engines.mf.REFLECTION_STRENGTH
        pick = 1
    if model != "lama" and not engines.usable(model, engines.device()):
        raise Fail(_("{model} is not installed or does not run on this computer (see --check)", model=MODELS[model]))
    s = Session(LC(host=host_for(args)), args)
    try:
        s.prepare()
        reflection, draw = model in REFLECTION_MODELS, model in DRAW_MODELS
        if s.init_mask is None and not reflection:
            raise Fail(_("--auto needs a \"Remove\" mask on the photo in {app} (e.g. an Object mask renamed "
                         "\"Remove\", or \"Remove: old wooden door\" to guide the fill)", app=s.lc.name))
        if draw and not s.prompt:
            raise Fail(_("--auto fill draws what the mask's name says: rename it \"Remove: <what to draw, in "
                         "English>\" (e.g. \"Remove: a wooden bench\")"))
        sel = s.init_mask if s.init_mask is not None else np.ones(s.base_arr.shape[:2], bool)
        if getattr(args, "shadow", False) and not (reflection or draw):
            shadow = s.find_shadow(sel)
            if shadow is not None:
                sel = sel | shadow
        made = []
        # far-apart parts: removals of their own, one after another (a reflection's: one, it is light over all of it;
        # something new drawn: one, the selection is its shape)
        for part in [sel] if reflection or draw else split_selection(sel, s.base_scale):
            r = s.new_removal(part, reflection=reflection, draw=draw)
            if model == "lama":
                s.run_lama(r)
                pick = 1
            else:
                for __ in range(pick):
                    s.run_model(r, model, s.prompt)
            if strength is not None:
                s.set_strength(r, strength)
            r.chosen, r.user_picked = pick - 1, True
            made.append(r)
        s.save_project()
        out, nid, update = s.write_all()
        # "dng": the result for any photo (its name since before pictures), "file" the same; "removal" / "variant":
        # the first part's (from before selections were split), "removals": every part's
        print(json.dumps({"ok": True, "app": s.lc.host.key, "dng": str(out), "file": str(out), "photo_id": nid,
                          "updated": update,
                          "removal": made[0].id, "removals": [r.id for r in made],
                          "variant": variant_text(made[0], made[0].chosen_label()),
                          "project": str(project.path_for(s.src_path))}), flush=True)
    finally:
        s.close()
    return 0


def main():
    ap = argparse.ArgumentParser(description="AI Remove for LightCraft and Chromaforge")
    ap.add_argument("files", nargs="*", metavar="photo",
                    help="a photo (RAW, JPEG, PNG, TIFF, WebP, HEIC, AVIF) or its .airemove project: the one the app "
                         "passes (its external editor; Chromaforge passes every selected photo, the active one opens), "
                         "or any file, opened on its own")
    ap.add_argument("--app", choices=[h.key for h in system.HOSTS],
                    help="the app to work in (default: the one that answers; both: the one with an active photo)")
    ap.add_argument("--id", type=int, help="photo id in the app (default: the active photo)")
    ap.add_argument("--variants", type=int, default=None, help="variants per removal (window default: last used)")
    ap.add_argument("--auto", help=f"no window: {' | '.join(ENGINES)}[N] on the photo's Rimuovi masks")
    ap.add_argument("--shadow", action="store_true", help="--auto: remove the object's shadow and reflection too")
    ap.add_argument("--check", action="store_true", help="print a JSON report and exit")
    ap.add_argument("--settings", action="store_true",
                    help="the Settings window: where LightCraft's and Chromaforge's programs and AI Remove's models "
                         "are, the apps' control channel, external editor and shortcut")
    ap.add_argument("--panel", action="store_true",
                    help="the panel next to the app's window, on its active photo and its masks (what the app's "
                         f"{SHORTCUT} opens, unless turned off in the window's menu); one per app: a second one "
                         "brings the open one forward")
    ap.add_argument("--tab", choices=["remove", "fill", "reflect"],
                    help="the tab the panel or the window opens on (what the entries in Chromaforge's Photo > Edit In "
                         "menu give; default: the panel's Remove, the window's last one)")
    args = ap.parse_args()
    args.raw = args.files[0] if args.files else None
    if args.check:
        return check()
    if args.settings:
        import settings
        return settings.run()
    # the panel: --panel, or the app's Ctrl+Shift+X on its selection. One per app: if it is open, it comes forward
    # and this launch ends — before the log is emptied, which is the open panel's
    host = None
    if args.panel:
        host = host_for(args)
    elif not args.auto and args.id is None:
        host = shortcut_panel_host(args)
    if host is not None:
        args.app = host.key
        if show_panel(host, args.tab):
            log(f"a new launch from {host.name}: the panel open next to it comes forward")
            return 0
    LOG_FILE.write_text("", encoding="utf-8")
    log(f"AI Remove {system.VERSION} started ({system.system()})",
        f"(files: {', '.join(args.files)})" if args.files else "")
    if args.auto:
        return auto(args)
    if host is not None:
        import panel
        return panel.run(args)
    session = open_session(args)
    if session is None:  # no photo chosen
        log("no photo chosen")
        return 0
    import ui
    return ui.run(session, args)


def _quiet_streams():
    """Under pythonw (launched from LightCraft) there is no console: send stray output to a file."""
    if sys.stdout is None or sys.stderr is None:
        f = open(ROOT / "work" / "last-run.out", "w", encoding="utf-8", buffering=1)
        sys.stdout = sys.stdout or f
        sys.stderr = sys.stderr or f


def run():
    """The program: the installed `airemove` launcher (AI Remove.exe on Windows) and `python airemove.py` both
    come here."""
    (ROOT / "work").mkdir(parents=True, exist_ok=True)
    _quiet_streams()
    code = 1
    try:
        code = main() or 0
    except Exception as e:
        said = in_words(e)  # any error: or the window would just not open, and --auto's caller get no answer
        if isinstance(e, Fail):
            log("ERROR:", e)
        else:
            log("ERROR:", traceback.format_exc())
            traceback.print_exc()
        if "--auto" in sys.argv or "--check" in sys.argv:  # no window: the caller reads stdout
            print(json.dumps({"ok": False, "error": said}), flush=True)  # ASCII, as --check's
        else:
            try:
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk(); r.withdraw(); messagebox.showerror("AI Remove", said); r.destroy()
            except Exception:
                pass
    # never through the normal shutdown once torch has touched the GPU: ROCm can hang in it (system.hard_exit)
    system.hard_exit(code)


if __name__ == "__main__":
    run()
