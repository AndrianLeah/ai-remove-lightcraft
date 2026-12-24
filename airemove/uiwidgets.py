"""The widgets of AI Remove's windows: the zoomable photo view, scrolling panels, steppers, buttons drawn as labels
(macOS), text fields with a hint, the model menu. Moved out of ui.py, which still offers every name here
(from uiwidgets import *)."""
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageTk
from scipy import ndimage as ndi

from i18n import _, _n, N_
from uitheme import *  # noqa: F401,F403
from uimodels import *  # noqa: F401,F403

def outline(u, width=2):
    """Edge pixels of a bool mask (computed on its bounding box only: quick on a full-size photo)."""
    e = np.zeros_like(u)
    sl = ndi.find_objects(u.astype(np.uint8))
    if sl and sl[0]:
        ys, xs = sl[0]
        y0, y1 = max(0, ys.start - 3), min(u.shape[0], ys.stop + 3)
        x0, x1 = max(0, xs.start - 3), min(u.shape[1], xs.stop + 3)
        sub = u[y0:y1, x0:x1]
        e[y0:y1, x0:x1] = sub ^ ndi.binary_erosion(sub, iterations=width)
    return e


class ZoomView:
    """A Canvas showing a PIL image fitted to it, with zoom (1 = fit, up to 400 % of the image's pixels) around a
    point and panning. Only the visible part is resampled, so it stays quick when zoomed in."""

    def __init__(self, canvas, on_change=None):
        self.c, self.on_change = canvas, on_change
        self.img, self._tk, self.last = None, None, None
        self.z, self.cx, self.cy = 1.0, 0.0, 0.0

    def size(self):
        w, h = self.c.winfo_width(), self.c.winfo_height()
        if w <= 1 or h <= 1:
            w, h = int(self.c.cget("width")), int(self.c.cget("height"))
        return max(1, w), max(1, h)

    def fit(self):
        cw, ch = self.size()
        return min(cw / self.img.width, ch / self.img.height)

    def scale(self):
        return self.fit() * self.z

    def set_image(self, img, keep=True):
        fresh = self.img is None or img.size != self.img.size or not keep
        self.img = img
        if fresh:
            self.z, self.cx, self.cy = 1.0, img.width / 2, img.height / 2
        self.render()

    def _clamp(self):
        s, (cw, ch), (W, H) = self.scale(), self.size(), self.img.size
        hw, hh = cw / s / 2, ch / s / 2
        self.cx = W / 2 if hw >= W / 2 else min(max(self.cx, hw), W - hw)
        self.cy = H / 2 if hh >= H / 2 else min(max(self.cy, hh), H - hh)

    def render(self):
        if self.img is None:
            return
        self._clamp()
        s, (cw, ch), (W, H) = self.scale(), self.size(), self.img.size
        x0, y0 = self.cx - cw / s / 2, self.cy - ch / s / 2
        ix0, iy0 = max(0, int(np.floor(x0))), max(0, int(np.floor(y0)))
        ix1, iy1 = min(W, int(np.ceil(x0 + cw / s))), min(H, int(np.ceil(y0 + ch / s)))
        out = (max(1, round((ix1 - ix0) * s)), max(1, round((iy1 - iy0) * s)))
        crop = self.img.crop((ix0, iy0, ix1, iy1))
        crop = crop.resize(out, Image.NEAREST) if s >= 2 else crop.resize(out, Image.BILINEAR, reducing_gap=2.0)
        self.last = crop  # what is on screen (tests save it)
        self._tk = ImageTk.PhotoImage(crop)
        self.c.delete("img", "mark")
        self.c.create_image((ix0 - x0) * s, (iy0 - y0) * s, image=self._tk, anchor="nw", tags="img")
        self.c.tag_lower("img")
        if self.on_change:
            self.on_change(self)

    def to_image(self, x, y):
        s, (cw, ch) = self.scale(), self.size()
        return self.cx + (x - cw / 2) / s, self.cy + (y - ch / 2) / s

    def to_canvas(self, ix, iy):
        s, (cw, ch) = self.scale(), self.size()
        return (ix - self.cx) * s + cw / 2, (iy - self.cy) * s + ch / 2

    def zoom(self, factor, x=None, y=None):
        if self.img is None:
            return
        cw, ch = self.size()
        x = cw / 2 if x is None else x
        y = ch / 2 if y is None else y
        ix, iy = self.to_image(x, y)
        z = min(max(self.z * factor, 1.0), max(1.0, 4.0 / self.fit()))
        if abs(z - self.z) < 1e-6:
            return
        self.z = z
        s = self.scale()
        self.cx, self.cy = ix - (x - cw / 2) / s, iy - (y - ch / 2) / s
        self.render()

    def zoom_to(self, y0, y1, x0, x1, margin=1.5):
        if self.img is None:
            return
        cw, ch = self.size()
        want = min(cw / max(1, (x1 - x0) * margin), ch / max(1, (y1 - y0) * margin))
        self.z = min(max(want / self.fit(), 1.0), max(1.0, 4.0 / self.fit()))
        self.cx, self.cy = (x0 + x1) / 2, (y0 + y1) / 2
        self.render()

    def reset(self):
        if self.img is not None:
            self.z = 1.0
            self.render()

    def pan(self, dx, dy):
        if self.img is not None and self.z > 1.0:
            s = self.scale()
            self.cx -= dx / s
            self.cy -= dy / s
            self.render()

    def percent(self):
        return 0 if self.img is None else round(self.scale() * 100)


