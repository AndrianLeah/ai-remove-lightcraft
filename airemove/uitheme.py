"""The look and the platform of AI Remove's windows (the window, the panel, Settings): Tk's modifiers, mouse buttons
and fonts on each system, the colours, and small helpers that need no picture library. Moved out of ui.py, which
still offers every name here (from uitheme import *)."""
import ctypes
import re
import sys
import tkinter as tk

import i18n
import system
from i18n import _, _n, N_, num  # noqa: F401  (num: for the windows)

# ---------------------------------------------------------------------------------------------- PLATFORM
MAC, WIN = sys.platform == "darwin", sys.platform == "win32"
X11 = not (MAC or WIN)
# Tk's event.state bits: Shift 0x1 and Control 0x4 everywhere; Alt is 0x20000 on Windows and Mod1 (0x8) on X11; on
# macOS Mod1 (0x8) is Command and Mod2 (0x10) is Option
ALT_MASK = 0x20000 if WIN else (0x10 if MAC else 0x8)
CMD_MASK = 0x8 if MAC else 0
# right button: Button-2 on macOS's Tk (Aqua), Button-3 elsewhere; the middle one is the other
RIGHT, MIDDLE = ("2", "3") if MAC else ("3", "2")
MOD = "Cmd" if MAC else "Ctrl"  # the zoom / undo modifier, as shown in the hints
ALT = "Option" if MAC else "Alt"
ICON = system.ROOT / "assets" / "icon" / "airemove-256.png"
# px (times the screen's scale) more than one row needs, for the top bar to go back to one row from two (fit_header)
HEAD_HYSTERESIS = 24
# The symbols in the sentences (a button's or a label's own is a drawn icon: uiicons.py) where Tk draws with the X
# server's own fonts: Tk on X11 without Xft, as uv's Python has it on Linux (its Tk's build says "no-xft"). The X
# server's fonts are bitmaps, misc-fixed on a stock Ubuntu (xfonts-base), and a character outside Latin-1 shows only if
# the misc-fixed font Tk takes for that size has it: for one it lacks the server answers with its default glyph, a
# dotted box, and Tk looks no further (#69). Which font of a size Tk takes depends on the order the server lists them
# in (7x13 or 12x13ja at 13 px). So there each of these is drawn as a symbol that every misc-fixed font from 5x8 to
# 10x20 has, or left out ("") where none of those says the same. Elsewhere (Windows, macOS, Tk with Xft: fontconfig
# finds a font for each character) they stay as they are.
CORE_GLYPHS = {"＋": "+", "✓": "√"}
CORE_GLYPHS_RE = re.compile("|".join(re.escape(s) for s in sorted(CORE_GLYPHS, key=len, reverse=True)))
CORE_FONTS = False  # whether Tk draws with the X server's fonts: check_fonts()


def check_fonts(w):
    """Whether this Tk draws text with the X server's own fonts (X11 without Xft), as Tk's own default fonts ask
    (ttk/fonts.tcl): sets CORE_FONTS, for glyphs(). Called once a Tk is there (the window, the panel, Settings)."""
    global CORE_FONTS
    try:
        fs = w.tk.call("::tk::pkgconfig", "get", "fontsystem")
    except tk.TclError:  # as Tk itself takes it: not Xft
        fs = ""
    CORE_FONTS = X11 and fs != "xft"
    return CORE_FONTS


def plain_labels(w):
    """Labels without the border and the padding Tk gives them, from now on in w's Tk: a text starts where the box above
    it does."""
    for option in ("borderWidth", "padX", "padY"):
        w.option_add("*Label." + option, 0)


def glyphs(text):
    """text as this Tk can draw it: with the X server's fonts its symbols as CORE_GLYPHS says (one left out takes the
    spaces that set it apart with it); elsewhere as it is."""
    if not CORE_FONTS or not text:
        return text
    out = CORE_GLYPHS_RE.sub(lambda m: CORE_GLYPHS[m.group()] or "\0", text)
    return re.sub(r" *\0 *", " ", out).strip() if "\0" in out else out


def mods(e):
    """(zoom modifier: Ctrl, or Cmd on a Mac; Shift; Alt / Option) from a Tk event."""
    st = getattr(e, "state", 0) or 0
    return bool(st & (0x4 | CMD_MASK)), bool(st & 0x1), bool(st & ALT_MASK)


def real_pixels():
    """Windows: this process draws in the screen's own pixels (at 125 % and more its windows would be stretched, and
    blurred). Before the first window."""
    if WIN:
        try:
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass


