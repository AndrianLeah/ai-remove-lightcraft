"""The widgets of AI Remove's windows: the zoomable photo view, scrolling panels, buttons and labels with an icon,
sliders, steppers, text fields with a hint, the model menu. Moved out of ui.py, which still offers every name here
(from uiwidgets import *)."""
import tkinter as tk
from tkinter import font as tkfont, ttk

import numpy as np
from PIL import Image, ImageTk
from scipy import ndimage as ndi

from i18n import _, _n, N_
import uiicons
from uiicons import icon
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


class ScrollBar(ttk.Scrollbar):
    """A thin scrollbar at its master's right edge, over the content's margin: a round-ended thumb, no arrows, there
    only while there is something to scroll. bg: the colour under it; edge: its distance from the edge (at 96 dpi);
    on_show(shown) is told when it comes and goes."""

    def __init__(self, master, command, k, bg, edge=3, on_show=None):
        self.shown, self.on_show = False, on_show
        super().__init__(master, orient="vertical", command=command, style=self.look(master, k, bg, edge))

    @staticmethod
    def look(w, k, bg, edge):
        """Its ttk style's name: the thumb is a picture, stretched between its round ends."""
        st, wide, edge = ttk.Style(w), max(4, round(6 * k)), max(2, round(edge * k))
        thumb, name = f"Look{edge}.Scrollbar.thumb", f"Look{edge}{bg[1:]}.Vertical.TScrollbar"

        def picture(colour):
            im = Image.new("RGBA", (wide + 2 * edge, 4 * wide), colour + "00")
            dot = uiicons.picture("dot", wide, colour)
            im.paste(dot, (edge, 0))
            im.paste(dot, (edge, 3 * wide))
            im.paste(colour, (edge, wide // 2, edge + wide, 3 * wide + wide // 2))
            return im
        if thumb not in st.element_names():
            rest, over = (uiicons.kept(w, (thumb, c), lambda c=c: picture(c)) for c in (RAIL, "#6a6a6a"))
            st.element_create(thumb, "image", rest, ("pressed", over), ("active", over), border=(0, wide), sticky="ns")
        st.layout(name, [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            (thumb, {"expand": "1", "sticky": "ns"})]})])
        st.configure(name, **dict.fromkeys(("background", "troughcolor", "bordercolor", "lightcolor", "darkcolor"), bg))
        return name

    def set(self, first, last):
        super().set(first, last)
        shown = float(first) > 0 or float(last) < 1
        if shown != self.shown:
            self.shown = shown
            if shown:
                self.place(relx=1, rely=0, relheight=1, anchor="ne")
            else:
                self.place_forget()
            if self.on_show:
                self.on_show(shown)


class Scroll(tk.Frame):
    """A vertically scrollable frame (self.inner holds the content, as wide as the frame, less the scrollbar while
    there is one)."""

    def __init__(self, master, height, width, k=1.0, bg=None):
        bg = bg or CARD
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, height=height, width=width)
        self.bar = ScrollBar(self, self.canvas.yview, k, bg, edge=0, on_show=lambda shown: self._fit())
        self.inner = tk.Frame(self.canvas, bg=bg)
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.bind("<Configure>", lambda e: self._fit())
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(fill="both", expand=True)

    def _fit(self):
        room = self.bar.winfo_reqwidth() + 2 if self.bar.shown else 0
        self.canvas.itemconfigure(self.win, width=self.canvas.winfo_width() - room)


class Panel(tk.Frame):
    """The side panel's body (self.inner): as tall as the window. Content taller than that (a small screen, the
    model's description open) scrolls, with a scrollbar shown only then, over the content's right margin (so the
    content keeps its width and nothing wraps anew); on a taller window the content gets the extra height, so what
    is packed to expand (the variants) grows. fit() follows the content's size: the window calls it on every poll,
    as no event says that a frame's requested size changed."""

    def __init__(self, master, k, bg, edge=3):
        super().__init__(master, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, yscrollincrement=int(24 * k))
        self.sb = ScrollBar(self, self.canvas.yview, k, bg, edge)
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
            if not scrolls:
                self.canvas.yview_moveto(0)
        self.canvas.itemconfigure(self.win, width=w, height=max(req, h))
        self.canvas.configure(scrollregion=(0, 0, w, max(req, h)))


CORNERS = ("nw", "ne", "sw", "se")


