"""The computer: its graphics card, and which PyTorch build and models suit it; the space on its drives."""
import platform
import re
import shutil
from pathlib import Path

import system
from i18n import _, N_
from console import Stop, output

# AMD's PyTorch for Windows: Radeon RX 7000 / 9000, Radeon PRO W7000 / AI PRO, Ryzen AI Max / 300 graphics
AMD_WIN_OK = re.compile(r"RX\s*[79]\d{3}|PRO\s*W7\d{3}|AI\s*PRO|Radeon\s*(8060S|8050S|890M|880M)", re.I)
TORCH_FLAVOURS = {
    "cuda": ("NVIDIA (CUDA)", 4.5), "rocm": ("AMD (ROCm, Linux)", 9.0), "rocm-win": (N_("AMD (ROCm for Windows)"), 6.0),
    "xpu": ("Intel Arc (XPU)", 3.5), "mps": ("Apple Silicon (Metal)", 1.0), "cpu": (N_("processor only"), 1.0)}
# PyTorch's CUDA builds (#58): since 2.8 the one for CUDA 12.8 has no code for NVIDIA cards before Turing (GTX 10
# series and older), which then fail at their first use with "no kernel image is available for execution on the
# device". Those take the CUDA 12.6 build, which still has them (not RTX 50 cards); every other card the 12.8 one.
CUDA_BUILDS = {"cu128": "12.8", "cu126": "12.6"}  # build -> torch.version.cuda
CUDA_TURING = 7.5  # the compute capability from which a card takes the CUDA 12.8 build (RTX 20, GTX 16 and later)
# cards before Turing by name, when the driver is too old to give the capability: GeForce GTX 750-1080 (laptops' M
# too), GeForce 830M-940MX, GTX / TITAN X, Xp and V, MX110-350, Quadro K / M / P / GV, Tesla K / M / P / V
OLD_NVIDIA = re.compile(r"GTX\s*(?:[5-9]\d\d|10\d0)M?\b|GeForce\s*[89][1-4]0MX?\b|GTX\s*TITAN|TITAN\s*(?:Xp?|V)\b|"
                        r"\bMX\s*[1-3]\d0\b|Quadro\s*(?:[KMP]\d|GV)|Tesla\s*[KMPV]\d", re.I)
# Qwen-Image: its 8B text encoder (~10 GB in FP8) and then its transformer with the picture's attention cache (~10 GB)
# take a 16 GB card, next to what the desktop and LightCraft keep on it (2-4 GB). Measured on an RX 7800 XT 16 GB; the
# runtimes it needs (CUDA, ROCm) are NVIDIA's and AMD's.
QWEN_VRAM, QWEN_TORCH = 15.5, ("cuda", "rocm", "rocm-win")
SDXL_VRAM = 7.5  # SDXL Inpainting / RORem: an 8 GB card (7.98 GB reported) fits with the CPU offload, a 6 GB one
# does not (the peak measured: ~6.2 GB, and a driver holds some too)
# does not (the peak measured: ~6.2 GB, and a driver holds some too)


def nearest(path):
    """The folder itself, or the nearest one above it that is there; Stop when not even its drive is."""
    p = Path(path)
    while not p.exists():
        if p.parent == p:
            raise Stop(_("{dir} cannot be reached: connect its drive, or choose another models folder in AI Remove's "
                         "Settings", dir=path))
        p = p.parent
    return p


def gb_free(path):
    return shutil.disk_usage(nearest(path)).free / 2 ** 30


def drive(path):
    return nearest(path).stat().st_dev


def space(needs):
    """[(folder, GB free, GB needed)], one per drive, of [(folder, GB to write there)]."""
    drives = {}
    for folder, gb in needs:
        where = drives.setdefault(drive(folder), [folder, 0.0])
        where[1] += gb
    return [(folder, gb_free(folder), gb) for folder, gb in drives.values()]


def short_of_space(drives):
    """(folder, GB missing) of the first drive too full for what goes there, with 2 GB to spare; None if none is."""
    return next(((folder, gb + 2 - free) for folder, free, gb in drives if gb and free < gb + 2), None)