def bring_to_front(root):
    """A window started from another app (LightCraft) opens behind it on macOS unless the process activates itself."""
    root.lift()
    root.attributes("-topmost", True)
    root.after(800, lambda: root.attributes("-topmost", False))
    root.focus_force()
    if MAC:
        try:
            import ctypes.util
            objc = ctypes.cdll.LoadLibrary(ctypes.util.find_library("objc"))
            objc.objc_getClass.restype = ctypes.c_void_p
            objc.sel_registerName.restype = ctypes.c_void_p
            objc.objc_msgSend.restype = ctypes.c_void_p
            objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
            app = objc.objc_msgSend(objc.objc_getClass(b"NSApplication"), objc.sel_registerName(b"sharedApplication"))
            objc.objc_msgSend.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_bool]
            objc.objc_msgSend(app, objc.sel_registerName(b"activateIgnoringOtherApps:"), True)
        except Exception:
            pass

def dark_title(top):
    """Windows 10 and 11: top's title bar dark as the window (a white one is the brightest thing over the photo); on
    Windows 11 in the window's own colour. The Mac's and Linux's stay the system's. Again at each <Map>: Tk makes the
    window anew when it gets or loses its frame (overrideredirect), and the new one is white."""
    if not WIN:
        return

    def paint(e=None):
        if e is not None and e.widget is not top:  # a widget inside it
            return
        try:
            hwnd = ctypes.c_void_p(ctypes.windll.user32.GetAncestor(ctypes.c_void_p(top.winfo_id()), 2))  # GA_ROOT

            def tell(attribute, value):
                return ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(ctypes.c_int(value)), 4)
            if tell(20, 1):  # DWMWA_USE_IMMERSIVE_DARK_MODE; refused: its number on Windows 10 before 20H1
                tell(19, 1)
            r, g, b = (int(BG[i:i + 2], 16) for i in (1, 3, 5))
            tell(35, r | g << 8 | b << 16)  # DWMWA_CAPTION_COLOR (Windows 11; refused before it)
            # Windows 10 draws the bar again only when told: no move, no size, no order, not active, frame changed
            ctypes.windll.user32.SetWindowPos(hwnd, None, 0, 0, 0, 0, 0x1 | 0x2 | 0x4 | 0x10 | 0x20)
        except (AttributeError, OSError, tk.TclError):  # without it the bar stays white, nothing else
            pass
    top.bind("<Map>", paint, add="+")


# The look, "Clean darkroom": neutral greys around the photo, the brand's yellow (the icon's) for two things only, what
# is active (the open tab, the tool, the chosen variant) and the next step (next_step). One level of boxes: the controls
# lie on their panel, in groups set apart by room and a title; Settings has a card for each app.
BG, SIDE, CARD, LINE, CANVAS = "#141414", "#1b1b1b", "#242424", "#303030", "#0e0e0e"
BTN, BTN_HI, BTN_OFF = "#2c2c2c", "#383838", "#202020"  # a control; under the pointer; one that can't be used now
FG, DIM = "#ececec", "#a3a3a3"
ACCENT, ACCENT_HI, ON_ACCENT = "#f5c518", "#ffd84a", "#141414"  # ON_ACCENT: the text on it
ACCENT_SOFT = "#38311a"  # behind the active tool, whose text is ACCENT
RAIL = "#505050"  # a slider's track, a scrollbar's thumb
OK = "#74c08a"  # an app that answers, what went well
WARN = "#e8955a"  # what a model is not for (model_caveat)
OFF = "#8a8a8a"  # a disabled button's or field's text: dimmer than FG, still readable on BTN_OFF (4.7:1)
WAITING_RGB = (235, 120, 90)  # the outline of a part still waiting for its model ("Split selection")
PANEL = CARD
RED = (235, 64, 52)
SHADOW_RGB = (56, 198, 244)  # the selection's shadow part ("Include the shadow")
WHITE = (240, 240, 240)

def next_step(act, waiting, unsaved, busy):
    """Which button is yellow, one at most: what the user would press now. "act" (the main action has something to work
    on), else "part" (a part waits for its first variants), else "save" (something chosen is not saved yet; not while
    variants are being made), else None."""
    return "act" if act else "part" if waiting else "save" if unsaved and not busy else None


def elide(text, font, width, end=False):
    """text shortened in the middle with "…" to fit `width` pixels in `font` (a file name keeps its extension), or at
    its end (a sentence); "" when not even a few letters fit."""
    if font.measure(text) <= width:
        return text

    def cut(n):  # with n characters kept: half from each end, or all from the beginning
        after = 0 if end else n // 2
        return text[:n - after].rstrip() + "…" + text[len(text) - after:]
    lo, hi = 0, len(text)
    while lo < hi:
        n = (lo + hi + 1) // 2
        lo, hi = (n, hi) if font.measure(cut(n)) <= width else (lo, n - 1)
    return "" if lo < 4 else cut(lo)
