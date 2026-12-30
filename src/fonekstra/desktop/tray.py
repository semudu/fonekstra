"""System tray application & silent single-instance local daemon for Fonekstra."""

from __future__ import annotations

import argparse
import logging
import subprocess
import sys
import threading
import time
import webbrowser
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
from fonekstra.desktop.icon import build_tray_image
from fonekstra.desktop.launcher import (
    clear_pid,
    copy_to_clipboard,
    is_daemon_healthy,
    log_file_path,
    open_ui,
    wait_for_daemon,
    write_pid,
)
from fonekstra.desktop.updater import check_for_updates
from fonekstra.web_api import create_fonekstra_app

logger = logging.getLogger(__name__)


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
        self._server: uvicorn.Server | None = None
        self._thread: threading.Thread | None = None
        self._started = threading.Event()
        self._error: BaseException | None = None

    def start(self) -> None:
        cfg = get_settings()
        service = FonekstraService(cfg)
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


def _run_with_tray(
    controller: _DaemonController,
    *,
    ui_url: str,
    mcp_url: str,
    open_on_ready: bool,
    app_mode: bool,
) -> None:
    import pystray

    restart_requested = False

    def _notify(icon: Any, title: str, message: str) -> None:
        try:
            icon.notify(message, title)
        except Exception:
            pass

    def _on_open(icon: Any, _item: Any) -> None:
        open_ui(ui_url, app_mode=app_mode)

    def _on_copy_mcp(icon: Any, _item: Any) -> None:
        if copy_to_clipboard(mcp_url):
            _notify(icon, "Fonekstra MCP", f"MCP adresi kopyalandı: {mcp_url}")

    def _on_toggle_autostart(icon: Any, _item: Any) -> None:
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

    def _on_check_update(icon: Any, _item: Any) -> None:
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

    def _on_restart(icon: Any, _item: Any) -> None:
        nonlocal restart_requested
        restart_requested = True
        icon.stop()

    def _on_quit(icon: Any, _item: Any) -> None:
        icon.stop()

    menu = pystray.Menu(
        pystray.MenuItem("Fonekstra'yı Aç", _on_open, default=True),
        pystray.MenuItem(f"Çalışıyor · MCP Aktif (:{controller.port})", None, enabled=False),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("MCP Adresini Kopyala", _on_copy_mcp),
        pystray.MenuItem(
            "Açılışta Otomatik Başlat",
            _on_toggle_autostart,
            checked=lambda _item: is_autostart_enabled(),
        ),
        pystray.MenuItem(f"Güncelleme Kontrol Et (v{__version__})", _on_check_update),
        pystray.Menu.SEPARATOR,
        pystray.MenuItem("Yeniden Başlat", _on_restart),
        pystray.MenuItem("Çıkış (Arka Planı Durdur)", _on_quit),
    )

    icon = pystray.Icon(
        "fonekstra",
        build_tray_image(64),
        f"Fonekstra v{__version__} — Portföy & MCP Aktif",
        menu,
    )

    def _setup(tray_icon: Any) -> None:
        tray_icon.visible = True
        if open_on_ready:
            if wait_for_daemon(controller.host, controller.port, timeout_s=20.0):
                open_ui(ui_url, app_mode=app_mode)

    try:
        icon.run(setup=_setup)
    finally:
        controller.stop()

    if restart_requested:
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


def main(argv: list[str] | None = None) -> None:
    """Console-free desktop entry point: single-instance guard + System Tray + embedded MCP server."""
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
        help="Uygulama penceresi (--app) yerine normal tarayıcı sekmesinde aç.",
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

    # Single-instance guard: if already running, just pop open the UI window and exit fast!
    if is_daemon_healthy(host, port):
        if not args.background:
            open_ui(ui_url, app_mode=app_mode)
        return

    controller = _DaemonController(host=host, port=port, start_sync=True, run_warmup=False)
    controller.start()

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
