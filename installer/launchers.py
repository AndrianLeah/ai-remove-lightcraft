"""The menu entry, the uninstaller's, and the .airemove file type, on each system."""
import os
import re
import shutil
from pathlib import Path

import system
from i18n import _
from console import VERSION, out, output, run
from folder import KEPT, launcher_exe

APP_NAME = "AI Remove"
WIN_UNINSTALL_KEY = r"HKCU\Software\Microsoft\Windows\CurrentVersion\Uninstall\AIRemoveLightCraft"
# a photo's project (<raw>.airemove): its own file type, which opens the photo in AI Remove when double-clicked
WIN_PROJECT_CLASS = "AIRemove.Project"
MAC_PROJECT_UTI = "com.airemove.project"
LINUX_PROJECT_MIME = "application/x-airemove-project"
LSREGISTER = ("/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/"
              "lsregister")


def applescript_text(text):
    """text as an AppleScript expression in ASCII: osacompile may read a script as MacRoman, where the UTF-8 bytes of an
    accent in the install folder would name another folder."""
    parts = []
    for ascii_, other in re.findall(r"([\x20-\x7e]+)|(.)", str(text), re.S):
        parts.append(f"(character id {ord(other)})" if other else
                     '"' + ascii_.replace("\\", "\\\\").replace('"', '\\"') + '"')
    return " & ".join(parts) or '""'


def write_entry(entry, text, d):
    """Linux: AI Remove's menu entry. Another program's of that name is kept: remove_entry puts it back."""
    entry.parent.mkdir(parents=True, exist_ok=True)
    if entry.exists() and not re.search(r'^Exec=".*[/\\]airemove(\.exe)?" ', entry.read_text(encoding="utf-8"), re.M):
        os.replace(entry, entry.with_name(entry.name + KEPT))
    entry.write_text(text, encoding="utf-8")


def remove_entry(entry, d):
    """The menu entry goes when it is this install's (another one may have written its own over it)."""
    if str(launcher_exe(d)) not in entry.read_text(encoding="utf-8"):
        return
    entry.unlink()
    kept = entry.with_name(entry.name + KEPT)
    if kept.exists():
        os.replace(kept, entry)


