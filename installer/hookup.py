"""LightCraft and Chromaforge: their control channel, AI Remove as their external editor, the shortcut, its entries in
Chromaforge's Edit In menu. The Settings window uses it too."""
import json
import os
import re
import shutil
import socket
from pathlib import Path

import system
from i18n import _, _n
from console import Stop, out, output, para
from folder import KEPT, launcher_exe

SHORTCUT = "Cmd+Shift+X"  # LightCraft's notation: Cmd = Ctrl on Windows and Linux
APP_KEY = "Cmd+Shift+X" if system.system() == "macos" else "Ctrl+Shift+X"  # the same, as the user presses it
EDIT_COMMAND = "photo.openOriginalInExternal"
MENU_NAME = "AI Remove"  # its submenu in Chromaforge's Photo > Edit In
MENU_SINCE = (26, 48, 1)  # the first Chromaforge whose Edit In entries have items of their own
MAC_AGENT = "com.airemove.lightcraft-control"


def lc_running(host=system.LIGHTCRAFT):
    """Whether the app (LightCraft, Chromaforge) is running, with or without its control channel: under any name its
    program has had (chromaforge.exe, lightcraft-classic.exe) or the one chosen in AI Remove's Settings window."""
    if system.system() == "windows":
        listed = output(["tasklist", "/NH", "/FO", "CSV"]).lower()
        return any(f'"{exe}"' in listed for exe in host.programs())
    return any(output(["pgrep", "-x", p]).strip() for p in host.processes())


def lc_request(port, method, params, timeout=10, host=system.LIGHTCRAFT):
    """One control-channel request to the running app (None if it does not answer); after its token, on the same
    connection, when the app wants one (Chromaforge). A refused token: that reply."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2) as c:
            c.settimeout(timeout)
            token, buf = host.token(port), b""
            for n, (m, p) in enumerate(([("auth", {"token": token})] if token else []) + [(method, params)], 1):
                c.sendall((json.dumps({"id": n, "method": m, "params": p}) + "\n").encode())
                while b"\n" not in buf:
                    chunk = c.recv(65536)
                    if not chunk:
                        return None
                    buf += chunk
                line, buf = buf.split(b"\n", 1)
                reply = json.loads(line.decode("utf-8", "replace").lstrip("﻿"))
                if m == "auth" and not reply.get("ok"):
                    return reply
            return reply
    except (OSError, ValueError):
        return None


def mac_agent(host):
    """The LaunchAgent that sets the app's control port at login (LightCraft's kept its name from before)."""
    return MAC_AGENT if host is system.LIGHTCRAFT else f"com.airemove.{host.key}-control"


def set_control_port(port, cfg, host=system.LIGHTCRAFT):
    """The app's <PREFIX>_CONTROL_PORT for the app started from now on (it reads it at start): LightCraft's
    LIGHTCRAFT_CONTROL_PORT; Chromaforge's under each prefix of its own (CHROMAFORGE_CONTROL_PORT, and
    LIGHTCRAFT_CLASSIC_CONTROL_PORT for a build from before its rename). Without its own, Chromaforge 26.45 would take
    LIGHTCRAFT_CONTROL_PORT, LightCraft's port (system.Host.clash)."""
    s, done, names = system.system(), [], host.own_vars("CONTROL_PORT")
    pairs = [f"{v}={port}" for v in names]
    if s == "windows":
        for v in names:
            output(["setx", v, str(port)])
        done.append(_n("user variable {variable}", "user variables {variable}", len(names), variable=", ".join(names)))
    elif s == "macos":
        agent = Path.home() / "Library" / "LaunchAgents" / f"{mac_agent(host)}.plist"
        agent.parent.mkdir(parents=True, exist_ok=True)
        setenv = "; ".join(f"/bin/launchctl setenv {v} {port}" for v in names)
        agent.write_text(
            '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" '
            '"http://www.apple.com/DTDs/PropertyList-1.0.dtd">\n<plist version="1.0"><dict>\n'
            f'  <key>Label</key><string>{mac_agent(host)}</string>\n'
            '  <key>ProgramArguments</key><array><string>/bin/sh</string><string>-c</string>'
            f'<string>{setenv}</string></array>\n'
            '  <key>RunAtLoad</key><true/>\n</dict></plist>\n', encoding="utf-8")
        for v in names:
            output(["launchctl", "setenv", v, str(port)])
        output(["launchctl", "unload", str(agent)])  # an agent from before: loaded again with what it says now
        output(["launchctl", "load", "-w", str(agent)])
        done.append(f"LaunchAgent {agent.name}")
    else:
        envd = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "environment.d"
        envd.mkdir(parents=True, exist_ok=True)
        (envd / f"60-{host.key}-control.conf").write_text("".join(f"{x}\n" for x in pairs), encoding="utf-8")
        done.append(_("~/.config/environment.d (from the next login)"))
        output(["systemctl", "--user", "set-environment"] + pairs)
        if host.is_flatpak():
            output(["flatpak", "override", "--user"] + [f"--env={x}" for x in pairs] +
                   ["--share=network", f"--filesystem={cfg['dir']}", "--talk-name=org.freedesktop.Flatpak",
                    host.app_id])
            done.append(_("Flatpak permissions (local network, AI Remove's folder, starting programs)"))
            cfg[host.cfg_key("flatpak_override")] = True
        else:  # the menu entry starts the app with the channel on, without waiting for a new login
            data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share") / "applications"
            src = next((Path(p) / "applications" / f"{host.app_id}.desktop" for p in
                        (os.environ.get("XDG_DATA_DIRS") or "/usr/local/share:/usr/share").split(":")
                        if (Path(p) / "applications" / f"{host.app_id}.desktop").exists()), None)
            if src:
                text = src.read_text(encoding="utf-8")
                text = re.sub(rf"^Exec=(?!env {names[0]}=)", f"Exec=env {' '.join(pairs)} ", text, flags=re.M)
                data.mkdir(parents=True, exist_ok=True)
                (data / src.name).write_text(text, encoding="utf-8")
                cfg[host.cfg_key("desktop_override")] = str(data / src.name)
                done.append(_("{app}'s menu entry", app=host.name))
    cfg[host.cfg_key("port")], cfg[host.cfg_key("control_env")] = port, True
    return done


