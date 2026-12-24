"""The AI models: which ones, from where, and their download (fetch_models.py)."""
import json
import os
import re
import shutil
from pathlib import Path

import model_files as mf
import system
from i18n import _, num
from computer import SDXL_VRAM, qwen_fits, recommended_models
from console import out, para, prompt, run
from folder import venv_python

MODELS = mf.MODELS  # what each model is for, its download and licence, its files (airemove/model_files.py)
GPU_ONLY = ("flux", "osor", "qwen")  # not offered without a GPU (they fail on the processor)
# models AI Remove had and no longer uses: their folders in the install's own models/ are removed at the next run (a
# folder of the user's own is never touched). ObjectClear (7.3 GB): "Include the shadow" with SAM 3 and OSOR, then RORem
# or FLUX, does its job sharper; it worked at 512 px.
RETIRED = {"objectclear": ("objectclear",)}


def retire_models(models_dir, own=True):
    """The models AI Remove no longer uses (RETIRED), removed from its own models folder: a link to a folder of the
    user's own (a junction, a symlink) is unlinked, never followed; hard-linked files lose only this link. In a models
    folder chosen in Settings (own=False: it may be shared with other programs, which may have a folder of that name)
    nothing is removed: what could go is said."""
    for model, parts in RETIRED.items():
        for part in parts:
            p = models_dir / part
            if not (p.exists() or p.is_symlink()):
                continue
            if not own:
                out.write("  " + _("{model} is no longer used by AI Remove: if {dir} is its download, you can remove "
                                   "it (in a models folder you chose, AI Remove removes nothing)", model=model, dir=p))
                continue
            try:
                if p.is_symlink() or (hasattr(p, "is_junction") and p.is_junction()):
                    p.unlink()
                else:
                    size = sum(f.stat().st_size for f in p.rglob("*") if f.is_file()) / 2 ** 30  # as the sizes shown
                    shutil.rmtree(p)
                    out.write("  " + _("{model} is no longer used by AI Remove: its folder removed ({gb} GB freed)",
                                       model=model, gb=num(size)))
            except OSError as e:
                out.write("  ! " + _("{model} is no longer used: remove {dir} by hand ({error})", model=model, dir=p,
                                     error=e))


YES, NO = ("y", "yes", "s", "si", "sì", "j", "ja"), ("n", "no", "nein")
FOLDER = ("f", "folder", "c", "cartella", "d", "dir")


def clean_path(text):
    """A folder as typed, pasted or dragged into the console: without quotes, file:// and (macOS, Linux) the
    backslashes before spaces; a file stands for the folder it is in."""
    t = text.strip()
    if len(t) > 1 and t[0] == t[-1] and t[0] in "'\"":
        t = t[1:-1]
    if t.startswith("file://"):
        from urllib.parse import unquote, urlparse
        t = unquote(urlparse(t).path)
        if re.match(r"/[A-Za-z]:", t):
            t = t[1:]
    elif system.system() != "windows":
        t = re.sub(r"\\(.)", r"\1", t)
    p = Path(os.path.abspath(Path(t).expanduser()))
    return p.parent if p.is_file() else p


def look(model, folder):
    """The model's parts in a folder of the user's: ({part: folder}, "") — or ({}, why not)."""
    f, name = clean_path(str(folder)), MODELS[model].name
    if not f.is_dir():
        return {}, _("{model}: {folder} is not a folder", model=name, folder=f)
    out.write("    " + _("looking for {model} in {folder} …", model=name, folder=f))
    found = mf.find_model(model, f)
    if not found:
        return {}, _("{model}: nothing of it in {folder} (it looks for files like {files}, there or a few levels "
                     "below)", model=name, folder=f, files=mf.looks_for(model))
    return found, ""


def say_found(model, found):
    for p in MODELS[model].parts:
        out.write("    " + (_("found: {part} in {folder}", part=p, folder=found[p]) if p in found else
                            _("not in that folder, to download: {part} ({gb} GB)", part=p, gb=num(mf.PARTS[p].gb))))