def make_shortcuts(d, cfg):
    s = system.system()
    icon = d / "assets" / "icon"
    if s != "windows":  # double-click uninstaller in the install folder (Windows: in Settings > Apps, below)
        u = d / ("Uninstall AI Remove.command" if s == "macos" else "uninstall.sh")
        u.write_text('#!/bin/sh\nD="$(cd "$(dirname "$0")" && pwd)"\n'
                     'AIREMOVE_HOME="$D" sh "$D/installer/bootstrap.sh" --uninstall --dir "$D" "$@"\n', encoding="utf-8")
        u.chmod(0o755)
    if s == "windows":
        programs = Path(os.environ["APPDATA"]) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
        lnk = programs / f"{APP_NAME}.lnk"
        ps = ("$s = (New-Object -ComObject WScript.Shell).CreateShortcut('%s'); $s.TargetPath = '%s'; "
              "$s.WorkingDirectory = '%s'; $s.IconLocation = '%s,0'; "
              "$s.Description = '%s'; $s.Save()"
              % (str(lnk).replace("'", "''"), str(launcher_exe(d)).replace("'", "''"),
                 str(d).replace("'", "''"), str(icon / "airemove.ico").replace("'", "''"),
                 _("AI Remove for LightCraft and Chromaforge: removes objects from photos").replace("'", "''")))
        run(["powershell", "-NoProfile", "-Command", ps], quiet=True, check=False)
        cfg["shortcut"] = str(lnk)
        size_kb = int(sum(f.stat().st_size for f in d.rglob("*") if f.is_file()) / 1024)
        uninst = d / "Uninstall AI Remove.cmd"
        uninst.write_text('@echo off\r\nset "AIREMOVE_HOME=%~dp0"\r\n'
                          'powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0installer\\bootstrap.ps1" '
                          '--uninstall %*\r\n', encoding="utf-8")
        for name, typ, val in (("DisplayName", "REG_SZ", "AI Remove for LightCraft and Chromaforge"),
                               ("DisplayVersion", "REG_SZ", VERSION),
                               ("Publisher", "REG_SZ", "AI Remove (unofficial plug-in for LightCraft and Chromaforge)"),
                               ("DisplayIcon", "REG_SZ", str(icon / "airemove.ico")),
                               ("InstallLocation", "REG_SZ", str(d)),
                               ("UninstallString", "REG_SZ", f'"{uninst}"'),
                               ("NoModify", "REG_DWORD", "1"), ("NoRepair", "REG_DWORD", "1"),
                               ("EstimatedSize", "REG_DWORD", str(size_kb))):
            output(["reg", "add", WIN_UNINSTALL_KEY, "/v", name, "/t", typ, "/d", val, "/f"])
        out.write("  " + _("Start menu: {app} · Settings > Apps: \"AI Remove for LightCraft and Chromaforge\" "
                           "(to uninstall)", app=APP_NAME))
        win_project_type(f'"{launcher_exe(d)}" "%1"', str(icon / "airemove-project.ico"))
        return str(launcher_exe(d))
    if s == "macos":
        app = Path.home() / "Applications" / f"{APP_NAME}.app"
        exe = f"quoted form of ({applescript_text(launcher_exe(d))})"
        script = d / "launcher" / "AI Remove.applescript"
        script.write_text(
            'on run\n'
            f'\tdo shell script {exe} & " > /dev/null 2>&1 &"\n'
            'end run\n\n'
            'on open theFiles\n'
            '\trepeat with f in theFiles\n'
            f'\t\tdo shell script {exe} & " " & quoted form of POSIX path of f & " > /dev/null 2>&1 &"\n'
            '\t\texit repeat\n'
            '\tend repeat\n'
            'end open\n', encoding="utf-8")
        if app.exists():
            shutil.rmtree(app)
        app.parent.mkdir(parents=True, exist_ok=True)
        run(["osacompile", "-o", str(app), str(script)])
        shutil.copyfile(icon / "airemove.icns", app / "Contents" / "Resources" / "applet.icns")
        mac_project_type(app, icon / "airemove-project.icns")
        # a new icon breaks the applet's signature (it seals its resources): sign it again, ad hoc. Made here, not
        # downloaded, it carries no quarantine, so Gatekeeper lets it run; Apple Silicon needs the valid signature
        output(["codesign", "--force", "--deep", "--sign", "-", str(app)])
        output(["xattr", "-dr", "com.apple.quarantine", str(app)])
        output(["touch", str(app)])
        output([LSREGISTER, "-f", str(app)])  # Finder learns the .airemove type now, not at the next login
        cfg["shortcut"] = str(app)
        out.write("  " + _("app: {app} (drag it to the Dock if you like)", app=app))
        return str(app)
    # Linux: a menu entry with the icon in the user's icon theme
    data = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    for sz_dir, kind in ((s, k) for s in (icon / "hicolor").iterdir() for k in ("apps", "mimetypes")):
        if not (sz_dir / kind).is_dir():  # apps: the app's icon; mimetypes: the .airemove files'
            continue
        dst = data / "icons" / "hicolor" / sz_dir.name / kind
        dst.mkdir(parents=True, exist_ok=True)
        for f in (sz_dir / kind).iterdir():
            shutil.copyfile(f, dst / f.name)
    entry = data / "applications" / "airemove.desktop"
    write_entry(entry, "[Desktop Entry]\nType=Application\nName=AI Remove\n"
                     "GenericName=Object removal for LightCraft and Chromaforge\n"
                     "GenericName[it]=Rimozione oggetti per LightCraft e Chromaforge\n"
                     "Comment=Removes objects from photos with AI, in LightCraft, in Chromaforge or on its own\n"
                     "Comment[it]=Rimuove oggetti dalle foto con l'AI, in LightCraft, in Chromaforge o da solo\n"
                     f'Exec="{launcher_exe(d)}" %f\nIcon=airemove\nTerminal=false\n'
                     f"Categories=Graphics;Photography;\nMimeType={LINUX_PROJECT_MIME};\nStartupWMClass=Airemove\n", d)
    output(["update-desktop-database", str(entry.parent)])
    linux_project_type(data)
    cfg["shortcut"] = str(entry)
    editor = str(launcher_exe(d))
    if any(h.is_flatpak() for h in system.HOSTS):  # the app in its sandbox starts the editor inside it: hop out
        hop = d / "airemove-flatpak.sh"
        hop.write_text(f'#!/bin/sh\nexec flatpak-spawn --host "{launcher_exe(d)}" "$@"\n', encoding="utf-8")
        hop.chmod(0o755)
        editor = str(hop)
    out.write("  " + _("applications menu: AI Remove ({entry})", entry=entry))
    return editor