class Scroll(tk.Frame):
    """A vertically scrollable frame (self.inner holds the content, as wide as the frame)."""

    def __init__(self, master, height, width, bg=None):
        bg = bg or CARD
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, height=height, width=width)
        sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="AI.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self.win, width=e.width))
        self.canvas.configure(yscrollcommand=sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        sb.pack(side="left", fill="y")


class Panel(tk.Frame):
    """The side panel's body (self.inner): as tall as the window. Content taller than that (a small screen, the
    model's description open) scrolls, with a scrollbar shown only then, over the content's right margin (so the
    content keeps its width and nothing wraps anew); on a taller window the content gets the extra height, so what
    is packed to expand (the variants) grows. fit() follows the content's size: the window calls it on every poll,
    as no event says that a frame's requested size changed."""

    def __init__(self, master, k, bg):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, yscrollincrement=int(24 * k))
        self.sb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="AI.Vertical.TScrollbar")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.sb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.fit())
        self._last, self.scrolls = None, False

    def fit(self):
        req, h, w = self.inner.winfo_reqheight(), self.canvas.winfo_height(), self.canvas.winfo_width()
        if (req, h, w) == self._last or h <= 1:
            return
        self._last = (req, h, w)
        scrolls = req > h
        if scrolls != self.scrolls:
            self.scrolls = scrolls
            if scrolls:
                self.sb.place(relx=1, rely=0, relheight=1, anchor="ne")
            else:
                self.sb.place_forget()
                self.canvas.yview_moveto(0)
        self.canvas.itemconfigure(self.win, width=w, height=max(req, h))
        self.canvas.configure(scrollregion=(0, 0, w, max(req, h)))


class Stepper(tk.Frame):
    """−  N  +  (with the Spinbox methods the window uses: get / delete / insert)."""

    def __init__(self, master, value, lo, hi, app, on_change=None):
        super().__init__(master, bg=CARD)
        self.lo, self.hi, self.on_change = lo, hi, None
        self.minus = app.button(self, "−", lambda: self.set(self.v - 1), small=True)
        self.minus.pack(side="left")
        self.lbl = tk.Label(self, text="", font=app.f_bold, fg=FG, bg=CARD, width=3)
        self.lbl.pack(side="left")
        self.plus = app.button(self, "+", lambda: self.set(self.v + 1), small=True)
        self.plus.pack(side="left")
        self.set(value)
        self.on_change = on_change

    def set(self, v):
        self.v = int(min(max(int(v), self.lo), self.hi))
        self.lbl.configure(text=str(self.v))
        if self.on_change:
            self.on_change()

    def get(self):
        return str(self.v)

    def delete(self, *a):
        pass

    def insert(self, i, v):
        self.set(v)