class Corners:
    """Round corners for a flat box (Tk's are square): a small picture over each, of the box and of the colour under it.
    paint() after each change of the box's colours; labels: theirs, for the box's own bindings."""

    def __init__(self, w, k, r=4, which=CORNERS):
        self.w, self.r, self.under = w, round(r * k), str(w.master.cget("bg"))
        self.at = {c: tk.Label(w, bd=0, padx=0, pady=0) for c in which}
        for c, lbl in self.at.items():
            lbl.place(relx=int("e" in c), rely=int("s" in c), anchor=c, bordermode="outside")
        self.labels = tuple(self.at.values())
        self.paint()

    def paint(self, edge=None, thick=0):
        """edge: the colour of the box's outline, thick px (its highlightthickness)."""
        face = str(self.w.cget("bg"))
        for c, lbl in self.at.items():
            lbl.configure(image=uiicons.corner(self.w, c, self.r, self.under, face, edge, thick))


class Progress(tk.Canvas):
    """The bar of the work under way: thin, yellow up to value (0 to 1000), on the colour `rail`."""

    def __init__(self, master, k, rail):
        super().__init__(master, bg=rail, height=max(2, round(3 * k)), highlightthickness=0, bd=0)
        self.value = 0
        self.done = self.create_rectangle(0, 0, 0, 0, fill=ACCENT, width=0)
        self.bind("<Configure>", lambda e: self._draw())

    def configure(self, cnf=None, **kw):
        if "value" in kw:
            self.value = kw.pop("value")
            self._draw()
            if not kw and cnf is None:
                return None
        return super().configure(cnf, **kw)

    config = configure

    def _draw(self):
        self.coords(self.done, 0, 0, round(self.winfo_width() * self.value / 1000), self.winfo_height())