def unset_control_port(d, cfg, host=system.LIGHTCRAFT):
    """Undo set_control_port (every variable of the app's own, also one set by an AI Remove from before)."""
    s, names = system.system(), host.own_vars("CONTROL_PORT")
    if s == "windows":
        for v in names:
            output(["reg", "delete", "HKCU\\Environment", "/v", v, "/f"])
    elif s == "macos":
        agent = Path.home() / "Library" / "LaunchAgents" / f"{mac_agent(host)}.plist"
        output(["launchctl", "unload", str(agent)])
        for v in names:
            output(["launchctl", "unsetenv", v])
        agent.unlink(missing_ok=True)
    else:
        envd = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "environment.d"
        (envd / f"60-{host.key}-control.conf").unlink(missing_ok=True)
        output(["systemctl", "--user", "unset-environment"] + names)
        if cfg.get(host.cfg_key("desktop_override")):
            Path(cfg[host.cfg_key("desktop_override")]).unlink(missing_ok=True)
        if cfg.get(host.cfg_key("flatpak_override")):
            output(["flatpak", "override", "--user"] + [f"--unset-env={v}" for v in names] +
                   [f"--nofilesystem={d}", "--no-talk-name=org.freedesktop.Flatpak", host.app_id])
    out.write("  " + _("{app}'s control channel: removed", app=host.name))


def ui_json(host=system.LIGHTCRAFT):
    return host.ui_json()


def is_ours(value, d, cfg):
    """Whether the app's external editor is this install's AI Remove — never another program, nor another copy of
    AI Remove (uninstalling a second install must not unhook the first)."""
    if not value:
        return False
    norm = lambda x: os.path.normcase(os.path.abspath(str(x)))  # noqa: E731
    v = norm(value)
    return v in [norm(x) for x in (cfg.get("editor"), cfg.get("shortcut")) if x] or v.startswith(norm(d) + os.sep)