def win_project_type(command=None, icon=None):
    """Windows, for this user: a double-clicked .airemove runs `command` ("%1" = the file); without a command the
    file type is removed, with what Explorer noted about it once a project was opened (FileExts: its "open with"
    list). Explorer is told, so the files' icons change at once."""
    classes = "HKCU\\Software\\Classes\\"
    if command is None:
        for key in (classes + ".airemove", classes + WIN_PROJECT_CLASS,
                    "HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Explorer\\FileExts\\.airemove"):
            output(["reg", "delete", key, "/f"])
    else:
        for key, val in ((".airemove", WIN_PROJECT_CLASS), (WIN_PROJECT_CLASS, _("AI Remove project")),
                         (WIN_PROJECT_CLASS + "\\DefaultIcon", icon),
                         (WIN_PROJECT_CLASS + "\\shell\\open\\command", command)):
            output(["reg", "add", classes + key, "/ve", "/d", val, "/f"])
        out.write("  " + _(".airemove projects: a double-click opens the photo in AI Remove"))
    import ctypes
    ctypes.windll.shell32.SHChangeNotify(0x08000000, 0, None, None)  # SHCNE_ASSOCCHANGED


def mac_project_type(app, icns):
    """macOS: the app declares the .airemove type and opens it (its applet's `on open` gets the file); the files
    show `icns`, copied into the app as project.icns. Written into the app before it is signed; LaunchServices is
    told after."""
    import plistlib
    shutil.copyfile(icns, app / "Contents" / "Resources" / "project.icns")
    plist = app / "Contents" / "Info.plist"
    info = plistlib.loads(plist.read_bytes())
    info.setdefault("CFBundleIdentifier", "com.airemove.app")  # LaunchServices files document types under it
    info["UTExportedTypeDeclarations"] = [{
        "UTTypeIdentifier": MAC_PROJECT_UTI, "UTTypeDescription": _("AI Remove project"),
        "UTTypeConformsTo": ["public.data"], "UTTypeIconFile": "project",
        "UTTypeTagSpecification": {"public.filename-extension": ["airemove"]}}]
    info.setdefault("CFBundleDocumentTypes", []).append({
        "CFBundleTypeName": _("AI Remove project"), "CFBundleTypeRole": "Editor", "LSHandlerRank": "Owner",
        "LSItemContentTypes": [MAC_PROJECT_UTI], "CFBundleTypeIconFile": "project"})
    plist.write_bytes(plistlib.dumps(info))
    out.write("  " + _(".airemove projects: a double-click opens the photo in AI Remove"))


def linux_project_type(data, remove=False):
    """Linux: *.airemove is its own file type (a zip, as it is), opened by AI Remove's menu entry (its MimeType=)."""
    mime = data / "mime"
    xml = mime / "packages" / "airemove.xml"
    apps = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "mimeapps.list"
    if remove:
        xml.unlink(missing_ok=True)
        try:  # the default xdg-mime set below
            lines = apps.read_text(encoding="utf-8").splitlines(keepends=True)
            kept = [x for x in lines if not x.startswith(LINUX_PROJECT_MIME + "=")]
            if kept != lines:
                apps.write_text("".join(kept), encoding="utf-8")
        except OSError:
            pass
    else:
        xml.parent.mkdir(parents=True, exist_ok=True)
        xml.write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                       '<mime-info xmlns="http://www.freedesktop.org/standards/shared-mime-info">\n'
                       f'  <mime-type type="{LINUX_PROJECT_MIME}">\n'
                       '    <comment>AI Remove project</comment>\n'
                       '    <comment xml:lang="it">Progetto di AI Remove</comment>\n'
                       '    <sub-class-of type="application/zip"/>\n'
                       '    <icon name="airemove-project"/>\n'
                       '    <glob pattern="*.airemove"/>\n'
                       '  </mime-type>\n'
                       '</mime-info>\n', encoding="utf-8")
    output(["update-mime-database", str(mime)])
    if not remove:  # before the archive managers, which open any zip
        output(["xdg-mime", "default", "airemove.desktop", LINUX_PROJECT_MIME])
        out.write("  " + _(".airemove projects: a double-click opens the photo in AI Remove"))
