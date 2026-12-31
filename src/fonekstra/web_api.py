"""REST API (/api/v1/*) + static SPA serving alongside unified MCP (/mcp)."""

from __future__ import annotations

import logging
import mimetypes
import threading
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fon_mcp import create_http_app
from starlette.applications import Starlette
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.middleware.cors import CORSMiddleware
from starlette.middleware.gzip import GZipMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from fonekstra._activity import install_activity_handler
from fonekstra._service import FonekstraService
from fonekstra.mcp_tools import create_fonekstra_mcp
from fonekstra.routes import funds, portfolios, security, system, tools

logger = logging.getLogger(__name__)

WEB_DIST_DIR = Path(__file__).resolve().parent / "web_dist"

_MISSING_UI_HTML = """<!doctype html>
<html lang="tr">
<head><meta charset="utf-8"><title>fonekstra — Arayüz Derlenmemiş</title>
<style>body{font-family:system-ui,sans-serif;max-width:600px;margin:4rem auto;padding:0 1.5rem;color:#111}code{background:#f3f4f6;padding:2px 6px;border-radius:4px}</style>
</head>
<body>
  <h1>fonekstra Web Arayüzü</h1>
  <p>Arayüz dosyaları (<code>src/fonekstra/web_dist</code>) henüz derlenmemiş.</p>
  <pre><code>cd web && pnpm install && pnpm run build</code></pre>
  <p>API uç noktaları aktif: <code>/api/v1/system</code>, <code>/health</code>, <code>/mcp</code>.</p>
</body>
</html>
"""


def create_fonekstra_app(
    service: FonekstraService,
    *,
    host: str | None = None,
    port: int | None = None,
    start_sync: bool = True,
    run_warmup: bool = True,
    web_dist_dir: Path | None = None,
) -> Starlette:
    """Create unified Starlette ASGI app exposing ``/api/v1/*``, ``/mcp``, ``/health``, and SPA UI."""
    install_activity_handler()
    started_at = time.monotonic()
    mcp_server = create_fonekstra_mcp(service, host=host, port=port)
    dist_dir = (web_dist_dir or WEB_DIST_DIR).resolve()

    portfolios.register(mcp_server, service)
    funds.register(mcp_server, service)
    tools.register(mcp_server, service)
    system.register(mcp_server, service, started_at)
    security.register(mcp_server, service)

    app = create_http_app(
        service.market_engine,
        mcp_server=mcp_server,
        start_sync=start_sync,
        run_warmup=run_warmup,
    )

    _BACKGROUND_POLL_PATHS = frozenset(
        {"/api/v1/activity", "/api/v1/hydration/status", "/api/v1/alerts", "/api/v1/security/status"}
    )

    class _AuthGateMiddleware(BaseHTTPMiddleware):
        async def dispatch(self, request: Request, call_next: Any) -> Response:
            path = request.url.path
            if request.method == "OPTIONS":
                return await call_next(request)
            if path in (
                "/health",
                "/api/v1/security/status",
                "/api/v1/security/unlock",
                "/api/v1/system/window/show",
            ):
                return await call_next(request)

            if path.startswith("/mcp"):
                if service.security.is_password_enabled() or service.security.has_mcp_tokens():
                    auth = request.headers.get("authorization")
                    if not service.security.verify_mcp_bearer(auth):
                        return JSONResponse(
                            {"error": "Geçersiz veya eksik MCP Bearer token"},
                            status_code=401,
                        )
                return await call_next(request)

            if path.startswith("/api/v1/"):
                if service.security.is_password_enabled():
                    sess = request.cookies.get(security.SESSION_COOKIE)
                    auth = request.headers.get("authorization")
                    if not service.security.validate_session(
                        sess
                    ) and not service.security.verify_mcp_bearer(auth):
                        return JSONResponse(
                            {
                                "error": "Kasa kilitli veya oturum gerekli",
                                "locked": service.security.is_locked(),
                            },
                            status_code=401,
                        )
                if path not in _BACKGROUND_POLL_PATHS:
                    service.enricher.notify_user_activity()

            return await call_next(request)

    class _SafeGZipMiddleware:
        """Pure-ASGI gzip middleware that compresses REST/SPA responses while leaving /mcp SSE untouched."""

        def __init__(self, asgi_app: Any, minimum_size: int = 1024) -> None:
            self._app = asgi_app
            self._gzip = GZipMiddleware(asgi_app, minimum_size=minimum_size, compresslevel=4)

        async def __call__(self, scope: dict[str, Any], receive: Any, send: Any) -> None:
            if scope.get("type") == "http" and not str(scope.get("path", "")).startswith("/mcp"):
                await self._gzip(scope, receive, send)
            else:
                await self._app(scope, receive, send)

    app.add_middleware(_AuthGateMiddleware)
    app.add_middleware(_SafeGZipMiddleware, minimum_size=1024)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8780",
            "http://127.0.0.1:8780",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    async def _serve_spa(request: Request) -> Response:
        rel = request.path_params.get("full_path", "").lstrip("/")
        if rel.startswith(("api/", "mcp")) or rel in {"api", "health"}:
            return JSONResponse({"error": "Not found"}, status_code=404)
        index_file = dist_dir / "index.html"
        if not index_file.is_file():
            return HTMLResponse(_MISSING_UI_HTML, status_code=503)
        if rel:
            candidate = (dist_dir / rel).resolve()
            if candidate.is_file() and str(candidate).startswith(str(dist_dir)):
                media_type, _ = mimetypes.guess_type(str(candidate))
                headers = (
                    {"Cache-Control": "public, max-age=31536000, immutable"}
                    if rel.startswith("assets/")
                    else {"Cache-Control": "public, max-age=3600"}
                )
                return FileResponse(candidate, media_type=media_type, headers=headers)
        return FileResponse(
            index_file,
            media_type="text/html; charset=utf-8",
            headers={"Cache-Control": "no-cache"},
        )

    app.router.routes.append(Route("/", _serve_spa, methods=["GET"]))
    app.router.routes.append(Route("/{full_path:path}", _serve_spa, methods=["GET"]))

    orig_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def _combined_lifespan(starlette_app: Starlette) -> AsyncIterator[None]:
        if not service.security.is_locked():
            service.portfolio_db.open()
        try:
            async with orig_lifespan(starlette_app):
                # Tune DuckDB threads and initialize Security Master schema once at startup
                try:
                    from fon_mcp import _db as market_db

                    from fonekstra._instruments import ensure_instrument_schema

                    with market_db.cursor() as con:
                        con.execute("SET threads = 4")
                    ensure_instrument_schema()
                except Exception:
                    pass
                if start_sync:
                    service.enricher.start()
                    # Warm screener universe cache once in background so first Funds/Scorecard click is instant
                    def _warm_universe() -> None:
                        time.sleep(1.5)
                        try:
                            from fonekstra._screener import load_universe

                            load_universe()
                        except Exception:
                            pass

                    threading.Thread(
                        target=_warm_universe, daemon=True, name="fonekstra-cache-warmer"
                    ).start()
                yield
        finally:
            service.enricher.stop()
            service.security.seal_on_shutdown(service.portfolio_db)

    app.router.lifespan_context = _combined_lifespan
    return app