class LabelButton(tk.Label):
    """macOS: a button drawn as a Label. Tk's Aqua button is the system's own, light grey whatever bg says, so the
    window's light text (FG) on it, and a disabled one's (OFF) above all, could not be read; a Label takes the
    colours it is given. It runs its command on a click released over it, as a button does, and only when it is
    not disabled."""

    _BUTTON_ONLY = ("command", "overrelief", "default", "repeatdelay", "repeatinterval")

    def __init__(self, master=None, cnf=None, **kw):
        kw = {**(cnf or {}), **kw}
        self._command = kw.pop("command", None)
        for o in self._BUTTON_ONLY[1:]:
            kw.pop(o, None)
        super().__init__(master, **kw)
        self._down = False
        self.bind("<ButtonPress-1>", self._press, add="+")
        self.bind("<ButtonRelease-1>", self._release, add="+")

    def configure(self, cnf=None, **kw):
        if isinstance(cnf, str):  # one option asked for (configure("bg")), as tkinter allows: a Button's answer
            return ("command", "command", "Command", "", self._command) if cnf == "command" else super().configure(cnf)
        kw = {**(cnf or {}), **kw}
        if "command" in kw:
            self._command = kw.pop("command")
        for o in self._BUTTON_ONLY[1:]:
            kw.pop(o, None)
        return super().configure(**kw) if kw else super().configure()

    config = configure

    def cget(self, key):
        return self._command if key == "command" else super().cget(key)

    __getitem__ = cget

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    def invoke(self):
        if str(self["state"]) != "disabled" and self._command is not None:
            return self._command()

    def _press(self, e):
        self._down = str(self["state"]) != "disabled"

    def _release(self, e):
        down, self._down = self._down, False
        if down and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.invoke()


Button = LabelButton if MAC else tk.Button  # the window's buttons (and the Settings window's): coloured as asked


class FlatButton(Button):
    """The windows' button (the window's, the panel's, Settings'), with a hover colour. What it is now is its look():
    "grey"; "accent", the next step; "ghost", quiet, on the colour under it; "tool", the active tool; "tab", the open
    tab. Disabled, an accent one turns grey, its text dimmed on it: dimmed on the colour itself it could not be read."""

    def __init__(self, master, kind="grey", **kw):
        super().__init__(master, relief="flat", bd=0, cursor="hand2", disabledforeground=OFF, **kw)
        self.kind, self._under = None, str(master.cget("bg"))
        self.look(kind)
        self.bind("<Enter>", lambda e: self.configure(bg=self._hi) if str(self["state"]) == "normal" else None)
        self.bind("<Leave>", lambda e: self.configure(bg=self._bg))

    def look(self, kind):
        """Another of its kinds, from now on."""
        if kind == self.kind:
            return
        self.kind = kind
        self._bg, fg, self._hi = {
            "grey": (BTN, FG, BTN_HI), "accent": (ACCENT, ON_ACCENT, ACCENT_HI), "ghost": (self._under, DIM, CARD),
            "tool": (ACCENT_SOFT, ACCENT, ACCENT_SOFT), "tab": (self._under, FG, self._under)}[kind]
        self._off = BTN if kind == "accent" else self._bg  # its colour when disabled
        self.configure(bg=self._bg, fg=fg, activebackground=self._hi, activeforeground=fg)

    def configure(self, cnf=None, **kw):
        out = super().configure(cnf, **kw)
        if hasattr(self, "_off"):
            if str(self["state"]) == "disabled":
                super().configure(bg=self._off)
            elif "state" in kw:  # enabled again (the hover colour, bg alone, stays)
                super().configure(bg=kw.get("bg", self._bg))
        return out

    config = configure


class Tabs(tk.Frame):
    """Remove, Fill, Reflections: a row of buttons as wide as each other, a line under them, yellow under the open one.
    app: the window or the panel (its button(), fonts and scale); btns: name -> button."""

    def __init__(self, master, app, titles, command):
        super().__init__(master, bg=master.cget("bg"))
        self.app, self.btns, self.lines = app, {}, {}
        for i, (name, title) in enumerate(titles.items()):
            b = self.btns[name] = app.button(self, title, lambda n=name: command(n), kind="ghost")
            b.grid(row=0, column=i, sticky="nsew")
            line = self.lines[name] = tk.Frame(self, bg=LINE, height=max(2, int(2 * app.k)))
            line.grid(row=1, column=i, sticky="ew")
            self.columnconfigure(i, weight=1, uniform="tab")

    def show(self, name):
        """That one is the open one."""
        for n, b in self.btns.items():
            b.look("tab" if n == name else "ghost")
            b.configure(font=self.app.f_bold if n == name else self.app.f_txt)
            self.lines[n].configure(bg=ACCENT if n == name else LINE)


