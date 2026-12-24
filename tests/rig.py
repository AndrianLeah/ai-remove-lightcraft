"""The panel, the window and a photo's Session with their real code and nothing around it: no Tk window, no app, no
model. A photo is a small picture made here; the models are stand-ins that record what is asked of them."""
import queue
import threading
import time
import types
from argparse import Namespace

import numpy as np
from PIL import Image

import airemove as A
import engines
import selection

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
    monkeypatch.setattr(engines, "_DEVICE", "cuda")  # the card they run on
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
        r.reflection, r.fill, r.hints, r.reg_mask = reflection, draw, list(hints or []), mask_e
        self.next_id += 1
        self.removals.append(r)
        return r

    def plan_removal(self, mask_e, hints=None):
        r = self.new_removal(mask_e, hints)
        r.base_rect = (0, H, 0, W)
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

    def close(self):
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
    p.sessions, p.gens = {}, {}
    p.events, p.jobs, p.overlays = queue.Queue(), queue.Queue(), queue.Queue()
    p.held, p.root, p.status = A.engine_holder(), Root(), Label()
    p.leftover_looked = True
    p.layout_before, p.overlay_files, p.overlay_shown, p.window_app, p.window = None, [], None, None, None
    p.busy = p.saving = p.closing = False
    p.job = p.cur = p.down = None
    p.stop_asked = threading.Event()
    return p


def events(p):
    """What was posted since the last time: [(kind, data)]."""
    out = []
    while not p.events.empty():
        out.append(p.events.get_nowait())
    return out


MASK = {"id": 1, "name": "Remove"}


class Root:
    """A Tk root for the code that closes a window: what it asked to run later runs with `turn`."""

    def __init__(self):
        self.later, self.destroyed, self.hidden = [], False, False

    def after(self, ms, f=None, *a):
        self.later.append(f)

    def turn(self, seconds=2.0, until=None):
        """The event loop for at most that long: ends once the window is destroyed, or `until` says so."""
        end = time.time() + seconds
        while time.time() < end and not (until() if until else self.destroyed):
            now, self.later = self.later, []
            for f in now:
                f()
            time.sleep(0.005)

    def destroy(self):
        self.destroyed = True

    def withdraw(self):
        self.hidden = True

    def deiconify(self):
        self.hidden = False


class Label:
    """A widget that is only told things: `told` holds its last options."""

    def __init__(self):
        self.told = {}

    def configure(self, **k):
        self.told.update(k)

    def __getattr__(self, name):  # pack, pack_forget, focus_set…: nothing to see
        if name.startswith("__"):
            raise AttributeError(name)
        return lambda *a, **k: None


def make_window(s, monkeypatch, **more):
    """An App without its window, on the Session s; `errors` holds the messages it showed."""
    import ui
    w = ui.App.__new__(ui.App)
    w.s, w.root, w.status, w.events, w.jobs = s, Root(), Label(), queue.Queue(), queue.Queue()
    w.sam_off = w.busy = w.extracting = w.writing = w.describing = w.closed = False
    w.shadow_wait, w.on_close, w.errors = 0, None, []
    w.clicks, w.base_ready, w.drawn = queue.Queue(), threading.Event(), threading.Event()
    w.drawn.set()
    w.sel = selection.Selection()
    w.pending_gen, w.making, w.next_status, w.job, w.cur = set(), None, None, None, None
    w.prompt_mode, w.prompt_text, w.prompt = None, {}, Label()
    w.shadow_found, w.shadow_next, w.sam_ready, w.tool = [], None, True, "sam"
    for name in ("update_buttons", "update_row", "render_main", "sam_worker", "preload_sdxl", "autosave"):
        if name not in more:
            setattr(w, name, lambda *a: None)
    w.set_idle_status = lambda text: w.status.configure(text=text)
    monkeypatch.setattr(ui.messagebox, "showerror", lambda title, msg, **k: w.errors.append(msg))
    for k, v in more.items():
        setattr(w, k, v)
    return w


def photo(monkeypatch, pid=1, removals=1, standalone=False, path=None):
    """A Session read already, with removals that each have two variants, the first chosen."""
    s = Photo(None if standalone else app(), args(pid))
    s.find()
    s.prepare()
    s.src_path = path
    for __ in range(removals):
        r = s.new_removal(s.init_mask)
        r.box, r.reg_mask, r.gain = (0, 1, 0, 1), np.ones((1, 1), bool), 1.0
        r.candidates, r.chosen = [("LaMa", s.base), ("FLUX 1", s.base)], 0
    return s


class Raw:
    """The photo's data, for write_all: `during` runs while the result is being written."""

    def __init__(self, during=lambda: None):
        self.during = during

    def write_cfa(self, path, cfa, boxes):
        self.during()
        with open(path, "wb") as f:
            f.write(b"the result")
