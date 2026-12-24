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
# The symbols in the texts where Tk draws with the X server's own fonts: Tk on X11 without Xft, as uv's Python has it on
# Linux (its Tk's build says "no-xft"). The X server's fonts are bitmaps, misc-fixed on a stock Ubuntu (xfonts-base),
# and a character outside Latin-1 shows only if the misc-fixed font Tk takes for that size has it: for one it lacks
# the server answers with its default glyph, a dotted box, and Tk looks no further (#69: the Brush's ✎, the gear).
# Which font of a size Tk takes depends on the order the server lists them in (7x13 or 12x13ja at 13 px). So there each
# of these is drawn as a symbol that every misc-fixed font from 5x8 to 10x20 has (the bold ones too, for the ones a
# bold text has: › »), or left out ("") where none of those says the same. Elsewhere (Windows, macOS, Tk with Xft:
# fontconfig finds a font for each character) they stay as they are.
CORE_GLYPHS = {"▶▶": "»", "▶": "›", "＋": "+", "↶": "←", "☀": "☼", "✦": "◆", "▾": "▼", "⚙": "≡", "⚠": "!",
               "✓": "√", "ⓘ": "(i)", "◎": "", "✎": "", "⌫": "", "◐": "", "✂": "", "⏎": "", "⟳": ""}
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

BG, SIDE, CARD, CARD_HI, LINE, CANVAS = "#141414", "#1b1b1b", "#232323", "#2c2c2c", "#303030", "#0e0e0e"
BTN, BTN_HI, FG, DIM = "#2f2f2f", "#3c3c3c", "#ececec", "#8e8e8e"
ACCENT, ACCENT_HI, GREEN, GREEN_HI = "#e8c35a", "#f2d27a", "#3d8a55", "#4a9c63"
WARN = "#e8955a"  # what a model is not for (model_caveat)
OFF = "#8a8a8a"  # a disabled button's or field's text: dimmer than FG, still readable on BTN (3.8:1)
WAITING_RGB = (235, 120, 90)  # the outline of a part still waiting for its model ("Split selection")
PANEL = CARD
RED = (235, 64, 52)
SHADOW_RGB = (56, 198, 244)  # the selection's shadow part ("Include the shadow")
WHITE = (240, 240, 240)

def elide(text, font, width):
    """text shortened in the middle with "…" to fit `width` pixels in `font` (a file name keeps its extension);
    "" when not even a few letters fit."""
    if font.measure(text) <= width:
        return text
    lo, hi = 0, len(text)  # how many characters are kept, half from each end
    while lo < hi:
        n = (lo + hi + 1) // 2
        cut = text[:(n + 1) // 2] + "…" + text[len(text) - n // 2:]
        lo, hi = (n, hi) if font.measure(cut) <= width else (lo, n - 1)
    return "" if lo < 4 else text[:(lo + 1) // 2] + "…" + text[len(text) - lo // 2:]