class HintEntry(tk.Entry):
    """Entry showing a grey hint while empty; get() returns "" then."""

    def __init__(self, master, hint, **kw):
        super().__init__(master, **kw)
        self.hint, self._fg, self._ph = hint, kw.get("fg", FG), False
        self.bind("<FocusIn>", self._in, add="+")
        self.bind("<FocusOut>", self._out, add="+")
        self._out()

    def _in(self, e=None):
        if self._ph:
            super().delete(0, "end")
            self.configure(fg=self._fg)
            self._ph = False

    def _out(self, e=None):
        if not super().get():
            self._ph = True
            self.configure(fg=DIM)
            super().insert(0, self.hint)

    def get(self):
        return "" if self._ph else super().get()

    def delete(self, a, b=None):
        if not self._ph:
            super().delete(a, b)

    def insert(self, i, s):
        self._in()
        super().insert(i, s)
        if not super().get() and self.focus_get() is not self:
            self._out()

    def set_hint(self, hint):
        """Another grey hint, shown at once if the field is empty (also while it is disabled)."""
        st = self.cget("state")
        self.configure(state="normal")
        self.hint = hint
        if self._ph:
            super().delete(0, "end")
            super().insert(0, hint)
        self.configure(state=st)

    def set_text(self, s):
        """Replaces what is typed (the hint comes back when s is empty)."""
        st = self.cget("state")
        self.configure(state="normal")
        self._in()
        super().delete(0, "end")
        super().insert(0, s)
        if not s and self.focus_get() is not self:
            self._out()
        self.configure(state=st)


