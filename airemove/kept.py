"""What AI Remove keeps in its work/ folder for the next time: its log, how long each step took on this PC, the user's
choices."""
import json
import os
import threading
import time
from pathlib import Path

import system

ROOT = Path(__file__).resolve().parent.parent
LOG_FILE = Path(os.environ.get("AIREMOVE_LOG") or ROOT / "work" / "last-run.log")  # tests use their own


def log(*a):
    line = " ".join([time.strftime("%H:%M:%S")] + [str(x) for x in a])
    print(line, flush=True)
    try:
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except OSError:
        pass


TIMINGS = ROOT / "work" / "timings.json"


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


_kept_lock = threading.Lock()  # timings.json and settings.json: read, changed and written by one thread at a time


def measured(key, seconds):
    with _kept_lock:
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
    with _kept_lock:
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
