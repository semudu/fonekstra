"""System tray application & silent single-instance local daemon for Fonekstra."""

from __future__ import annotations

import argparse
import ctypes
import logging
import os
import subprocess
import sys
import threading
import time
import webbrowser
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from typing import Any

import uvicorn

from fonekstra import __version__
from fonekstra._service import FonekstraService
from fonekstra._settings import get_settings
from fonekstra.desktop.autostart import (
    disable_autostart,
    enable_autostart,
    is_autostart_enabled,
    resolve_gui_command,
)
from fonekstra.desktop.icon import build_tray_image, ensure_icon_files
from fonekstra.desktop.launcher import (
    _focus_existing_window,
    app_data_dir,
    clear_pid,
    copy_to_clipboard,
    is_daemon_healthy,
    log_file_path,
    open_ui,
    request_running_window_show,
    wait_for_daemon,
    write_pid,
)
from fonekstra.desktop.updater import check_for_updates
from fonekstra.web_api import create_fonekstra_app

logger = logging.getLogger(__name__)

WINDOWS_APP_USER_MODEL_ID = "Fonekstra.Desktop.App"


def _set_windows_app_id() -> None:
    """Bind this process to Fonekstra's own AppUserModelID so Windows Taskbar pinning works natively."""
    if sys.platform != "win32":
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_USER_MODEL_ID)
    except Exception as exc:
        logger.debug("SetCurrentProcessExplicitAppUserModelID failed: %s", exc)