class ModelPicker(tk.Frame):
    """The model menu: a button with the chosen model's name, what it is for and its time on this PC; a click opens
    the list, in two groups, each model with what it is best for (a Combobox line was too short to say it)."""

    def __init__(self, master, app, var):
        super().__init__(master, bg=BTN, highlightthickness=1, highlightbackground=LINE, cursor="hand2")
        self.app, self.var, self.k = app, var, app.k
        self.meta, self.keys, self.pop = {}, [], None
        k, pad = app.k, int(9 * app.k)
        self.name = tk.Label(self, font=app.f_bold, fg=FG, bg=BTN, anchor="w")
        self.time = tk.Label(self, font=app.f_small, fg=DIM, bg=BTN, anchor="e")
        self.arrow = tk.Label(self, text=glyphs("▾"), font=app.f_txt, fg=FG, bg=BTN)
        self.use = tk.Label(self, font=app.f_small, fg=DIM, bg=BTN, anchor="w")
        # what the model is not for, always in sight (model_caveat): FLUX Fill draws people back into a crowd
        self.caveat = tk.Label(self, font=app.f_small, fg=WARN, bg=BTN, anchor="w", justify="left")
        self.name.grid(row=0, column=0, sticky="w", padx=(pad, 0), pady=(int(5 * k), 0))
        self.time.grid(row=0, column=1, sticky="e", padx=(int(6 * k), 0), pady=(int(5 * k), 0))
        self.arrow.grid(row=0, column=2, rowspan=3, padx=pad)
        self.use.grid(row=1, column=0, columnspan=2, sticky="w", padx=(pad, 0), pady=(0, int(5 * k)))
        self.caveat.grid(row=2, column=0, columnspan=2, sticky="w", padx=(pad, 0), pady=(0, int(5 * k)))
        self.columnconfigure(0, weight=1)
        self.parts = (self, self.name, self.time, self.arrow, self.use, self.caveat)
        for w in self.parts:
            w.bind("<Button-1>", lambda e: self.open())
            w.bind("<Enter>", lambda e: self._paint(BTN_HI))
            w.bind("<Leave>", lambda e: self._paint(BTN))

    def _paint(self, bg):
        for w in self.parts:
            w.configure(bg=bg)

    def set_models(self, meta, keys):
        """meta: model -> (name, what it is for, time); keys: the models installed, in MODEL_KEYS order."""
        self.meta, self.keys = meta, keys
        self.show()

    def show(self):
        m = self.app.model_key()
        name, use, t = self.meta.get(m, ("", "", ""))
        self.name.configure(text=name)
        self.use.configure(text=use)
        self.time.configure(text=t)
        caveat = self.app.model_caveat(m) if m in self.meta else ""
        self.caveat.configure(text=glyphs("⚠  " + caveat) if caveat else "",
                              wraplength=self.app.side_w - int(90 * self.k))
        if caveat:
            self.caveat.grid()
        else:
            self.caveat.grid_remove()

    def open(self):
        if self.pop is not None:
            self.close()
            return
        app, k = self.app, self.k
        top = self.pop = tk.Toplevel(self)
        top.overrideredirect(True)
        top.configure(bg=LINE)
        box = tk.Frame(top, bg=CARD)
        box.pack(fill="both", expand=True, padx=1, pady=1)
        width = max(self.winfo_width(), int(360 * k))
        cur = app.model_key()
        for title, keys in MODEL_GROUPS:
            keys = [m for m in keys if m in self.keys]
            if not keys:
                continue
            tk.Label(box, text=_(title).upper(), font=app.f_head, fg=DIM, bg=CARD, anchor="w").pack(
                fill="x", padx=int(12 * k), pady=(int(9 * k), int(3 * k)))
            for m in keys:
                self._row(box, m, m == cur, width - int(44 * k))
        tk.Frame(box, bg=CARD, height=int(6 * k)).pack()
        top.update_idletasks()
        w, h = max(width, top.winfo_reqwidth()), top.winfo_reqheight()
        x, y = self.winfo_rootx() + self.winfo_width() - w, self.winfo_rooty() + self.winfo_height() + 2
        if y + h > self.winfo_screenheight() - int(40 * k):  # no room below: it opens upwards
            y = max(0, self.winfo_rooty() - h - 2)
        top.geometry(f"{w}x{h}+{max(0, x)}+{y}")
        top.bind("<Escape>", lambda e: self.close())
        top.bind("<ButtonPress>", self._outside, add="+")
        top.focus_force()
        try:
            top.grab_set()  # a click anywhere else in the window closes it
        except tk.TclError:
            pass

    def _row(self, box, m, on, wrap):
        app, k = self.app, self.k
        name, __, t = self.meta[m]  # the list says what the model is best for (model_best), not its short use
        bg = CARD_HI if on else CARD
        f = tk.Frame(box, bg=bg, cursor="hand2")
        f.pack(fill="x", padx=int(5 * k), pady=1)
        bar = tk.Frame(f, bg=ACCENT if on else bg, width=max(2, int(3 * k)))
        bar.pack(side="left", fill="y")
        txt = tk.Frame(f, bg=bg)
        txt.pack(side="left", fill="x", expand=True, padx=int(8 * k), pady=int(6 * k))
        head = tk.Frame(txt, bg=bg)
        head.pack(fill="x")
        a = tk.Label(head, text=name, font=app.f_bold, fg=ACCENT if on else FG, bg=bg, anchor="w")
        a.pack(side="left")
        b = tk.Label(head, text=t, font=app.f_small, fg=DIM, bg=bg, anchor="e")
        b.pack(side="right")
        c = tk.Label(txt, text=app.model_best(m), font=app.f_small, fg=DIM, bg=bg, anchor="w", justify="left",
                     wraplength=wrap)
        c.pack(fill="x")
        ws = (f, txt, head, a, b, c)
        if app.model_caveat(m):  # what it is not for, in the list too: chosen knowing it
            d = tk.Label(txt, text=glyphs("⚠  " + app.model_caveat(m)), font=app.f_small, fg=WARN, bg=bg, anchor="w",
                         justify="left", wraplength=wrap)
            d.pack(fill="x", pady=(int(2 * k), 0))
            ws += (d,)
        for w in ws + (bar,):
            w.bind("<ButtonRelease-1>", lambda e, m=m: self.pick(m))
            w.bind("<Enter>", lambda e, ws=ws: [x.configure(bg=CARD_HI) for x in ws])
            w.bind("<Leave>", lambda e, ws=ws, bg=bg: [x.configure(bg=bg) for x in ws])

    def _outside(self, e):
        t = self.pop
        if t is None:
            return
        x, y = e.x_root, e.y_root
        if not (t.winfo_rootx() <= x < t.winfo_rootx() + t.winfo_width()
                and t.winfo_rooty() <= y < t.winfo_rooty() + t.winfo_height()):
            self.close()

    def pick(self, m):
        self.close()
        if m in self.app.model_labels:
            self.var.set(self.app.model_labels[m])
        self.app.root.focus_set()

    def close(self):
        t, self.pop = self.pop, None
        if t is not None:
            try:
                t.grab_release()
            except tk.TclError:
                pass
            t.destroy()
