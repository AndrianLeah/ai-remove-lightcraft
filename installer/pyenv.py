"""The install's own Python: uv, the environment with PyTorch and the libraries, the launcher's package."""
import os
import re
import shutil
from pathlib import Path

import system
from i18n import _
from computer import CUDA_BUILDS, TORCH_FLAVOURS
from console import VERSION, Stop, out, output, run
from folder import venv_python

PY_VERSION = "3.12"
TORCH, TORCHVISION = "2.9.1", "0.24.1"
# tested together (Windows / AMD, October 2026); if a pin has no wheel for a platform the newest is taken instead
PACKAGES = ["diffusers==0.41.0", "transformers==5.20.1", "accelerate==1.15.0", "safetensors==0.8.0",
            "huggingface_hub==1.33.0", "peft==0.21.2", "gguf==0.19.0", "sentencepiece==0.2.2", "protobuf",
            "onnxruntime==1.31.0", "numpy==2.5.4", "scipy==1.18.1", "pillow==13.0.0", "tifffile==2026.10.15",
            "pillow-heif==1.8.1",  # HEIC pictures (its wheels: GPLv2, see THIRD-PARTY-NOTICES.md); AVIF is Pillow's
            "imagecodecs==2026.11.11"]  # compressed TIFFs (LZW, ZIP...): tifffile reads them through it
AMD_WIN = "https://repo.radeon.com/rocm/windows/rocm-rel-7.2.1/"
AMD_WIN_FILES = ["rocm_sdk_core-7.2.1-py3-none-win_amd64.whl", "rocm_sdk_devel-7.2.1-py3-none-win_amd64.whl",
                 "rocm_sdk_libraries_custom-7.2.1-py3-none-win_amd64.whl", "rocm-7.2.1.tar.gz",
                 "torch-2.9.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl",
                 "torchvision-0.24.1%2Brocm7.2.1-cp312-cp312-win_amd64.whl"]


def pin_missing(text):
    """Whether pip or uv failed because a pinned version does not exist for this system (Python, OS, processor), not
    for the network or the disk."""
    t = text.lower()
    return any(s in t for s in ("no solution found", "no version of", "no matching distribution",
                                "could not find a version", "not found in the package registry"))


def pinned(cmd, newest, env, missing):
    """cmd installs pinned versions. Only when this system has no such version are the newest installed instead
    (newest, the note `missing` said first). A failure of another kind (a network blip, a full disk) is tried once
    more, then stops the install: never the newest in silence."""
    for attempt in (1, 2):
        code, txt = run(cmd, env=env, check=False)
        if not code:
            return
        if pin_missing(txt):
            out.write("  " + missing)
            run(newest, env=env)
            return
        if attempt == 1:
            out.write("  " + _("the download failed: trying again"))
    raise Stop(_("the command failed ({code}): {command} …", code=code, command=" ".join(str(c) for c in cmd[:4]))
               + "\n" + "\n".join(txt.splitlines()[-15:]))


def uv_exe():
    """uv: next to the installer (bootstrap put it in <dir>/bin), else on the PATH."""
    env = os.environ.get("AIREMOVE_UV")
    if env and Path(env).exists():
        return env
    w = shutil.which("uv")
    if w:
        return w
    raise Stop(_("uv not found: start the installation with the \"Install\" file for your system (it fetches uv "
                 "by itself)."))


def uv_env(d):
    e = dict(os.environ)
    e["UV_PYTHON_INSTALL_DIR"] = str(d / "python")  # the interpreter outside AppData: LightCraft must see it
    e["UV_PYTHON_PREFERENCE"] = "only-managed"  # a distribution's Python may lack Tk
    e.setdefault("UV_HTTP_TIMEOUT", "300")
    return e


def torch_there(d, flavour, build=None):
    """Whether the install has PyTorch already, for an NVIDIA card the build it needs: an update does not download it
    again (make_venv, which asks PyTorch itself)."""
    for site in [d / "venv" / "Lib" / "site-packages", *(d / "venv" / "lib").glob("python*/site-packages")]:
        try:
            text = (site / "torch" / "version.py").read_text(encoding="utf-8")
        except OSError:
            continue
        cuda = re.search(r"^cuda\b[^=]*= *'([\d.]+)'", text, re.M)
        return not (flavour == "cuda" and build and cuda) or cuda.group(1) == CUDA_BUILDS[build]
    return False


def uv_cache(d):
    """uv's cache, where what it downloads is unpacked: linked into the install on the same drive, copied from another."""
    return Path(output([uv_exe(), "cache", "dir"]).strip() or d)