def _apply_windows_taskbar_properties(
    hwnd: int,
    *,
    relaunch_command: str,
    display_name: str = "Fonekstra",
    icon_path: str | None = None,
) -> bool:
    """Set Windows Shell ``PKEY_AppUserModel_*`` properties on *hwnd* via ``SHGetPropertyStoreForWindow``.

    This ensures that pinning the running window to the Windows Taskbar always pins
    ``fonekstra-app.exe`` (or ``Fonekstra.exe``) with Fonekstra's Konsept C icon — never
    ``python.exe`` / ``pythonw.exe`` — even in uv/venv development mode.
    """
    if sys.platform != "win32" or not hwnd:
        return False

    try:
        from ctypes import wintypes

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_ulong),
                ("Data2", ctypes.c_ushort),
                ("Data3", ctypes.c_ushort),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        class _PROPERTYKEY(ctypes.Structure):
            _fields_ = [("fmtid", _GUID), ("pid", ctypes.c_ulong)]

        class _PROPVARIANT(ctypes.Structure):
            _fields_ = [
                ("vt", ctypes.c_ushort),
                ("wReserved1", ctypes.c_ushort),
                ("wReserved2", ctypes.c_ushort),
                ("wReserved3", ctypes.c_ushort),
                ("pwszVal", ctypes.c_wchar_p),
                ("_pad", ctypes.c_void_p),
            ]

        def _make_guid(guid_str: str) -> _GUID:
            import uuid

            u = uuid.UUID(guid_str)
            d4 = (ctypes.c_ubyte * 8)(*u.bytes[8:])
            return _GUID(u.time_low, u.time_mid, u.time_hi_version, d4)

        iid_propstore = _make_guid("{886D8EEB-8CF2-4446-8D02-CDBA1DBDCF99}")
        fmtid_app_user_model = _make_guid("{9F4C2855-9F79-4B39-A8D0-E1D42DE1D5F3}")

        shell32 = ctypes.windll.shell32
        shell32.SHGetPropertyStoreForWindow.argtypes = [
            wintypes.HWND,
            ctypes.POINTER(_GUID),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetPropertyStoreForWindow.restype = ctypes.c_long

        store_ptr = ctypes.c_void_p()
        hr = shell32.SHGetPropertyStoreForWindow(
            wintypes.HWND(hwnd),
            ctypes.byref(iid_propstore),
            ctypes.byref(store_ptr),
        )
        if hr != 0 or not store_ptr.value:
            logger.debug("SHGetPropertyStoreForWindow returned hr=0x%08x", hr & 0xFFFFFFFF)
            return False

        vtable = ctypes.cast(store_ptr, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        fn_release = ctypes.WINFUNCTYPE(ctypes.c_ulong, ctypes.c_void_p)(vtable[2])
        fn_set_value = ctypes.WINFUNCTYPE(
            ctypes.c_long,
            ctypes.c_void_p,
            ctypes.POINTER(_PROPERTYKEY),
            ctypes.POINTER(_PROPVARIANT),
        )(vtable[6])
        fn_commit = ctypes.WINFUNCTYPE(ctypes.c_long, ctypes.c_void_p)(vtable[7])

        try:
            vt_lpwstr = 31
            props: list[tuple[int, str]] = [
                (5, WINDOWS_APP_USER_MODEL_ID),  # PKEY_AppUserModel_ID
                (2, relaunch_command),  # PKEY_AppUserModel_RelaunchCommand
                (4, display_name),  # PKEY_AppUserModel_RelaunchDisplayNameResource
            ]
            if icon_path:
                props.append((3, f"{icon_path},0"))  # PKEY_AppUserModel_RelaunchIconResource

            for pid, value in props:
                pkey = _PROPERTYKEY(fmtid_app_user_model, pid)
                pvar = _PROPVARIANT(vt=vt_lpwstr, pwszVal=value)
                fn_set_value(store_ptr, ctypes.byref(pkey), ctypes.byref(pvar))

            hr_commit = fn_commit(store_ptr)
            return hr_commit == 0
        finally:
            fn_release(store_ptr)
    except Exception as exc:
        logger.debug("Applying Windows taskbar properties failed: %s", exc)
        return False


def _configure_desktop_logging(*, console: bool = False) -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")

    # Avoid duplicate handlers if invoked repeatedly in tests
    has_file = any(isinstance(h, RotatingFileHandler) for h in root.handlers)
    if not has_file:
        try:
            fh = RotatingFileHandler(
                str(log_file_path()),
                maxBytes=2 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
            )
            fh.setFormatter(fmt)
            root.addHandler(fh)
        except OSError:
            pass

    if console and not any(isinstance(h, logging.StreamHandler) and not isinstance(h, RotatingFileHandler) for h in root.handlers):
        sh = logging.StreamHandler()
        sh.setFormatter(fmt)
        root.addHandler(sh)


class _DaemonController:
    """Runs Fonekstra FastAPI/MCP Uvicorn server on a managed background thread."""

    def __init__(
        self,
        *,
        host: str,
        port: int,
        start_sync: bool = True,
        run_warmup: bool = False,
    ) -> None:
        self.host = host
        self.port = port
        self.start_sync = start_sync
        self.run_warmup = run_warmup
        self.service: FonekstraService | None = None
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._error: BaseException | None = None

    def start(self) -> None:
        cfg = get_settings()
        service = FonekstraService(cfg)
        self.service = service
        app = create_fonekstra_app(
            service,
            host=self.host,
            port=self.port,
            start_sync=self.start_sync,
            run_warmup=self.run_warmup,
        )
        uv_cfg = uvicorn.Config(
            app,
            host=self.host,
            port=self.port,
            log_level="warning",
            access_log=False,
            timeout_graceful_shutdown=2,
            # Don't let uvicorn override main-thread signal handlers when pystray owns main thread
            log_config=None,
        )
        server = uvicorn.Server(uv_cfg)
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._server = server

        def _serve() -> None:
            try:
                write_pid()
                self._started.set()
                server.run()
            except BaseException as exc:  # noqa: BLE001
                self._error = exc
                logger.exception("Fonekstra arka plan sunucusu beklenmedik şekilde durdu: %s", exc)
            finally:
                clear_pid()

        self._thread = threading.Thread(target=_serve, name="fonekstra-uvicorn", daemon=False)
        self._thread.start()
        self._started.wait(timeout=3.0)

    def stop(self, timeout_s: float = 8.0) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None and self._thread.is_alive():
            self._thread.join(timeout=timeout_s)
        clear_pid()

    @property
    def is_alive(self) -> bool:
        return self._thread is not None and self._thread.is_alive()


def _hard_exit() -> None:
    """Terminate this process right now, even if WebView2/.NET threads would stall a normal exit."""
    if sys.platform == "win32":
        try:
            kernel32 = ctypes.windll.kernel32
            kernel32.TerminateProcess(kernel32.GetCurrentProcess(), 0)
        except Exception:
            pass
    os._exit(0)


def _spawn_restart() -> None:
    """Spawn a fresh background Fonekstra process after releasing locks and exit immediately."""
    time.sleep(0.6)
    cmd = resolve_gui_command(background=True)
    kwargs: dict[str, Any] = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.DEVNULL,
        "stderr": subprocess.DEVNULL,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NO_WINDOW
    else:
        kwargs["start_new_session"] = True
    subprocess.Popen(cmd, **kwargs)
    # Exit immediately so no lingering non-daemon threads hold DuckDB or port 8780
    _hard_exit()


def _build_tray_icon(
    controller: _DaemonController,
    *,
    mcp_url: str,
    on_open: Callable[[], None],
    on_restart: Callable[[], None],
    on_quit: Callable[[], None],
) -> Any:
    import pystray

    def _notify(icon: Any, title: str, message: str) -> None:
        try:
            icon.notify(message, title)
        except Exception:
            pass

    def _handle_open(_icon: Any, _item: Any) -> None:
        on_open()

    def _handle_copy_mcp(icon: Any, _item: Any) -> None:
        if copy_to_clipboard(mcp_url):
            _notify(icon, "Fonekstra MCP", f"MCP adresi kopyalandı: {mcp_url}")

    def _handle_toggle_autostart(icon: Any, _item: Any) -> None:
        try:
            if is_autostart_enabled():
                disable_autostart()
                _notify(icon, "Fonekstra", "Otomatik başlatma kapatıldı.")
            else:
                enable_autostart()
                _notify(icon, "Fonekstra", "Bilgisayar açılışında otomatik başlatma etkinleştirildi.")
            icon.update_menu()
        except Exception as exc:
            logger.warning("Autostart toggle failed: %s", exc)

    def _handle_check_update(icon: Any, _item: Any) -> None:
        def _worker() -> None:
            info = check_for_updates(force=True)
            if info.get("update_available"):
                latest = info.get("latest_version")
                _notify(
                    icon,
                    "Fonekstra Güncellemesi Hazır",
                    f"Yeni sürüm v{latest} yayınlandı (mevcut: v{__version__}). İndirme sayfası açılıyor.",
                )
                webbrowser.open(str(info.get("release_url")))
            elif info.get("checked_ok"):
                _notify(icon, "Fonekstra Güncel", f"En güncel sürümü kullanıyorsunuz (v{__version__}).")
            else:
                _notify(icon, "Fonekstra", "Güncelleme sunucusuna şu an ulaşılamadı.")

        threading.Thread(target=_worker, daemon=True).start()

    def _handle_restart(_icon: Any, _item: Any) -> None:
        on_restart()

    def _handle_quit(_icon: Any, _item: Any) -> None:
        on_quit()

    menu = pystray.Menu(
        pystray.MenuItem("Fonekstra'yı Aç", _handle_open, default=True),
        pystray.MenuItem(f"Çalışıyor · MCP Aktif (:{controller.port})", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("MCP Adresini Kopyala", _handle_copy_mcp),
        pystray.MenuItem(
            "Açılışta Otomatik Başlat",
            _handle_toggle_autostart,
            checked=lambda _item: is_autostart_enabled(),
        ),
        pystray.MenuItem(f"Güncelleme Kontrol Et (v{__version__})", _handle_check_update),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Yeniden Başlat", _handle_restart),
        pystray.MenuItem("Çıkış (Arka Planı Durdur)", _handle_quit),
    )

    return pystray.Icon(
        "fonekstra",
        build_tray_image(64),
        f"Fonekstra v{__version__} — Portföy & MCP Aktif",
        menu,
    )


def _run_with_native_window(
    controller: _DaemonController,
    *,
    ui_url: str,
    mcp_url: str,
    open_on_ready: bool,
    enable_tray: bool = True,
) -> None:
    """Own a standalone native desktop WebView window (Edge WebView2 / WKWebView / WebKitGTK).

    * ``pywebview`` runs on the main thread (required by Windows WinForms/STA and macOS Cocoa).
    * ``pystray`` runs detached on a background thread.
    * Closing the window (``X``) hides it to the System Tray in 0ms while keeping MCP & sync alive.
    * Clicking the Start Menu, pinned Taskbar icon, or Tray icon brings the exact same window forward.
    """
    import webview

    wait_for_daemon(controller.host, controller.port, timeout_s=20.0)

    icon_path: str | None = None
    try:
        icons = ensure_icon_files(app_data_dir() / "icons")
        chosen = icons["ico"] if sys.platform == "win32" else icons["png"]
        if chosen.is_file():
            icon_path = str(chosen)
    except Exception as exc:
        logger.debug("App icon generation skipped: %s", exc)

    storage_dir = app_data_dir() / "webview_data"
    storage_dir.mkdir(parents=True, exist_ok=True)

    state = {"quitting": False, "restart": False}
    tray_icon: Any = None

    window = webview.create_window(
        "fonekstra — Yerel Fon Portföy Takibi",
        url=ui_url,
        width=1380,
        height=860,
        min_size=(960, 640),
        hidden=not open_on_ready,
        background_color="#070b14",
        text_select=True,
    )
    if window is None:
        raise RuntimeError("pywebview penceresi oluşturulamadı")

    def _on_closing() -> bool:
        if state["quitting"] or not enable_tray:
            return True
        # Hide to System Tray instead of killing the local daemon & MCP server
        try:
            window.hide()
        except Exception:
            pass
        return False

    window.events.closing += _on_closing

    taskbar_applied = {"done": False}
    relaunch_cmd = subprocess.list2cmdline(resolve_gui_command(background=False))

    def _bind_taskbar_metadata() -> None:
        if sys.platform != "win32" or taskbar_applied["done"]:
            return
        try:
            native = getattr(window, "native", None)
            handle = getattr(native, "Handle", None)
            hwnd = int(handle.ToInt64()) if handle is not None else 0
            if hwnd and _apply_windows_taskbar_properties(
                hwnd,
                relaunch_command=relaunch_cmd,
                display_name="Fonekstra",
                icon_path=icon_path,
            ):
                taskbar_applied["done"] = True
                logger.info("Windows taskbar pin metadata applied (hwnd=%s, cmd=%s)", hwnd, relaunch_cmd)
        except Exception as exc:
            logger.debug("Binding taskbar metadata deferred: %s", exc)

    window.events.shown += _bind_taskbar_metadata

    def show_window() -> None:
        try:
            window.show()
        except Exception:
            pass
        try:
            window.restore()
        except Exception:
            pass
        _bind_taskbar_metadata()
        _focus_existing_window()

    def _shutdown(*, restart: bool) -> None:
        state["quitting"] = True
        state["restart"] = restart
        if tray_icon is not None:
            try:
                tray_icon.stop()
            except Exception:
                pass
        try:
            window.destroy()
        except Exception:
            pass

    if controller.service is not None:
        controller.service._show_window_callback = show_window

    if enable_tray:
        try:
            tray_icon = _build_tray_icon(
                controller,
                mcp_url=mcp_url,
                on_open=show_window,
                on_restart=lambda: _shutdown(restart=True),
                on_quit=lambda: _shutdown(restart=False),
            )
            tray_icon.run_detached()
        except Exception as exc:
            logger.warning("Sistem tepsisi başlatılamadı (%s); yalnız pencere modu aktif.", exc)
            tray_icon = None

    def _on_webview_started() -> None:
        # Apply taskbar pin metadata even if started with --background (hidden=True)
        for _ in range(15):
            _bind_taskbar_metadata()
            if taskbar_applied["done"]:
                break
            time.sleep(0.2)

    try:
        webview.start(
            func=_on_webview_started,
            icon=icon_path,
            private_mode=False,
            storage_path=str(storage_dir),
        )
    finally:
        if controller.service is not None:
            controller.service._show_window_callback = None
        if tray_icon is not None:
            try:
                tray_icon.stop()
            except Exception:
                pass
        controller.stop(timeout_s=5.0)

    if state["restart"]:
        _spawn_restart()


def _run_with_tray(
    controller: _DaemonController,
    *,
    ui_url: str,
    mcp_url: str,
    open_on_ready: bool,
    app_mode: bool,
) -> None:
    restart_requested = False
    icon_holder: dict[str, Any] = {}

    def _on_restart() -> None:
        nonlocal restart_requested
        restart_requested = True
        if "icon" in icon_holder:
            icon_holder["icon"].stop()

    def _on_quit() -> None:
        if "icon" in icon_holder:
            icon_holder["icon"].stop()

    icon = _build_tray_icon(
        controller,
        mcp_url=mcp_url,
        on_open=lambda: open_ui(ui_url, app_mode=app_mode),
        on_restart=_on_restart,
        on_quit=_on_quit,
    )
    icon_holder["icon"] = icon

    def _setup(tray_icon: Any) -> None:
        tray_icon.visible = True
        if open_on_ready:
            if wait_for_daemon(controller.host, controller.port, timeout_s=20.0):
                open_ui(ui_url, app_mode=app_mode)

    try:
        icon.run(setup=_setup)
    finally:
        controller.stop(timeout_s=5.0)

    if restart_requested:
        _spawn_restart()


def main(argv: list[str] | None = None) -> None:
    """Console-free desktop entry point: single-instance guard + Native Window + System Tray + MCP."""
    _set_windows_app_id()

    parser = argparse.ArgumentParser(
        prog="fonekstra-app",
        description="Fonekstra masaüstü başlatıcı ve sessiz sistem tepsisi servisi.",
    )
    parser.add_argument(
        "--background",
        action="store_true",
        help="Sadece arka planda ve sistem tepsisinde başlat (pencere açma).",
    )
    parser.add_argument(
        "--browser",
        action="store_true",
        help="Yerel masaüstü penceresi yerine normal tarayıcı sekmesinde aç.",
    )
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--no-tray", action="store_true", help="Sistem tepsisi olmadan çalıştır.")
    parser.add_argument(
        "--register-mcp",
        action="store_true",
        help="Kurulu YZ araçlarına (Claude, Codex, Antigravity, Cursor, Windsurf, VS Code) MCP olarak kaydet ve çık.",
    )
    args = parser.parse_args(argv)

    cfg = get_settings()
    host = args.host or cfg.host
    port = args.port or cfg.port
    probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
    ui_url = f"http://{probe_host}:{port}"
    mcp_url = f"{ui_url}/mcp"
    app_mode = not args.browser

    _configure_desktop_logging(console=bool(args.no_tray))

    if args.register_mcp:
        from fonekstra.desktop.mcp_clients import register_all_detected_clients

        res = register_all_detected_clients(mcp_url=mcp_url)
        logger.info(
            "Otomatik MCP kaydı tamamlandı: %d istemci güncellendi (%s)",
            res.get("registered_count", 0),
            ", ".join(r["name"] for r in res.get("registered", [])) or "kurulu istemci yok",
        )
        return

    # Single-instance guard: if already running, bring the existing native window forward and exit!
    if is_daemon_healthy(host, port):
        if not args.background:
            if not args.browser and request_running_window_show(host, port):
                return
            open_ui(ui_url, app_mode=app_mode)
        return

    controller = _DaemonController(host=host, port=port, start_sync=True, run_warmup=False)
    controller.start()

    # If the server could not start (port taken by another instance), never show a dead window.
    if not wait_for_daemon(host, port, timeout_s=25.0) and not controller.is_alive:
        logger.error("Fonekstra sunucusu başlatılamadı (port %s dolu olabilir); çıkılıyor.", port)
        if not args.background and not args.browser:
            request_running_window_show(host, port)
        _hard_exit()

    # Prefer the true standalone native desktop window (own taskbar icon & pinning, no Chrome grouping)
    if not args.browser:
        try:
            _run_with_native_window(
                controller,
                ui_url=ui_url,
                mcp_url=mcp_url,
                open_on_ready=not args.background,
                enable_tray=not args.no_tray,
            )
            return
        except Exception as exc:
            logger.warning(
                "Yerel masaüstü penceresi başlatılamadı (%s); tarayıcı + sistem tepsisi moduna düşülüyor.",
                exc,
            )

    if args.no_tray:
        if not args.background and wait_for_daemon(host, port, timeout_s=20.0):
            open_ui(ui_url, app_mode=app_mode)
        try:
            while controller.is_alive:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            controller.stop()
        return

    try:
        _run_with_tray(
            controller,
            ui_url=ui_url,
            mcp_url=mcp_url,
            open_on_ready=not args.background,
            app_mode=app_mode,
        )
    except Exception as exc:
        logger.warning("Sistem tepsisi başlatılamadı (%s); arka plan servisi olarak devam ediliyor.", exc)
        if not args.background and wait_for_daemon(host, port, timeout_s=20.0):
            open_ui(ui_url, app_mode=app_mode)
        try:
            while controller.is_alive:
                time.sleep(0.5)
        except KeyboardInterrupt:
            pass
        finally:
            controller.stop()
