"""Cross-platform OS login autostart & desktop shortcut manager (Windows, macOS, Linux)."""

from __future__ import annotations

import logging
import os
import plistlib
import shlex
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from fonekstra.desktop.icon import ensure_icon_files
from fonekstra.desktop.launcher import app_data_dir, log_file_path

logger = logging.getLogger(__name__)

_WIN_RUN_SUBKEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
_WIN_VALUE_NAME = "Fonekstra"
_MAC_LABEL = "com.fonekstra.app"


def is_frozen_bundle() -> bool:
    """Return True when running inside a PyInstaller standalone desktop package."""
    return bool(getattr(sys, "frozen", False))


def resolve_gui_command(*, background: bool = False) -> list[str]:
    """Return the exact console-free command to launch Fonekstra on the current OS."""
    extra = ["--background"] if background else []

    if is_frozen_bundle():
        return [str(Path(sys.executable).resolve()), *extra]

    # Prefer installed GUI entry point (fonekstra-app.exe uses Windows GUI subsystem = zero console!)
    scripts_dir = Path(sys.executable).resolve().parent
    if sys.platform == "win32":
        gui_exe = scripts_dir / "fonekstra-app.exe"
        if gui_exe.is_file():
            return [str(gui_exe), *extra]
        pythonw = scripts_dir / "pythonw.exe"
        if not pythonw.is_file():
            pythonw = Path(sys.base_prefix) / "pythonw.exe"
        exe = str(pythonw) if pythonw.is_file() else sys.executable
        return [exe, "-m", "fonekstra.desktop", *extra]

    gui_bin = scripts_dir / "fonekstra-app"
    if gui_bin.is_file():
        return [str(gui_bin), *extra]
    which_gui = shutil.which("fonekstra-app")
    if which_gui:
        return [which_gui, *extra]
    return [sys.executable, "-m", "fonekstra.desktop", *extra]


# ---------------------------------------------------------------------------
# Autostart: Windows (HKCU\...\Run), macOS (LaunchAgent), Linux (XDG Autostart)
# ---------------------------------------------------------------------------


def _mac_plist_path() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / f"{_MAC_LABEL}.plist"


def _linux_autostart_path() -> Path:
    xdg = Path(os.environ.get("XDG_CONFIG_HOME") or (Path.home() / ".config"))
    return xdg / "autostart" / "fonekstra.desktop"


def _linux_app_desktop_path() -> Path:
    xdg_data = Path(os.environ.get("XDG_DATA_HOME") or (Path.home() / ".local" / "share"))
    return xdg_data / "applications" / "fonekstra.desktop"


def is_autostart_enabled() -> bool:
    """Return True if Fonekstra is registered to start automatically at OS user login."""
    if sys.platform == "win32":
        try:
            import winreg

            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _WIN_RUN_SUBKEY, 0, winreg.KEY_READ) as k:
                val, _ = winreg.QueryValueEx(k, _WIN_VALUE_NAME)
                return bool(str(val).strip())
        except FileNotFoundError:
            return False
        except Exception as exc:
            logger.debug("Windows autostart read failed: %s", exc)
            return False

    if sys.platform == "darwin":
        return _mac_plist_path().is_file()

    return _linux_autostart_path().is_file()


def enable_autostart() -> dict[str, Any]:
    """Register Fonekstra to launch silently in the background on OS user login (no admin needed)."""
    cmd = resolve_gui_command(background=True)
    icons = ensure_icon_files(app_data_dir() / "icons")

    if sys.platform == "win32":
        import winreg

        cmd_str = subprocess.list2cmdline(cmd)
        with winreg.CreateKeyEx(
            winreg.HKEY_CURRENT_USER, _WIN_RUN_SUBKEY, 0, winreg.KEY_SET_VALUE
        ) as k:
            winreg.SetValueEx(k, _WIN_VALUE_NAME, 0, winreg.REG_SZ, cmd_str)
        return {
            "enabled": True,
            "platform": "windows",
            "mechanism": "HKCU\\Run",
            "command": cmd_str,
        }

    if sys.platform == "darwin":
        plist_path = _mac_plist_path()
        plist_path.parent.mkdir(parents=True, exist_ok=True)
        log_path = str(log_file_path())
        payload = {
            "Label": _MAC_LABEL,
            "ProgramArguments": cmd,
            "RunAtLoad": True,
            "KeepAlive": {"SuccessfulExit": False},
            "ProcessType": "Background",
            "StandardOutPath": log_path,
            "StandardErrorPath": log_path,
        }
        with plist_path.open("wb") as f:
            plistlib.dump(payload, f)
        try:
            subprocess.run(["launchctl", "load", "-w", str(plist_path)], check=False)
        except Exception:
            pass
        return {
            "enabled": True,
            "platform": "macos",
            "mechanism": "LaunchAgent",
            "path": str(plist_path),
        }

    # Linux XDG autostart
    desktop_path = _linux_autostart_path()
    desktop_path.parent.mkdir(parents=True, exist_ok=True)
    exec_line = " ".join(shlex.quote(p) for p in cmd)
    desktop_path.write_text(
        "\n".join(
            [
                "[Desktop Entry]",
                "Type=Application",
                "Version=1.0",
                "Name=Fonekstra",
                "Comment=Yerel Yatırım Fonu Portföy Takipçisi ve MCP Sunucusu",
                f"Exec={exec_line}",
                f"Icon={icons['png']}",
                "Terminal=false",
                "StartupNotify=false",
                "X-GNOME-Autostart-enabled=true",
                "Categories=Finance;Office;",
                "",
            ]
        ),
        encoding="utf-8",
    )
    return {
        "enabled": True,
        "platform": "linux",
        "mechanism": "XDG Autostart",
        "path": str(desktop_path),
    }


