"""The AI models loaded now: one EngineHolder per process, shared by every photo's Session (the panel keeps a Session
per photo). Each Session used to keep its own reference to an engine: one photo changing model took it off the graphics
card, and the photos before it went on using what was left of it; or the same model was loaded twice."""
import threading
import time

import engines
from errors import Fail
from i18n import _


class EngineHolder:
    """specs: airemove.ENGINES. Its attributes sdxl, rorem, flux, qwen, dai (a model's engine: the first model using
    it names it, so OSOR and the generative fill are in flux) and sam are the ones loaded, None the others."""

    def __init__(self, specs, log=print, measured=lambda key, seconds: None):
        self.specs, self.log, self.measured = specs, log, measured
        self.lock = threading.RLock()
        self.attrs = {}
        for model, spec in specs.items():
            if spec.engine:
                self.attrs.setdefault(spec.engine, model)
        for attr in self.attrs.values():
            setattr(self, attr, None)
        self.sam, self.sam_photo = None, None  # SAM 3, and the picture it has analysed

    # -------------------------------------------------------------- SAM 3
    def load_sam(self):
        with self.lock:
            if self.sam is None:
                t0 = time.time()
                self.sam, self.sam_photo = engines.SAM3(self.log), None
                self.log(f"SAM 3 loaded in {time.time() - t0:.0f}s")
            return self.sam

    def sam_on(self, photo):
        """SAM 3 with the picture analysed (photo None: with none)."""
        with self.lock:
            sam = self.load_sam()
            if photo is not None and self.sam_photo is not photo:
                t0 = time.time()
                sam.set_image(photo)
                self.sam_photo = photo
                self.log(f"SAM 3: photo analysed in {time.time() - t0:.1f}s")
            return sam

    # -------------------------------------------------------------- the models that fill
    def _unload(self, attr):
        engine = getattr(self, attr)
        if engine is not None:
            setattr(self, attr, None)  # first: an unload that fails half way leaves nothing to use
            engine.unload()

    def free(self):
        """Every model but SAM 3 off the graphics card."""
        with self.lock:
            for attr in self.attrs.values():
                self._unload(attr)
        engines._free_gpu()

    def loaded(self, model):
        if model == "osor":
            return self.flux is not None and self.flux.osor_loaded()
        spec = self.specs.get(model)  # "fill" runs on FLUX's engine, kept in flux
        return getattr(self, self.attrs[spec.engine] if spec and spec.engine else model, None) is not None

    def get(self, model):
        """The model's engine, loaded now if it is not; the others go off the card first (one at a time). Fail for one
        that needs the card when PyTorch sees none: the menu may still offer it (engines.likely_device)."""
        with self.lock:
            if model in engines.NEED_CARD and not self.loaded(model) and engines.device() == "cpu":
                raise Fail(_("{model} is not installed or does not run on this computer (see --check)",
                             model=self.specs[model].label))
            cls = self.specs[model].engine
            name = self.attrs[cls]
            for other in self.attrs.values():
                if other != name:
                    self._unload(other)
            if name in ("flux", "qwen") and self.sam is not None:
                self._unload("sam")
                self.sam_photo = None
            t0 = time.time()
            if getattr(self, name) is None:
                setattr(self, name, getattr(engines, cls)(self.log))
            if model == "osor" and not self.flux.osor_loaded():
                self.flux.load_osor(self.log)
            if time.time() - t0 > 1:
                self.measured(f"{model}_load", time.time() - t0)
            return getattr(self, name)
