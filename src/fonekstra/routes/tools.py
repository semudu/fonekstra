"""Local interactive analytical tool routes (/api/v1/tools/*)."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse

from fonekstra._hydration import compute_open_and_closed_funds
from fonekstra._tools_engine import (
    backtest_portfolio,
    find_similar_funds,
    get_risk_return_map,
    simulate_dca,
    simulate_lump_sum,
)
from fonekstra.routes._helpers import error_response, opt_float, read_json

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService


def register(mcp_server: Any, service: FonekstraService) -> None:
    @mcp_server.custom_route("/api/v1/tools/lump-sum", methods=["POST"])
    async def api_tools_lump_sum(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            pdb = None if service.security.is_locked() else service.portfolio_db
            res = await anyio.to_thread.run_sync(
                lambda: simulate_lump_sum(
                    pdb,
                    str(body.get("fund_code") or ""),
                    float(body.get("amount_tl") or 0),
                    str(body.get("start_date") or ""),
                    body.get("end_date"),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/tools/dca", methods=["POST"])
    async def api_tools_dca(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            pdb = None if service.security.is_locked() else service.portfolio_db
            res = await anyio.to_thread.run_sync(
                lambda: simulate_dca(
                    pdb,
                    str(body.get("fund_code") or ""),
                    float(body.get("monthly_amount_tl") or 0),
                    str(body.get("start_date") or ""),
                    body.get("end_date"),
                    day_of_month=int(body.get("day_of_month") or 1),
                    inflation_adjust=bool(body.get("inflation_adjust", False)),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/tools/backtest", methods=["POST"])
    async def api_tools_backtest(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            pdb = None if service.security.is_locked() else service.portfolio_db
            res = await anyio.to_thread.run_sync(
                lambda: backtest_portfolio(
                    pdb,
                    list(body.get("allocations") or []),
                    str(body.get("start_date") or ""),
                    body.get("end_date"),
                    initial_capital_tl=float(body.get("initial_capital_tl") or 100_000.0),
                    rebalance=str(body.get("rebalance") or "none"),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/tools/risk-return-map", methods=["GET"])
    async def api_tools_risk_return_map(request: Request) -> JSONResponse:
        try:
            qp = request.query_params

            def _load() -> dict[str, Any]:
                held: set[str] = set()
                pdb = None
                if not service.security.is_locked():
                    pdb = service.portfolio_db
                    txs = pdb.list_transactions()
                    open_funds, _closed, _earliest = compute_open_and_closed_funds(txs)
                    held = set(open_funds)
                return get_risk_return_map(
                    scope=qp.get("scope") or "YAT",
                    category=qp.get("category"),
                    min_aum=opt_float(qp.get("min_aum")) or 0.0,
                    period=qp.get("period") or "ret_1y",
                    held_codes=held,
                    portfolio_db=pdb,
                )

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/tools/similar/{fund_code}", methods=["GET"])
    async def api_tools_similar(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            qp = request.query_params
            days = int(qp.get("days") or 365)
            limit = int(qp.get("limit") or 10)
            res = await anyio.to_thread.run_sync(
                lambda: find_similar_funds(code, days=days, limit=limit)
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)
