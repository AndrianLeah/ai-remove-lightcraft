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
import argparse, base64, collections, json, os, re, shutil, socket, subprocess, sys, threading, time, traceback, zlib
from pathlib import Path
import numpy as np
from PIL import Image, ImageFilter
from scipy import ndimage as ndi

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
from rawdng import RawDNG  # noqa: E402
import exifcopy  # noqa: E402
import imagefile  # noqa: E402
import engines  # noqa: E402
import blend  # noqa: E402
import tiles  # noqa: E402
import project  # noqa: E402
import system  # noqa: E402
from i18n import _  # noqa: E402

SHORTCUT = "Cmd+Shift+X" if system.system() == "macos" else "Ctrl+Shift+X"
MASK_PREFIXES = ("rimuovi", "remove")
# raw files a photo opened on its own can be (what LightCraft reads; Bayer and X-Trans RAF work, linear DNGs fail later, clearly)
RAW_EXTS = (".dng", ".cr2", ".cr3", ".crw", ".nef", ".nrw", ".arw", ".srf", ".sr2", ".raf", ".orf", ".rw2", ".rwl",
            ".pef", ".srw", ".3fr", ".fff", ".iiq", ".erf", ".mef", ".mos", ".kdc", ".dcr", ".x3f", ".raw")
PHOTO_EXTS = RAW_EXTS + imagefile.EXTS  # and ordinary pictures: JPEG, PNG, TIFF, WebP, HEIC, AVIF (imagefile.py)
ALL_GROUPS = ["profile", "treatment", "whiteBalance", "light", "toneCurve", "color", "colorMixer", "colorGrading",
              "effects", "vignette", "grain", "detail", "optics", "geometry", "crop", "masks", "spots", "redEye",
              "lensBlur", "calibration"]
# SDXL starts from pure noise (strength 1.0) on the photo with the hole masked out: nothing of the removed object can
# leak in, so it needs no LaMa pre-fill (below 1.0 the object shows through as a ghost)
SDXL_STRENGTH = 1.0
# SDXL sees the area upright, as the photo is seen. Sideways (sensor orientation, which a portrait photo has) it took
# the sky for ground — a mound or a rock where a hat stood against the sky — and filled a person-shaped hole with
# posts. Upright it fills a hole in the shape of a person with a person if something of theirs is left outside the
# selection (a bag at their side: 3 variants in 4); with the bag selected too, none.
SDXL_UPRIGHT = True
SDXL_LIKE = ("sdxl", "rorem")  # RORem is SDXL Inpainting with another UNet: everything above applies to it too
SHADOW_MARGIN = 1.35  # "Includi l'ombra" looks for the shadow in an area this many times the object's extent
# a split selection's parts (split_selection): pieces that see each other are joined while the part's area stays
# within this many sensor px — 1.5 times the generative models' 1024 px: no part is drawn much smaller than the photo
PART_MOST = 1536
# Long removals (tiles.py). When one pass would enlarge an engine's fill more than TILE_FROM times and the hole is
# long and thin (a pole, a cord, a railing — at least TILE_LONG times longer than wide, measured in the area: a pole
# 21, cords 22, a person 5-7, a person with their shadow 10) so that squares along it see the photo across it (its
# width at most TILE_WIDE of a square's side), each variant is filled in squares as small as TILE_BUDGET seconds per
# variant allow on this PC. "Full detail" redraws such a removal's chosen variant in squares as near the engine's own
# size as REFINE_BUDGET allows, at REFINE_STRENGTH: sharp, and what the variant shows stays where it is.
# Not for a person or a car: squares through such a hole each drew a piece of something (a wall, a giant bush), and
# redrawn in squares an invented bush became a felt blob or a dark silhouette, at every strength and size tried.
TILE_FROM = 3.2
TILE_LONG = 12.0
TILE_WIDE = 0.5
TILE_BUDGET = 60.0
REFINE_BUDGET = 150.0
REFINE_STRENGTH = 0.75  # on the pole: 0.5 kept the variant's blur in places (a grid of strokes on a plain wall)
# Every model the app runs, in one place (the window's names and menu: ui.py; downloads and licences: model_files):
# - label: the first word of its variants' labels ("FLUX 2", stored in projects: never change one);
# - engine: the engines class it runs on, kept in the Session attribute of the first model using it (OSOR runs on
#   FLUX's engine with its adapter); None: LaMa, a function;
# - sizes: what it draws at (tiles.py squares, Session.enlarged);
# - seed: its seed offset, so that variants of different models for the same removal differ.
ModelSpec = collections.namedtuple("ModelSpec", "label engine sizes seed")
ENGINES = {
    "lama": ModelSpec("LaMa", None, (512,), 0),
    "sdxl": ModelSpec("SDXL", "SDXL", (engines.SDXL.S,), 0),
    "rorem": ModelSpec("RORem", "RORem", (engines.SDXL.S,), 5000),
    "flux": ModelSpec("FLUX", "FLUX", engines.FLUX_SIZES, 1000),
    "osor": ModelSpec("OSOR", "FLUX", engines.FLUX_SIZES, 2000),
    "qwen": ModelSpec("Qwen", "Qwen", (engines.QWEN_SIZE,), 4000),
    "dai": ModelSpec("DAI", "DAI", (), 6000),  # no squares: it sees the whole area at engines.DAI_SIZE
    "fill": ModelSpec("Fill", "FLUX", engines.FLUX_SIZES, 3000),  # "Draw something new": FLUX drawing its prompt
}
# "Remove reflections": what these take away is a reflection's light, subtracted from the photo where the selection is
# (or everywhere), not a hole filled — no blend, no squares, the raw's own values kept (RawDNG.subtract_region). The
# model runs once per removal; how much of its light is taken away is the removal's strength (Removal.strength, the
# window's slider: 0 to model_files.REFLECTION_MAX).
REFLECTION_MODELS = ("dai",)
# projects saved before the slider had a variant per strength, in this order ("DAI 2": 100 %): the chosen one's
# becomes the removal's strength
OLD_REFLECTION_STRENGTHS = (0.75, 1.0, 0.5, 1.25)
REFLECTION_FEATHER = 0.01  # a selection's reflection fades out over this share of its area's long side, both ways
# "Draw something new" (generative fill): what the prompt describes, drawn into the selection by FLUX Fill and written
# into the RAW like a removal's fill. Measured on 6 fills of the user's photos (a bench, an amphora, a tram out of
# focus, clouds, a man walking a dog, a lemon tree in a pot), after the RAW write-back:
# - the prompt alone: none of the words that keep a removal's hole empty (engines.FLUX.fill draw=True);
# - the area square and seen upright, as the photo is seen: on its side, as removals show it to FLUX, a lemon tree in
#   a pot came out as broken pots in 2 variants of 2, upright it was drawn in 2 of 2;
# - in one pass (no squares), blended without texture transfer: the ring's texture is the surroundings', not the new
#   object's;
# - no "Full detail": its squares declined wide holes and drew an artifact under a bench.
# A removal of this kind gets only Fill variants (Removal.kind), one removal per selection (never split in parts).
DRAW_MODELS = ("fill",)
DRAW_SOFT = 2.0  # drawn more than this many times smaller than the photo: the window says it may look soft
SRGB16 = (RawDNG.oetf(np.arange(65536) / 65535) * 255).round().astype(np.uint8)  # 16-bit linear -> 8-bit sRGB
# the Session attribute each engine lives in: sdxl, rorem, flux, qwen (one loaded at a time)
ENGINE_ATTRS = {}
for _m, _s in ENGINES.items():
    if _s.engine:
        ENGINE_ATTRS.setdefault(_s.engine, _m)
del _m, _s
# models AI Remove had and no longer runs, and the one that does their job now (--auto, the MCP server)
RETIRED = {"objectclear": "osor"}
TILE_SIZES = {m: s.sizes for m, s in ENGINES.items()}
# SDXL fills a long, thin hole with a long, thin thing (a plank where a cord was, a rod where a pole was), in one pass
# and more so in squares, measured: its variants stay in one pass. It still redraws for "Full detail" without FLUX.
TILED_VARIANTS = ("flux", "lama")
# A cord, a cable, a wire, a pole selected closely: a long hole at most THIN px wide. LaMa, in squares at its own
# size, continues what is behind it best and in seconds (railing cords in front of columns, a doorway, a sign: FLUX
# redrew a column's base, SDXL drew planks): the window adds a LaMa variant to the generative ones.
THIN = 128
TILE_SCALES = (1.0, 1.25, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0)  # square side / engine size tried, smallest first
# Qwen-Image in squares (an area longer than a square): each square sees the area as it is as its condition picture,
# not the earlier squares' fill (which it still continues: engines.QWEN_LOCK), so one encoder session per removal reads
# every square of every variant (engines.Qwen.prepare). False: each square that sees an earlier one's fill is read
# again in each variant (an encoder session each, ~10-15 s). Measured on a woman in front of steps (2 squares): the
# same fill and no seam where the squares meet; reading 17 s per removal instead of 28-30 s, then ~14 s per variant.
QWEN_SQUARES_SEE_AREA = True
# Qwen-Image draws any size: an area up to QWEN_ONE_PASS times longer than wide is drawn in one pass in its own shape
# (QWEN_SIZE on its short side, engines.qwen_dims), not in squares of its short side. Measured (RX 7800 XT, woman in
# front of steps, 3456 x 4878): 79-82 s per variant instead of 101-128 s in 2 squares, no seam, the same memory (its
# condition pictures have a square's pixels). 1024 x 1792: 8.5 s/step instead of 4.1, still less than 2 squares.
QWEN_ONE_PASS = 1.75
REFINED = " HD"  # label suffix of a variant redrawn by "Full detail"
NEUTRAL_GEOMETRY = {"upright": "off", "vertical": 0, "horizontal": 0, "rotate": 0, "aspect": 0, "scale": 100,
                    "offset_x": 0, "offset_y": 0}


LOG_FILE = Path(os.environ.get("AIREMOVE_LOG") or ROOT / "work" / "last-run.log")  # tests use their own


def log(*a):
    line = " ".join([time.strftime("%H:%M:%S")] + [str(x) for x in a])
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


class Fail(Exception):
    pass


class Stopped(Exception):
    """The window's Stop: the variant under way was dropped, between two of its steps (Session.stop)."""


class LC:
    """The running LightCraft (or Chromaforge: host), through its control channel: one JSON request per line on
    127.0.0.1:<port>, one reply per line (LightCraft docs/control-protocol.md). Commands go through engine.execute;
    replies are {"ok": true, "result": ...} or {"ok": false, "error": ...}. An app that wants a token (Chromaforge) gets
    it first on every new connection. One connection, one request at a time (the window's threads share it)."""

    def __init__(self, port=None, host=None):
        self.host = host or system.LIGHTCRAFT
        self.port = port or self.host.port()
        self._lock = threading.Lock()
        self._sock, self._buf, self._id = None, b"", 0

    @property
    def name(self):
        return self.host.name

    def _not_running(self, e):
        return Fail(_("{app} does not answer on port {port} ({error}).\n\nOpen {app}. If it is open already, close "
                      "it and open it again: AI Remove talks to it through its control channel, which the "
                      "installation turns on ({variable}) but only for {app} started after it. On Linux with Wayland "
                      "{app}'s window must be visible.",
                      app=self.name, port=self.port, error=type(e).__name__, variable=self.host.var("CONTROL_PORT")))

    def _connect(self):
        """A new connection; with the app's token first when it wants one (it closes a connection that starts
        with anything else)."""
        self._sock = socket.create_connection(("127.0.0.1", self.port), timeout=5)
        self._sock.settimeout(180)  # LightCraft gives a request up to 60 s; exports of big raws included
        token = self.host.token(self.port)
        if token:
            self._send("auth", {"token": token})
            r = self._reply()
            if not r.get("ok"):
                self.close()
                raise Fail(_("{app} did not accept AI Remove on its control channel ({error}). Close {app} and open "
                             "it again.", app=self.name, error=r.get("error")))

    def _send(self, method, params):
        self._id += 1
        self._sock.sendall((json.dumps({"id": self._id, "method": method, "params": params}) + "\n").encode())

    def _reply(self):
        while b"\n" not in self._buf:
            chunk = self._sock.recv(1 << 20)
            if not chunk:
                raise ConnectionResetError(f"connection closed by {self.name}")
            self._buf += chunk
        line, self._buf = self._buf.split(b"\n", 1)
        return json.loads(line.decode("utf-8").lstrip("﻿"))

    def close(self):
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock, self._buf = None, b""

    def _request(self, method, params):
        """One request -> its reply. A connection found closed is reopened once (the request never reached the
        app then); a timeout is not retried (the app may still be running it)."""
        for attempt in (0, 1):
            sent = False
            try:
                if self._sock is None:
                    self._connect()
                self._send(method, params)
                sent = True
                return self._reply()
            except socket.timeout as e:
                self.close()
                raise Fail(_("{app} did not answer {command} in time", app=self.name,
                             command=params.get("command", method))) from e
            except (OSError, ValueError) as e:
                self.close()
                if attempt or (sent and not isinstance(e, (ConnectionResetError, BrokenPipeError))):
                    raise self._not_running(e) from e

    def run(self, cmds):
        """Run commands in order; every reply is returned (a failed one does not stop the rest)."""
        with self._lock:
            return [self._request("engine.execute", {"command": c["command"], "params": c.get("params") or {}})
                    for c in cmds]

    def one(self, cid, params=None):
        r = self.run([{"command": cid, "params": params or {}}])[0]
        if not r.get("ok"):
            raise Fail(f"{cid}: {r.get('error')}")
        return r.get("result")

    def state(self):
        return self.one("library.state")

    def call(self, method, params=None):
        """A method of the control channel other than engine.execute (ui.inspect, ui.set): its result."""
        with self._lock:
            r = self._request(method, params or {})
        if not r.get("ok"):
            raise Fail(f"{method}: {r.get('error')}")
        return r.get("result")


