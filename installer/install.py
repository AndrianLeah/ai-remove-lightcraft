"""AI Remove for LightCraft and Chromaforge — installer for Windows, macOS and Linux.

Started by the double-click files next to it (or by the MCP server), through uv, on a Python 3.12 that uv keeps in the
install folder. Standard library only. What it does, in order (each step can be re-run: it skips what is done):

  1. looks at the computer: OS, graphics card -> which PyTorch build (NVIDIA CUDA, AMD ROCm, Intel XPU, Apple MPS, CPU)
  2. copies the app into the install folder (default: ~/AIRemove — outside AppData on Windows on purpose)
  3. makes a private Python environment there (venv) with PyTorch and the other libraries
  4. downloads the AI models the user chose (LaMa, SAM 3 — or links LightCraft's copy —, RORem, FLUX, OSOR,
     Qwen-Image) and removes the ones AI Remove no longer uses from its own models folder (RETIRED);
     a model the user already has in a folder of their own is used from there (airemove.json "model_paths")
  5. creates the launcher (AI Remove.exe / app / command) with its icon, a Start menu / Applications / menu entry
  6. sets up the apps chosen — LightCraft, Chromaforge (once LightCraft Classic) or both, asked at the start (--apps):
     the app's control channel (LIGHTCRAFT_CONTROL_PORT 7980; CHROMAFORGE_CONTROL_PORT 7981, and
     LIGHTCRAFT_CLASSIC_CONTROL_PORT for its builds from before the rename), AI Remove as its external editor and the
     shortcut Ctrl+Shift+X (Cmd+Shift+X on a Mac) for Photo > Edit In > Open Original in Other Editor
  7. checks the result (airemove --check)

  install.py [--dir DIR] [--models lama,sam3,rorem,flux,osor,qwen | recommended | none]
             [--yes] [--model-dir MODEL=FOLDER ...] [--hf-token-file FILE] [--torch auto|cuda|rocm|rocm-win|xpu|mps|cpu]
             [--models-from DIR] [--apps lightcraft|chromaforge|both|none] [--port 7980] [--no-lightcraft]
  install.py --configure-lightcraft [--apps …] [--dir DIR]   only step 6 (e.g. after closing the app, or installing
                                                             Chromaforge); asks which apps unless --apps / --yes
  install.py --status [--dir DIR]                    JSON: what is installed
  install.py --uninstall [--keep-models] [--yes]     removes AI Remove and its settings in the apps (not your photos,
                                                     not the .airemove projects next to them)
--yes without --apps: the apps chosen last time (an install from before Chromaforge: LightCraft), else the ones
installed, else LightCraft.
"""
import platform
import argparse
import shutil
import os
import subprocess
import json
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "airemove"))
# standard library only, shared with the app
import model_files as mf  # noqa: E402
import system  # noqa: E402
from i18n import _, num  # noqa: E402
from choosing import MODELS, RETIRED, choose_models, get_models, look, retire_models, say_found  # noqa: E402
from computer import (CUDA_BUILDS, TORCH_FLAVOURS, choose_torch, cuda_build, detect_gpus, drive,  # noqa: E402
                      recommended_models, short_of_space, space)
from console import VERSION, Stop, another_install, ask, out, output, para, run  # noqa: E402
from folder import (CODE, copy_app, launcher_exe, made_here, models_root, need_closed, read_cfg,  # noqa: E402
                    venv_python, write_cfg)
from hookup import (APP_KEY, EDIT_COMMAND, choose_apps, configure_apps, lc_running, parse_apps,  # noqa: E402
                    ui_json, unhook, unset_control_port)
from launchers import (LSREGISTER, WIN_UNINSTALL_KEY, linux_project_type, make_shortcuts, remove_entry,  # noqa: E402
                       win_project_type)
from pyenv import make_venv, torch_there, uv_cache  # noqa: E402