def editor_before(d, cfg, host, settings):
    """Keep in cfg the external editor and the shortcut the user had in the app before ours, to put them back at
    uninstall. settings: the app's; with our own editor there (an update) what is kept stays."""
    if is_ours(settings.get("externalEditor"), d, cfg):
        return
    km = settings.get("keymap")
    cfg[host.cfg_key("editor_before")] = {"editor": settings.get("externalEditor") or "",
                                          "shortcut": (km if isinstance(km, dict) else {}).get(EDIT_COMMAND) or ""}


def write_in_place(p, text):
    """On Windows a new file under AppData made from inside a packaged app (the Claude app) would be invisible to the
    app: the file itself is written, not another put in its place."""
    with open(p, "r+" if p.exists() else "w", encoding="utf-8") as f:
        f.seek(0)
        f.write(text)
        f.truncate()


def put_back(safe, p):
    shutil.copyfile(safe, p)
    safe.unlink()


def safe_copy(p):
    return p.with_name(p.name + ".airemove-safe")


def mend(p):
    """The app's settings file p back from its copy, when a write by write_safely was cut short (a power cut)."""
    safe = safe_copy(p)
    if safe.exists():
        try:
            json.loads(p.read_text(encoding="utf-8-sig"))
            safe.unlink()
        except (OSError, ValueError):
            put_back(safe, p)


def write_safely(p, text):
    """write_in_place, with a copy next to the file meanwhile: a write cut short is put back, at once or the next time
    (mend)."""
    safe, had = safe_copy(p), p.exists()
    p.parent.mkdir(parents=True, exist_ok=True)
    if had:
        shutil.copyfile(p, safe)
    try:
        write_in_place(p, text)
    except BaseException:
        if had:
            put_back(safe, p)
        raise
    safe.unlink(missing_ok=True)


def edit_ui_json(editor, remove=None, host=system.LIGHTCRAFT, shortcut="", seen=lambda settings: None):
    """Set the external editor and its shortcut in the app's ui.json — only while the app is closed (it rewrites the
    file when it quits). seen: given the settings before the change. remove: a test of the current editor (is_ours);
    only when it says yes the editor, and our shortcut, become the given ones ("": none). Returns whether it was
    changed."""
    p = ui_json(host)
    data = {}
    mend(p)
    if p.exists():
        raw = p.read_text(encoding="utf-8-sig")
        data = json.loads(raw) if raw.strip() else {}
        st = data.get("settings", {}) if isinstance(data, dict) else None
        if not isinstance(st, dict) or not isinstance(st.get("keymap", {}), dict):
            raise ValueError(f"{p.name} does not hold an object of settings")
        seen(st)
        backup = p.with_name("ui.json" + KEPT)
        if not backup.exists() and not remove:
            backup.write_text(raw, encoding="utf-8")
    st = data.setdefault("settings", {})
    km = st.setdefault("keymap", {})
    if remove:
        if not remove(st.get("externalEditor")):
            return False
        st["externalEditor"] = editor
        if km.get(EDIT_COMMAND) == SHORTCUT:
            km.pop(EDIT_COMMAND)
            if shortcut:
                km[EDIT_COMMAND] = shortcut
    else:
        st["externalEditor"] = editor
        km[EDIT_COMMAND] = SHORTCUT
    write_safely(p, json.dumps(data, indent=2, ensure_ascii=False))
    return True


def app_version(host):
    """The app's version as its command line says it, (26, 48, 1); () when there is none to ask."""
    cli = host.cli()
    return system.version_tuple(output(cli + ["--version"])) if cli else ()


def menu_entry(d, editor, host):
    """AI Remove in the app's Photo > Edit In menu, one item for each thing it is opened for: the photo's own file (a
    RAW included) handed over as with the shortcut, the program started with the item's arguments."""
    # on a Mac the program itself: AI Remove.app takes files, not arguments
    program = str(launcher_exe(d)) if system.system() == "macos" else editor
    return {"name": MENU_NAME, "app": program, "args": ["--app", host.key], "mode": "sourceFile", "menu": "actions",
            "actions": [{"label": _("Remove…"), "args": ["--tab", "remove"]},
                        {"label": _("Remove reflections…"), "args": ["--tab", "reflect"]}]}