def make_venv(d, flavour, reinstall=False, build=None, retry=True):
    """The venv with PyTorch for `flavour` (and for an NVIDIA card its CUDA build, cuda_build) and the packages; returns
    the device PyTorch sees. retry: if that CUDA build has no code for the card after all, the other one, once."""
    uv, env = uv_exe(), uv_env(d)
    py = venv_python(d)
    if py.exists() and not reinstall:
        out.write("  " + _("Python environment already there"))
    else:
        # replaces a venv already there (--reinstall, or one left broken): newer uv refuses without it. The variable,
        # not --clear: an older uv on the PATH would reject the flag, and replaced it anyway
        run([uv, "venv", "--python", PY_VERSION, "--seed", str(d / "venv")], env=dict(env, UV_VENV_CLEAR="1"))
    pip = [uv, "pip", "install", "--python", str(py)]
    have_torch = run([py, "-c", "import torch, sys; sys.exit(0)"], check=False, quiet=True)[0] == 0
    # an update keeps the PyTorch already there, unless it is the CUDA build for another card (#58: a GTX 10 card had
    # the 12.8 one, made before the installer told them apart); replaced, also when the version is the same
    replace = []
    if have_torch and not reinstall and flavour == "cuda" and build:
        txt = run([py, "-c", "import torch; print(torch.version.cuda or '')"], check=False, quiet=True)[1]
        have = (txt.strip().splitlines() or [""])[-1].strip()
        if have and have != CUDA_BUILDS[build]:
            out.write("  " + _("PyTorch is the build for CUDA {have}; this card needs the one for CUDA {need}: "
                               "replacing it", have=have, need=CUDA_BUILDS[build]))
            replace = ["--reinstall-package", "torch", "--reinstall-package", "torchvision"]
    if not have_torch or reinstall or replace:
        out.write("  " + _("PyTorch for {build} (~{gb} GB)…", build=_(TORCH_FLAVOURS[flavour][0]),
                                gb=f"{TORCH_FLAVOURS[flavour][1]:.0f}"))
        if flavour == "rocm-win":
            run(pip + [AMD_WIN + f for f in AMD_WIN_FILES], env=env)
        else:
            index = {"cuda": f"https://download.pytorch.org/whl/{build or 'cu128'}",
                     "rocm": "https://download.pytorch.org/whl/rocm6.4", "xpu": "https://download.pytorch.org/whl/xpu",
                     "cpu": "https://download.pytorch.org/whl/cpu", "mps": None}[flavour]
            if flavour == "cuda" and system.system() == "linux" and build != "cu126":
                index = None  # PyPI's Linux torch already carries CUDA (12.8)
            # uv asks an extra index before the default one (PyPI), and takes a package from the first index that has
            # it: PyTorch's index must be the extra one, else PyPI's torch wins (CUDA on Linux, processor-only on
            # Windows) whatever the build asked for
            idx = ["--extra-index-url", index] if index else []
            pinned(pip + replace + idx + [f"torch=={TORCH}", f"torchvision=={TORCHVISION}"],
                   pip + replace + idx + ["torch", "torchvision"], env,
                   _("the pinned version is not available here: trying the newest"))
    pinned(pip + PACKAGES, pip + [re.split(r"[=<>]", p)[0] for p in PACKAGES], env,
           _("some pinned versions are missing for this system: installing the newest"))
    # the launcher: a real program (AI Remove.exe on Windows: no console window) that starts the app
    run(pip + [str(make_launcher_pkg(d))], env=env)
    # the folder as an argument, not in the code: any character of a path (an apostrophe: D'Angelo) stays text
    code, txt = run([py, "-c", "import sys, tkinter; sys.path.insert(0, sys.argv[1]); import system; "
                               "print('DEVICE', *system.gpu_summary())", str(d / "airemove")], check=False, quiet=True)
    dev = next((ln for ln in txt.splitlines() if ln.startswith("DEVICE")), "")
    out.write("  " + _("check: {result}", result=dev[7:] if dev else txt[-300:]))
    if code:
        raise Stop(_("the Python environment does not work:") + "\n" + txt[-800:])
    if system.NO_GPU_CODE in dev:  # PyTorch sees the card but has no code for it (system.gpu_summary)
        if flavour == "cuda" and build and retry:  # the card was not told apart rightly (cuda_build): the other build
            other = "cu128" if build == "cu126" else "cu126"
            out.write("  " + _("PyTorch's build for CUDA {have} has no code for this card: trying the one for CUDA "
                               "{need}", have=CUDA_BUILDS[build], need=CUDA_BUILDS[other]))
            return make_venv(d, flavour, False, other, retry=False)
        out.write("  ! " + _("PyTorch has no code for this graphics card: AI Remove will work on the processor, "
                               "slowly"))
        if flavour == "rocm":  # PyTorch's ROCm builds for Linux leave out many Radeon cards: some pass for another
            out.write("    " + _("Some Radeon RX 6000 cards and Radeon 700M graphics work as a supported card: set "
                                 "HSA_OVERRIDE_GFX_VERSION to 10.3.0 (RX 6000) or 11.0.0 (700M) in the environment "
                                 "AI Remove starts from"))
        return "cpu"
    if flavour != "cpu" and " cpu " in f" {dev} ":
        out.write("  ! " + _("PyTorch does not see the graphics card: check its drivers (AI Remove will work, but "
                               "slowly)"))
    return dev[7:].split(" ", 1)[0] if dev else "cpu"


def make_launcher_pkg(d):
    p = d / "launcher"
    p.mkdir(parents=True, exist_ok=True)
    (p / "airemove_launcher.py").write_text(
        '"""The installed `airemove` program: AI Remove\'s window (or --check / --auto)."""\n'
        "import sys\nfrom pathlib import Path\n\n\n"
        "def main():\n"
        "    root = Path(sys.prefix).resolve().parent  # <install>/venv -> <install>\n"
        "    sys.path.insert(0, str(root / 'airemove'))\n"
        "    import airemove\n"
        "    airemove.run()\n", encoding="utf-8")
    (p / "pyproject.toml").write_text(
        '[project]\nname = "airemove-launcher"\nversion = "%s"\n\n'
        '[project.gui-scripts]\nairemove = "airemove_launcher:main"\n\n'
        '[project.scripts]\nairemove-cli = "airemove_launcher:main"\n\n'
        '[build-system]\nrequires = ["setuptools>=68"]\nbuild-backend = "setuptools.build_meta"\n\n'
        '[tool.setuptools]\npy-modules = ["airemove_launcher"]\n' % VERSION, encoding="utf-8")
    return p