# ------------------------------------------------------------------------------------------------ status / uninstall
def status(d):
    """JSON: what is installed. The lightcraft_* keys are LightCraft's, as before Chromaforge; "apps" has both."""
    cfg = read_cfg(d)
    rep = {"installed": venv_python(d).exists(), "dir": str(d), "config": cfg, "os": system.system(), "apps": {}}
    for h in system.HOSTS:
        a = rep["apps"][h.key] = {"name": h.name, "app": h.app(), "cli": " ".join(h.cli() or []) or None,
                                  "running": lc_running(h),
                                  "reachable": h.reachable(int(cfg.get(h.cfg_key("port")) or h.default_port)),
                                  "settings": str(h.config_dir()), "configured": cfg.get(h.key)}
        if h.clash():  # Chromaforge 26.45 would take LightCraft's port: --configure-lightcraft sets its own
            a["clash"] = h.clash().key
        try:
            st = json.loads(ui_json(h).read_text(encoding="utf-8-sig")).get("settings", {})
            a["editor"], a["shortcut"] = st.get("externalEditor"), (st.get("keymap") or {}).get(EDIT_COMMAND)
        except (OSError, ValueError):
            pass
    lc = rep["apps"]["lightcraft"]
    rep.update(lightcraft_app=lc["app"], lightcraft_running=lc["running"], lightcraft_reachable=lc["reachable"],
               lightcraft_settings=lc["settings"])
    if "editor" in lc:
        rep["lightcraft_editor"], rep["lightcraft_shortcut"] = lc["editor"], lc["shortcut"]
    if rep["installed"]:
        __, txt = run([venv_python(d), str(d / "airemove" / "airemove.py"), "--check"], check=False, quiet=True)
        try:
            rep["check"] = json.loads(txt[txt.index("{"):])
        except ValueError:
            rep["check_output"] = txt[-1000:]
    print(json.dumps(rep, indent=1))  # ASCII (a path's accent as è): read back right whatever the code page


REMOVE_EVERY = 5  # s: Windows, how often what is in use at the end of uninstall is tried again


def uninstall(d, keep_models, yes):
    if system.install_running(d):
        raise another_install(d, system.install_running(d))
    if d.exists() and not any((d / f).exists() for f in ("airemove.json", "install-status.json", "install.log")):
        raise Stop(_("{dir} is not an AI Remove installation: nothing was removed", dir=d))
    cfg = read_cfg(d)
    s = system.system()
    sure = ask((_("Uninstall AI Remove from {dir}, keeping the models?", dir=d) if keep_models else
                _("Uninstall AI Remove from {dir}?", dir=d)) + " " +
               _("The photos, the DNGs made and the .airemove projects next to the RAWs stay."), True, yes, nobody=None)
    if sure is None:
        out.write(_("Nobody answered: nothing was removed (--yes uninstalls without asking)."))
    if not sure:
        return
    need_closed(d, yes)
    for host in system.HOSTS:  # LightCraft as before; Chromaforge where this install set it up
        if host is system.LIGHTCRAFT or cfg.get(host.key):
            unhook(d, cfg, host, yes)
        if cfg.get(host.cfg_key("control_env")):
            unset_control_port(d, cfg, host)
    sc = cfg.get("shortcut")
    if sc and s == "macos" and Path(sc).exists():
        output([LSREGISTER, "-u", sc])  # its .airemove type goes with it
    if sc and s == "linux" and Path(sc).exists():
        remove_entry(Path(sc), d)
    elif sc and Path(sc).exists():
        (shutil.rmtree if Path(sc).is_dir() else os.remove)(sc)
    if s == "windows":
        output(["reg", "delete", WIN_UNINSTALL_KEY, "/f"])
        win_project_type(None)
    elif s == "linux":
        data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
        for pattern in ("*/apps/airemove.*", "*/mimetypes/airemove-project.*"):
            for f in (data / "icons" / "hicolor").glob(pattern):
                f.unlink(missing_ok=True)
        linux_project_type(data, remove=True)
    keep = {"models"} if keep_models else set()
    left, theirs = [], []
    for item in list(d.iterdir()) if d.exists() else []:
        if item.name in keep:
            continue
        if not made_here(d, item):
            if item.name not in CODE and item.name != ".git":  # a clone's code stays without a word
                theirs.append(item.name)
            continue
        if s == "windows" and item.suffix.lower() == ".cmd":
            # cmd may be running it (Settings > Apps, the MCP server): removed now, cmd would stop with "the batch
            # file cannot be found" and exit code 1. Removed with what is in use, below
            left.append(item)
            continue
        try:
            shutil.rmtree(item) if item.is_dir() else item.unlink()
        except OSError:
            left.append(item)  # in use: on Windows this very Python; removed once it has quit
    if left and s == "windows":
        import tempfile
        bat = Path(tempfile.gettempdir()) / f"airemove-uninstall-{os.getpid()}.cmd"
        # cmd reads a batch file in the console's code page, and this one runs detached, with no console to switch
        # to UTF-8: the install folder (an accent in it: Removè) comes in an environment variable, which cmd keeps in
        # Unicode; the file holds only our own names (ASCII: what made_here knows)
        gone = "%AIREMOVE_UNINSTALLED%"
        # tried for an hour: the MCP server that asked for this may run on the install's own Python
        lines = ["@echo off", "for /l %%i in (1,1,720) do (", f"ping 127.0.0.1 -n {REMOVE_EVERY + 1} >nul"]
        lines += [f'rmdir /s /q "{gone}\\{p.name}" 2>nul & del /f /q "{gone}\\{p.name}" 2>nul' for p in left]
        lines += [" ".join(f'if not exist "{gone}\\{p.name}"' for p in left) + " goto done", ")", ":done"]
        if not keep and not theirs:
            lines.append(f'rmdir "{gone}" 2>nul')  # the folder itself, when nothing is left in it
        lines.append('del "%~f0"')
        bat.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
        subprocess.Popen(["cmd", "/c", str(bat)], env=dict(os.environ, AIREMOVE_UNINSTALLED=str(d)),
                         creationflags=0x00000008 | 0x00000200)  # detached
    if not left and not keep and not theirs:
        try:
            d.rmdir()
        except OSError:
            pass
    out.write(_("AI Remove uninstalled.") + (" " + _("The models stay in {dir}.", dir=d / "models")
                                              if keep_models else ""))
    if s == "windows" and any(p.name == "venv" for p in left):
        out.write(_("Some of its files are in use: they go by themselves within an hour, once the programs using them "
                    "(an AI assistant's connection to AI Remove) are closed."))
    if cfg.get("models_dir") and Path(cfg["models_dir"]).exists():
        out.write(_("The models folder chosen in Settings is left as it is: {dir}", dir=cfg["models_dir"]))
    if theirs:
        out.write(_("Left in {dir}, not made by AI Remove: {names}", dir=d, names=", ".join(sorted(theirs))))
    mine = sorted(set((cfg.get("model_paths") or {}).values()))
    if mine:
        out.write(_("Your own model folders are left as they are: {dirs}", dirs=", ".join(mine)))