class Slider(tk.Canvas):
    """A slider: a thin rail, the part before the thumb lighter, a round thumb, all grey (it sets something, it is not
    the next step). It answers and behaves as a ttk.Scale: get(), set() (which runs the command, as any change does);
    the thumb is dragged, a press on the rail moves it by 1 towards it, again while it is held, the middle and the
    right button bring it there; with the focus (Tab) the arrows move it by 1, with Ctrl by 10, Home and End to its
    ends."""

    def __init__(self, master, k=1.0, from_=0, to=100, command=None):
        bg = str(master.cget("bg"))
        super().__init__(master, bg=bg, height=round(20 * k), width=round(100 * k), highlightthickness=0, bd=0)
        self.k, self.lo, self.hi, self.command, self.v = k, from_, to, command, float(from_)
        self._grab = self._again = None  # where the thumb was taken; the next step of a press held on the rail
        self._focus = False
        for seq, f in (("<Configure>", lambda e: self._draw()), ("<ButtonPress-1>", self._press),
                       ("<B1-Motion>", self._move), ("<ButtonRelease-1>", self._release),
                       ("<FocusIn>", lambda e: self._focused(True)), ("<FocusOut>", lambda e: self._focused(False))):
            self.bind(seq, f)
        for b in "23":
            self.bind(f"<ButtonPress-{b}>", self._jump)
            self.bind(f"<B{b}-Motion>", self._move)
            self.bind(f"<ButtonRelease-{b}>", self._release)
        for keys, d in ((("<<PrevChar>>", "<<PrevLine>>"), -1), (("<<NextChar>>", "<<NextLine>>"), 1),
                        (("<<PrevWord>>", "<<PrevPara>>"), -10), (("<<NextWord>>", "<<NextPara>>"), 10)):
            for key in keys:
                self.bind(key, lambda e, d=d: self.set(self.v + d))
        self.bind("<<LineStart>>", lambda e: self.set(self.lo))
        self.bind("<<LineEnd>>", lambda e: self.set(self.hi))

    def get(self):
        return self.v

    def set(self, v):
        self.v = min(max(float(v), self.lo), self.hi)
        self._draw()
        if self.command:
            self.command(self.v)

    def _x(self, v=None):
        """Where the thumb's middle is for a value (the present one)."""
        r = round(14 * self.k) / 2
        return r + ((self.v if v is None else v) - self.lo) / (self.hi - self.lo) * (self.winfo_width() - 2 * r)

    def _value(self, x):
        r = round(14 * self.k) / 2
        return self.lo + (x - r) / max(1, self.winfo_width() - 2 * r) * (self.hi - self.lo)

    def _draw(self):
        self.delete("all")
        w, h, k = self.winfo_width(), self.winfo_height(), self.k
        if w <= 1:
            return
        side, thick = round(14 * k), max(2, round(4 * k))
        y, x = (h - thick) // 2, round(self._x())
        for x0, x1, colour in ((0, w, RAIL), (0, x, DIM)):  # the rail, then its part before the thumb
            for end in (x0, x1 - thick):
                self.create_image(end, y, image=icon(self, "dot", thick, colour), anchor="nw")
            self.create_rectangle(x0 + thick // 2, y, x1 - thick // 2, y + thick, fill=colour, width=0)
        self.create_image(x, h // 2, image=icon(self, "dot", side, FG))
        if self._focus:  # Tab brought it here
            self.create_oval(x - side // 2 - 2, h // 2 - side // 2 - 2, x + side // 2 + 1, h // 2 + side // 2 + 1,
                             outline=DIM)

    def _press(self, e):
        if abs(e.x - self._x()) <= round(14 * self.k) / 2:
            self._grab = e.x - self._x()
        else:
            self._step(1 if e.x > self._x() else -1, 300)

    def _focused(self, on):
        self._focus = on
        self._draw()

    def _step(self, d, wait=50):
        self._again = self.after(wait, lambda: self._step(d))
        self.set(self.v + d)

    def _jump(self, e):
        self._grab = 0
        self._move(e)

    def _move(self, e):
        if self._grab is not None:
            self.set(self._value(e.x - self._grab))

    def _release(self, e):
        if self._again is not None:
            self.after_cancel(self._again)
        self._grab = self._again = None


class Stepper(tk.Frame):
    """−  N  +  (with the Spinbox methods the window uses: get / delete / insert)."""

    def __init__(self, master, value, lo, hi, app, on_change=None):
        super().__init__(master, bg=master.cget("bg"))
        self.lo, self.hi, self.on_change = lo, hi, None
        self.minus = app.button(self, "", lambda: self.set(self.v - 1), small=True, icon="minus")
        self.minus.pack(side="left")
        self.lbl = tk.Label(self, text="", font=app.f_bold, fg=FG, bg=self.cget("bg"), width=4)
        self.lbl.pack(side="left")
        self.plus = app.button(self, "", lambda: self.set(self.v + 1), small=True, icon="plus")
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


class FlatButton(tk.Canvas):
    """The windows' button (the window's, the panel's, Settings'), drawn here, the same on every system: Tk's own is
    the system's on macOS, light grey whatever bg says (#66). An icon before the text, another after it (key: the key
    that presses it, or the arrow of a menu). What it is now is its look(): "grey"; "accent", the next step; "ghost",
    quiet, on the colour under it; "tool", the active tool; "tab" and "tab off", the open tab and the others.

    It answers as a tk.Button to what the windows ask: configure / cget / [] of text, command, state, font, icon and
    key, bg and fg (its colours now, read only), invoke(). The command runs on a click released over it, or on Space
    when Tab has brought it the focus; never while it is disabled."""
    # kind: its colour, its text's, and both under the pointer (None: the colour under the button)
    LOOKS = {"grey": (BTN, FG, BTN_HI, FG), "accent": (ACCENT, ON_ACCENT, ACCENT_HI, ON_ACCENT),
             "ghost": (None, DIM, BTN, FG), "tool": (ACCENT_SOFT, ACCENT, ACCENT_SOFT, ACCENT),
             "tab": (None, FG, None, FG), "tab off": (None, DIM, None, FG)}
    OWN = ("text", "command", "state", "font", "icon", "key")

    def __init__(self, master, kind="grey", k=1.0, padx=12, height=28, gap=8, **own):
        """padx, height, gap (between icon and text): at 96 dpi, k times that here (a taller font: as tall as it
        needs)."""
        self._under = str(master.cget("bg"))
        super().__init__(master, bg=self._under, highlightthickness=0, bd=0, cursor="hand2")
        self.k, self.padx, self.high, self.gap, self.kind = k, padx, height, gap, kind
        self.own = {"text": "", "command": None, "state": "normal", "font": "TkDefaultFont", "icon": None, "key": None}
        self._over = self._down = self._focus = False
        for seq, f in (("<Enter>", self._enter), ("<Leave>", self._leave), ("<ButtonPress-1>", self._press),
                       ("<ButtonRelease-1>", self._release), ("<Configure>", lambda e: self._draw()),
                       ("<KeyRelease-space>", lambda e: self.invoke()), ("<FocusIn>", lambda e: self._focused(True)),
                       ("<FocusOut>", lambda e: self._focused(False))):
            self.bind(seq, f)
        self.configure(**own)

    # what it shows
    def look(self, kind, height=None):
        """Another of its kinds, or heights, from now on."""
        if height not in (None, self.high):
            self.high = height
            self._measure()
        if kind != self.kind:
            self.kind = kind
            self._draw()

    def colours(self):
        """(its colour, its text's) now."""
        face, ink, face_over, ink_over = self.LOOKS[self.kind]
        if self.own["state"] == "disabled":
            face, ink = face and BTN_OFF, OFF
        elif self._over:
            face, ink = face_over, ink_over
        return face or self._under, ink

    def _font(self):
        f = self.own["font"]
        fonts = self.nametowidget(".").__dict__.setdefault("_look_fonts", {})
        if f not in fonts:
            fonts[f] = tkfont.Font(root=self, font=f)
        return fonts[f]

    def _parts(self):
        """[(what, its width)] from left to right, and the room between two."""
        px, own = round(16 * self.k), self.own
        return ([("icon", px)] if own["icon"] else []) + ([("text", self._font().measure(own["text"]))]
                                                          if own["text"] else []) + (
            [("key", px)] if own["key"] else []), round(self.gap * self.k)

    def _measure(self):
        """The size it asks for: its content's, with room around."""
        parts, gap = self._parts()
        padx = round((self.padx if self.own["text"] else 7) * self.k)
        w = sum(w for __, w in parts) + gap * max(0, len(parts) - 1) + 2 * padx
        h = max(round(self.high * self.k), self._font().metrics("linespace") + round(8 * self.k))
        super().configure(width=w, height=h)

    def _draw(self):
        self.delete("all")
        w, h = self.winfo_width(), self.winfo_height()
        if w <= 1 or h <= 1:  # not shown yet: <Configure> will tell
            return
        face, ink = self.colours()
        self._box(w, h, face)
        parts, gap = self._parts()
        free = w - sum(x for __, x in parts) - gap * max(0, len(parts) - 1)
        text = self.own["text"]
        if free < 0:  # narrower than its text: shortened, as a file's name is
            room = max(0, dict(parts).get("text", 0) + free - round(8 * self.k))
            text = elide(text, self._font(), room)
            parts = [(n, self._font().measure(text) if n == "text" else x) for n, x in parts]
            free = w - sum(x for __, x in parts) - gap * max(0, len(parts) - 1)
        x, px = free // 2, round(16 * self.k)
        for name, wide in parts:
            if name == "text":
                self.create_text(x, h // 2, text=text, font=self._font(), fill=ink, anchor="w")
            else:
                self.create_image(x, (h - px) // 2, image=icon(self, self.own[name], px, ink), anchor="nw")
            x += wide + gap

    def _box(self, w, h, face):
        edge = DIM if self._focus else None  # Tab brought it here
        if edge:
            self.create_rectangle(0, 0, w - 1, h - 1, fill=face, outline=edge)
        else:
            self.create_rectangle(0, 0, w, h, fill=face, width=0)
        if edge or face != self._under:
            r = round(4 * self.k)
            for c in CORNERS:
                self.create_image(w if "e" in c else 0, h if "s" in c else 0, anchor=c,
                                  image=uiicons.corner(self, c, r, self._under, face, edge, 1 if edge else 0))

    # as a tk.Button
    def configure(self, cnf=None, **kw):
        if isinstance(cnf, str):  # one option asked for, as tkinter allows
            return (cnf, cnf, cnf.capitalize(), "", self.cget(cnf)) if cnf in self.OWN + ("bg", "fg") else \
                super().configure(cnf)
        kw = {**(cnf or {}), **kw}
        mine = {o: kw.pop(o) for o in self.OWN if o in kw}
        if any(self.own[o] != v for o, v in mine.items()):
            self.own.update(mine)
            if "state" in mine:  # the canvas's too: Tab skips a disabled one
                super().configure(state=mine["state"], cursor="hand2" if mine["state"] != "disabled" else "")
            self._measure()
            self._draw()
        if kw or not mine:
            return super().configure(**kw)

    config = configure

    def cget(self, key):
        if key in ("bg", "background", "fg", "foreground"):
            return self.colours()[key[0] == "f"]
        return self.own[key] if key in self.OWN else super().cget(key)

    __getitem__ = cget

    def __setitem__(self, key, value):
        self.configure(**{key: value})

    def invoke(self):
        if self.own["state"] != "disabled" and self.own["command"] is not None:
            return self.own["command"]()

    def _enter(self, e):
        self._over = True
        self._draw()

    def _leave(self, e):
        self._over = False
        self._draw()

    def _focused(self, on):
        self._focus = on
        self._draw()

    def _press(self, e):
        self._down = self.own["state"] != "disabled"

    def _release(self, e):
        down, self._down = self._down, False
        if down and 0 <= e.x < self.winfo_width() and 0 <= e.y < self.winfo_height():
            self.invoke()


class IconLabel(tk.Label):
    """A label with an icon before its text, in the text's colour whatever it becomes. icon: None for none now."""

    def __init__(self, master, icon=None, k=1.0, px=16, gap=6, **kw):
        self._icon = (icon, max(1, round(px * k)), round(gap * k))
        super().__init__(master, compound="left", **{"bd": 0, "padx": 0, "pady": 0, **kw})
        self.icon(icon)

    def icon(self, name):
        """Another icon."""
        __, px, gap = self._icon
        self._icon = (name, px, gap)
        super().configure(image=icon(self, name, px, str(self.cget("fg")), gap) if name else "")

    def configure(self, cnf=None, **kw):
        out = super().configure(cnf, **kw)
        if self._icon[0] and ("fg" in kw or "foreground" in kw):
            self.icon(self._icon[0])
        return out

    config = configure


class Elided(tk.Label):
    """A label on one line whose text is shortened ("…") to the room its place leaves: in the middle, or at its end
    (sentence=True)."""

    def __init__(self, master, text="", sentence=False, **kw):
        self.whole, self.sentence = text, sentence
        super().__init__(master, text=text, width=1, anchor="w", **kw)
        self.bind("<Configure>", lambda e: self._fit())

    def configure(self, cnf=None, **kw):
        if "text" in kw:
            self.whole, self.sentence = kw.pop("text"), kw.pop("sentence", False)
        out = super().configure(cnf, **kw)
        self._fit()
        return out

    config = configure

    def _fit(self):
        room = self.winfo_width()
        super().configure(text=self.whole if room <= 1 else
                          elide(self.whole, tkfont.Font(root=self, font=self.cget("font")), room, self.sentence))


class Tick(IconLabel):
    """A box to tick and its words, drawn as the buttons are: `variable` (a BooleanVar) is turned by a click, or by
    Space when Tab has brought it the focus; then `command` runs."""

    def __init__(self, master, variable, command=None, k=1.0, **kw):
        self.variable, self.command, self.k = variable, command, k
        super().__init__(master, None, k, cursor="hand2", takefocus=1, **kw)
        for seq in ("<Button-1>", "<KeyRelease-space>"):
            self.bind(seq, lambda e: self.toggle())
        for seq, colour in (("<FocusIn>", DIM), ("<FocusOut>", str(self.cget("bg")))):  # Tab brought it here
            self.bind(seq, lambda e, c=colour: super(Tick, self).configure(highlightbackground=c, highlightcolor=c))
        super().configure(highlightthickness=1, highlightbackground=self.cget("bg"))
        self.trace = variable.trace_add("write", lambda *a: self.show())
        self.show()

    def toggle(self):
        self.variable.set(not self.variable.get())
        if self.command:
            self.command()

    def show(self):
        super().configure(image=tick_picture(self, bool(self.variable.get()), self.k))


def tick_picture(w, on, k):
    """Tick's box, with its check mark or not."""
    side, px, gap = round(16 * k), round(12 * k), round(8 * k)

    def make():
        im = Image.new("RGBA", (side + gap, side), (0, 0, 0, 0))
        im.paste(uiicons.box(side, side, round(2 * k), BTN_HI), (0, 0))
        if on:
            mark = uiicons.picture("check", px, FG)
            im.alpha_composite(mark, ((side - px) // 2, (side - px) // 2))
        return im
    return uiicons.kept(w, ("tick", on, side), make)


class Choice(tk.Frame):
    """A menu to choose from, closed: the value of `variable` and an arrow; a click opens its ["menu"] (a tk.Menu)
    under it. Tk's own OptionMenu draws the system's mark on it, not an arrow."""

    def __init__(self, master, variable, font, k=1.0):
        super().__init__(master, bg=BTN, cursor="hand2", takefocus=1, height=round(30 * k), highlightthickness=1,
                         highlightbackground=BTN, highlightcolor=DIM)
        self.edge = None
        self.menu = tk.Menu(self, tearoff=0, bg=CARD, fg=FG, activebackground=BTN_HI, activeforeground=FG, bd=0,
                            relief="flat", font=font)
        text = tk.Label(self, textvariable=variable, font=font, fg=FG, bg=BTN, anchor="w", bd=0)
        arrow = IconLabel(self, "chevron", k, gap=0, fg=FG, bg=BTN)
        arrow.pack(side="right", padx=round(8 * k))
        text.pack(side="left", fill="both", expand=True, padx=(round(9 * k), 0))
        self.pack_propagate(False)
        self.parts, self.corners = (self, text, arrow), Corners(self, k)
        for w in self.parts + self.corners.labels:
            w.bind("<Button-1>", lambda e: self.open())
            w.bind("<Enter>", lambda e: self._paint(BTN_HI))
            w.bind("<Leave>", lambda e: self._paint(BTN))
        for seq, edge in (("<FocusIn>", DIM), ("<FocusOut>", None)):  # Tab brought it here
            self.bind(seq, lambda e, edge=edge: self._focused(edge))
        for seq in ("<KeyRelease-space>", "<Down>"):
            self.bind(seq, lambda e: self.open())

    def __getitem__(self, key):
        return self.menu if key == "menu" else super().__getitem__(key)

    def _paint(self, bg):
        for w in self.parts:
            w.configure(bg=bg)
        self.configure(highlightbackground=bg)
        self.corners.paint(self.edge, 1)

    def _focused(self, edge):
        self.edge = edge
        self.corners.paint(edge, 1)

    def open(self):
        self.menu.tk_popup(self.winfo_rootx(), self.winfo_rooty() + self.winfo_height())


class RemovalRow(tk.Frame):
    """A removal in the photo's list: its picture, its name, a note. mark(True): it is the one shown (a box, the yellow
    bar at its left). parts: all it is made of, for its bindings."""

    def __init__(self, master, app, side, name="", note=""):
        super().__init__(master, bg=master.cget("bg"), cursor="hand2")
        k, self.on, self.over, self.side = app.k, False, False, side
        self.r = round(4 * k)
        bg = self.under = str(self.cget("bg"))
        self.bar = tk.Frame(self, bg=bg, width=round(3 * k))
        self.pic = tk.Label(self, bg=bg)
        self.pic.pack(side="left", padx=(round(8 * k), round(12 * k)), pady=round(6 * k))
        text = tk.Frame(self, bg=bg)
        text.pack(side="left", fill="x", expand=True)
        self.name = tk.Label(text, text=name, font=app.f_bold, fg=FG, bg=bg, anchor="w")
        self.name.pack(anchor="w")
        self.note = tk.Label(text, text=note, font=app.f_small, fg=DIM, bg=bg, anchor="w")
        self.note.pack(anchor="w", pady=(round(2 * k), 0))
        self.bar.place(x=0, y=0, relheight=1)
        self.corners = Corners(self, k, which=("ne", "se"))
        self.flat = (self, self.pic, text, self.name, self.note)
        self.parts = self.flat + (self.bar,) + self.corners.labels
        for w in self.parts:
            w.bind("<Enter>", lambda e: self._paint(over=True))
            w.bind("<Leave>", lambda e: self._paint(over=False))
        self.show(None)

    def show(self, im):
        """Its picture (side × side); None: none yet."""
        im = Image.new("RGB", (self.side, self.side), BTN_HI) if im is None else im
        self.photo = ImageTk.PhotoImage(uiicons.rounded(im, self.r), master=self)
        self.pic.configure(image=self.photo)

    def mark(self, on):
        self.on = on
        self._paint(self.over)

    def _paint(self, over):
        self.over = over
        bg = BTN if self.on else CARD if over else self.under
        for w in self.flat:
            w.configure(bg=bg)
        self.bar.configure(bg=ACCENT if self.on else bg)
        self.corners.paint()


class VariantTile(tk.Frame):
    """A variant: its picture, its name; mark(True): the chosen one (outlined in yellow, a check mark). parts: all it is
    made of, for its bindings."""

    def __init__(self, master, app, im, text, chosen):
        k = app.k
        self.edge = max(2, round(2 * k))
        super().__init__(master, bg=BTN, highlightthickness=self.edge, highlightbackground=BTN, cursor="hand2")
        self.photo = ImageTk.PhotoImage(uiicons.rounded(im, round(3 * k)), master=self)
        pic = tk.Label(self, image=self.photo, bg=BTN)
        pic.pack(padx=round(4 * k) - self.edge, pady=(round(4 * k) - self.edge, 0))
        self.cap = IconLabel(self, None, k, gap=4, text=text, font=app.f_small, fg=FG, bg=BTN)
        self.cap.pack(pady=(round(5 * k), round(6 * k) - self.edge))
        self.corners = Corners(self, k)
        self.parts = (self, pic, self.cap) + self.corners.labels
        self.mark(chosen)

    def mark(self, chosen):
        self.chosen = chosen
        self.cap.icon("check" if chosen else None)
        self.cap.configure(fg=ACCENT if chosen else FG)
        self.hover(False)

    def hover(self, inside):
        colour = ACCENT if self.chosen else "#5a5a5a" if inside else BTN
        self.configure(highlightbackground=colour)
        self.corners.paint(colour, self.edge)


def tile_side(width, k):
    """The side of a variant's picture, two tiles side by side in width px."""
    return (width - round(8 * k)) // 2 - 2 * round(4 * k)


def lay_tiles(tiles, k):
    """The tiles in two columns, from the left."""
    for i, t in enumerate(tiles):
        t.grid(row=i // 2, column=i % 2, padx=(0 if i % 2 == 0 else round(8 * k), 0),
               pady=(0 if i < 2 else round(8 * k), 0), sticky="nw")


class Tabs(tk.Frame):
    """Remove, Fill, Reflections: a row of buttons as wide as each other, a line under them, yellow under the open one.
    app: the window or the panel (its button(), fonts and scale); btns: name -> button."""

    def __init__(self, master, app, titles, command):
        super().__init__(master, bg=master.cget("bg"))
        self.app, self.btns, self.lines = app, {}, {}
        for i, (name, title) in enumerate(titles.items()):
            b = self.btns[name] = app.button(self, title, lambda n=name: command(n), kind="tab off", height=36)
            b.grid(row=0, column=i, sticky="nsew")
            line = self.lines[name] = tk.Frame(self, bg=LINE, height=round(2 * app.k))
            line.grid(row=1, column=i, sticky="ew")
            self.columnconfigure(i, weight=1, uniform="tab")

    def show(self, name):
        """That one is the open one."""
        for n, b in self.btns.items():
            b.look("tab" if n == name else "tab off")
            b.configure(font=self.app.f_bold if n == name else self.app.f_txt)
            self.lines[n].configure(bg=ACCENT if n == name else LINE)


class HintEntry(tk.Entry):
    """Entry showing a grey hint while empty; get() returns "" then. It lies in a box with round corners (self.box),
    outlined in yellow while it is typed in: pack(), pack_forget() and winfo_manager() are the box's."""

    def __init__(self, master, hint, font, k=1.0):
        self.box = tk.Frame(master, bg=BTN, highlightthickness=1, highlightbackground=BTN, height=round(30 * k),
                            cursor="xterm")
        super().__init__(self.box, font=font, bg=BTN, fg=FG, insertbackground=FG, relief="flat", bd=0,
                         highlightthickness=0, disabledbackground=BTN_OFF, disabledforeground=OFF)
        self.box.pack_propagate(False)
        super().pack(fill="both", expand=True, padx=round(9 * k), pady=1)
        self.corners = Corners(self.box, k)
        self.box.bind("<Button-1>", lambda e: self.focus_set())
        self.hint, self._fg, self._ph, self._typing = hint, FG, False, False
        self.bind("<FocusIn>", self._in, add="+")
        self.bind("<FocusOut>", self._out, add="+")
        self.bind("<FocusIn>", lambda e: self._typed_in(True), add="+")
        self.bind("<FocusOut>", lambda e: self._typed_in(False), add="+")
        self._out()

    def pack(self, **kw):
        self.box.pack(**kw)

    def pack_forget(self):
        self.box.pack_forget()

    def winfo_manager(self):
        return self.box.winfo_manager()

    def _typed_in(self, on):
        self._typing = on
        self._paint()

    def _paint(self):
        off = str(self.cget("state")) == "disabled"
        bg, edge = BTN_OFF if off else BTN, ACCENT if self._typing and not off else None
        self.box.configure(bg=bg, highlightbackground=edge or bg)
        self.corners.paint(edge, 1)

    def configure(self, cnf=None, **kw):
        out = super().configure(cnf, **kw)
        if "state" in kw:
            self._paint()
        return out

    config = configure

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


class Caveat(tk.Frame):
    """What a model is not for: a warning sign and the words, which wrap beside it. width: the room for both."""

    def __init__(self, master, app, bg, width):
        super().__init__(master, bg=bg)
        sign = IconLabel(self, "warning", app.k, gap=6, fg=WARN, bg=bg)
        self.text = tk.Label(self, font=app.f_small, fg=WARN, bg=bg, anchor="w", justify="left", bd=0, pady=0,
                             wraplength=width - round(22 * app.k))
        sign.pack(side="left", anchor="n")
        self.text.pack(side="left", anchor="n")
        self.parts = (self, sign, self.text)

    def say(self, text):
        self.text.configure(text=text)


class ModelPicker(tk.Frame):
    """The model menu: a button with the chosen model's name, what it is for and its time on this PC; a click opens
    the list, in two groups, each model with what it is best for (a Combobox line was too short to say it)."""

    def __init__(self, master, app, var):
        super().__init__(master, bg=BTN, cursor="hand2")
        self.app, self.var, self.k = app, var, app.k
        self.meta, self.keys, self.pop = {}, [], None
        k = app.k
        side, top, low = round(12 * k), round(8 * k), round(2 * k)
        self.name = tk.Label(self, font=app.f_bold, fg=FG, bg=BTN, anchor="w", bd=0, pady=0)
        self.time = tk.Label(self, font=app.f_small, fg=DIM, bg=BTN, anchor="e", bd=0, pady=0)
        self.arrow = IconLabel(self, "chevron", k, gap=0, fg=FG, bg=BTN)
        self.use = tk.Label(self, font=app.f_small, fg=DIM, bg=BTN, anchor="w", bd=0, pady=0)
        # what the model is not for, always in sight (model_caveat): FLUX Fill draws people back into a crowd
        self.caveat = Caveat(self, app, BTN, app.pick_w - round((12 + 10 + 16 + 10) * k))
        self.name.grid(row=0, column=0, sticky="w", padx=(side, 0), pady=(top, low))
        self.time.grid(row=0, column=1, sticky="e", padx=(round(8 * k), 0), pady=(top, low))
        self.arrow.grid(row=0, column=2, rowspan=4, padx=round(10 * k))
        self.use.grid(row=1, column=0, columnspan=2, sticky="w", padx=(side, 0))
        self.caveat.grid(row=2, column=0, columnspan=2, sticky="w", padx=(side, 0), pady=(low, 0))
        self.foot = tk.Frame(self, bg=BTN, height=top)
        self.foot.grid(row=3, column=0)
        self.columnconfigure(0, weight=1)
        self.parts = (self, self.name, self.time, self.arrow, self.use, self.foot, *self.caveat.parts)
        self.corners = Corners(self, k)
        for w in self.parts + self.corners.labels:
            w.bind("<Button-1>", lambda e: self.open())
            w.bind("<Enter>", lambda e: self._paint(BTN_HI))
            w.bind("<Leave>", lambda e: self._paint(BTN))

    def _paint(self, bg):
        for w in self.parts:
            w.configure(bg=bg)
        self.corners.paint()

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
        self.caveat.say(caveat)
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
        width = max(self.winfo_width(), int(384 * k))
        cur = app.model_key()
        for title, keys in MODEL_GROUPS:
            keys = [m for m in keys if m in self.keys]
            if not keys:
                continue
            tk.Label(box, text=_(title).upper(), font=app.f_head, fg=DIM, bg=CARD, anchor="w").pack(
                fill="x", padx=int(18 * k), pady=(int(14 * k), int(6 * k)))
            for m in keys:
                self._row(box, m, m == cur, width - int(38 * k))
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
        bg = BTN_HI if on else CARD
        f = tk.Frame(box, bg=bg, cursor="hand2")
        f.pack(fill="x", padx=int(6 * k), pady=int(2 * k))
        txt = tk.Frame(f, bg=bg)
        txt.pack(side="left", fill="x", expand=True, padx=int(12 * k), pady=int(8 * k))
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
            d = Caveat(txt, app, bg, wrap)
            d.say(app.model_caveat(m))
            d.pack(fill="x", pady=(int(2 * k), 0))
            ws += d.parts
        corners = Corners(f, k)

        def paint(colour):
            for x in ws:
                x.configure(bg=colour)
            corners.paint()
        for w in ws + corners.labels:
            w.bind("<ButtonRelease-1>", lambda e, m=m: self.pick(m))
            w.bind("<Enter>", lambda e: paint(BTN_HI if on else BTN))
            w.bind("<Leave>", lambda e: paint(bg))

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
