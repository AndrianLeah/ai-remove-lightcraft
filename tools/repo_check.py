"""What the repository holds, checked in CI's lint job (standard library only): the project's rules kept by a script
instead of by memory.

  python tools/repo_check.py

In the files Git tracks:
  - no model weights (WEIGHTS: .safetensors, .ckpt, .onnx...): each user downloads the models from their provider,
    AI Remove never ships one, nor anything made from one (tools/check_dist.py checks the packages the same way);
  - no file over BIG_MB outside Git LFS (design files and other large files go through LFS);
  - no Hugging Face token (hf_ and 30 or more letters and digits);
  - not the name of the photo-editing app AI Remove is often compared to: what a feature does is said instead.
Exit status 1 when anything is wrong (every problem is listed).
"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEIGHTS = (".safetensors", ".ckpt", ".pt", ".pth", ".onnx", ".gguf", ".bin", ".npz", ".npy", ".pkl", ".h5", ".tflite")
BIG_MB = 5
TOKEN = re.compile(rb"hf_[A-Za-z0-9]{30,}")
NAME = re.compile(("light" + "room").encode(), re.I)  # spelt in two parts, so this file does not hold it either


def tracked():
    """The tracked files, each with whether Git LFS stores it."""
    names = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.split(b"\0")
    names = [n.decode("utf-8") for n in names if n]
    attrs = subprocess.run(["git", "check-attr", "-z", "--stdin", "filter"], cwd=ROOT, capture_output=True, check=True,
                           input=b"\0".join(n.encode("utf-8") for n in names) + b"\0").stdout.split(b"\0")
    lfs = {attrs[i].decode("utf-8") for i in range(0, len(attrs) - 2, 3) if attrs[i + 2] == b"lfs"}
    return [(n, n in lfs) for n in names]


def problems():
    out = []
    for name, lfs in tracked():
        p = ROOT / name
        if not p.is_file():  # deleted in the working tree, not yet committed
            continue
        if name.lower().endswith(WEIGHTS):
            out.append(f"{name}: a model's weights (or made from them) must never be in the repository")
        if lfs:  # its content is LFS's, the checkout may hold only a pointer
            continue
        if p.stat().st_size > BIG_MB * 2 ** 20:
            out.append(f"{name}: {p.stat().st_size / 2 ** 20:.1f} MB outside Git LFS (over {BIG_MB} MB)")
        data = p.read_bytes()
        if TOKEN.search(data):
            out.append(f"{name}: holds what looks like a Hugging Face token")
        if NAME.search(data):
            out.append(f"{name}: names a photo-editing app this project does not name: say what the feature does")
    return out


def main():
    found = problems()
    for pr in found:
        print("  FAIL", pr)
    print("repo_check: all checks passed" if not found else f"repo_check: {len(found)} problem(s)")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
