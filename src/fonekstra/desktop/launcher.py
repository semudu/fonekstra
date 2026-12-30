"""Single-instance daemon probe, native app-window launcher (--app mode), and clipboard utils."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.request
import webbrowser
from pathlib import Path

logger = logging.getLogger(__name__)


def app_data_dir() -> Path:
    d = Path.home() / ".fonekstra"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pid_file_path() -> Path:
    return app_data_dir() / "daemon.pid"


def log_file_path() -> Path:
    logs_dir = app_data_dir() / "logs"
    logs_dir.mkdir(parents=True, exist_ok=True)
    return logs_dir / "fonekstra.log"


def write_pid(pid: int | None = None) -> None:
    try:
        pid_file_path().write_text(str(pid or os.getpid()), encoding="utf-8")
    except OSError:
        pass


def clear_pid() -> None:
    try:
        p = pid_file_path()
        if p.exists():
            p.unlink()
    except OSError:
        pass


def is_daemon_healthy(host: str = "127.0.0.1", port: int = 8780, timeout: float = 0.6) -> bool:
    """Return True if a local Fonekstra HTTP/MCP daemon is already answering on *host:port*."""
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    url = f"http://{probe_host}:{port}/health"
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


def wait_for_daemon(
    host: str = "127.0.0.1", port: int = 8780, timeout_s: float = 15.0
) -> bool:
    """Poll ``/health`` until the local daemon is ready or *timeout_s* expires."""
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if is_daemon_healthy(host, port, timeout=0.5):
            return True
        time.sleep(0.2)
    return False


def _find_chromium_binary() -> str | None:
    """Locate an installed Chromium-family browser supporting ``--app=<url>`` frameless mode."""
    if sys.platform == "win32":
        program_files = [
            os.environ.get("PROGRAMFILES", r"C:\Program Files"),
            os.environ.get("PROGRAMFILES(X86)", r"C:\Program Files (x86)"),
            os.environ.get("LOCALAPPDATA", ""),
        ]
        rel_candidates = [
            r"Microsoft\Edge\Application\msedge.exe",
            r"Google\Chrome\Application\chrome.exe",
            r"BraveSoftware\Brave-Browser\Application\brave.exe",
            r"Vivaldi\Application\vivaldi.exe",
            r"Chromium\Application\chrome.exe",
        ]
        for base in program_files:
            if not base:
                continue
            for rel in rel_candidates:
                cand = Path(base) / rel
                if cand.is_file():
                    return str(cand)
        for name in ("msedge", "chrome", "brave", "chromium"):
            found = shutil.which(name)
            if found:
                return found
        return None

    if sys.platform == "darwin":
        mac_candidates = [
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
            "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
            "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
            "/Applications/Vivaldi.app/Contents/MacOS/Vivaldi",
            "/Applications/Chromium.app/Contents/MacOS/Chromium",
        ]
        for cand in mac_candidates:
            if Path(cand).is_file():
                return cand
        return None

    # Linux / BSD
    for name in (
        "google-chrome",
        "google-chrome-stable",
        "microsoft-edge",
        "microsoft-edge-stable",
        "brave-browser",
        "chromium",
        "chromium-browser",
        "vivaldi",
    ):
        found = shutil.which(name)
        if found:
            return found
    return None


def open_ui(url: str = "http://127.0.0.1:8780", *, app_mode: bool = True) -> bool:
    """Open the Fonekstra UI in a sleek frameless ``--app`` window, falling back to default browser."""
    if app_mode:
        browser = _find_chromium_binary()
        if browser:
            try:
                cmd = [browser, f"--app={url}"]
                kwargs: dict[str, object] = {
                    "stdin": subprocess.DEVNULL,
                    "stdout": subprocess.DEVNULL,
                    "stderr": subprocess.DEVNULL,
                }
                if sys.platform == "win32":
                    kwargs["creationflags"] = (
                        subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
                    )
                else:
                    kwargs["start_new_session"] = True
                subprocess.Popen(cmd, **kwargs)  # type: ignore[arg-type]
                return True
            except Exception as exc:
                logger.debug("App-mode browser launch failed, falling back: %s", exc)
    try:
        webbrowser.open(url)
        return True
    except Exception as exc:
        logger.warning("Default browser open failed for %s: %s", url, exc)
        return False


def copy_to_clipboard(text: str) -> bool:
    """Copy *text* to the OS clipboard without extra dependencies."""
    try:
        if sys.platform == "win32":
            subprocess.run(
                ["clip"],
                input=text.encode("utf-16le"),
                check=True,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )
            return True
        if sys.platform == "darwin":
            subprocess.run(["pbcopy"], input=text.encode("utf-8"), check=True)
            return True
        for cmd in (["wl-copy"], ["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]):
            if shutil.which(cmd[0]):
                subprocess.run(cmd, input=text.encode("utf-8"), check=True)
                return True
    except Exception as exc:
        logger.debug("Clipboard copy failed: %s", exc)
    return False