def ask_model(model, default, required):
    """y / n / the folder where the user already has the model. Returns None (no), {} (download it) or
    {part: folder} (use it from there)."""
    hint = _("[Y/folder]") if required else _("[Y/n/folder]") if default else _("[y/N/folder]")
    while True:
        a = prompt("    " + _("Install {model}?", model=MODELS[model].name) + f" {hint} ")
        if not a:
            return {} if default or required else None
        if a.lower() in YES:
            return {}
        if a.lower() in NO:
            if not required:
                return None
            out.write("    " + _("LaMa is always installed: it is the window's quick fill"))
            return {}
        if a.lower() in FOLDER:
            a = prompt("    " + _("Folder (you can drag it here): "))
            if not a:
                continue
        found, why = look(model, a)
        if found:
            say_found(model, found)
            return found
        para(why, "    ! ", "      ")


def choose_models(flavour, gpu, installed, given, sam_host):
    """The questions, model by model: what it is for, its download and its licence; y, n, or the folder where the
    user already has it (what is there goes into given). Returns the models wanted."""
    rec = recommended_models(flavour, gpu)
    out.write("")
    para(_("The AI models: what each one is for, its download and its licence. Answer y to install it or n to skip "
           "it, or give the folder where you already have it (another AI Remove, a Hugging Face cache, ComfyUI's "
           "models; you can drag the folder into this window): it is used from there, not downloaded again."),
         "  ", "  ")
    wanted = []
    for m, mod in MODELS.items():
        if not mod.offered:  # SDXL: RORem brings its files
            continue
        if m in GPU_ONLY and flavour == "cpu" and m not in given and m not in installed:
            continue
        if m == "qwen" and not qwen_fits(flavour, gpu) and m not in given and m not in installed:
            continue
        if m == "osor" and "flux" not in wanted + installed:
            continue  # it runs on FLUX
        lc = m == "sam3" and sam_host is not None
        out.write("")
        para(f"{mod.name} — {_(mod.what)}")
        notes = [f"{num(mod.gb)} GB", _("licence {licence}", licence=mod.licence)]
        if mod.gated and not lc and m not in installed:
            notes.append(_("needs a free Hugging Face token (its licence accepted)"))
        para(" · ".join(notes), "    ", "      ")
        if m in installed:
            out.write("    " + _("already installed, kept"))
        elif m in given:
            say_found(m, given[m])
            wanted.append(m)
        elif lc:
            out.write("    " + _("already in {app}: linked, nothing to download", app=sam_host.name))
            wanted.append(m)
        else:
            ans = ask_model(m, m in ("lama", "sam3") or m in rec, m == "lama")
            if ans is not None:
                wanted.append(m)
                given.update({m: ans} if ans else {})
    if flavour == "cpu":
        out.write("")
        para(_("FLUX and OSOR need a graphics card: not offered on this computer (--models installs them "
               "anyway)."))
    elif not qwen_fits(flavour, gpu) and "qwen" not in wanted + installed:
        out.write("")
        para(_("Qwen-Image needs an NVIDIA or AMD graphics card with 16 GB or more: not offered on this computer "
               "(--models installs it anyway)."))
    vram = (gpu[2] if gpu else None) or 0
    if flavour not in ("cpu", "mps", "rocm-win") and 0 < vram < SDXL_VRAM and "rorem" not in wanted + installed:
        out.write("")  # recommended_models leaves it out: say why
        para(_("RORem needs a graphics card with 8 GB or more: not selected by default on this computer (answer y "
               "to install it anyway)."))
    return wanted


def get_models(d, wanted, token, models_from, paths, dest=None):
    py = venv_python(d)
    cmd = [py, str(d / "installer" / "fetch_models.py"), "--dest", str(dest or d / "models"), "--models",
           ",".join(wanted),
           "--paths", json.dumps({p: str(f) for p, f in paths.items()})]
    if models_from:
        cmd += ["--from", str(models_from)]
    env = dict(os.environ)
    if token:
        env["HF_TOKEN"] = token
    env["PYTHONIOENCODING"] = "utf-8"
    __, txt = run(cmd, env=env, check=False)  # what failed is in its MODEL_FAIL lines, not its exit code
    done = re.findall(r"^MODEL_OK (\w+)", txt, re.M)
    failed = re.findall(r"^MODEL_FAIL (\w+) (.*)$", txt, re.M)
    return done, failed