def menu_presets(host):
    """(file, entries) of the app's Edit In menu, the user's own and ours: its editors.json."""
    p = ui_json(host).with_name("editors.json")
    mend(p)
    had = json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else []
    if not isinstance(had, list) or not all(isinstance(x, dict) for x in had):
        raise ValueError(f"{p.name} does not hold a list of entries")
    return p, had


def add_menu(d, cfg, editor, host):
    """AI Remove's entries in Chromaforge's Edit In menu, next to the user's own; also while it is open (it reads the
    file when the menu first needs it). Not for a version from before MENU_SINCE: it refuses the whole file, the
    user's own entries with it, for a word it does not know. What goes wrong here is said, and stops nothing."""
    if host is not system.CHROMAFORGE or app_version(host) < MENU_SINCE:
        return
    ours = menu_entry(d, editor, host)
    try:
        p, had = menu_presets(host)
        at = next((n for n, x in enumerate(had) if x.get("name") == MENU_NAME), len(had))
        if at < len(had) and not is_ours(had[at].get("app"), d, cfg):
            out.write("  " + _("{app}: the {name} entry in its Edit In menu is not this installation's, left as it is",
                               app=host.name, name=MENU_NAME))
            return
        now = had[:at] + [ours] + had[at + 1:]
        if now != had:
            write_safely(p, json.dumps(now, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as e:
        out.write("  ! " + _("{app}: no entries added to its Edit In menu, editors.json could not be changed ({error})",
                             app=host.name, error=e))
        return
    msg = _("Photo > Edit In > {name}: {items}", name=MENU_NAME, items=" · ".join(a["label"] for a in ours["actions"]))
    if lc_running(host):
        port = int(cfg.get(host.cfg_key("port")) or host.default_port)
        r = lc_request(port, "engine.execute", {"command": "editIn.presets", "params": {}}, host=host)
        if MENU_NAME not in [x.get("name") for x in ((r or {}).get("result") or {}).get("user") or []]:
            msg += " " + _("(from its next start)")  # it had read its entries before ours were there
    out.write("  " + msg)


def remove_menu(d, cfg, host):
    """Undo add_menu: in the app when it is open (it would write its own list again), else in its file."""
    if host is not system.CHROMAFORGE:
        return
    mine = lambda x: x.get("name") == MENU_NAME and is_ours(x.get("app"), d, cfg)  # noqa: E731
    try:
        if not any(mine(x) for x in menu_presets(host)[1]):
            return
        port = int(cfg.get(host.cfg_key("port")) or host.default_port)
        lc_request(port, "engine.execute", {"command": "editIn.deletePreset", "params": {"name": MENU_NAME}}, host=host)
        p, had = menu_presets(host)
        if any(mine(x) for x in had):
            write_safely(p, json.dumps([x for x in had if not mine(x)], indent=2, ensure_ascii=False))
        out.write("  " + _("{app}: AI Remove's entries removed from its Edit In menu", app=host.name))
    except (OSError, ValueError) as e:
        out.write("  ! " + _("{app}: its Edit In menu not changed: {error}", app=host.name, error=e))


def default_apps(cfg):
    """The apps to set up when nobody is asked: the ones chosen last time; LightCraft for an install from before
    Chromaforge (an update does not take over Chromaforge's external editor unasked); else the ones installed, else
    LightCraft (it may be installed after AI Remove)."""
    if isinstance(cfg.get("apps"), list):
        return [h for h in system.HOSTS if h.key in cfg["apps"]]
    if cfg.get("lightcraft"):
        return [system.LIGHTCRAFT]
    return system.installed_hosts() or [system.LIGHTCRAFT]


def parse_apps(value):
    """--apps: lightcraft, chromaforge, both (or lightcraft,chromaforge), none."""
    v = value.strip().lower()
    if v in ("both", "all"):
        return list(system.HOSTS)
    if v == "none":
        return []
    hosts = [system.host_named(x) for x in v.split(",") if x.strip()]
    if not hosts or None in hosts:
        raise Stop(_("--apps wants lightcraft, chromaforge, both or none (it was: {value})", value=value))
    return [h for h in system.HOSTS if h in hosts]


def choose_apps(cfg, yes):
    """The question: which apps AI Remove is set up for — LightCraft, Chromaforge or both, each said found or not;
    the default is the ones chosen last time, else the ones found."""
    default = default_apps(cfg)
    if yes:
        return default
    options = {str(n): [h] for n, h in enumerate(system.HOSTS, 1)}
    options.update({str(len(system.HOSTS) + 1): list(system.HOSTS), "0": []})
    out.write("")
    para(_("AI Remove works inside LightCraft and inside Chromaforge (once LightCraft Classic): it becomes the app's "
           "external editor, on {key}, and turns on its control channel. Which one should it be set up for?",
           key=APP_KEY), "  ", "  ")
    for n, h in enumerate(system.HOSTS, 1):
        out.write(f"    {n}) {h.name} — " + (h.app() or _("not found on this computer")))
    out.write(f"    {len(system.HOSTS) + 1}) " + _("both"))
    out.write("    0) " + _("neither (their settings are left alone)"))
    dflt = next((k for k, v in options.items() if v == default), "1")
    while True:
        try:
            a = input("  " + _("Choice [{default}]: ", default=dflt)).strip()
        except EOFError:
            a = ""
        if a in options or not a:
            return options[a or dflt]


def wait_closed(host, yes):
    """Whether the app is closed, now or once the user has closed it (asked up to three times; never with --yes):
    its ui.json can then be written, which it rewrites when it quits."""
    tries = 0
    while lc_running(host):
        if yes or tries >= 3:
            return False
        try:
            input("  " + _("{app} is open: close it (save your work), then press Enter… ", app=host.name))
        except EOFError:  # nobody to close it
            return False
        tries += 1
    return True


def configurable(host):
    """Whether the app can be set up now: LightCraft always (it may be installed after AI Remove, as before
    Chromaforge); Chromaforge once it is installed or has run (one never opened gets only its port: see
    configure_lightcraft)."""
    return host is system.LIGHTCRAFT or bool(host.app()) or host.config_dir().is_dir()


def configure_lightcraft(d, cfg, editor, yes=False, host=system.LIGHTCRAFT):
    """Set up one app (LightCraft or Chromaforge). Returns (state, message): state 'done' | 'pending' (the app must be
    closed first) | 'first_run' (Chromaforge never opened: it must be opened once first)."""
    port = int(cfg.get(host.cfg_key("port")) or host.default_port)
    notes = set_control_port(port, cfg, host)
    out.write("  " + _("control channel: {how}", how=", ".join(notes)))
    cfg["editor"] = editor
    if host is not system.LIGHTCRAFT and not host.config_dir().is_dir():
        # never opened: its settings folder made now (ui.json) would stop Chromaforge copying LightCraft's at its
        # first start (models, preferences). The port is set (a variable, no folder); the rest waits for that start
        cfg[host.key] = "pending"
        return "first_run", _("{app} has never been opened: open it once, close it, then run the configuration again "
                              "(install --configure-lightcraft, or the MCP tool configure_lightcraft) for its external "
                              "editor and shortcut", app=host.name)
    add_menu(d, cfg, editor, host)
    if lc_request(port, "engine.execute", {"command": "library.state", "params": {}}, host=host):
        now = lc_request(port, "ui.set", {}, host=host)  # no change: replies with the app's current settings
        if now and now.get("ok"):
            editor_before(d, cfg, host, (now.get("result") or {}).get("settings") or {})
        r1 = lc_request(port, "ui.set", {"settings": {"externalEditor": editor}}, host=host)
        if r1 and r1.get("ok"):
            # the shortcut only once the editor is this AI Remove: else it would start whatever editor the app had
            r2 = lc_request(port, "engine.execute", {"command": "app.setShortcut",
                                                     "params": {"id": EDIT_COMMAND, "shortcut": SHORTCUT}}, host=host)
            msg = _("{app} is open: external editor set right away", app=host.name)
            if not (r2 and r2.get("ok")):
                msg += " " + _("(shortcut not set: {error})", error=(r2 or {}).get("error"))
            cfg[host.key] = "done"
            return "done", msg
        if r1 is not None:
            # refused: LightCraft lets only the user choose the programs Edit In starts while it runs
            # (storytold/lightcraft#2638; an update that keeps the same editor is no change, and passes). Its
            # ui.json, read when it starts, still takes them while it is closed
            out.write("  " + _("{app} does not let another program change its external editor while it is open",
                               app=host.name))
    if not wait_closed(host, yes):
        cfg[host.key] = "pending"
        return "pending", _("{app} is open: close it, then run the configuration again "
                            "(install --configure-lightcraft, or the MCP tool configure_lightcraft)", app=host.name)
    try:
        edit_ui_json(editor, host=host, seen=lambda settings: editor_before(d, cfg, host, settings))
    except (OSError, ValueError) as e:  # the rest of the install goes on, and airemove.json keeps what was set
        cfg[host.key] = "pending"
        return "pending", _("{app}: its settings file could not be changed ({error}): open {app} once, close it, then "
                            "run the configuration again (install --configure-lightcraft, or the MCP tool "
                            "configure_lightcraft)", app=host.name, error=e)
    cfg[host.key] = "done"
    return "done", _("settings written to {file}", file=ui_json(host))


def configure_apps(d, cfg, editor, apps, yes=False):
    """Step 6 for the apps chosen (choose_apps): [(host, state, message)]; the others are left as they are."""
    cfg["apps"] = [h.key for h in apps]
    results = []
    for host in system.HOSTS:
        if host not in apps:
            out.write(f"  {host.name}: " + _("not chosen, left as it is"))
        elif not configurable(host):
            out.write(f"  {host.name}: " + _("not installed yet, nothing set up: once it is (and has been opened "
                                              "once), run the configuration again (install --configure-lightcraft)"))
        else:
            out.write(f"  {host.name}:")
            state, msg = configure_lightcraft(d, cfg, editor, yes, host)
            out.write("  " + msg)
            results.append((host, state, msg))
    return results


def unhook(d, cfg, host=system.LIGHTCRAFT, yes=False):
    """The app's external editor and shortcut, when they are this install's: what the user had before them is put back
    (editor_before; else none), live, else in its ui.json once the app is closed (LightCraft refuses the editor live:
    see configure_lightcraft). AI Remove's entries in its menu too."""
    remove_menu(d, cfg, host)
    before = cfg.get(host.cfg_key("editor_before")) or {}
    editor, shortcut = before.get("editor") or "", before.get("shortcut") or ""
    gone = (_("{app}: its earlier external editor is back: {editor}", app=host.name, editor=editor) if editor else
            _("{app}: external editor and shortcut removed", app=host.name))
    port = int(cfg.get(host.cfg_key("port")) or host.default_port)
    ours = lambda v: is_ours(v, d, cfg)  # noqa: E731
    live = lc_request(port, "ui.set", {}, host=host)  # no change: replies with the app's current settings
    if live and live.get("ok"):
        st = (live.get("result") or {}).get("settings") or {}
        if not ours(st.get("externalEditor")):
            out.write("  " + _("{app}: its external editor is not this installation, left as it is", app=host.name))
            return
        if (st.get("keymap") or {}).get(EDIT_COMMAND) == SHORTCUT:  # ours in any case: it would start what is gone
            lc_request(port, "engine.execute", {"command": "app.setShortcut",
                                                "params": {"id": EDIT_COMMAND, "shortcut": shortcut}}, host=host)
        r = lc_request(port, "ui.set", {"settings": {"externalEditor": editor}}, host=host)
        if r and r.get("ok"):
            out.write("  " + gone)
            return
        out.write("  " + _("{app} does not let another program change its external editor while it is open",
                           app=host.name))
    if not wait_closed(host, yes):
        out.write("  ! " + _("{app} is open: remove the external editor yourself in Settings > External Editing",
                             app=host.name))
        return
    try:
        done = edit_ui_json(editor, remove=ours, host=host, shortcut=shortcut)
        out.write("  " + (gone if done else
                          _("{app}: its external editor is not this installation, left as it is", app=host.name)))
    except (OSError, ValueError) as e:
        out.write("  ! " + _("ui.json not changed: {error}", error=e))