def disable_autostart() -> dict[str, Any]:
    """Remove Fonekstra login autostart registration on the current OS."""
    if sys.platform == "win32":
        import winreg

        try:
            with winreg.OpenKey(
                winreg.HKEY_CURRENT_USER, _WIN_RUN_SUBKEY, 0, winreg.KEY_SET_VALUE
            ) as k:
                winreg.DeleteValue(k, _WIN_VALUE_NAME)
        except FileNotFoundError:
            pass
        return {"enabled": False, "platform": "windows", "mechanism": "HKCU\\Run"}

    if sys.platform == "darwin":
        plist_path = _mac_plist_path()
        if plist_path.is_file():
            try:
                subprocess.run(["launchctl", "unload", "-w", str(plist_path)], check=False)
            except Exception:
                pass
            plist_path.unlink(missing_ok=True)
        return {"enabled": False, "platform": "macos", "mechanism": "LaunchAgent"}

    desktop_path = _linux_autostart_path()
    desktop_path.unlink(missing_ok=True)
    return {"enabled": False, "platform": "linux", "mechanism": "XDG Autostart"}


def autostart_status() -> dict[str, Any]:
    plat = (
        "windows"
        if sys.platform == "win32"
        else ("macos" if sys.platform == "darwin" else "linux")
    )
    return {
        "enabled": is_autostart_enabled(),
        "platform": plat,
        "command": resolve_gui_command(background=True),
        "frozen_bundle": is_frozen_bundle(),
    }


# ---------------------------------------------------------------------------
# Desktop / App-Menu Shortcuts (zero-terminal launching for end users)
# ---------------------------------------------------------------------------


def create_shortcuts(*, desktop: bool = True, app_menu: bool = True) -> dict[str, Any]:
    """Create native desktop and Start Menu / Applications shortcuts for Fonekstra."""
    icons = ensure_icon_files(app_data_dir() / "icons")
    cmd = resolve_gui_command(background=False)
    created: list[str] = []

    if sys.platform == "win32":
        target_exe = cmd[0]
        args = subprocess.list2cmdline(cmd[1:]) if len(cmd) > 1 else ""
        ico = str(icons["ico"])

        def _make_lnk(lnk_path: Path) -> None:
            lnk_path.parent.mkdir(parents=True, exist_ok=True)
            # PowerShell WScript.Shell COM shortcut creation (built into every Windows 10/11)
            ps = (
                "$ws = New-Object -ComObject WScript.Shell; "
                f"$s = $ws.CreateShortcut('{str(lnk_path).replace(chr(39), chr(39)*2)}'); "
                f"$s.TargetPath = '{target_exe.replace(chr(39), chr(39)*2)}'; "
                f"$s.Arguments = '{args.replace(chr(39), chr(39)*2)}'; "
                f"$s.IconLocation = '{ico.replace(chr(39), chr(39)*2)},0'; "
                "$s.Description = 'Fonekstra — Yerel Fon Portföy Takipçisi'; "
                "$s.WindowStyle = 7; "
                "$s.Save()"
            )
            subprocess.run(
                ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            created.append(str(lnk_path))

        if desktop:
            desk_dir = Path.home() / "Desktop"
            if desk_dir.is_dir():
                _make_lnk(desk_dir / "Fonekstra.lnk")
        if app_menu:
            appdata = os.environ.get("APPDATA")
            if appdata:
                start_menu = (
                    Path(appdata) / "Microsoft" / "Windows" / "Start Menu" / "Programs" / "Fonekstra.lnk"
                )
                _make_lnk(start_menu)
        return {"platform": "windows", "created": created}

    if sys.platform == "darwin":
        if app_menu:
            app_dir = Path.home() / "Applications" / "Fonekstra.app"
            macos_dir = app_dir / "Contents" / "MacOS"
            res_dir = app_dir / "Contents" / "Resources"
            macos_dir.mkdir(parents=True, exist_ok=True)
            res_dir.mkdir(parents=True, exist_ok=True)
            shutil.copy2(icons["png"], res_dir / "fonekstra.png")
            launcher = macos_dir / "Fonekstra"
            exec_line = " ".join(shlex.quote(p) for p in cmd)
            launcher.write_text(f"#!/bin/sh\nexec {exec_line} \"$@\"\n", encoding="utf-8")
            launcher.chmod(0o755)
            info_plist = {
                "CFBundleName": "Fonekstra",
                "CFBundleDisplayName": "Fonekstra",
                "CFBundleIdentifier": _MAC_LABEL,
                "CFBundleExecutable": "Fonekstra",
                "CFBundlePackageType": "APPL",
                "LSUIElement": True,
            }
            with (app_dir / "Contents" / "Info.plist").open("wb") as f:
                plistlib.dump(info_plist, f)
            created.append(str(app_dir))
        return {"platform": "macos", "created": created}

    # Linux .desktop entry
    if app_menu:
        entry = _linux_app_desktop_path()
        entry.parent.mkdir(parents=True, exist_ok=True)
        exec_line = " ".join(shlex.quote(p) for p in cmd)
        entry.write_text(
            "\n".join(
                [
                    "[Desktop Entry]",
                    "Type=Application",
                    "Version=1.0",
                    "Name=Fonekstra",
                    "GenericName=Yatırım Fonu Portföy Takipçisi",
                    "Comment=Yerel Türk yatırım fonu portföy takipçisi ve MCP sunucusu",
                    f"Exec={exec_line}",
                    f"Icon={icons['png']}",
                    "Terminal=false",
                    "Categories=Finance;Office;",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        entry.chmod(0o755)
        created.append(str(entry))
    return {"platform": "linux", "created": created}
