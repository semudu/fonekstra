"""Security routes (optional AES-256-GCM vault lock + MCP Bearer tokens)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse

from fonekstra.routes._helpers import error_response, read_json

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

SESSION_COOKIE = "fonekstra_session"


def register(mcp_server: Any, service: FonekstraService) -> None:
    @mcp_server.custom_route("/api/v1/security/status", methods=["GET"])
    async def api_security_status(request: Request) -> JSONResponse:
        sess = request.cookies.get(SESSION_COOKIE)
        return JSONResponse(service.security.status(session_token=sess))

    @mcp_server.custom_route("/api/v1/security/password/enable", methods=["POST"])
    async def api_security_enable(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            pw = str(body.get("password") or "")
            sess = await anyio.to_thread.run_sync(
                lambda: service.security.enable_password(pw, service.portfolio_db)
            )
            resp = JSONResponse(service.security.status(session_token=sess))
            resp.set_cookie(SESSION_COOKIE, sess, httponly=True, samesite="strict", path="/")
            return resp
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/security/password/disable", methods=["POST"])
    async def api_security_disable(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            pw = str(body.get("password") or "")
            await anyio.to_thread.run_sync(
                lambda: service.security.disable_password(pw, service.portfolio_db)
            )
            resp = JSONResponse(service.security.status())
            resp.delete_cookie(SESSION_COOKIE, path="/")
            return resp
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/security/unlock", methods=["POST"])
    async def api_security_unlock(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            pw = str(body.get("password") or "")
            sess = await anyio.to_thread.run_sync(
                lambda: service.security.unlock(pw, service.portfolio_db)
            )
            resp = JSONResponse(service.security.status(session_token=sess))
            if sess:
                resp.set_cookie(SESSION_COOKIE, sess, httponly=True, samesite="strict", path="/")
            return resp
        except ValueError as exc:
            return JSONResponse({"error": str(exc)}, status_code=401)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/security/lock", methods=["POST"])
    async def api_security_lock(_request: Request) -> JSONResponse:
        try:
            await anyio.to_thread.run_sync(lambda: service.security.lock(service.portfolio_db))
            resp = JSONResponse(service.security.status())
            resp.delete_cookie(SESSION_COOKIE, path="/")
            return resp
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/security/tokens", methods=["POST"])
    async def api_security_create_token(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            label = str(body.get("label") or "MCP İstemci")
            res = await anyio.to_thread.run_sync(lambda: service.security.create_mcp_token(label))
            return JSONResponse(res, status_code=201)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/security/tokens/{token_id}", methods=["DELETE"])
    async def api_security_revoke_token(request: Request) -> JSONResponse:
        try:
            tid = str(request.path_params["token_id"])
            removed = await anyio.to_thread.run_sync(lambda: service.security.revoke_mcp_token(tid))
            return JSONResponse({"id": tid, "removed": removed})
        except Exception as exc:
            return error_response(exc)