# ------------------------------------------------------------------------------------------------ geometry helpers
def transforms():
    for flip in (False, True):
        for k in range(4):
            yield (k, flip)


def apply_t(a, t):
    k, flip = t
    return np.rot90(np.fliplr(a) if flip else a, k)


def invert_t(b, t):
    k, flip = t
    a = np.rot90(b, -k)
    return np.fliplr(a) if flip else a


def small(a, w=192):
    h = max(8, int(round(w * a.shape[0] / a.shape[1])))
    im = Image.fromarray(a.astype(np.float32), mode="F").resize((w, h), Image.BILINEAR)
    x = np.log1p(np.asarray(im) * 50.0)
    return (x - x.mean()) / (x.std() + 1e-9)


def match_orientation(sensor_lum, export_lum):
    """Which rotation/flip turns the sensor frame into LightCraft's (uncropped) export frame."""
    ex_aspect = export_lum.shape[1] / export_lum.shape[0]
    best = None
    for t in transforms():
        c = apply_t(sensor_lum, t)
        if abs(c.shape[1] / c.shape[0] - ex_aspect) > 0.03 * ex_aspect:
            continue
        score = float((small(c) * small(export_lum)).mean())
        if best is None or score > best[0]:
            best = (score, t)
    if best is None or best[0] < 0.5:
        raise Fail(_("cannot align the export with the sensor (correlation {score})",
                       score=f"{best[0]:.2f}" if best else "n/a"))
    return best[1], best[0]


def grow(mask_bool, px):
    """Round dilation by px pixels."""
    return ndi.distance_transform_edt(~mask_bool) <= px


