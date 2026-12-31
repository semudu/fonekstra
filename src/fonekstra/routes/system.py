"""System status, hydration, activity telemetry, and personal Parquet ZIP backup routes."""

from __future__ import annotations

import tempfile
import time
from pathlib import Path
from typing import TYPE_CHECKING, Any

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from fonekstra._activity import (
    get_data_sources_summary,
    get_recent_logs,
    get_telemetry_overview,
)
from fonekstra.routes._helpers import error_response, read_json

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService


def register(mcp_server: Any, service: FonekstraService, started_at: float) -> None:
    @mcp_server.custom_route("/api/v1/system", methods=["GET"])
    async def api_system(_request: Request) -> JSONResponse:
        try:
            res = await anyio.to_thread.run_sync(service.get_system_status)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/hydration/status", methods=["GET"])
    async def api_hydration_status(_request: Request) -> JSONResponse:
        try:
            res = await anyio.to_thread.run_sync(service.hydrator.status)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/hydration/start", methods=["POST"])
    async def api_hydration_start(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            include_backfill = bool(body.get("include_backfill", True))
            res = await anyio.to_thread.run_sync(
                lambda: service.hydrator.start(include_backfill=include_backfill)
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/enrichment/pause", methods=["POST"])
    async def api_enrichment_pause(_request: Request) -> JSONResponse:
        try:
            return JSONResponse(await anyio.to_thread.run_sync(service.enricher.pause))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/enrichment/resume", methods=["POST"])
    async def api_enrichment_resume(_request: Request) -> JSONResponse:
        try:
            return JSONResponse(await anyio.to_thread.run_sync(service.enricher.resume))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/schedule", methods=["GET"])
    async def api_get_schedule(_request: Request) -> JSONResponse:
        try:
            from fonekstra._db import DEFAULT_SCHEDULE_CONFIG

            sched = await anyio.to_thread.run_sync(service.get_schedule_config)
            return JSONResponse({"schedule": sched, "defaults": dict(DEFAULT_SCHEDULE_CONFIG)})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/schedule", methods=["PATCH"])
    async def api_update_schedule(request: Request) -> JSONResponse:
        try:
            from fonekstra._db import DEFAULT_SCHEDULE_CONFIG

            body = await read_json(request)
            sched = await anyio.to_thread.run_sync(lambda: service.update_schedule_config(body))
            return JSONResponse({"schedule": sched, "defaults": dict(DEFAULT_SCHEDULE_CONFIG)})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/activity", methods=["GET"])
    async def api_activity(request: Request) -> JSONResponse:
        try:
            limit = int(request.query_params.get("limit") or 120)

            def _load() -> dict[str, Any]:
                hyd = service.hydrator.status()
                return {
                    "logs": get_recent_logs(limit=limit),
                    "sources": get_data_sources_summary(service),
                    "hydration": hyd,
                    "telemetry": get_telemetry_overview(
                        service,
                        uptime_seconds=time.monotonic() - started_at,
                        hydration=hyd,
                    ),
                }

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/market/export", methods=["POST"])
    async def api_market_export(_request: Request) -> Response:
        try:

            def _do_export() -> bytes:
                with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tf:
                    tmp_path = Path(tf.name)
                try:
                    service.export_market_warehouse(tmp_path)
                    return tmp_path.read_bytes()
                finally:
                    tmp_path.unlink(missing_ok=True)

            payload = await anyio.to_thread.run_sync(_do_export)
            return Response(
                content=payload,
                media_type="application/zip",
                headers={
                    "Content-Disposition": 'attachment; filename="fonekstra-market-warehouse.zip"'
                },
            )
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/market/import", methods=["POST"])
    async def api_market_import(request: Request) -> JSONResponse:
        try:
            mode = (request.query_params.get("mode") or "merge").strip().lower()
            if mode not in {"merge", "replace"}:
                raise ValueError("mode 'merge' veya 'replace' olmalıdır")
            body = await request.body()
            if not body:
                raise ValueError("ZIP gövdesi boş olamaz")

            def _do_import() -> dict[str, Any]:
                with tempfile.NamedTemporaryFile(suffix=".zip", delete=False) as tf:
                    tmp_path = Path(tf.name)
                    tf.write(body)
                try:
                    return service.import_market_warehouse(tmp_path, mode=mode)
                finally:
                    tmp_path.unlink(missing_ok=True)

            res = await anyio.to_thread.run_sync(_do_import)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    # ------------------------------------------------------------------
    # Desktop Integration: Autostart, Version / Update Check & MCP Info
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/system/desktop", methods=["GET"])
    async def api_desktop_status(_request: Request) -> JSONResponse:
        try:
            from fonekstra import __version__
            from fonekstra.desktop.autostart import autostart_status
            from fonekstra.desktop.launcher import log_file_path

            host = service.cfg.host
            probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
            base_url = f"http://{probe_host}:{service.cfg.port}"

            def _load() -> dict[str, Any]:
                return {
                    "version": __version__,
                    "autostart": autostart_status(),
                    "ui_url": base_url,
                    "mcp_url": f"{base_url}/mcp",
                    "log_file": str(log_file_path()),
                }

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/system/autostart", methods=["POST"])
    async def api_toggle_autostart(request: Request) -> JSONResponse:
        try:
            from fonekstra.desktop.autostart import disable_autostart, enable_autostart

            body = await read_json(request)
            enabled = bool(body.get("enabled", True))
            res = await anyio.to_thread.run_sync(enable_autostart if enabled else disable_autostart)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/system/update-check", methods=["GET"])
    async def api_update_check(request: Request) -> JSONResponse:
        try:
            from fonekstra.desktop.updater import check_for_updates

            force = str(request.query_params.get("force") or "").lower() in ("1", "true", "yes")
            res = await anyio.to_thread.run_sync(lambda: check_for_updates(force=force))
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    def _mcp_url() -> str:
        host = service.cfg.host
        probe_host = "127.0.0.1" if host in ("0.0.0.0", "::", "") else host
        return f"http://{probe_host}:{service.cfg.port}/mcp"

    @mcp_server.custom_route("/api/v1/system/mcp-clients", methods=["GET"])
    async def api_list_mcp_clients(_request: Request) -> JSONResponse:
        try:
            from fonekstra.desktop.mcp_clients import list_mcp_clients

            url = _mcp_url()
            items = await anyio.to_thread.run_sync(lambda: list_mcp_clients(mcp_url=url))
            return JSONResponse({"mcp_url": url, "clients": items})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/system/mcp-clients/register", methods=["POST"])
    async def api_register_mcp_clients(request: Request) -> JSONResponse:
        try:
            from fonekstra.desktop.mcp_clients import (
                register_all_detected_clients,
                register_mcp_client,
            )

            body = await read_json(request)
            client_id = str(body.get("client_id") or "all").strip()
            bearer = body.get("bearer_token")
            url = _mcp_url()
            if client_id == "all":
                res = await anyio.to_thread.run_sync(
                    lambda: register_all_detected_clients(mcp_url=url, bearer_token=bearer)
                )
            else:
                res = await anyio.to_thread.run_sync(
                    lambda: register_mcp_client(client_id, mcp_url=url, bearer_token=bearer)
                )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/system/mcp-clients/unregister", methods=["POST"])
    async def api_unregister_mcp_clients(request: Request) -> JSONResponse:
        try:
            from fonekstra.desktop.mcp_clients import unregister_mcp_client

            body = await read_json(request)
            client_id = str(body.get("client_id") or "").strip()
            if not client_id:
                raise ValueError("client_id zorunludur")
            res = await anyio.to_thread.run_sync(lambda: unregister_mcp_client(client_id))
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/system/window/show", methods=["POST"])
    async def api_show_native_window(_request: Request) -> JSONResponse:
        try:
            cb = getattr(service, "_show_window_callback", None)
            if callable(cb):
                cb()
                return JSONResponse({"shown": True})
            return JSONResponse({"shown": False})
        except Exception as exc:
            return error_response(exc)
