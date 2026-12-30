"""Desktop launcher, system tray, OS autostart, and privacy-first updater for Fonekstra."""

from __future__ import annotations

import os
import sys

# Guard against None stdio streams under Windows pythonw.exe / PyInstaller console=False bundles
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115

from fonekstra.desktop.tray import main

__all__ = ["main"]