def detect_gpus():
    """[(vendor, name, VRAM GB or None)] from the OS, without PyTorch."""
    s, gpus = system.system(), []
    nv = output(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"]) \
        if shutil.which("nvidia-smi") else ""
    for line in nv.splitlines():
        if "," in line:
            name, mem = line.rsplit(",", 1)
            gpus.append(("nvidia", name.strip(), round(float(mem) / 1024, 1) if mem.strip().isdigit() else None))
    if s == "windows":
        ps = ("Get-ItemProperty 'HKLM:\\SYSTEM\\CurrentControlSet\\Control\\Class\\{4d36e968-e325-11ce-bfc1-08002be10318}"
              "\\0*' -ErrorAction SilentlyContinue | ForEach-Object { \"$($_.DriverDesc)|$($_.'HardwareInformation."
              "qwMemorySize')\" }")
        for line in output(["powershell", "-NoProfile", "-Command", ps]).splitlines():
            name, _, mem = line.partition("|")
            name = name.strip()
            if not name or any(g[1] == name for g in gpus):
                continue
            vendor = "amd" if re.search(r"AMD|Radeon", name, re.I) else "intel" if "Intel" in name else \
                "nvidia" if re.search(r"NVIDIA|GeForce|RTX|Quadro", name, re.I) else "other"
            vram = round(int(mem) / 2 ** 30, 1) if mem.strip().isdigit() else None
            gpus.append((vendor, name, vram))
    elif s == "linux":
        for card in sorted(Path("/sys/class/drm").glob("card[0-9]")):
            dev = card / "device"
            try:
                vendor = (dev / "vendor").read_text().strip()
            except OSError:
                continue
            if vendor == "0x1002":
                try:
                    vram = round(int((dev / "mem_info_vram_total").read_text()) / 2 ** 30, 1)
                except (OSError, ValueError):
                    vram = None
                name = next((ln.split(":", 2)[-1].strip() for ln in output(["lspci"]).splitlines()
                             if re.search(r"VGA|Display|3D", ln) and re.search(r"AMD|ATI", ln)), "AMD Radeon")
                gpus.append(("amd", name, vram))
            elif vendor == "0x8086" and "Arc" in output(["lspci"]):
                gpus.append(("intel", "Intel Arc", None))
    elif s == "macos" and platform.machine() == "arm64":
        chip = output(["sysctl", "-n", "machdep.cpu.brand_string"]).strip() or "Apple Silicon"
        mem = output(["sysctl", "-n", "hw.memsize"]).strip()
        gpus.append(("apple", chip, round(int(mem) / 2 ** 30) if mem.isdigit() else None))
    return gpus


def choose_torch(gpus):
    """(flavour, gpu) for this computer."""
    s = system.system()
    if s == "macos":
        if platform.machine() != "arm64":
            raise Stop(_("Macs with an Intel processor are not supported (PyTorch is no longer made for them): "
                         "it needs a Mac with Apple silicon (M1 or later)."))
        return "mps", gpus[0] if gpus else None
    nv = [g for g in gpus if g[0] == "nvidia"]
    if nv:
        return "cuda", nv[0]
    amd = sorted([g for g in gpus if g[0] == "amd"], key=lambda g: -(g[2] or 0))
    if amd and (amd[0][2] or 0) >= 4:  # a dedicated card, not the processor's graphics
        if s == "windows":
            return ("rocm-win" if AMD_WIN_OK.search(amd[0][1]) else "cpu"), amd[0]
        return "rocm", amd[0]
    if s == "windows" and amd and AMD_WIN_OK.search(amd[0][1]):  # Ryzen AI Max: shared memory, size not reported
        return "rocm-win", amd[0]
    arc = [g for g in gpus if g[0] == "intel" and "Arc" in g[1]]
    if arc:
        return "xpu", arc[0]
    return "cpu", None


def nvidia_capability():
    """The compute capability of the first NVIDIA card (6.1 for a GTX 1060, 12.0 for an RTX 5070), from nvidia-smi;
    None if it cannot say (no nvidia-smi, or a driver older than 510)."""
    if not shutil.which("nvidia-smi"):
        return None
    for line in output(["nvidia-smi", "--query-gpu=compute_cap", "--format=csv,noheader"]).splitlines():
        try:
            return float(line.strip())
        except ValueError:
            continue
    return None


def cuda_build(gpu):
    """PyTorch's CUDA build for this NVIDIA card (CUDA_BUILDS): "cu126" for a card before Turing, else "cu128"."""
    cap = nvidia_capability()
    old = cap < CUDA_TURING if cap is not None else bool(gpu and OLD_NVIDIA.search(gpu[1]))
    return "cu126" if old else "cu128"


def qwen_fits(flavour, gpu):
    """Qwen-Image runs on this GPU: NVIDIA or AMD, 16 GB or more (QWEN_VRAM)."""
    return flavour in QWEN_TORCH and ((gpu[2] if gpu else None) or 0) >= QWEN_VRAM


def recommended_models(flavour, gpu):
    """The models picked by default: LaMa and SAM 3, and RORem when the GPU can run it (SDXL_VRAM)."""
    vram = (gpu[2] if gpu else None) or 0
    picks = ["lama", "sam3"]
    if flavour != "cpu" and (vram >= SDXL_VRAM or flavour == "mps" and vram >= 16 or flavour == "rocm-win"):
        picks.append("rorem")  # with SDXL's files
    return picks
