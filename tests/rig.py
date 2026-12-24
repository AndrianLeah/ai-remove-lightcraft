"""The panel, the window and a photo's Session with their real code and nothing around it: no Tk window, no app, no
model. A photo is a small picture made here; the models are stand-ins that record what is asked of them."""
import queue
import types
from argparse import Namespace

import numpy as np
from PIL import Image

import airemove as A
import engines

H, W = 30, 40


class Engine:
    """A model on the graphics card: `loads` counts how many were loaded; one unloaded cannot run, as the real ones."""
    loads = []

    def __init__(self, log=print):
        type(self).loads.append(self)
        self.pipe, self.osor, self.img, self.analysed = "weights", False, None, 0

    def run(self):
        return self.pipe

    def unload(self):
        del self.pipe

    def osor_loaded(self):
        return self.osor

    def load_osor(self, log=print):
        self.osor = True

    def set_image(self, img):
        self.img, self.analysed = img, self.analysed + 1


def fake_engines(monkeypatch):
    """Every model's engine a stand-in; returns {engine class: the ones loaded so far}."""
    made = {}
    for name in {s.engine for s in A.ENGINES.values() if s.engine} | {"SAM3"}:
        cls = type(name, (Engine,), {"loads": []})
        monkeypatch.setattr(engines, name, cls)
        made[name] = cls.loads
    monkeypatch.setattr(engines, "_free_gpu", lambda: None)
    return made


class Photo(A.Session):
    """A Session whose photo is made here: reading it, rendering an area and a fill take no time; which engine a
    variant runs on, the counters, the stop and the labels are the real code's."""
    thin_ones = leaking = ()

    def find(self):
        self.pid = self.args.id
        self.info = {"file_name": f"IMG_{self.pid}.CR3", "develop": {"masks": [{"id": 1, "name": "Remove"}]}}
        self.targets, self.prompt = [], ""

    def prepare(self):
        self.base = Image.new("RGB", (W, H), (self.pid or 0, 0, 0))
        self.base_arr, self.base_scale, self.work = np.asarray(self.base), 1.0, None
        self.init_mask = np.zeros((H, W), bool)
        self.init_mask[5:9, 5:9] = True

    def new_removal(self, mask_e, hints=None, reflection=False, draw=False):
        r = A.Removal(self.next_id, mask_e)
        r.reflection, r.fill, r.hints = reflection, draw, list(hints or [])
        self.next_id += 1
        self.removals.append(r)
        return r

    def area_ready(self, r):
        return True

    def thin(self, r):
        return r.id in self.thin_ones

    def leaks(self, r):
        return r.id in self.leaking

    def fit_area(self, r):
        self.leaking = tuple(i for i in self.leaking if i != r.id)

    def variant_seconds(self, r, model):
        return 1.0

    def run_lama(self, r):
        self.check_stop()
        r.candidates.append(("LaMa", self.base))

    def _run_model(self, r, model, prompt, progress):
        eng = self.get_engine(model)
        k = r.counts[model] = r.counts.get(model, 0) + 1
        eng.run()
        progress(1, 1)
        r.candidates.append((f"{A.MODELS[model]} {k}", self.base))
        r.chosen = len(r.candidates) - 1

    def save_project(self):
        pass


def args(pid=1):
    return Namespace(id=pid, raw=None, variants=None, auto=None, shadow=False, check=False, app=None)


def app():
    """The app's control channel, for a Session that asks it nothing."""
    return types.SimpleNamespace(name="LightCraft", host=types.SimpleNamespace(name="LightCraft", key="lightcraft"))


def make_panel(monkeypatch):
    """A Panel without its window: its worker's code runs on what is set here; `events` holds what it posts."""
    import panel
    monkeypatch.setattr(A, "Session", Photo)
    p = panel.Panel.__new__(panel.Panel)
    p.lc = app()
    p.host = p.lc.host
    p.sessions, p.gens, p.saved = {}, {}, {}
    p.events, p.jobs, p.overlays = queue.Queue(), queue.Queue(), queue.Queue()
    p.held = A.engine_holder()
    p.busy, p.closing, p.job = False, False, None
    return p


def events(p):
    """What was posted since the last time: [(kind, data)]."""
    out = []
    while not p.events.empty():
        out.append(p.events.get_nowait())
    return out


MASK = {"id": 1, "name": "Remove"}