def tone_curve(xs, ys):
    """One channel's curve from a removal's render space to base.png's developed look (the window's preview), as a
    256-entry uint8 table, fitted on the pixels around the hole: xs their render values, ys the photo's (uint8).
    Each value's median, from values with at least 1 in 10,000 of the pixels (and 4): a handful of stray ones — 5
    pixels at red 0 that were 183 in the photo, beside a man at the edge of a Pompeii street — had taken the whole
    lower half of the red channel to 174 through the monotone step, and the fill showed red. Made monotone by pooling
    neighbours weighted by their pixel counts (isotonic regression), then smoothed. Too few pixels: the identity."""
    ident = np.arange(256, dtype=np.uint8)
    if xs.size < 500:
        return ident
    order = np.argsort(xs, kind="stable")  # the pixels of each value together: one pass, not 256 scans
    xs_s, ys_s = xs[order], ys[order]
    cuts = np.searchsorted(xs_s, np.arange(257))
    least = max(4, int(1e-4 * xs.size))
    known, vals, weights = [], [], []
    for v in range(256):
        sel = ys_s[cuts[v]:cuts[v + 1]]
        if sel.size >= least:
            known.append(v)
            vals.append(float(np.median(sel)))
            weights.append(sel.size)
    if len(known) < 8:
        return ident
    blocks = []  # pool adjacent violators: [value, weight, values pooled]
    for v, w in zip(vals, weights):
        blocks.append([v, w, 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    vals = [b[0] for b in blocks for __ in range(b[2])]
    lut = np.interp(np.arange(256), known, vals)
    lut = np.convolve(np.pad(lut, 3, mode="edge"), np.ones(7) / 7, mode="valid")
    return np.clip(np.maximum.accumulate(lut), 0, 255).astype(np.uint8)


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
        lc.run([{"command": "develop.cancelInteraction", "params": {}}])
        raise
    check(lc.run([{"command": "develop.endInteraction", "params": {}}]))
    log(f"{name}: split into {len(parts)} masks in {lc.name} ({', '.join(map(str, ids))})")
    return ids


def harmonize(cand, src, mask, sigma=None):
    """Remove the low-frequency colour/brightness offset between a fill and the photo around the mask edge
    (SDXL's VAE shifts tones a little), so the patch does not show as a lighter/darker block."""
    c = np.asarray(cand).astype(np.float64)
    s = np.asarray(src).astype(np.float64)
    sigma = sigma or max(12.0, 0.03 * mask.shape[0])
    ring = (grow(mask, int(sigma)) & ~mask).astype(np.float64)
    w = ndi.gaussian_filter(ring, sigma)
    off = np.stack([ndi.gaussian_filter((s[..., i] - c[..., i]) * ring, sigma) for i in range(3)], -1)
    off = off / np.maximum(w, 1e-4)[..., None]
    out = np.where(mask[..., None], c + off, c)
    return Image.fromarray(np.clip(out, 0, 255).round().astype(np.uint8))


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
            want = os.path.normcase(os.path.abspath(raw_arg))
            for i in cands[:50]:
                p = (lc.one("photo.inspect", {"id": i}).get("source") or {}).get("path", "")
                if p and os.path.normcase(os.path.abspath(p)) == want:
                    pid = i
                    break
    if not pid:
        raise Fail(_("No active photo in {app}: select a photo and press {shortcut} again.", app=lc.name,
                     shortcut=SHORTCUT))
    info = lc.one("photo.inspect", {"id": pid})
    src = Path((info.get("source") or {}).get("path", ""))
    if (raw_arg and Path(raw_arg).suffix.lower() in (".tif", ".tiff", ".psd")
            and os.path.normcase(os.path.abspath(raw_arg)) != os.path.normcase(os.path.abspath(src))):
        # a copy LightCraft made for "Edit In" (a TIFF original is the photo's own file, and opens)
        raise Fail(_("{app} passed a TIFF/PSD copy: for AI Remove use\nPhoto > Edit In > \"Open Original in Other "
                     "Editor (RAW, no copy)\".\n(The copy {file} can be deleted from the library.)", app=lc.name,
                     file=Path(raw_arg).name))
    m = re.match(r"(.+)-AIRemove(?:-\d+)?$", src.stem)
    if m and (src.suffix.lower() == ".dng" or imagefile.format_of(src)):
        # launched on a result: work on its original (the project lives there)
        found = None
        for i in ((info.get("stack") or {}).get("photos") or []):
            if i == pid:
                continue
            oi = lc.one("photo.inspect", {"id": i})
            op = Path((oi.get("source") or {}).get("path", ""))
            if op.stem == m.group(1) and oi.get("kind") in ("raw", "image"):
                found = (i, oi)
                break
        if found is None:
            raise Fail(_("{file} is an AI Remove result but its stack has no original ({stem}): open AI Remove "
                         "on the original photo.", file=src.name, stem=m.group(1)))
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
                  {"command": "app.export", "params": {"path": lens_png, "longEdge": 2400}}]
    if base_png:
        steps += [{"command": "develop.merge", "params": {"settings": {"optics": {"lens_profile": False, "distortion": 0},
                                                                      "geometry": NEUTRAL_GEOMETRY}, "label": "AI Remove (temporaneo)"}},
                  {"command": "app.export", "params": {"path": base_png, "longEdge": 2400}}]
    try:
        r = lc.run(steps
                   + ([] if not targets else
                      [{"command": "mask.adjust", "params": {"id": m["id"], "values": {"exposure": -4}}} for m in targets]
                      + [{"command": "app.export", "params": {"path": mask_png, "longEdge": 2400}}]))
        bad = [x for x in r if not x.get("ok")]
        if bad:
            raise Fail(f"{lc.name}: " + str(bad[0].get("error")))
    finally:
        restore = [sel] + [{"command": "mask.adjust", "params": {"id": m["id"], "values": {k: v for k, v in m["adjust"].items()}}}
                           for m in targets]
        restore += [{"command": "develop.merge", "params": {"settings": saved, "label": "AI Remove (ripristino)"}},
                    {"command": "mask.select", "params": {"id": None}}]
        lc.run(restore)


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
        r = lc.run([sel, {"command": "app.export", "params": {"path": dng, "dngCompression": "uncompressed"}}])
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
    m = re.match(r"(.+)-AIRemove(?:-\d+)?$", path.stem)
    picture = imagefile.format_of(path) is not None
    if m and (path.suffix.lower() == ".dng" or picture):
        exts = imagefile.EXTS if picture else RAW_EXTS  # a picture's result is a picture, a RAW's is a DNG
        orig = next((p for p in sorted(path.parent.iterdir())
                     if p.stem == m.group(1) and p.suffix.lower() in exts and p.is_file()), None)
        if orig is None:
            raise Fail(_("{file} is an AI Remove result, but its original ({stem}) is not next to it: open the "
                         "original photo.", file=path.name, stem=m.group(1)))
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
    want = {os.path.normcase(os.path.abspath(p)): p for p in paths}
    sel = lc.state().get("selection") or {}
    for i in ([sel.get("active")] + list(sel.get("ids") or []))[:50]:
        if i:
            p = (lc.one("photo.inspect", {"id": i}).get("source") or {}).get("path", "")
            if p and os.path.normcase(os.path.abspath(p)) in want:
                return want[os.path.normcase(os.path.abspath(p))]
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


def show_panel(host):
    """The panel already open next to that app, asked to come forward: True when it said yes (this launch then ends,
    and the models stay loaded once), else False (none open, or one that went away without removing its file)."""
    try:
        d = json.loads(panel_link(host).read_text(encoding="utf-8"))
        # a panel that is open accepts at once; a refused port takes Windows 2 s to say so (a panel that went away)
        with socket.create_connection(("127.0.0.1", int(d["port"])), timeout=0.5) as c:
            c.settimeout(2)
            c.sendall((json.dumps({"token": d["token"], "do": "show"}) + "\n").encode())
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


def pattern_size(raw):
    """The side of the raw's colour-pattern tile: 2 (Bayer; also a picture's, which has none), 6 (Fuji X-Trans)."""
    return getattr(raw, "pdim", (2, 2))[0]


def plan_region(raw, mask_e, lum_e, t=None, margin=1.35, square=True, box=None):
    """The sensor area around mask_e (side = margin x the object's extent) and the object's hole in it: a square, at
    most the photo's short side. square=False: an object longer than that (a pole as tall as a portrait photo, from
    its lamp to its base) gets an area as long as it needs along that axis — in a square its ends were left out, and
    never removed. Such an area is filled in squares (Session.tile_plan). box: the hole in that area instead."""
    if t is None:
        t, __ = match_orientation(raw.preview_lum(), lum_e)
    y0, x0, h, w = raw.frame
    oriented_shape = apply_t(np.zeros((h, w), bool), t).shape
    m = Image.fromarray((mask_e * 255).astype(np.uint8)).resize((oriented_shape[1], oriented_shape[0]), Image.BILINEAR)
    sensor = invert_t(np.asarray(m) > 64, t)
    ys, xs = np.nonzero(sensor)
    long_edge = max(h, w)
    g = max(6, int(round(0.004 * long_edge)))  # cover the object's soft edge pixels, nothing more
    by0, by1, bx0, bx1 = ys.min() - g, ys.max() + g, xs.min() - g, xs.max() + g
    side = int(max(by1 - by0, bx1 - bx0) * margin)
    side = int(np.clip(max(side, 384), 0, min(h, w)))
    q = pattern_size(raw)  # the area sits on the colour pattern's tile (2: Bayer, 6: X-Trans)
    side -= side % q
    H = W = side
    if not square:  # longer than the square can be: as long as it needs (and the photo allows) along that axis
        if by1 - by0 > side:
            H = int(np.clip((by1 - by0) * margin, side, h)) // q * q
        if bx1 - bx0 > side:
            W = int(np.clip((bx1 - bx0) * margin, side, w)) // q * q
    cy, cx = (by0 + by1) // 2, (bx0 + bx1) // 2
    ry0 = int(np.clip(cy - H // 2, 0, h - H)); rx0 = int(np.clip(cx - W // 2, 0, w - W))
    ry0 -= ry0 % q; rx0 -= rx0 % q
    if box is not None:
        ry0, rx0, H, W = box[0] - y0, box[2] - x0, box[1] - box[0], box[3] - box[2]
    reg_mask = grow(sensor[ry0:ry0 + H, rx0:rx0 + W], g)
    box = (y0 + ry0, y0 + ry0 + H, x0 + rx0, x0 + rx0 + W)
    log(f"area {W}x{H} px | mask {int(reg_mask.sum())} px")
    return t, box, reg_mask


def split_selection(mask, scale, margin=1.35, units=None, most=PART_MOST):
    """The selection (bool, base.png's frame) as the parts to remove one after another, each in its own area. In one
    area, a person far on the left and a sign far on the right make that area as wide as the photo, which a model sees
    at about its own size (~1 Mpx): every part of it filled soft. Apart, each is filled near the model's size.
    - Pieces: each of `units` (the objects selected: a Describe instance, a SAM click, a brush stroke), its bits
      closer than plan_region's edge cover joined; without units, the selection's own pieces.
    - What a piece's fill sees: its area (plan_region's: margin x the extent, at least 384 sensor px). A long piece
      filled in squares along it (tiles.py) sees less, but not with every model (SDXL fills a square area in one
      pass): its whole area is the safe reckoning, which only makes it come after the pieces that area holds.
    - Two pieces that each see some of the other are one part (a person and their shadow, a person and their bag):
      neither could be filled with the other still there, in sight — while that part's area stays within `most`
      sensor px (or within what one of them takes already). A crowd shoulder to shoulder made one part half the
      photo wide (a street in Pompeii), which every model drew soft; now it is several, filled one after another.
    - The order lets an area hold only parts filled before it, when it can: the window fills them one after another,
      each from the photo with the earlier ones applied (Session.new_removal). A part that holds no other comes in
      reading order; parts that see each other (a crowd), the one that sees the fewest still to remove first.
    scale: base.png px per sensor px (Session.base_scale). Returns bool masks in that order, whose union is mask."""
    H, W = mask.shape
    if not mask.any():
        return []
    g = max(6 * scale, 0.004 * max(H, W))  # plan_region's cover of the object's soft edge, in base.png px
    lab = np.zeros((H, W), np.int32)
    n = 0
    for u in list(units or []) + [mask]:  # the selection itself last: what no unit covers (an erased unit's rest)
        own = u & mask & (lab == 0)
        if not own.any():
            continue
        ys, xs = np.nonzero(own)
        pad = int(np.ceil(g)) + 1
        sl = (slice(max(0, ys.min() - pad), ys.max() + pad + 1), slice(max(0, xs.min() - pad), xs.max() + pad + 1))
        sub = own[sl]
        ul, k = ndi.label(ndi.distance_transform_edt(~sub) <= g)
        ul[~sub] = 0
        lab[sl][sub] = ul[sub] + n
        n += k
    comps = [(i + 1, sl, lab[sl] == i + 1) for i, sl in enumerate(ndi.find_objects(lab)) if sl is not None]
    cap = most * scale  # in base.png px

    def bbox(group):
        return (min(comps[c][1][0].start for c in group), max(comps[c][1][0].stop for c in group),
                min(comps[c][1][1].start for c in group), max(comps[c][1][1].stop for c in group))

    def area(group):  # plan_region's area, in base.png px: (y0, y1, x0, x1)
        by0, by1, bx0, bx1 = bbox(group)
        by0, by1, bx0, bx1 = by0 - g, by1 + g, bx0 - g, bx1 + g
        side = min(max(max(by1 - by0, bx1 - bx0) * margin, 384 * scale), min(H, W))
        h = min(max((by1 - by0) * margin, side), H) if by1 - by0 > side else side
        w = min(max((bx1 - bx0) * margin, side), W) if bx1 - bx0 > side else side
        y0 = int(np.clip((by0 + by1 - h) / 2, 0, H - h))
        x0 = int(np.clip((bx0 + bx1 - w) / 2, 0, W - w))
        return y0, int(np.ceil(y0 + h)), x0, int(np.ceil(x0 + w))

    def holds(a, group):  # whether area a has a pixel of the group's parts
        for c in group:
            __, (ys, xs), m = comps[c]
            y0, y1, x0, x1 = max(a[0], ys.start), min(a[1], ys.stop), max(a[2], xs.start), min(a[3], xs.stop)
            if y0 < y1 and x0 < x1 and m[y0 - ys.start:y1 - ys.start, x0 - xs.start:x1 - xs.start].any():
                return True
        return False

    def side(a):
        return max(a[1] - a[0], a[3] - a[2])

    groups = [[c] for c in range(len(comps))]
    areas = [area(gr) for gr in groups]
    h = [[i != j and holds(areas[i], groups[j]) for j in range(len(groups))] for i in range(len(groups))]
    tried = set()  # pairs whose part would be too large: kept apart
    while True:  # join two parts that see each other, while the joined one stays small enough; one at a time
        k = len(groups)
        pair = None
        for i in range(k):
            for j in range(i + 1, k):
                if h[i][j] and h[j][i] and (id(groups[i]), id(groups[j])) not in tried:
                    a = area(groups[i] + groups[j])
                    if side(a) <= max(cap, 1.05 * max(side(areas[i]), side(areas[j]))):
                        pair = (i, j, a)
                        break
                    tried.add((id(groups[i]), id(groups[j])))
            if pair:
                break
        if pair is None:
            break
        i, j, a = pair
        groups[i] = groups[i] + groups.pop(j)  # a new list: pairs tried with the old one are tried again
        areas.pop(j)
        areas[i] = a
        h.pop(j)
        for row in h:
            row.pop(j)
        for x in range(len(groups)):  # only the joined part's row and column change
            h[i][x] = x != i and holds(areas[i], groups[x])
            h[x][i] = x != i and holds(areas[x], groups[i])
    order, left = [], set(range(len(groups)))
    while left:  # each part after those its area holds; among the free ones, in reading order
        free = [i for i in left if not any(h[i][j] for j in left)]
        if free:
            i = min(free, key=lambda i: (areas[i][0] // max(1, H // 8), areas[i][2]))
        else:  # parts that see each other (too large to be one): the one that sees the fewest still to remove
            i = min(left, key=lambda i: (sum(h[i][j] for j in left), areas[i][0] // max(1, H // 8), areas[i][2]))
        order.append(i)
        left.discard(i)
    return [np.isin(lab, [comps[c][0] for c in groups[i]]) for i in order]


def shadows_touching(found, mask, scale, most=4.0):
    """Of the shadows SAM 3 finds in the photo (Describe "shadow": bool masks, base.png's frame), those of the
    selection: touching one of its parts (within plan_region's edge cover), and at most `most` times the size of the
    parts they touch — a person's long shadow at a low sun, not a building's shade a person stands in. Their union
    outside the selection, or None."""
    if not found or not mask.any():
        return None
    g = max(6 * scale, 0.006 * max(mask.shape))
    lab, n = ndi.label(mask)
    sizes = np.bincount(lab.ravel(), minlength=n + 1)
    near = ndi.distance_transform_edt(~mask, return_indices=True)
    dist, (iy, ix) = near
    out = np.zeros_like(mask)
    for m in found:
        touch = m & (dist <= g)
        if not touch.any():
            continue
        parts = np.unique(lab[iy[touch], ix[touch]])
        if m.sum() <= most * sizes[parts[parts > 0]].sum():
            out |= m
    out &= ~mask
    return out if out.any() else None


# ------------------------------------------------------------------------------------------------ import into LightCraft
def import_stacked(lc, pid, info, out_path, drop=()):
    """The result imported, stacked on the original with its development; the masks that were only the selection
    ("Remove…", and `drop`: the names of the masks the panel used) are deleted from the new photo."""
    res = lc.one("library.import", {"paths": [str(out_path)], "mode": "add"})
    # a file at a path that was deleted from the library before comes back from Recently Deleted as "restored"
    ids = (res.get("imported") or []) + (res.get("restored") or []) + (res.get("duplicates") or [])
    ids = [(i.get("id") or i.get("existing")) if isinstance(i, dict) else i for i in ids]
    if not ids:
        raise Fail(_("import failed: {result}", result=res))
    nid = ids[0]
    steps = [{"command": "photo.reload", "params": {"ids": [nid]}},
             {"command": "library.select", "params": {"ids": [pid], "active": pid}},
             {"command": "develop.copy", "params": {"groups": ALL_GROUPS}},
             {"command": "library.select", "params": {"ids": [nid], "active": nid}},
             {"command": "develop.paste", "params": {}}]
    lc.run(steps)
    new = lc.one("photo.inspect", {"id": nid})
    dels = [{"command": "mask.delete", "params": {"id": m["id"]}} for m in new["develop"]["masks"]
            if m.get("name", "").strip().lower().startswith(MASK_PREFIXES) or m.get("name") in drop]
    # same albums as the original, so the new version shows up where the user is looking (smart albums refuse
    # additions and fill themselves; --keep-going lets those fail quietly)
    meta = [{"command": "album.addPhotos", "params": {"id": a, "ids": [nid]}} for a in info.get("albums") or []]
    if info.get("rating"):
        meta.append({"command": "photo.rate", "params": {"rating": info["rating"], "ids": [nid]}})
    if info.get("flag") == "pick":
        meta.append({"command": "photo.pick", "params": {"ids": [nid]}})
    lc.run([{"command": "library.select", "params": {"ids": [nid], "active": nid}}] + dels + meta +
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
TIMINGS = ROOT / "work" / "timings.json"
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
DEFAULT_TIMES = {"lama": 16, "sdxl_load": 25, "sdxl_variant": 8, "flux_load": 20, "flux_variant": 90,
                 "fill_load": 20, "fill_variant": 90,
                 "rorem_load": 20, "rorem_variant": 7,
                 "osor_load": 25, "osor_variant": 8, "shadow": 12,
                 "qwen_load": 15, "qwen_variant": 35, "dai_load": 15, "dai_variant": 8,
                 "area": 3, "reflection_area": 1, "save": 6, "panel_read": 8, "panel_mask": 4,
                 # one square of a tiled fill (tiles.py), one redrawn by "Full detail", the blend of the area after
                 "flux_tile512": 13, "flux_tile768": 22, "sdxl_tile1024": 7.5, "lama_tile512": 2,
                 "rorem_tile1024": 6.5,
                 "flux_refine512": 12, "flux_refine768": 21, "sdxl_refine1024": 7, "tiled_blend": 5,
                 "qwen_tile1024": 40}


def expected(key):
    """Seconds an operation took recently on this PC (for the progress bar)."""
    try:
        return float(json.loads(TIMINGS.read_text(encoding="utf-8-sig")).get(key, DEFAULT_TIMES.get(key, 10)))
    except (OSError, ValueError):
        return float(DEFAULT_TIMES.get(key, 10))


def measured(key, seconds):
    try:
        d = json.loads(TIMINGS.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        d = {}
    old = d.get(key)
    d[key] = round(seconds if old is None else 0.5 * old + 0.5 * seconds, 1)
    try:
        system.write_json(TIMINGS, d, indent=1)  # whole: the window, the panel and --auto all write it
    except OSError:
        pass


SETTINGS = ROOT / "work" / "settings.json"


def setting(key, default=None):
    """Window choices remembered between runs (last model, number of variants)."""
    try:
        return json.loads(SETTINGS.read_text(encoding="utf-8-sig")).get(key, default)
    except (OSError, ValueError):
        return default


def remember(key, value):
    try:
        d = json.loads(SETTINGS.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        d = {}
    if d.get(key) != value:
        d[key] = value
        try:
            system.write_json(SETTINGS, d, indent=1)  # whole: the window, the panel and --auto all write it
        except OSError:
            pass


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


def rect_t(r, shape, t):
    """Rectangle (y0, y1, x0, x1) of an array with `shape` -> the same rectangle after apply_t(array, t)."""
    y0, y1, x0, x1 = r
    H, W = shape
    k, flip = t
    if flip:
        x0, x1 = W - x1, W - x0
    for __ in range(k % 4):  # np.rot90: out[i, j] = a[j, W-1-i]
        y0, y1, x0, x1 = W - x1, W - x0, y0, y1
        H, W = W, H
    return y0, y1, x0, x1


MODELS = {m: s.label for m, s in ENGINES.items()}  # model -> its variants' label
LABEL_MODELS = {v: k for k, v in MODELS.items()}  # a variant label's first word -> its model


# ------------------------------------------------------------------------------------------------ removals
class Removal:
    """One removal: its own area of the photo, its own variants and the chosen one. Removals are applied in order;
    each sees the chosen fills of the earlier ones."""

    def __init__(self, rid, mask_e):
        self.id, self.mask_e = rid, mask_e
        self.candidates = []  # (label, PIL area image, already blended into the photo)
        self.chosen = None  # index into candidates
        self.user_picked = False
        self.counts = {}  # model -> variants made so far
        self.hints = []  # what Describe found in its selection ("person", "bag"): told to Qwen-Image's namer
        self.prefill = None
        self.deleted = False
        self.preview = {}  # label -> (patch uint8 HxWx3, alpha float HxW) in base.png's look and frame
        self.png = {}  # encoded images for the project file (label / "selection" / "area" -> PNG bytes)
        self.mask_name = None  # the app's mask it was made from (the panel): not carried to the result
        self.gain = None  # render gain of this area (set once, stored in the project: variants depend on it)
        # label -> bool hole of a variant that also removed the object's shadow/reflection (OSOR; ObjectClear's in
        # projects made before 1.5):
        # the area's own hole grown by what the model changed. Other variants use reg_mask.
        self.holes = {}
        self.hole_cache = {}  # label -> (mask image, alpha, alpha in base.png's frame)
        self.flat = False  # (region, colours) of the sky its hole continues (blend.flat_region), None: none, False: not yet
        self.plans = {}  # (model, refine?, variant whose hole it is or None) -> (engine size, tiles.Plan) or None
        self.shape = None  # (width, length) of its hole (tiles.shape), once
        self.scale = {}  # label -> how enlarged that variant's fill is (Session.enlarged), for those made here
        self.reflection = False  # made by "Remove reflections" (REFLECTION_MODELS); reopened: its labels say it
        self.fill = False  # made by "Draw something new" (DRAW_MODELS): stored in the project
        # its reflection's light as the model found it (engines.reflection_light: float16, at the model's size,
        # upright): the project keeps it instead of a picture, and how much of it is taken away is its strength
        self.light = None
        self.strength = engines.mf.REFLECTION_STRENGTH
        self.small = None  # its area as the window needs it (Session._reflection_area): no full-size render
        # the area image (render space, earlier removals applied) and its blend solver are made when first needed:
        # a reopened project shows its removals at once, and an area is rendered from the RAW only to change it or
        # to write the DNG (_load: Session._load_area)
        self._src, self._load, self._membrane = None, None, None

    @property
    def src(self):
        if self._src is None and self._load is not None:
            self._load(self)
        return self._src

    @src.setter
    def src(self, im):
        self._src = im

    @property
    def membrane(self):
        """blend.Membrane of the area's hole (a sparse factorization, ~0.8 s for a large area), at the first blend."""
        if self._membrane is None:
            self._membrane = blend.Membrane(self.reg_mask)
        return self._membrane

    @membrane.setter
    def membrane(self, m):
        self._membrane = m

    def chosen_label(self):
        return None if self.chosen is None else self.candidates[self.chosen][0]

    def reflects(self):
        """Whether it takes a reflection away ("Remove reflections") rather than filling a hole."""
        return self.reflection or any(reflection_variant(label) for label, __ in self.candidates)

    def draws(self):
        """Whether it draws something new where the selection is ("Draw something new") rather than removing it."""
        return self.fill or any(LABEL_MODELS.get(label.split()[0]) in DRAW_MODELS for label, __ in self.candidates)

    def kind(self):
        """What it does, as model_kind says of a model: only models of its kind make its variants."""
        return "reflect" if self.reflects() else "draw" if self.draws() else "remove"


def model_kind(model):
    """What a model's variants do: "reflect" (Remove reflections), "draw" (Draw something new) or "remove"."""
    return "reflect" if model in REFLECTION_MODELS else "draw" if model in DRAW_MODELS else "remove"


def feathered(mask, sigma):
    """A selection (bool) fading out around it over a gaussian of sigma pixels, 0..1 float32: blurred on the mask made
    smaller when sigma is large (a whole photo's in ~0.1 s, not 4), all of it 1 for a mask that is all True."""
    if mask.all():
        return np.ones(mask.shape, np.float32)
    f = max(1, int(sigma // 6))  # blurred 6 pixels or more at the smaller size: within 1 % of the exact one
    h, w = mask.shape
    H, W = -(-h // f) * f, -(-w // f) * f  # a multiple of f: the smaller mask lies exactly on the pixels
    a = np.pad(mask.astype(np.float32), ((0, H - h), (0, W - w)), mode="edge")
    small = ndi.gaussian_filter(a.reshape(H // f, f, W // f, f).mean(axis=(1, 3)), sigma / f, mode="nearest")
    return np.clip(np.asarray(Image.fromarray(small).resize((W, H), Image.BILINEAR))[:h, :w], 0, 1)


def label_text(label):
    """A variant's label as shown: model names stay, the old result's is translated (projects made before the
    translation say "Precedente")."""
    return _("Previous") if label in ("Previous", "Precedente") else label


def variant_text(r, label):
    """A variant of r as shown: its label (label_text), or for a reflection removal's, how much of the reflection it
    takes away ("DAI 75 %": its strength)."""
    if reflection_variant(label):
        return f"{label.split()[0]} {round(100 * r.strength)} %"
    return label_text(label)


def reflection_variant(label):
    """The number of a reflection removal's variant ("DAI 1" -> 1), None for any other label."""
    parts = (label or "").split()
    if len(parts) == 2 and LABEL_MODELS.get(parts[0]) in REFLECTION_MODELS and parts[1].isdigit():
        return int(parts[1])
    return None


class Session:
    """Everything for one photo: the export from LightCraft (or Chromaforge: self.lc.host), the removals, the
    engines, writing the result. self.raw is the photo's data, a RAW's or a picture's (open_source); dng_path /
    dng_id: the result, a DNG for a RAW, a picture in the original's format for a picture."""

    def __init__(self, lc, args, path=None):
        """lc None: a photo on its own (path), read through lightcraft-cli or as it is; the result is written next to
        it only."""
        self.lc, self.args = lc, args
        self.standalone, self.file = lc is None, path
        # the app's name in the window: the one the photo is in, or (on its own) the one whose command line reads RAWs
        self.app = lc.name if lc is not None else (system.host_cli()[0] or system.LIGHTCRAFT).name
        self.raw = self.info = self.sam = None
        for attr in ENGINE_ATTRS.values():  # self.sdxl, self.flux, ...: the engine loaded, if any
            setattr(self, attr, None)
        self.removals, self.next_id = [], 1
        self.seed = int(time.time()) % 100000
        self._engine_lock = threading.RLock()
        self.stop = threading.Event()  # set by the window's Stop: generations end at their next step (Stopped)
        self._proj_lock = threading.Lock()
        # a project file that cannot be saved: said once per new error, where the user is (the window, the panel)
        self.on_project_error, self.project_error = None, None
        self._area_lock = threading.RLock()  # the working sensor data and the areas rendered from it
        self._work_cfa, self._work_key = None, None
        self.dng_path, self.dng_id, self.restored = None, None, None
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

    # -------------------------------------------------------------- project file (all patches, next to the raw)
    def restore(self):
        """Reopen the photo's project: every removal with its variants and choice, as it was left. Without a project,
        a result made before projects existed (<stem>-AIRemove*.dng) is adopted."""
        res = project.load(self.src_path, log)
        if res is None:
            self.adopt_legacy()
            return
        meta, items = res
        bw, bh = self.base.size
        for e, sel, area, variants, light in items:
            if sel.shape != (bh, bw):  # base.png came out at another size: same frame, rescale the selection
                sel = np.asarray(Image.fromarray(sel.astype(np.uint8) * 255).resize((bw, bh), Image.NEAREST)) > 127
            r = Removal(e["id"], sel)
            r.box, r.reg_mask = tuple(e["box"]), area
            r.counts, r.user_picked = dict(e.get("counts") or {}), bool(e.get("user_picked"))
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
            same = os.path.normcase(os.path.abspath(d["path"])) == os.path.normcase(os.path.abspath(self.dng_path))
            self.dng_id = d.get("id") if same else None
        self.restored = meta
        log(f"project reopened: {len(self.removals)} removals, saved {meta.get('saved')}"
            + (f", result {self.dng_path.name}" if self.dng_path else ""))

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
        cands = sorted(self.src_path.parent.glob(f"{self.src_path.stem}-AIRemove*.dng"),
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
        for d in sorted((ROOT / "work").glob(f"{self.src_path.stem}-*"), key=lambda p: p.stat().st_mtime, reverse=True):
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
            if p and os.path.normcase(os.path.abspath(p)) == os.path.normcase(str(path.resolve())):
                return i
        return None

    def save_project(self):
        with self._proj_lock:
            try:
                project.save(self)
                self.project_error = None
            except Exception as e:  # the removals stay in memory, and the next change saves again
                log(f"ERROR saving the project: {e!r}")
                if repr(e) != self.project_error and self.on_project_error is not None:
                    self.on_project_error(_("{file} could not be saved ({error}): the removals stay here, and it is "
                                            "saved again at the next change",
                                            file=project.path_for(self.src_path).name, error=e))
                self.project_error = repr(e)

    # -------------------------------------------------------------- removals
    def working_cfa(self, upto=None):
        """The sensor data with the chosen fills of the removals before `upto` (all if None) applied. When only
        removals were added after the ones applied already (a project reopened area by area, a new removal), just
        those are applied: each fill once, not every earlier one again for each removal."""
        rs = self.removals
        if upto is not None and upto in rs:
            rs = rs[:rs.index(upto)]
        rs = [r for r in rs if not r.deleted and r.chosen is not None]
        key = tuple((r.id, r.chosen_label(), tuple(r.box), r.strength if r.reflects() else None) for r in rs)
        with self._area_lock:
            done = self._work_key
            if done is None or key[:len(done)] != done:
                self._work_cfa, self._work_key = self.raw.cfa.copy(), ()
            for i in range(len(self._work_key), len(rs)):
                r = rs[i]
                y0, y1, x0, x1 = r.box
                cfa = self._work_cfa
                if reflection_variant(r.chosen_label()):  # its strength of the reflection's light, where its
                    # selection is, off the raw's own values
                    light, alpha = self._reflection(r)
                    take = light * (r.strength * alpha[..., None])
                    cfa[y0:y1, x0:x1] = self.raw.subtract_region(r.box, take, r.gain, cfa=cfa)
                else:
                    fill = r.filled()  # may render r's own area first (Removal.src), from the data before it
                    cfa[y0:y1, x0:x1] = self.raw.fill_region(r.box, fill, r.gain, self.hole(r)[1], cfa=cfa,
                                                             rng_seed=r.id)
                self._work_key = key[:i + 1]
            return self._work_cfa

    def area_ready(self, r):
        """Whether r's area is rendered already (a reopened removal's is, at its first change; a reflection removal's
        is the half-size one the window shows, _reflection_area)."""
        return r.small is not None if r.reflects() else r._src is not None

    def ensure_area(self, r):
        return self._reflection_area(r) if r.reflects() else r.src

    def _load_area(self, r):
        """Removal.src of a reopened removal: its area rendered from the photo with the earlier removals applied."""
        with self._area_lock:
            if r._src is None:
                t0 = time.time()
                self._init_area(r, upto=r)
                log(f"#{r.id}: area rendered from the photo in {time.time() - t0:.1f}s")

    @staticmethod
    def leaks(r):
        """Whether part of r's selection lies outside its area (fit_area)."""
        Y0, Y1, X0, X1 = r.base_rect
        inside = np.zeros(r.mask_e.shape, bool)
        inside[Y0:Y1, X0:X1] = True
        return (r.mask_e & ~inside).sum() >= 20

    def fit_area(self, r):
        """A removal whose area leaves part of its selection out — made before areas could be longer than the photo's
        short side: those parts were never removed (a pole's base). Its area grows to hold all of the selection; its
        variants stay as they were (each keeps the old hole, in the larger area), new ones fill all of it. Returns
        whether it grew."""
        if not self.leaks(r):
            return False
        __, box, __ = plan_region(self.raw, r.mask_e, self.lum_e, self.t, square=False)
        oy0, oy1, ox0, ox1 = r.box
        box = (min(box[0], oy0), max(box[1], oy1), min(box[2], ox0), max(box[3], ox1))
        if box == tuple(r.box):
            return False
        __, __, reg = plan_region(self.raw, r.mask_e, self.lum_e, self.t, box=box)
        old_reg, old_cands = r.reg_mask, list(r.candidates)
        dy, dx = oy0 - box[0], ox0 - box[2]
        h, w = old_reg.shape

        def placed(a):  # an old area's bool array in the new area
            out = np.zeros(reg.shape, bool)
            out[dy:dy + h, dx:dx + w] = a
            return out
        old_holes = {label: placed(r.holes.get(label, old_reg)) for label, __ in old_cands}
        r.box, r.reg_mask = box, reg | placed(old_reg)
        self._init_area(r, upto=r)
        r.candidates = []
        for label, im in old_cands:
            a = np.asarray(r.src).copy()
            a[dy:dy + h, dx:dx + w] = np.asarray(im.convert("RGB"))
            r.candidates.append((label, Image.fromarray(a)))
            r.holes[label] = old_holes[label]
        r.png.clear()  # images, holes and the area changed: encoded again at the next save
        r.preview, r.hole_cache, r.plans, r.shape, r.flat = {}, {}, {}, None, False
        self._work_cfa, self._work_key = None, None
        log(f"#{r.id}: area grown to hold its whole selection, {box[3] - box[2]}x{box[1] - box[0]} px"
            f" ({len(old_cands)} variants kept)")
        return True

    def new_removal(self, mask_e, hints=None, reflection=False, draw=False):
        """A removal for mask_e (bool, base.png frame): its area, rendered from the photo as it is now (earlier
        removals applied). hints: what Describe found in it (Removal.hints). reflection: one that takes a reflection
        away ("Remove reflections"), the whole photo when mask_e is all of it. draw: one that draws something new
        ("Draw something new", DRAW_MODELS), in a square area: drawn in one pass, never in squares."""
        self.working_cfa()  # a reopened project's areas are rendered once, first: not part of this one's time
        t0 = time.time()
        r = Removal(self.next_id, mask_e)
        r.hints = list(hints or [])
        r.reflection, r.fill = reflection, draw
        self.next_id += 1
        _, r.box, r.reg_mask = plan_region(self.raw, mask_e, self.lum_e, self.t, square=draw)
        self._init_area(r)
        self.removals.append(r)
        measured("reflection_area" if reflection else "area", time.time() - t0)  # a reflection's: half size
        return r

    def plan_removal(self, mask_e, hints=None):
        """A removal for mask_e that waits for its model ("Split selection": one per part, split_selection): its area
        is planned now and rendered at its first variant, from the photo with the removals before it applied, as a
        reopened removal's is (_load_area)."""
        r = Removal(self.next_id, mask_e)
        r.hints = list(hints or [])
        self.next_id += 1
        __, r.box, r.reg_mask = plan_region(self.raw, mask_e, self.lum_e, self.t, square=False)
        self._masks(r)
        r._load = self._load_area
        self._place(r)
        self.removals.append(r)
        return r

    def _init_area(self, r, upto=None):
        """The area image (photo with the earlier removals applied: those before `upto`, else all), its masks and
        preview placement. Its blend solver is made at the first blend (Removal.membrane)."""
        with self._area_lock:
            if r.reflection:  # shown from a half-size area (_place: _reflection_area), the model gets its own render
                self._masks(r)
                self._place(r)
                return
            srgb, r.gain = self.raw.render(r.box, r.gain, cfa=self.working_cfa(upto))  # gain None: from this area
            r.src = Image.fromarray((srgb * 255).round().astype(np.uint8))
            self._masks(r)
            r.membrane = None
            self._place(r)
        # for adopting results made before projects existed (_work_areas); quick PNG: they are only read back
        r.src.save(self.work / f"r{r.id}_src.png", compress_level=1)
        r.mask_img.save(self.work / f"r{r.id}_mask.png", compress_level=1)

    def _masks(self, r):
        """r's hole as an image and its feathered alpha (render space), and the chosen fill on its area."""
        r.mask_img = Image.fromarray((r.reg_mask * 255).astype(np.uint8))
        r.alpha = np.asarray(r.mask_img.filter(ImageFilter.GaussianBlur(3))).astype(np.float64) / 255.0
        r.hole_cache = {}
        r.flat = False
        r.filled = lambda r=r: np.asarray(Image.composite(r.candidates[r.chosen][1], r.src, self.hole(r)[0])
                                          ).astype(np.float64) / 255.0

    def _place(self, r):
        """Where the removal's area lands in base.png, and a per-channel tone curve from the render space to
        base.png's developed look (fitted on the pixels around the hole), for the window's preview."""
        y0, x0, h, w = self.raw.frame
        by0, by1, bx0, bx1 = r.box
        Y0, Y1, X0, X1 = rect_t((by0 - y0, by1 - y0, bx0 - x0, bx1 - x0), (h, w), self.t)
        s = self.base_scale
        Y0, Y1, X0, X1 = (int(round(v * s)) for v in (Y0, Y1, X0, X1))
        Y1, X1 = min(Y1, self.base.height), min(X1, self.base.width)
        r.base_rect = (Y0, Y1, X0, X1)
        size = (max(1, X1 - X0), max(1, Y1 - Y0))
        r.base_alpha = self._base_alpha(r, r.alpha)
        keep = r.base_alpha < 0.01
        if r.reflects():  # its area and curve, fitted on all of it (_reflection_area); placed again: rendered again,
            # from the data before it
            r.small = None
            self._reflection_area(r)
            return
        if r._src is None and not r.candidates:  # a part still waiting for its model (plan_removal): no preview yet,
            r.lut = [np.arange(256, dtype=np.uint8)] * 3  # this runs again when its area is rendered (_init_area)
            return
        if r._src is None and r.candidates:  # a reopened removal: outside its hole a variant IS the area
            label, im = r.candidates[r.chosen if r.chosen is not None else 0]  # (blend.seamless), no render needed
            area = np.asarray(im.convert("RGB"))
            if label in r.holes:  # a shadow variant changed more than the area's hole
                keep = keep & (self.hole(r, label)[2] < 0.01)
        else:
            area = np.asarray(r.src)
        src_o = np.asarray(Image.fromarray(np.ascontiguousarray(apply_t(area, self.t))).resize(size, Image.BILINEAR))
        base_c = self.base_arr[Y0:Y1, X0:X1]
        r.lut = [tone_curve(src_o[..., c][keep], base_c[..., c][keep]) for c in range(3)]

    def _base_alpha(self, r, alpha):
        """An area alpha (render space) in base.png's frame, over r.base_rect."""
        Y0, Y1, X0, X1 = r.base_rect
        return np.asarray(Image.fromarray(np.ascontiguousarray(apply_t((alpha * 255).astype(np.uint8), self.t))).resize(
            (max(1, X1 - X0), max(1, Y1 - Y0)), Image.BILINEAR)).astype(np.float32) / 255.0

    def hole(self, r, label=None):
        """(mask image, alpha, alpha in base.png) of a variant (default: the chosen one): the area's hole, or for a
        variant that also removed the object's shadow, that hole grown by what the model changed."""
        label = r.chosen_label() if label is None else label
        m = r.holes.get(label)
        if m is None:
            return r.mask_img, r.alpha, r.base_alpha
        if label not in r.hole_cache:
            mi = Image.fromarray((m * 255).astype(np.uint8))
            al = np.asarray(mi.filter(ImageFilter.GaussianBlur(3))).astype(np.float64) / 255.0
            r.hole_cache[label] = (mi, al, self._base_alpha(r, al))
        return r.hole_cache[label]

    def preview(self, r, idx=None):
        """(patch, alpha) of candidate idx (default: chosen) in base.png's frame and look."""
        idx = r.chosen if idx is None else idx
        label, im = r.candidates[idx]
        if label not in r.preview:
            mi, _al, base_al = self.hole(r, label)
            Y0, Y1, X0, X1 = r.base_rect
            size = (max(1, X1 - X0), max(1, Y1 - Y0))
            if reflection_variant(label):  # at its strength (set_strength clears this)
                r.preview[label] = (self._reflection_preview(r), base_al)
                return r.preview[label]
            # outside its hole a variant is the area itself (blend.seamless): a reopened removal needs no render
            a = np.asarray(Image.composite(im, r.src, mi)) if r._src is not None else np.asarray(im.convert("RGB"))
            a = np.stack([r.lut[c][a[..., c]] for c in range(3)], -1)
            patch = np.asarray(Image.fromarray(np.ascontiguousarray(apply_t(a, self.t))).resize(size, Image.LANCZOS))
            r.preview[label] = (patch, base_al)
        return r.preview[label]

    def composite(self, only=None):
        """base.png with the chosen fill of every removal (only=[removals] to limit), as uint8 HxWx3."""
        out = self.base_arr.astype(np.float32)
        for r in self.removals:
            if r.deleted or r.chosen is None or (only is not None and r not in only):
                continue
            patch, al = self.preview(r)
            Y0, Y1, X0, X1 = r.base_rect
            sub = out[Y0:Y1, X0:X1]
            ph, pw = sub.shape[:2]
            a = al[:ph, :pw, None]
            if r.reflects():  # light taken away: its change goes on what the removals before it made (its preview is
                # base.png with only its own change, computed from the photo with them: drawn over, it hid them)
                sub += (patch[:ph, :pw].astype(np.float32) - self.base_arr[Y0:Y0 + ph, X0:X0 + pw]) * a
            else:
                sub[:] = sub * (1 - a) + patch[:ph, :pw].astype(np.float32) * a
        return np.clip(out, 0, 255).astype(np.uint8)

    def variant_view(self, r, idx=None):
        """(patch, alpha) of candidate idx as the photo shows it (the window's tiles, the panel's thumbnails): a
        reflection removal's change on what the removals before it made, as composite draws it; a fill as it is."""
        patch, al = self.preview(r, idx)
        before = [x for x in self.removals[:self.removals.index(r)] if not x.deleted and x.chosen is not None]
        if not r.reflects() or not before:
            return patch, al
        Y0, Y1, X0, X1 = r.base_rect
        h, w = patch.shape[:2]
        under = self.composite(only=before)[Y0:Y0 + h, X0:X0 + w].astype(np.int16)
        return np.clip(under + patch.astype(np.int16) - self.base_arr[Y0:Y0 + h, X0:X0 + w], 0, 255).astype(
            np.uint8), al

    def add_candidate(self, r, label, im):
        r.candidates.append((label, im))
        try:
            if not reflection_variant(label):  # (a reflection's: its light is all there is to compare)
                im.save(self.work / f"r{r.id}_{label.replace(' ', '')}.png")  # for comparing / debugging
        except OSError:
            pass
        if not r.user_picked:
            r.chosen = len(r.candidates) - 1

    def delete_variant(self, r, idx):
        """Drop variant idx of r for good (the project keeps no copy of it). If it was the chosen one, the variant
        before it is chosen (none if it was the last). New variants keep counting (FLUX 5 after FLUX 4, even if FLUX
        4 was deleted): a label is never reused. Returns the label."""
        label = r.candidates[idx][0]
        del r.candidates[idx]
        for d in (r.png, r.preview, r.holes, r.hole_cache, r.scale):
            d.pop(label, None)
        r.png.pop(label + "#hole", None)
        if r.chosen is not None and r.chosen >= idx:
            r.chosen = max(0, r.chosen - 1) if r.candidates else None
        log(f"#{r.id}: deleted variant {label}" + (f", chosen {r.chosen_label()}" if r.chosen is not None else ""))
        return label

    # -------------------------------------------------------------- engines
    def load_sam(self):
        """SAM 3's model on the GPU, without a photo: the window loads it while the photo is being prepared."""
        with self._engine_lock:
            if self.sam is None:
                t0 = time.time()
                self.sam = engines.SAM3(log)
                log(f"SAM 3 loaded in {time.time() - t0:.0f}s")
            return self.sam

    def get_sam(self):
        """SAM 3 with the photo analysed; reloaded if FLUX pushed it off the GPU."""
        with self._engine_lock:
            self.load_sam()
            if getattr(self.sam, "img", None) is None and getattr(self, "base", None) is not None:
                t0 = time.time()
                self.sam.set_image(self.base)
                log(f"SAM 3: photo analysed in {time.time() - t0:.1f}s")
            return self.sam

    def free_engines(self):
        """Every model but SAM 3 off the graphics card (out of memory: Session.run_model); get_engine loads one
        again. SAM 3 stays, as when SDXL's weights move to RAM: selecting goes on."""
        with self._engine_lock:
            for attr in ENGINE_ATTRS.values():
                if getattr(self, attr) is not None:
                    getattr(self, attr).unload()
                    setattr(self, attr, None)
        engines._free_gpu()

    def engine_loaded(self, model):
        if model == "osor":
            return self.flux is not None and self.flux.osor_loaded()
        spec = ENGINES.get(model)  # "fill" runs on FLUX's engine, kept in self.flux
        return getattr(self, ENGINE_ATTRS[spec.engine] if spec and spec.engine else model, None) is not None

    def get_engine(self, model):
        """SDXL, RORem, FLUX or Qwen-Image on the GPU — one at a time (16 GB): switching unloads the
        others, and SAM 3 for FLUX and Qwen-Image. OSOR is FLUX's engine with OSOR's adapter (loaded the first time).
        A card with less memory keeps SDXL's and RORem's weights in RAM and moves them per step, or layer by layer
        when another program leaves too little free (engines.SDXL.offload), and DAI's UNet and ControlNet
        (engines.DAI.offload), so SAM 3 stays there and a removal still runs."""
        with self._engine_lock:
            cls = ENGINES[model].engine
            name = ENGINE_ATTRS[cls]  # OSOR: FLUX's
            for other in ENGINE_ATTRS.values():
                if other != name and getattr(self, other) is not None:
                    getattr(self, other).unload()
                    setattr(self, other, None)
            if name in ("flux", "qwen") and self.sam is not None:
                self.sam.unload()
                self.sam = None
            t0 = time.time()
            if getattr(self, name) is None:
                setattr(self, name, getattr(engines, cls)(log))
            if model == "osor" and not self.flux.osor_loaded():
                self.flux.load_osor(log)
            if time.time() - t0 > 1:
                measured(f"{model}_load", time.time() - t0)
            return getattr(self, name)

    # -------------------------------------------------------------- generation
    def run_lama(self, r):
        t0 = time.time()
        self.check_stop()
        plan = self.tile_plan(r, "lama")
        raw = (engines.lama(r.src, r.mask_img) if plan is None else
               self._tiled(r, "lama", None, plan, "", r.id, progress=self.check_stop))
        im = blend.seamless(raw, r.src, r.reg_mask, r.membrane, seed=r.id, texture=self.texture(r, "lama", plan))
        r.prefill = Image.composite(im, r.src, r.mask_img)  # diffusion starts from this, not from the object
        r.scale["LaMa"] = self.enlarged(r, "lama", plan)
        self.add_candidate(r, "LaMa", im)
        if plan is None:
            measured("lama", time.time() - t0)
        log(f"#{r.id} LaMa in {time.time() - t0:.1f}s")
        return "LaMa", im

    def check_stop(self, *__):
        """Raise Stopped when the window's Stop was pressed (called at every step and square)."""
        if self.stop.is_set():
            raise Stopped()

    def run_model(self, r, model, prompt, progress=None):
        """One variant of `model` for r: (label, image). Session.stop ends it at its next step: Stopped, and nothing
        is added (its number is used again by the next one)."""
        k = r.counts.get(model, 0)

        def step(i, total):
            self.check_stop()
            if progress:
                progress(i, total)
        try:
            self.check_stop()
            return self._run_model(r, model, prompt, step)
        except Stopped:
            r.counts[model] = k
            r.holes.pop(f"{MODELS[model]} {k + 1}", None)
            engines._free_gpu()
            log(f"#{r.id}: stopped, {MODELS[model]} {k + 1} dropped")
            raise
        except Exception as e:
            if not engines._out_of_memory(e):
                raise
            oom = (str(e).splitlines() or [type(e).__name__])[0][:160]
        # out of the except: its traceback no longer holds the step's tensors on the card
        r.counts[model] = k
        r.holes.pop(f"{MODELS[model]} {k + 1}", None)
        self.free_engines()
        log(f"#{r.id}: out of video memory in {MODELS[model]} {k + 1} ({oom}): the models are off the card")
        raise Fail(_("The graphics card ran out of memory for {model}. AI Remove has freed it: try again, or first "
                     "close the programs using the card (games, other AI apps), or choose LaMa, which needs the "
                     "least.", model=MODELS[model]))

    def _run_model(self, r, model, prompt, progress):
        eng = self.get_engine(model)
        if model in REFLECTION_MODELS:
            return self._reflection_variant(r, model, eng, progress)
        if model == "qwen":
            eng.hint = ", ".join(r.hints)
        if model in DRAW_MODELS:
            prompt = prompt.strip()
            if not prompt:
                raise Fail(_("Describe what to draw, in English (e.g. a wooden bench)."))
        k = r.counts.get(model, 0) + 1
        r.counts[model] = k
        seed = self.seed + 97 * r.id + ENGINES[model].seed + k
        if model == "flux":  # the text is encoded once per prompt (CPU, slow): not part of a variant's time
            eng.embeddings(f"{prompt}, {engines.DEFAULT_PROMPT}" if prompt else engines.DEFAULT_PROMPT, log)
        elif model in DRAW_MODELS:
            eng.embeddings(prompt, log)
        elif model == "osor":
            eng.embeddings(engines.OSOR_PROMPT, log, tokens=512)
        t0 = time.time()
        label = f"{MODELS[model]} {k}"
        plan = self.tile_plan(r, model)
        if plan is not None and model == "osor":  # an oblong area: in squares, effects joined
            effect = np.zeros(r.reg_mask.shape, np.uint8)
            raw_fill = self._tiled(r, model, eng, plan, prompt, seed, progress, effect=effect)
            hole = self._effect_hole(r, Image.fromarray(effect))
            if hole is not None:
                r.holes[label] = hole
        elif plan is not None:  # a long removal: in squares along the hole (tiles.py)
            raw_fill = self._tiled(r, model, eng, plan, prompt, seed, progress)
        elif model in SDXL_LIKE:
            # upright (SDXL_UPRIGHT); the sky the hole continues is held for the first steps (its colour is fixed
            # after the blend)
            up, down = (self._up, self._down) if SDXL_UPRIGHT else (lambda a: a, lambda a: a)
            flat = self.flat(r)
            hold = None if flat is None else (up(Image.fromarray(flat[1])), up(flat[0]))
            raw_fill = down(eng.fill(up(r.src), up(r.mask_img), prompt, seed, strength=SDXL_STRENGTH,
                                     progress=progress, hold=hold))
        elif model in DRAW_MODELS:  # upright, the prompt alone, in one pass (DRAW_MODELS)
            raw_fill = self._down(eng.fill(self._up(r.src), self._up(r.mask_img), prompt, seed, progress=progress,
                                           log=log, draw=True))
        elif model == "flux":
            # FLUX sees the area as the sensor stores it (a portrait photo on its side), unlike SDXL: sideways it keeps
            # skies clean, and upright it fills a standing, person-shaped hole with something standing — a signboard
            # on a path (4 variants in 8), a flag on a tower's edge (2 in 8), a new woman holding the bag left outside
            # the selection (6 in 8). Sideways: no signboards or flags, and a person once (legs, upside down).
            raw_fill = eng.fill(r.src, r.mask_img, prompt, seed, progress=progress, log=log)
        elif model == "qwen":
            raw_fill = self._qwen(eng, r.src, r.mask_img, prompt, seed, progress)
        else:  # OSOR: no prompt; it also says how far the object's shadow and reflection go
            raw_fill, effect = self._effect_fill(model, eng, r.src, r.reg_mask, seed, progress)
            hole = self._effect_hole(r, effect)
            if hole is not None:
                r.holes[label] = hole
        hole = r.holes.get(label)
        texture = self.texture(r, model, plan)
        if hole is None:
            im = blend.seamless(raw_fill, r.src, r.reg_mask, r.membrane, seed=seed, texture=texture)
        else:
            im = blend.seamless(raw_fill, r.src, hole, seed=seed, texture=texture)
        # SDXL only: its colours drift (a blue sky comes out grey) and seamless() over-corrects the held sky, which
        # match_flat puts right. RORem keeps the photo's colours: there match_flat only pulled the region towards
        # the colours spread in from the edge, and its border showed as a ghost of the selection's shape (a bin on a
        # wall, a pole's band in the sky, curves in a doorway: 6 of 22 removals on the bench, gone without it; a held
        # blue sky stays within 3 levels of the photo's)
        if model == "sdxl" and r.flat is not None:
            im = blend.match_flat(im, r.flat[1], r.flat[0])
        r.scale[label] = self.enlarged(r, model, plan)
        self.add_candidate(r, label, im)
        if plan is None:  # a tiled variant's time is the squares' (measured each)
            measured(f"{model}_variant", (time.time() - t0) / self.pass_cost(r, model))
        oblong = model == "qwen" and plan is None and self.pass_cost(r, model) > 1
        log(f"#{r.id} {label} in {time.time() - t0:.0f}s"
            + (f" ({len(plan[1])} squares of {plan[1].T} px at {plan[0]})" if plan is not None else "")
            + (" (one pass at {}x{})".format(*eng.drawn) if oblong else "")
            + (f" (prompt: {prompt or 'default'})" if model in ("sdxl", "flux") + DRAW_MODELS else "")
            + (f" (removing: {eng.what})" if model == "qwen" and eng.what else "")
            + (f" | shadow/reflection: +{int((hole & ~r.reg_mask).sum())} px" if hole is not None else ""))
        return label, im

    def _reflection_variant(self, r, model, eng, progress):
        """A reflection removal's result ("Remove reflections"): the reflection's light, found once (the model sees
        the area upright, as the photo is seen), taken away where the selection is and fading out around it
        (REFLECTION_FEATHER; a whole-photo selection: everywhere), as much as its strength says (set_strength). One
        result per removal: asked again, it is the same one."""
        done = next(((lb, im) for lb, im in r.candidates if reflection_variant(lb)), None)
        if done is not None:
            return done
        r.counts[model] = 1
        label = f"{MODELS[model]} 1"
        t0 = time.time()
        if r.light is None:  # from the area rendered as floats (r.src is rounded to 8 bits, for the window)
            srgb, __ = self.raw.render(r.box, r.gain, cfa=self.working_cfa(r))
            up = self._up(srgb.astype(np.float32))
            del srgb
            clean, __ = eng.remove(up, progress)
            r.light = engines.reflection_light(up, clean)
            del up
            measured(f"{model}_variant", time.time() - t0)
        im = self._reflection_result(r, label)
        self.add_candidate(r, label, im)
        log(f"#{r.id} {label} in {time.time() - t0:.1f}s: the reflection's light is "
            f"{float(r.light.mean()) / max(1e-6, float(self._reflection_area(r).mean())):.1%} of the area's; "
            f"{round(100 * r.strength)} % of it taken away")
        return label, im

    def _reflection(self, r):
        """(light, alpha) of a reflection removal at its area's size, sensor orientation: its light (Removal.light)
        enlarged, and where it is taken away — the selection, fading out around it (feathered). For the DNG; kept for
        the last removal asked about."""
        key = (r.id, id(r.light), r.reg_mask.shape)
        if getattr(self, "_reflection_of", (None,))[0] != key:
            up_size = self._up(np.zeros(r.reg_mask.shape, bool)).shape[::-1]  # (width, height) upright
            light = self._down(engines.enlarged_light(r.light, up_size))
            self._reflection_of = (key, light, feathered(r.reg_mask, REFLECTION_FEATHER * max(r.reg_mask.shape)))
        return self._reflection_of[1:]

    def _reflection_area(self, r):
        """A reflection removal's area for the window (Removal.small): linear light (render space, float32), as the
        photo is seen, at base.png's size, from the data before it — through RawDNG.render_small, a whole photo in
        ~0.5 s where demosaicing it at full size takes 4. Its gain, the first time, from it (as render's). And its
        curve to base.png's look (Removal.lut): its result differs from the photo a little all over (a whole-photo
        one has no "around"), so it is fitted on all of the area, the photo as it was."""
        if r.small is None:
            with self._area_lock:
                lin, r.gain = self.raw.render_small(r.box, r.gain, cfa=self.working_cfa(r))
            lin = self._up(lin)
            Y0, Y1, X0, X1 = r.base_rect
            size = (max(1, X1 - X0), max(1, Y1 - Y0))
            r.small = np.clip(engines._resized(lin, size, Image.BOX), 0, None)
            # bilinear, as a fill's curve: from values with their noise, which base.png's own development sees (box
            # averaged: 0.3 levels further from LightCraft's render of the DNG)
            src_o = np.asarray(Image.fromarray(SRGB16[(np.clip(lin, 0, 1) * 65535 + 0.5).astype(np.uint16)])
                               .resize(size, Image.BILINEAR))
            base_c = self.base_arr[Y0:Y0 + size[1], X0:X0 + size[0]]
            r.lut = [tone_curve(src_o[..., c].ravel(), base_c[..., c].ravel()) for c in range(3)]
        return r.small

    def _reflection_result(self, r, label):
        """A reflection removal's result as a variant: its scale (1: nothing is redrawn) and no picture — the window
        shows it from its area and light at its strength (_reflection_preview), the raw gets that light
        (working_cfa)."""
        r.scale[label] = 1.0
        return None

    def set_strength(self, r, strength):
        """How much of a reflection removal's light is taken away (0 to model_files.REFLECTION_MAX): its preview
        and the DNG follow."""
        r.strength = float(np.clip(strength, 0.0, engines.mf.REFLECTION_MAX))
        r.preview.clear()

    def _reflection_preview(self, r):
        """A reflection removal at its strength in base.png's frame and look: base.png with only the change (a tone
        curve over the whole photo would lose its local look — clarity, texture), computed at base.png's size, so
        that the window's slider redraws it at once. What does not change with the strength is kept for the last
        removal asked about."""
        Y0, Y1, X0, X1 = r.base_rect
        key = (r.id, id(r.light), id(r.small))
        if getattr(self, "_reflection_base", (None,))[0] != key:
            lin = self._reflection_area(r)
            size = lin.shape[1::-1]
            light = r.light.astype(np.float32)  # upright, as base.png
            light = np.clip(engines._resized(light, size, Image.BICUBIC if size[0] > light.shape[1] else Image.BOX),
                            0, None)
            take = light * feathered(r.base_alpha > 0.5, REFLECTION_FEATHER * max(size))[..., None]
            tabs = [r.lut[c][SRGB16] for c in range(3)]  # linear light, 16 bits -> base.png's look, per channel
            before = self._look(tabs, lin)
            self._reflection_base = (key, lin, take, tabs, before)
        __, lin, take, tabs, before = self._reflection_base
        d = self._look(tabs, lin - r.strength * take) - before
        h, w = d.shape[:2]
        return np.clip(self.base_arr[Y0:Y0 + h, X0:X0 + w] + d, 0, 255).astype(np.uint8)

    @staticmethod
    def _look(tabs, lin):
        """Linear light (render space, 0..1) in base.png's look, through 16-bit tables (tabs: one per channel): a
        whole photo in ~0.1 s, not 0.2 as through the sRGB curve itself — the same, but for a level on 0.1 % of
        the pixels."""
        i = (np.clip(lin, 0, 1) * 65535 + 0.5).astype(np.uint16)
        return np.stack([tabs[c][i[..., c]] for c in range(3)], -1).astype(np.int16)

    def _qwen(self, eng, src, mask, prompt, seed, progress=None, seen=None, what=None):
        """Qwen-Image sees the area upright, as the photo is seen: it names the selection first, and on its side a
        pole across columns was named "the overhead cable" and stayed (upright: "the floor lamp", removed). seen,
        what: a square's condition picture and the removal's name (Session._tiled)."""
        return self._down(eng.fill(self._up(src), self._up(mask), prompt, seed, progress=progress, log=log,
                                   seen=None if seen is None else self._up(seen), what=what))

    def _up(self, a):
        """An area image or array (sensor orientation) as the photo is seen; PIL in, PIL out."""
        o = np.ascontiguousarray(apply_t(np.asarray(a), self.t))
        return Image.fromarray(o) if isinstance(a, Image.Image) else o

    def _down(self, a):
        """The inverse of _up."""
        o = np.ascontiguousarray(invert_t(np.asarray(a), self.t))
        return Image.fromarray(o) if isinstance(a, Image.Image) else o

    def flat(self, r):
        """The part of r's hole that continues a sky (or another flat surface) and its colours (blend.flat_region),
        once per removal; None when it is too small to matter."""
        if r.flat is False:
            region, field = blend.flat_region(np.asarray(r.src), r.reg_mask, r.membrane)
            r.flat = (region, field) if region.sum() >= max(400, 0.01 * r.reg_mask.sum()) else None
        return r.flat

    # -------------------------------------------------------------- long removals, in squares (tiles.py)
    @staticmethod
    def tile_seconds(model, size, refine=False):
        """What one square takes on this PC (measured), drawn or redrawn ("Full detail")."""
        return expected(f"{model}_{'refine' if refine else 'tile'}{size}")

    def tile_plan(self, r, model, label=None, refine=False):
        """(engine size, tiles.Plan) to fill r's hole in squares, or None for one pass as before. label: the variant
        whose hole it is (OSOR variants have their own). For a variant: only a thin hole, only when one
        pass would enlarge the fill more than TILE_FROM times, in squares as small as TILE_BUDGET allows. For a
        refinement ("Full detail"): any hole, as near the engine's size as REFINE_BUDGET allows. An area longer than
        a square (plan_region square=False) is always filled in squares, by every engine: at worst squares of its
        short side, each as one pass would be; by Qwen-Image only beyond QWEN_ONE_PASS. Something new drawn
        (DRAW_MODELS): always one pass, in its square area."""
        sizes = TILE_SIZES.get(model)
        oblong = r.reg_mask.shape[0] != r.reg_mask.shape[1]
        if not sizes or model in DRAW_MODELS or (not refine and not oblong and model not in TILED_VARIANTS):
            return None
        if model == "qwen" and not refine and self.qwen_one_pass(r):
            return None
        own = label if label in r.holes else None
        key = (model, refine, own)  # decided once per removal: its variants are all made alike
        if key not in r.plans:
            r.plans[key] = self._tile_plan(r.holes[own] if own else r.reg_mask, model, sizes, refine)
        return r.plans[key]

    @staticmethod
    def qwen_one_pass(r):
        """Whether Qwen-Image draws r's area in one pass, in its own shape (QWEN_ONE_PASS)."""
        return max(r.reg_mask.shape) <= QWEN_ONE_PASS * min(r.reg_mask.shape)

    @staticmethod
    def pass_cost(r, model):
        """What one pass of `model` over r's area takes, in passes over a square area: Qwen-Image draws an oblong area
        in its own shape (QWEN_ONE_PASS), so its time grows with the area's length."""
        return max(r.reg_mask.shape) / min(r.reg_mask.shape) if model == "qwen" else 1.0

    def _tile_plan(self, hole, model, sizes, refine):
        short = min(hole.shape)
        oblong = hole.shape[0] != hole.shape[1]
        one = sizes[0] if short <= sum(sizes) // 2 else sizes[-1]  # the size one pass uses
        if not oblong and short <= (1.5 if refine else TILE_FROM) * one:
            return None
        width, length = tiles.shape(hole)
        if not refine and not oblong and length < TILE_LONG * width:
            return None
        budget = REFINE_BUDGET if refine else TILE_BUDGET
        best = None
        if refine or model in TILED_VARIANTS:
            for size in sizes:
                secs = self.tile_seconds(model, size, refine)
                for f in TILE_SCALES:
                    T = int(size * f) // 16 * 16
                    if T >= 0.8 * short:  # hardly better than one pass
                        break
                    if width > TILE_WIDE * T:  # each square must see the photo across the hole
                        continue
                    n = len(tiles.squares(hole, T))
                    if n * secs <= budget:
                        if best is None or (f, n) < best[:2]:
                            best = (f, n, size, T)
                        break  # larger squares only enlarge more
        if best is None:
            if not oblong:
                return None
            best = (0, 0, one, short)  # squares of the short side: each as one pass would be
        __, __, size, T = best
        return size, tiles.Plan(hole, T)

    @staticmethod
    def long(r):
        """Whether r's hole is long and thin (a pole, a cable, a railing; not a person): TILE_LONG."""
        if r.shape is None:
            r.shape = tiles.shape(r.reg_mask)
        width, length = r.shape
        return length >= TILE_LONG * width

    @classmethod
    def thin(cls, r):
        """Whether r's hole is a cord, a cable, a wire or a closely selected pole: long and at most THIN px wide."""
        return cls.long(r) and r.shape[0] <= THIN

    def variant_seconds(self, r, model):
        """What one variant of `model` will take for r (for the progress bar)."""
        plan = self.tile_plan(r, model)
        if plan is None:
            return expected("lama" if model == "lama" else f"{model}_variant") * self.pass_cost(r, model)
        return len(plan[1]) * self.tile_seconds(model, plan[0]) + expected("tiled_blend")

    def _tiled(self, r, model, eng, plan, prompt, seed, progress=None, src=None, strength=1.0, effect=None):
        """r's raw fill made square by square (tiles.Plan.fill); src (default: the area) and strength < 1 redraw a
        fill already in the hole. SDXL sees each square upright, with the sky it continues held. OSOR:
        `effect` (uint8, the area's shape) gets what each square changed (their shadow and reflection maps)."""
        size, P = plan
        up, down = (self._up, self._down) if model in SDXL_LIKE and SDXL_UPRIGHT else (lambda a: a, lambda a: a)
        flat = self.flat(r) if model in SDXL_LIKE and strength >= 1 else None
        key = f"{model}_{'tile' if strength >= 1 else 'refine'}{size}"
        what, seen = None, {}
        t0 = time.time()
        if model == "qwen":  # named once in the whole area, its squares read in one encoder session (Qwen.prepare)
            area = np.asarray(r.src.convert("RGB"))
            seen = {k: Image.fromarray(np.ascontiguousarray(area[st[0]])) for k, st in enumerate(P.steps) if st}
            if not QWEN_SQUARES_SEE_AREA:  # only the first square: the others see the earlier squares' fill
                seen = dict(list(seen.items())[:1])
            what = eng.prepare(self._up(r.src), self._up(r.mask_img),
                               [(self._up(im), self._up(Image.fromarray(P.steps[k][1].astype(np.uint8) * 255)))
                                for k, im in seen.items()], prompt, log)

        def one(img, mask, k):
            s = seed + 7919 * k
            if model == "flux":
                out = eng.fill(img, mask, prompt, s, log=log, strength=strength, size=size, progress=self.check_stop)
            elif model == "lama":
                out = engines.lama(img, mask)
            elif model == "qwen":
                out = self._qwen(eng, img, mask, prompt, s, self.check_stop, seen.get(k), what)
            elif model == "osor":
                out, eff = self._effect_fill(model, eng, img, np.asarray(mask) > 127, s, self.check_stop)
                sl = P.steps[k][0]
                effect[sl] = np.maximum(effect[sl], np.asarray(eff.convert("L")))
            else:
                hold = None
                if flat is not None:
                    sl = P.steps[k][0]
                    region = flat[0][sl] & (np.asarray(mask) > 127)
                    if region.sum() >= 400:
                        hold = (up(Image.fromarray(np.ascontiguousarray(flat[1][sl]))), up(region))
                out = down(eng.fill(up(img), up(mask), prompt, s, strength=SDXL_STRENGTH if strength >= 1 else strength,
                                    hold=hold, progress=self.check_stop))
            return out
        out = P.fill(r.src if src is None else src, one, progress)
        secs = time.time() - t0
        measured(key, secs / max(1, len(P)))  # a square with its share of the matching (blend.Membrane)
        redrawn = "" if strength >= 1 else f", redrawn at {strength}"
        log(f"#{r.id}: {len(P)} squares of {P.T} px ({model} at {size}{redrawn}) in {secs:.0f}s")
        return out

    @staticmethod
    def texture(r, model, plan):
        """Whether the blend adds texture copied from around the hole (blend.texture_field): only to a fill made in
        one pass, as before. Along a long removal the copied patches carry the edges next to it (columns beside a
        plain wall) into the fill as streaks — measured at every square size, 1.25x to 3.5x. Nor to an oblong area
        drawn by Qwen-Image in one pass (QWEN_ONE_PASS): on steps next to a paved floor it added dark pits. Nor to
        something new drawn (DRAW_MODELS): the ring's texture is the surroundings', not the new object's."""
        return plan is None and r.reg_mask.shape[0] == r.reg_mask.shape[1] and model not in DRAW_MODELS

    def refine_model(self):
        """The engine "Full detail" redraws with: FLUX (the most detail), else SDXL; None without a GPU model."""
        return next((m for m in ("flux", "sdxl") if engines.usable(m)), None)

    @staticmethod
    def enlarged(r, model, plan=None):
        """How many photo pixels one pixel of a fill of `model` for r covers (1: drawn at the photo's resolution)."""
        if plan is not None:
            return plan[1].T / plan[0]
        if model == "qwen":  # in the area's own shape, QWEN_SIZE on its short side
            return min(r.reg_mask.shape) / engines.QWEN_SIZE
        side = max(r.reg_mask.shape)
        if model in ("flux", "osor") + DRAW_MODELS:
            return side / (engines.FLUX_SIZES[0] if side <= sum(engines.FLUX_SIZES) // 2 else engines.FLUX_SIZES[1])
        return side / ENGINES[model].sizes[0]

    def refine_check(self, r):
        """Whether "Full detail" would redraw r's chosen variant sharper — a long removal's variant drawn smaller than
        the photo (more than 1.6 times), not redrawn already — and why not, for the window: (ok, why) with why one of
        "ok", "none" (no variant chosen), "done" (redrawn already), "model" (no FLUX nor SDXL), "shape" (not a long
        removal: in squares a person's or a car's hole gets pieces of things drawn in it), "sharp" (drawn near the
        photo's resolution already: a reflection removal redraws nothing) or "draw" (something new drawn: DRAW_MODELS,
        never redrawn)."""
        label = r.chosen_label()
        if label is None:
            return False, "none"
        if reflection_variant(label):
            return False, "sharp"
        if r.draws():
            return False, "draw"
        if label.endswith(REFINED):
            return False, "done"
        if self.refine_model() is None:
            return False, "model"
        if not self.long(r):
            return False, "shape"
        f = r.scale.get(label)  # unknown for variants of a reopened project: made in one pass
        if f is None:
            f = self.enlarged(r, LABEL_MODELS.get(label.split()[0], "lama"))
        return (True, "ok") if f > 1.6 else (False, "sharp")

    def can_refine(self, r):
        return self.refine_check(r)[0]

    def refine_seconds(self, r):
        model = self.refine_model()
        plan = self.tile_plan(r, model, r.chosen_label(), refine=True) if model else None
        return 0.0 if plan is None else len(plan[1]) * self.tile_seconds(model, plan[0], True) + expected("tiled_blend")

    def refine(self, r, prompt="", progress=None):
        """"Full detail": r's chosen variant redrawn in squares near the engine's own size (tiles.py), at
        REFINE_STRENGTH — what it shows stays, its detail is drawn at the photo's resolution. A new variant
        "<label> HD", chosen. Returns (label, image) or None when there is nothing to gain."""
        label = r.chosen_label()
        model = self.refine_model()
        plan = self.tile_plan(r, model, label, refine=True) if self.can_refine(r) else None
        if plan is None:
            return None
        eng = self.get_engine(model)
        if model == "flux":
            eng.embeddings(f"{prompt}, {engines.DEFAULT_PROMPT}" if prompt else engines.DEFAULT_PROMPT, log)
        t0 = time.time()
        mask_img, __, __ = self.hole(r, label)
        src = Image.composite(r.candidates[r.chosen][1], r.src, mask_img)
        seed = self.seed + 97 * r.id + 5000 + len(r.candidates)
        try:
            raw = self._tiled(r, model, eng, plan, prompt, seed, progress, src=src, strength=REFINE_STRENGTH)
        except Stopped:
            engines._free_gpu()
            log(f"#{r.id}: Full detail stopped")
            raise
        hole = r.holes.get(label)
        if hole is None:
            im = blend.seamless(raw, r.src, r.reg_mask, r.membrane, seed=seed, texture=self.texture(r, model, plan))
        else:
            im = blend.seamless(raw, r.src, hole, seed=seed, texture=self.texture(r, model, plan))
        labels = {c[0] for c in r.candidates}
        new, n = label + REFINED, 2
        while new in labels:
            new, n = f"{label}{REFINED} {n}", n + 1
        if hole is not None:
            r.holes[new] = hole
        r.scale[new] = self.enlarged(r, model, plan)
        self.add_candidate(r, new, im)
        r.chosen = len(r.candidates) - 1
        log(f"#{r.id} {new} in {time.time() - t0:.0f}s")
        return new, im

    def _effect_fill(self, model, eng, src, hole, seed, progress=None):
        """OSOR on an area (sensor orientation), shown to it upright — as the photo is seen: it recognises a shadow
        by where the light comes from and where the ground is — and turned back. Returns (image, effect) in the
        area's orientation."""
        img, effect = eng.fill_osor(self._up(src), self._up(Image.fromarray((hole * 255).astype(np.uint8))), seed=seed,
                           progress=progress, log=log)
        return self._down(img), self._down(effect)

    def _effect_hole(self, r, effect):
        """The hole of an OSOR variant: the area's hole plus what the model changed beyond it (the
        object's shadow, its reflection), slightly grown like the object's own hole. None if that adds nothing
        worth it. The very edge of the area stays out: the blend needs photo all around the hole."""
        e = np.asarray(effect.convert("L")) > 127
        side = max(e.shape)
        e = grow(e, max(3, side // 250))
        b = max(2, side // 100)
        e[:b], e[-b:], e[:, :b], e[:, -b:] = False, False, False, False
        extra = e & ~r.reg_mask
        if extra.sum() < max(50, 0.02 * r.reg_mask.sum()):
            return None
        return r.reg_mask | e

    def shadow_model(self):
        """The model "Includi l'ombra" uses besides SAM 3: OSOR, when it is installed and usable."""
        return next((m for m in engines.SHADOW_MODELS if engines.usable(m)), None)

    def _shadow_pass(self, model, eng, mask_e, margin, progress=None):
        """The model's effect map over the area around mask_e (side = margin x the object), on the whole sensor
        frame, and whether it reaches the area's edge (the shadow goes on beyond it)."""
        _t, box, hole = plan_region(self.raw, mask_e, self.lum_e, self.t, margin=margin)
        srgb, __ = self.raw.render(box, None, cfa=self.working_cfa())
        src = Image.fromarray((srgb * 255).round().astype(np.uint8))
        __, effect = self._effect_fill(model, eng, src, hole, self.seed, progress)
        a = np.asarray(effect.convert("L")) > 127
        b = max(2, a.shape[0] // 50)
        edge = np.ones_like(a)
        edge[b:-b, b:-b] = False
        e = np.zeros(self.raw.cfa.shape[:2], bool)  # a picture's pixels have a third axis, its colours
        y0, y1, x0, x1 = box
        e[y0:y1, x0:x1] = a
        return e, box, (a & edge).sum() > 0.005 * edge.sum()

    def find_shadow(self, mask_e, progress=None, margin=SHADOW_MARGIN, parts=None):
        """"Includi l'ombra": what OSOR removes together with the selected objects — their shadows,
        their reflections — as a bool mask in base.png's frame, outside the selection; None if there is nothing.
        Looked for part by part (split_selection, as the removals will be made; parts: already split): in one area
        around people all over a photo, each would be a few pixels in the model's view, and so would its shadow."""
        model = self.shadow_model()
        if model is None:
            raise Fail(_("OSOR is not installed: it finds the shadow (see the installer)"))
        parts = split_selection(mask_e, self.base_scale) if parts is None else parts
        found = [m for m in (self._shadow_of(model, p, progress, margin) for p in parts) if m is not None]
        if not found:
            return None
        m = np.logical_or.reduce(found) & ~mask_e  # one part's shadow is never another part
        if len(parts) > 1:
            log(f"shadow: {len(found)} of {len(parts)} parts have one, {int(m.sum())} px")
        return m if m.any() else None

    def _shadow_of(self, model, mask_e, progress, margin):
        """One part's shadow (find_shadow). Its area is the size of a removal's: the smaller the object is in the
        model's 512/768 px view, the less it sees of its shadow. When the shadow reaches the area's edge, once more in
        a larger area."""
        t0 = time.time()
        eng = self.get_engine(model)
        e, box, beyond = self._shadow_pass(model, eng, mask_e, margin, progress)
        if beyond:
            e2, box2, __ = self._shadow_pass(model, eng, mask_e, margin * 1.6, progress)
            if box2[1] - box2[0] > box[1] - box[0]:  # not already the whole photo's height or width
                log("shadow: it goes beyond the area, looked again in a larger one")
                e, box = e2, box2
        y0, y1, __, __ = box
        # the effect map is coarse (OSOR: 1/8 of its 512/768 px view): the band of one
        # or two of its cells around the object is its blur, not a shadow
        side = y1 - y0
        view = engines.FLUX_SIZES[0] if side <= sum(engines.FLUX_SIZES) // 2 else engines.FLUX_SIZES[1]
        cell = side / (view / 8)
        band_px = max(2, int(round(1.5 * cell * self.base_scale)))
        eff = self._sensor_to_base(e) & ~mask_e
        band = grow(mask_e, band_px) & ~mask_e
        m = eff & ~band
        lab, n = ndi.label(m)
        if n:  # specks are not a shadow
            sizes = ndi.sum(m, lab, range(1, n + 1))
            keep = np.zeros(n + 1, bool)
            keep[1:] = sizes >= max(30, 0.01 * mask_e.sum())
            m = keep[lab]
        if m.any():
            m |= eff & band & grow(m, band_px)  # the band only where a shadow crosses it, joining it to the object
        measured("shadow", time.time() - t0)
        log(f"shadow ({MODELS[model]}): {int(m.sum())} px next to a {int(mask_e.sum())} px selection, "
            f"in {time.time() - t0:.1f}s")
        return m if m.any() else None

    # -------------------------------------------------------------- output
    @property
    def out_format(self):
        """What the result is: 'DNG' for a RAW, else the picture's own format ('JPEG', 'PNG', ...)."""
        path = getattr(self, "src_path", None) or self.file
        return (imagefile.format_of(path) if path else None) or "DNG"

    def write_all(self):
        """The photo with every removal's chosen fill, always into the same <stem>-AIRemove.dng (a picture: .jpg,
        .png… as the original): created, stacked and given the original's development the first time; afterwards
        rewritten and reloaded in LightCraft (its own edits kept). A photo opened on its own: only written next to it.
        The project file is saved with it. Returns (path, photo id, updated?)."""
        rs = [r for r in self.removals if not r.deleted and r.chosen is not None]
        if not rs:
            raise Fail(_("No removal to save."))
        for r in rs:  # the areas of a reopened project, rendered now: not part of the save's time
            self.ensure_area(r)
        t0 = time.time()
        cfa = self.working_cfa()
        update = self.dng_path is not None and self.dng_path.exists()
        suffix = ".dng" if isinstance(self.raw, RawDNG) else self.src_path.suffix
        out = (self.dng_path if update else
               unique_path(self.src_path.with_name(f"{self.src_path.stem}-AIRemove{suffix}")))
        tmp = out.with_name(out.stem + ".tmp" + out.suffix)
        self.raw.write_cfa(str(tmp), cfa, [r.box for r in rs])
        if isinstance(self.raw, RawDNG):  # the app's DNG export has no EXIF: the original's, back in (exifcopy)
            try:
                log(f"EXIF from {self.src_path.name}: " + exifcopy.copy_exif(self.src_path, tmp))
            except Exception as e:  # the metadata never costs the save
                log(f"EXIF not copied from {self.src_path.name}: {e!r}")
        try:
            os.replace(tmp, out)
        except PermissionError:
            tmp.unlink(missing_ok=True)
            raise Fail(_("{file} is locked by another program: close it and save again.", file=out.name))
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
                same = os.path.normcase(os.path.abspath(inf["source"]["path"])) == os.path.normcase(str(out.resolve()))
                nid = self.dng_id if same and not inf.get("deleted") else None
            except Fail:
                nid = None
        if nid is not None:
            self.lc.run([{"command": "photo.reload", "params": {"ids": [nid]}},
                         {"command": "library.select", "params": {"ids": [nid], "active": nid}}])
            log(f"reloaded in {self.lc.name} (id {nid})")
        else:
            nid = import_stacked(self.lc, self.pid, self.info, out, drop=drop)
            log(f"imported into {self.lc.name} (id {nid}), stacked with the original, same development")
        return nid

    def close(self):
        if self.raw is not None:
            self.raw.close()
            self.raw = None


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
        if show_panel(host):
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
    except Fail as e:
        log("ERROR:", e)
        if "--auto" in sys.argv or "--check" in sys.argv:  # no window: the caller reads stdout
            print(json.dumps({"ok": False, "error": str(e)}), flush=True)  # ASCII, as --check's
        else:
            try:
                import tkinter as tk
                from tkinter import messagebox
                r = tk.Tk(); r.withdraw(); messagebox.showerror("AI Remove", str(e)); r.destroy()
            except Exception:
                pass
    except Exception:
        log("ERROR:", traceback.format_exc())
        traceback.print_exc()
    # never through the normal shutdown once torch has touched the GPU: ROCm can hang in it (system.hard_exit)
    system.hard_exit(code)


if __name__ == "__main__":
    run()