# ------------------------------------------------------------------------------------------------ main
def parse():
    ap = argparse.ArgumentParser(description="Install AI Remove for LightCraft and Chromaforge")
    ap.add_argument("--dir", help="install folder (default: ~/AIRemove)")
    ap.add_argument("--models", default=None, help=",".join(MODELS) + " | recommended | none")
    ap.add_argument("--hf-token", default=None, help="Hugging Face token (only for SAM 3 / FLUX, models with a licence "
                    "to accept); other programs can read a command line: HF_TOKEN or --hf-token-file keep it out of it")
    ap.add_argument("--hf-token-file", default=None, help="file holding the token (read, then deleted: the MCP server uses it)")
    ap.add_argument("--torch", default="auto", choices=["auto"] + list(TORCH_FLAVOURS))
    ap.add_argument("--models-from", default=None, help="another install's models/ folder to reuse (linked)")
    ap.add_argument("--model-dir", action="append", metavar="MODEL=FOLDER",
                    help="a model you already have on disk (another install, a Hugging Face cache, ComfyUI's models): "
                         "used from there, not downloaded; once per model")
    ap.add_argument("--apps", default=None, help="the apps to set up: lightcraft, chromaforge, both or none (default: "
                                                 "asked; with --yes the ones chosen last time, else the installed)")
    ap.add_argument("--port", type=int, default=None, help="port of LightCraft's control channel (7980)")
    ap.add_argument("--no-lightcraft", action="store_true", help="leave the apps' settings alone (--apps none)")
    ap.add_argument("--yes", "-y", action="store_true", help="no questions (recommended choices)")
    ap.add_argument("--reinstall", action="store_true", help="rebuild the Python environment")
    ap.add_argument("--configure-lightcraft", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--uninstall", action="store_true")
    ap.add_argument("--keep-models", action="store_true")
    return ap.parse_args()


def install_dir(args):
    return Path(args.dir or os.environ.get("AIREMOVE_HOME") or Path.home() / "AIRemove").expanduser().resolve()


def use_settings_of(d):
    """The install's airemove.json for what the code reads through system (the programs chosen in Settings,
    app_paths): run from an unpacked release package, an update would read the package folder's, which has none."""
    system.CONFIG_FILE = d / "airemove.json"


def main():
    args = parse()
    d = install_dir(args)
    use_settings_of(d)
    if args.status:
        return status(d)
    if args.uninstall:
        return uninstall(d, args.keep_models, args.yes)
    out.attach(d)
    cfg = read_cfg(d)
    cfg.update({"version": VERSION, "dir": str(d)})
    if args.port:
        cfg["port"] = args.port
    apps = [] if args.no_lightcraft else parse_apps(args.apps) if args.apps else None  # None: asked
    if args.configure_lightcraft:
        out.title(6, " · ".join(h.name for h in system.HOSTS))
        results = configure_apps(d, cfg, cfg.get("editor") or str(launcher_exe(d)),
                                 choose_apps(cfg, args.yes) if apps is None else apps, args.yes)
        write_cfg(d, cfg)
        pending = any(state != "done" for __, state, __ in results)
        msg = " · ".join(f"{h.name}: {m}" for h, __, m in results) or _("no app set up")
        out.status("pending" if pending else "done", msg)
        return 2 if pending else 0

    out.write(_("AI Remove for LightCraft and Chromaforge {version} — installation ({os})", version=VERSION,
                os=f"{platform.system()} {platform.machine()}"))
    out.title(1, _("The computer"))
    gpus = detect_gpus()
    for g in gpus:
        out.write("  " + _("graphics: {name}", name=g[1]) + (f" ({num(g[2])} GB)" if g[2] else ""))
    flavour, gpu = choose_torch(gpus) if args.torch == "auto" else (args.torch, gpus[0] if gpus else None)
    build = cuda_build(gpu) if flavour == "cuda" else None
    out.write(f"  PyTorch: {_(TORCH_FLAVOURS[flavour][0])}" + (f", CUDA {CUDA_BUILDS[build]}" if build else ""))
    if build == "cu126":
        out.write("  " + _("an NVIDIA card older than the RTX 20 series: PyTorch's build for CUDA 12.6, the one that "
                           "still supports it"))
    if flavour == "cpu":
        out.write("  ! " + _("no usable GPU: LaMa and the selection will work; SDXL would be very slow"))
    for h in system.HOSTS:
        out.write(f"  {h.name}: " + (h.app() or _("not found")))
    if not system.installed_hosts():
        out.write("  " + _("AI Remove works inside LightCraft (getartcraft.com) or Chromaforge "
                           "(github.com/emmertex/chromaforge): install one of them"))
    if apps is None:
        apps = choose_apps(cfg, args.yes)
    sam_host = system.sam3_host(mf.SAM3_WEIGHTS)  # an app that has SAM 3 already: linked, not downloaded

    # models: what this install has already — in its models/ or, from an earlier run, in the user's own folders (a
    # re-run keeps it and does not ask about it again) —, the folders given with --model-dir, then the questions
    models_dir = models_root(d, cfg)
    kept = {p: f for p, f in (cfg.get("model_paths") or {}).items() if p in mf.PARTS and mf.part_ok(p, f)}
    installed = [m for m in MODELS if mf.has(m, models_dir, kept, optional=True)]
    other = Path(args.models_from).expanduser() if args.models_from else None
    asked = args.models is None and not args.yes
    given = {}  # model: {part: folder} — what the user already has in a folder of their own
    for spec in args.model_dir or []:
        m, __, folder = spec.partition("=")
        if m.strip().lower() not in MODELS or not folder.strip():
            raise Stop(_("--model-dir wants MODEL=FOLDER, MODEL one of {models} (it was: {value})",
                         models=", ".join(MODELS), value=spec))
        found, why = look(m.strip().lower(), folder)
        if not found:
            raise Stop(why)
        given[m.strip().lower()] = found
        if not asked:  # the questions show it with the model
            say_found(m.strip().lower(), found)
    if args.models in (None, "recommended"):
        wanted = choose_models(flavour, gpu, installed, given, sam_host) if asked else recommended_models(flavour, gpu)
    elif args.models == "none":
        wanted = []
    else:
        wanted = [m.strip() for m in args.models.split(",") if m.strip() in MODELS]
    wanted += list(given)  # a folder given for a model: that model is wanted
    if args.models != "none":  # LaMa always; what is installed stays (listed below as already there)
        wanted += installed + ["lama"]
    wanted = [m for m in MODELS if m in wanted]

    def mine():
        """{part: folder} used from the user's own folders: from an earlier run, and given now for a wanted model."""
        return dict(kept, **{p: f for m in wanted for p, f in given.get(m, {}).items()})

    def source(part):
        """Where a part comes from: 'there' (models/), 'yours' (a folder of the user's), 'app' (SAM 3, from
        LightCraft or Chromaforge), 'other' (--models-from, linked) or 'get' (downloaded)."""
        paths = mine()
        if mf.part_ok(part, mf.part_dir(part, models_dir, paths)):
            return "yours" if part in paths else "there"
        if part == "sam3" and sam_host:
            return "app"
        return "other" if other and mf.part_ok(part, other / part) else "get"

    def drop(model, why):
        out.write("  " + why)
        wanted.remove(model)

    if "osor" in wanted and "flux" not in wanted:
        drop("osor", _("OSOR runs on FLUX: add flux to the models (it is skipped now)"))
    token = args.hf_token or os.environ.get("HF_TOKEN")
    if args.hf_token_file:
        try:
            token = Path(args.hf_token_file).read_text(encoding="utf-8").strip() or token
            Path(args.hf_token_file).unlink()
        except OSError:
            pass
    gated = [p for m in wanted for p in MODELS[m].parts if mf.PARTS[p].gated and source(p) == "get"]
    if gated and not token and not args.yes:
        repos = ", ".join(mf.PARTS[p].repo for p in gated)
        out.write("\n  " + _("{models}: a licence to accept on Hugging Face:", models=repos)
                  + "\n  " + _("1) make an account on huggingface.co  2) open {pages} and accept the licence  "
                               "3) make a token (Read) at https://huggingface.co/settings/tokens",
                               pages=", ".join(f"https://huggingface.co/{mf.PARTS[p].repo}" for p in gated)))
        try:
            token = getpass.getpass("  " + _("Paste the token (hidden; Enter to skip these models): ")).strip()
        except (EOFError, KeyboardInterrupt):
            token = ""
    if gated and not token:
        for m in [m for m in wanted if set(MODELS[m].parts) & set(gated)]:
            drop(m, _("skipping {model}: it needs the Hugging Face token", model=m)
                 + (" " + _("(selection will be with the brush)") if m == "sam3" else ""))
        if "osor" in wanted and "flux" not in wanted + installed:
            drop("osor", _("OSOR runs on FLUX: add flux to the models (it is skipped now)"))
    paths = mine()
    need = list(dict.fromkeys(p for m in wanted for p in MODELS[m].parts if source(p) == "get"))
    torch_gb = TORCH_FLAVOURS[flavour][1] if args.reinstall or not torch_there(d, flavour, build) else 0
    cache = uv_cache(d) if torch_gb else d
    drives = space([(d, torch_gb), (models_dir, sum(mf.PARTS[p].gb for p in need)),
                    (cache, torch_gb if drive(cache) != drive(d) else 0)])
    out.write("")
    for folder, free, gb in drives:
        out.write("  " + _("folder: {dir}  ·  free space {free} GB  ·  needed ~{need} GB", dir=folder,
                           free=f"{free:.0f}", need=f"{gb:.0f}"))
    for m in [m for m in wanted if MODELS[m].offered]:
        mod = MODELS[m]
        src = {p: source(p) for p in mod.parts}
        get = sum(mf.PARTS[p].gb for p, s in src.items() if s == "get")
        state = (_("used from your folder, {gb} GB to download", gb=num(get)) if "yours" in src.values() and get else
                 _("used from your folder (0 GB)") if "yours" in src.values() else
                 _("already in {app}: linked (0 GB)", app=sam_host.name) if "app" in src.values() else
                 _("linked from {dir} (0 GB)", dir=other) if "other" in src.values() and not get else
                 _("already there (0 GB)") if not get else f"{num(get)} GB")
        # the questions said what each model is for; without them, the summary says it
        para(f"· {mod.name}" + ("" if asked else f" — {_(mod.what)}") + f" — {state} — "
             + _("licence {licence}", licence=mod.licence), "   ", "       ")
        for p in [p for p, s in src.items() if s == "yours"]:
            out.write(f"       {p}: {paths[p]}")
    short = short_of_space(drives)
    if short:
        raise Stop(_("not enough space on the drive of {dir}: free at least {gb} GB or pick another folder (--dir)",
                     dir=short[0], gb=f"{short[1]:.0f}"))
    if not ask(_("Go ahead?"), True, args.yes):
        raise Stop(_("cancelled"))
    need_closed(d, args.yes)

    out.title(2, _("The app's files"))
    d.mkdir(parents=True, exist_ok=True)
    copy_app(d)
    (d / "work").mkdir(exist_ok=True)

    out.title(3, _("Python environment and PyTorch (the longest step)"))
    device = make_venv(d, flavour, args.reinstall, build)
    cfg.update({"torch": flavour, "device": device, "gpu": gpu[1] if gpu else None})
    write_cfg(d, cfg)

    out.title(4, _("AI models"))
    # the parts in the user's own folders: recorded first, so the app finds them even if a download fails later
    cfg["model_paths"] = {p: str(f) for p, f in paths.items()}
    write_cfg(d, cfg)
    done, failed = get_models(d, wanted, token, args.models_from, paths, models_dir) if wanted else ([], [])
    cfg["models"] = sorted(set(cfg.get("models", [])) | set(done))
    cfg["model_paths"] = {p: f for p, f in cfg["model_paths"].items() if mf.part_ok(p, f)}
    for m, why in failed:
        out.write("  ! " + _("{model} not installed: {why}", model=m, why=why))
    retire_models(models_dir, own=models_dir == d / "models")
    cfg["models"] = [m for m in cfg["models"] if m not in RETIRED]
    write_cfg(d, cfg)

    out.title(5, _("Program, icon and menu"))
    editor = make_shortcuts(d, cfg)
    write_cfg(d, cfg)

    out.title(6, " · ".join(h.name for h in system.HOSTS))
    if args.no_lightcraft:
        out.write("  " + _("skipped (--no-lightcraft)"))
    results = configure_apps(d, cfg, editor, apps, args.yes)
    write_cfg(d, cfg)
    names = " / ".join(h.name for h, __, __ in results)
    pending = " / ".join(h.name for h, state, __ in results if state == "pending")
    first_run = " / ".join(h.name for h, state, __ in results if state == "first_run")

    out.title(7, _("Check"))
    __, txt = run([venv_python(d), str(d / "airemove" / "airemove.py"), "--check"], check=False, quiet=True)
    try:
        rep = json.loads(txt[txt.index("{"):])
        conn = [f"{h.name} " + (_("connected") if (rep.get("apps") or {}).get(h.key, {}).get("connected") else
                                _("not reachable now")) for h, __, __ in results]
        out.write("  " + _("device: {gpu} · usable models: {models}", gpu=rep.get("gpu"),
                             models=", ".join(rep.get("usable_models", []))) + "".join(f" · {c}" for c in conn))
    except ValueError:
        out.write(txt[-800:])
    final = (_("Done. Restart {apps}, then select a photo and press {key} (Photo > Edit In > Open Original in Other "
               "Editor). Or open \"AI Remove\" from the menu.", apps=names, key=APP_KEY) if results else
             _("Done. Open \"AI Remove\" from the menu: it works on a photo on its own (no app was set up)."))
    if pending:
        final += " " + _("FIRST: close {apps} and finish the configuration (see above).", apps=pending)
    if first_run:
        final += " " + _("FIRST: open {apps} once, close it and finish the configuration (see above).", apps=first_run)
    if failed:
        final += " " + _("Some models were not installed (see above).")
    out.write("\n" + final)
    out.status("done" if not (pending or first_run) else "pending_lightcraft", final, models=cfg.get("models"),
               failed=[f"{m}: {w}" for m, w in failed])
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Stop as e:
        out.write("\n" + _("INSTALLATION STOPPED: {error}", error=e))
        out.status("failed", str(e))
        sys.exit(1)
    except KeyboardInterrupt:
        out.status("failed", _("interrupted"))
        sys.exit(130)
    except Exception as e:
        import traceback
        out.write(traceback.format_exc())
        out.status("failed", f"{type(e).__name__}: {e}")
        sys.exit(1)
