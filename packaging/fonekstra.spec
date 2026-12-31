# -*- mode: python ; coding: utf-8 -*-
"""Cross-platform PyInstaller spec for Fonekstra standalone zero-terminal desktop packages."""

from pathlib import Path
import sys

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).resolve().parent
ENTRY = ROOT / "src" / "fonekstra" / "desktop" / "__main__.py"
WEB_DIST = ROOT / "src" / "fonekstra" / "web_dist"
ICONS_DIR = ROOT / "packaging" / "icons"

datas = [
    (str(WEB_DIST), "fonekstra/web_dist"),
]
datas += collect_data_files("tzdata")
datas += collect_data_files("fon_mcp")
datas += collect_data_files("webview")

hiddenimports = [
    "uvicorn.logging",
    "uvicorn.loops.auto",
    "uvicorn.protocols.http.auto",
    "uvicorn.protocols.websockets.auto",
    "uvicorn.lifespan.on",
    "pystray._win32" if sys.platform == "win32" else (
        "pystray._darwin" if sys.platform == "darwin" else "pystray._appindicator"
    ),
]
hiddenimports += collect_submodules("fonekstra")
hiddenimports += collect_submodules("fon_mcp")
hiddenimports += collect_submodules("kap_client")
hiddenimports += collect_submodules("tefas_client")
hiddenimports += collect_submodules("mcp")
hiddenimports += collect_submodules("webview")
if sys.platform == "darwin":
    hiddenimports += ["objc", "Foundation", "Vision"]  # OCR (fonekstra/_ocr.py)

icon_file = None
if sys.platform == "win32" and (ICONS_DIR / "fonekstra.ico").is_file():
    icon_file = str(ICONS_DIR / "fonekstra.ico")
elif sys.platform == "darwin" and (ICONS_DIR / "fonekstra.icns").is_file():
    icon_file = str(ICONS_DIR / "fonekstra.icns")
elif (ICONS_DIR / "fonekstra.png").is_file():
    icon_file = str(ICONS_DIR / "fonekstra.png")

a = Analysis(
    [str(ENTRY)],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["tkinter", "matplotlib", "pytest"],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Fonekstra",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    icon=icon_file,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="Fonekstra",
)

if sys.platform == "darwin":
    app = BUNDLE(
        coll,
        name="Fonekstra.app",
        icon=icon_file,
        bundle_identifier="com.fonekstra.app",
        info_plist={
            "CFBundleDisplayName": "Fonekstra",
            "CFBundleShortVersionString": "0.1.0",
            "LSUIElement": True,
            "NSHighResolutionCapable": True,
        },
    )
