"""Download AI Remove's models from Hugging Face into <install>/models — or link them from another install
(--from) or, for SAM 3, from LightCraft's (or Chromaforge's) own copy. A part the user already has in a folder of
their own (--paths: the installer found it there and records it in airemove.json) stays where it is: nothing is
downloaded for it.
Runs in the install's Python (needs huggingface_hub). Prints one line per model for the installer:
MODEL_OK <name> | MODEL_FAIL <name> <why>.

  fetch_models.py --dest DIR --models lama,sam3,rorem,flux,osor,qwen [--from OTHER_MODELS_DIR]
                  [--paths '{"part": "folder", ...}']    (HF_TOKEN for gated ones)
"""
import argparse
import contextlib
import errno
import json
import os
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "airemove"))
import model_files as mf  # noqa: E402
import system  # noqa: E402
from i18n import _, N_  # noqa: E402

GATED_HELP = {
    "sam3": N_("accept the SAM License at https://huggingface.co/facebook/sam3 (approval can take a while)"),
    "flux": N_("accept the licence at https://huggingface.co/black-forest-labs/FLUX.1-Fill-dev"),
}


def complete(dest, model, paths=None):
    """All of the model is there (in dest, or in the user's folders in paths), Turbo included."""
    return mf.has(model, dest, paths or {}, optional=True)


def link_tree(src, dst):
    """dst gets every file of src (hard links when possible: no extra disk space)."""
    n = 0
    for f in src.rglob("*"):
        if f.is_file() and ".cache" not in f.parts:
            t = dst / f.relative_to(src)
            if not t.exists():
                system.link_or_copy(f, t)
                n += 1
    return n


@contextlib.contextmanager
def unfinished(folder):
    """folder is marked while its files come: cut short, it is not taken for the model (model_files.part_ok), however
    many of them are there already."""
    folder.mkdir(parents=True, exist_ok=True)
    mark = folder / mf.PARTIAL
    mark.write_text("")
    yield
    mark.unlink()


RETRY = (5, 20)  # s before each new try of a download that a network error stopped


def for_good(e):
    """An error another try would meet again: a refusal (no licence, no such file), a full disk, a bug."""
    status = getattr(getattr(e, "response", None), "status_code", None)
    if status is not None:
        return 400 <= status < 500 and status not in (408, 429)
    return getattr(e, "errno", None) == errno.ENOSPC or isinstance(e, (TypeError, ValueError, LookupError, ImportError))


def download(spec, folder, token):
    """The part's files from Hugging Face; the ones already there are not downloaded again."""
    from huggingface_hub import snapshot_download
    for wait in RETRY + (None,):
        try:
            return snapshot_download(spec.repo, allow_patterns=spec.get, local_dir=str(folder), token=token or None)
        except Exception as e:
            if wait is None or for_good(e):
                raise
            print("  " + _("the download stopped ({error}): again in {n} s", error=type(e).__name__, n=wait), flush=True)
            time.sleep(wait)


def sam3_from_lightcraft(dest):
    """SAM 3 from the copy LightCraft (or Chromaforge) downloaded for its Object masks, if one did."""
    host = system.sam3_host(mf.SAM3_WEIGHTS)
    if host is not None:
        how = system.link_or_copy(system.sam3_file(mf.SAM3_WEIGHTS), dest / "sam3" / mf.SAM3_WEIGHTS)
        print("  " + (_("SAM 3: using the model {app} already downloaded (linked)", app=host.name) if how != "copy" else
                      _("SAM 3: using the model {app} already downloaded (copied)", app=host.name)))
        return True
    return False


def sam3_to_lightcraft(sam3, token):
    """LightCraft's and Chromaforge's Object masks use the same model: give each our copy if it has none (with its
    two tokenizer files). LightCraft always, as before; Chromaforge when it is installed."""
    for host in (h for h in system.HOSTS if h is system.LIGHTCRAFT or h.app()):
        lcd = host.sam3_dir()
        if (lcd / mf.SAM3_WEIGHTS).exists():
            continue
        try:
            from huggingface_hub import hf_hub_download
            for f in ("vocab.json", "merges.txt"):
                hf_hub_download("facebook/sam3", f, local_dir=str(lcd), token=token)
            system.link_or_copy(sam3 / mf.SAM3_WEIGHTS, lcd / mf.SAM3_WEIGHTS)
            print("  " + _("SAM 3 given to {app} too ({dir}): its Object masks work now", app=host.name, dir=lcd))
        except Exception as e:  # nice to have only
            print("  " + _("(SAM 3 not shared with {app}: {error})", app=host.name, error=type(e).__name__))


def fetch(dest, model, token, other, paths):
    if complete(dest, model, paths):
        mine = [p for p in mf.MODELS[model].parts if mf.part_dir(p, dest, paths) != dest / p]
        print("  " + (_("{model}: used from your folder, nothing downloaded", model=model) if mine else
                      _("{model}: already there", model=model)))
        return
    for part in mf.MODELS[model].parts:
        spec = mf.PARTS[part]
        where = mf.part_dir(part, dest, paths)
        if mf.part_ok(part, where):
            if where != dest / part:
                print("  " + _("{model}: {part} used from your folder {dir}", model=model, part=part, dir=where))
            continue
        if other and mf.part_ok(part, other / part):
            with unfinished(dest / part):
                n = link_tree(other / part, dest / part)
            print("  " + _("{model}: {part} taken from {dir} ({n} files linked)", model=model, part=part, dir=other,
                           n=n))
            continue
        if part == "sam3" and sam3_from_lightcraft(dest):
            continue
        print("  " + _("{model}: downloading {repo} …", model=model, repo=spec.repo), flush=True)
        with unfinished(dest / part):
            download(spec, dest / part, token)
        if part == "sam3":
            sam3_to_lightcraft(dest / part, token)
    missing = [p for p in mf.MODELS[model].parts if not mf.part_ok(p, mf.part_dir(p, dest, paths))]
    if missing:
        raise RuntimeError(_("incomplete after the download: {parts}", parts=", ".join(missing)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest", required=True)
    ap.add_argument("--models", required=True)
    ap.add_argument("--from", dest="other")
    ap.add_argument("--paths", default="{}", help="JSON {part: folder}: parts in the user's own folders")
    a = ap.parse_args()
    dest = Path(a.dest)
    dest.mkdir(parents=True, exist_ok=True)
    other = Path(a.other) if a.other else None
    paths = {k: v for k, v in json.loads(a.paths).items() if k in mf.PARTS}
    token = os.environ.get("HF_TOKEN") or None
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    for model in [m for m in a.models.split(",") if m in mf.MODELS]:
        try:
            fetch(dest, model, token, other, paths)
            print(f"MODEL_OK {model}", flush=True)
        except Exception as e:
            msg = f"{type(e).__name__}: {str(e).splitlines()[0][:200] if str(e) else ''}"
            if model in GATED_HELP and any(k in msg for k in ("401", "403", "Gated", "gated", "Unauthorized")):
                msg = _("access denied: {what}, then run the installation again with the token",
                        what=_(GATED_HELP[model]))
            print(f"MODEL_FAIL {model} {msg}", flush=True)


if __name__ == "__main__":
    main()
