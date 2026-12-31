"""Fund search, screener, export, discovery (new/flows/founders/compare), and detail routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any
from urllib.parse import unquote

import anyio
from fon_mcp import _db as market_db
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from fonekstra._disclosures import (
    load_fund_disclosures_local,
    sync_fund_disclosures_live,
)
from fonekstra._discovery import (
    compare_funds_local,
    get_founders_summary,
    get_fund_flows,
    get_new_funds,
)
from fonekstra._exposure import find_funds_by_exposure, get_exposure_facets
from fonekstra._hydration import compute_open_and_closed_funds
from fonekstra._instruments import (
    get_instrument_detail,
    reconcile_instruments,
    resolve_unresolved_instruments,
    search_instruments,
)
from fonekstra._managers import get_manager_detail, list_portfolio_managers
from fonekstra._screener import (
    attach_report_exposures,
    export_screener_csv,
    get_fund_detail,
    load_holdings_history,
    screen_funds,
)
from fonekstra.routes._helpers import (
    error_response,
    opt_bool,
    opt_float,
    opt_int,
    opt_int_list,
    opt_str_list,
    parse_bool,
)

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService


def _screener_kwargs(qp: Any, service: FonekstraService) -> dict[str, Any]:
    return {
        "query": qp.get("q") or "",
        "scope": qp.get("scope"),
        "fund_type": qp.get("fund_type"),
        "category": qp.get("category"),
        "founder": qp.get("founder"),
        "risk_values": opt_int_list(qp.get("risk")),
        "min_aum": opt_float(qp.get("min_aum")),
        "max_aum": opt_float(qp.get("max_aum")),
        "min_investors": opt_int(qp.get("min_investors")),
        "min_age_years": opt_float(qp.get("min_age_years")),
        "stopaj": qp.get("stopaj"),
        "participation": opt_bool(qp.get("participation")),
        "free_fund": opt_bool(qp.get("free_fund")),
        "foreign": opt_bool(qp.get("foreign")),
        "index_fund": opt_bool(qp.get("index_fund")),
        "today_only": parse_bool(qp.get("today_only"), False),
        "tefas_status": qp.get("tefas_status"),
        "beat": opt_str_list(qp.get("beat")),
        "portfolio_db": None if service.security.is_locked() else service.portfolio_db,
        "sort_by": qp.get("sort_by") or "portfolio_size",
        "sort_desc": parse_bool(qp.get("sort_desc"), True),
    }


def register(mcp_server: Any, service: FonekstraService) -> None:
    # Static paths MUST be registered before /{fund_code}/* routes

    @mcp_server.custom_route("/api/v1/funds/search", methods=["GET"])
    async def api_funds_search(request: Request) -> JSONResponse:
        try:
            q = request.query_params.get("q") or ""
            limit = int(request.query_params.get("limit") or 25)
            items = await anyio.to_thread.run_sync(
                lambda: service.search_catalog_funds(q, limit=limit)
            )
            return JSONResponse({"funds": items, "count": len(items)})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/screener/export", methods=["GET"])
    async def api_funds_screener_export(request: Request) -> Response:
        try:
            kwargs = _screener_kwargs(request.query_params, service)
            csv_text = await anyio.to_thread.run_sync(lambda: export_screener_csv(**kwargs))
            return Response(
                content=csv_text.encode("utf-8-sig"),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": 'attachment; filename="fonekstra-fonlar.csv"'},
            )
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/screener", methods=["GET"])
    async def api_funds_screener(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            kwargs = _screener_kwargs(qp, service)
            limit = int(qp.get("limit") or 50)
            offset = int(qp.get("offset") or 0)
            inc_spark = parse_bool(qp.get("include_sparkline"), True)
            res = await anyio.to_thread.run_sync(
                lambda: screen_funds(
                    limit=limit,
                    offset=offset,
                    include_sparkline=inc_spark,
                    **kwargs,
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/new", methods=["GET"])
    async def api_funds_new(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: get_new_funds(
                    days=int(qp.get("days") or 90),
                    fund_type=qp.get("fund_type"),
                    limit=int(qp.get("limit") or 50),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/flows", methods=["GET"])
    async def api_funds_flows(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: get_fund_flows(
                    days=int(qp.get("days") or 30),
                    fund_type=qp.get("fund_type"),
                    direction=qp.get("direction") or "all",
                    limit=int(qp.get("limit") or 30),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/founders", methods=["GET"])
    async def api_funds_founders(request: Request) -> JSONResponse:
        try:
            ft = request.query_params.get("fund_type")
            res = await anyio.to_thread.run_sync(lambda: get_founders_summary(fund_type=ft))
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/compare", methods=["GET"])
    async def api_funds_compare(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            codes = opt_str_list(qp.get("codes")) or []
            days = int(qp.get("days") or 365)
            res = await anyio.to_thread.run_sync(
                lambda: compare_funds_local(codes, days=days)
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/by-exposure", methods=["GET"])
    async def api_funds_by_exposure(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: find_funds_by_exposure(
                    sector=qp.get("sector"),
                    country=qp.get("country"),
                    asset_class=qp.get("asset_class"),
                    instrument=qp.get("instrument"),
                    min_weight_pct=float(qp.get("min_weight_pct") or 1.0),
                    limit=int(qp.get("limit") or 30),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/managers", methods=["GET"])
    async def api_managers_list(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: list_portfolio_managers(
                    query=qp.get("q") or "",
                    sort_by=qp.get("sort_by") or "total_aum_tl",
                    sort_desc=parse_bool(qp.get("sort_desc"), True),
                    limit=int(qp.get("limit") or 100),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/managers/{manager_name}", methods=["GET"])
    async def api_manager_detail(request: Request) -> JSONResponse:
        try:
            name = unquote(str(request.path_params["manager_name"])).strip()
            res = await anyio.to_thread.run_sync(lambda: get_manager_detail(name))
            if res is None:
                return JSONResponse({"error": f"Yönetici bulunamadı: {name}"}, status_code=404)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/instruments/facets", methods=["GET"])
    async def api_instruments_facets(_request: Request) -> JSONResponse:
        try:
            return JSONResponse(await anyio.to_thread.run_sync(get_exposure_facets))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/instruments/search", methods=["GET"])
    async def api_instruments_search(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: search_instruments(
                    query=qp.get("q") or "",
                    asset_class=qp.get("asset_class"),
                    sector=qp.get("sector"),
                    limit=int(qp.get("limit") or 30),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/instruments/resolve", methods=["POST"])
    async def api_instruments_resolve(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            fc = (qp.get("fund_code") or "").strip().upper() or None
            lim = max(1, min(int(qp.get("limit") or 25), 60))
            res = await anyio.to_thread.run_sync(
                lambda: resolve_unresolved_instruments(
                    limit=lim,
                    fund_code=fc,
                    allow_network=True,
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/instruments/reconcile", methods=["POST"])
    async def api_reconcile_instruments(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            max_items = max(10, min(int(qp.get("limit") or 400), 1000))
            res = await anyio.to_thread.run_sync(
                lambda: reconcile_instruments(limit=max_items, allow_network=True)
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/instruments/{instrument_key}", methods=["GET"])
    async def api_instrument_detail(request: Request) -> JSONResponse:
        try:
            key = unquote(str(request.path_params["instrument_key"])).strip()
            inc_chart = parse_bool(request.query_params.get("include_chart"), True)

            def _load() -> dict[str, Any] | None:
                pf_funds: set[str] = set()
                if not service.security.is_locked():
                    try:
                        open_f, _closed, _ = compute_open_and_closed_funds(
                            service.portfolio_db.list_transactions()
                        )
                        pf_funds = set(open_f)
                    except Exception:
                        pass
                return get_instrument_detail(
                    key,
                    include_chart=inc_chart,
                    portfolio_funds=pf_funds,
                )

            res = await anyio.to_thread.run_sync(_load)
            if res is None:
                return JSONResponse({"error": f"Enstrüman bulunamadı: {key}"}, status_code=404)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    # Parameterized single-fund routes

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/price", methods=["GET"])
    async def api_fund_price_for_date(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            dt = str(request.query_params.get("date") or "").strip()
            if not dt:
                raise ValueError("date parametresi zorunludur (YYYY-MM-DD)")
            fetch_live = parse_bool(request.query_params.get("fetch_live"), True)
            res = await anyio.to_thread.run_sync(
                lambda: service.get_fund_price_for_date(code, dt, fetch_live=fetch_live)
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/detail", methods=["GET"])
    async def api_fund_detail(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            fetch_live = parse_bool(request.query_params.get("fetch_live"), True)
            res = await anyio.to_thread.run_sync(
                lambda: get_fund_detail(
                    service, code, fetch_live=fetch_live, with_report_exposures=True
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/disclosures", methods=["GET"])
    async def api_fund_disclosures(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            qp = request.query_params
            days = max(7, min(int(qp.get("days") or 180), 365))
            limit = max(1, min(int(qp.get("limit") or 25), 100))
            fetch_live = parse_bool(qp.get("fetch_live"), False)
            important_only = parse_bool(qp.get("important_only"), False)

            def _load() -> dict[str, Any]:
                if fetch_live:
                    return sync_fund_disclosures_live(
                        service,
                        code,
                        days_back=days,
                        limit=limit,
                        important_only=important_only,
                    )
                items = load_fund_disclosures_local(
                    code,
                    days_back=days,
                    limit=limit,
                    important_only=important_only,
                )
                return {
                    "fund_code": code,
                    "days_back": days,
                    "source": "local",
                    "count": len(items),
                    "disclosures": items,
                }

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/holdings/sync-history", methods=["POST"])
    async def api_fund_holdings_sync_history(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            months = max(1, min(int(request.query_params.get("months") or 6), 12))

            def _sync() -> dict[str, Any]:
                fetched = 0
                tool = service.market_tools()["get_fund_holdings"]
                for idx in range(months):
                    res = tool(code, report_index=idx)
                    if not isinstance(res, dict) or "error" in res:
                        break
                    if not res.get("holdings"):
                        break
                    fetched += 1
                history = attach_report_exposures(load_holdings_history(code, limit=12))
                return {
                    "fund_code": code,
                    "fetched": fetched,
                    "holdings_history": history,
                }

            return JSONResponse(await anyio.to_thread.run_sync(_sync))
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/holdings", methods=["GET"])
    async def api_fund_holdings(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            fetch_live = parse_bool(request.query_params.get("fetch_live"), True)

            def _load() -> dict[str, Any]:
                cached = market_db.holdings_report_latest(code)
                if cached is not None:
                    return cached
                if fetch_live:
                    return service.market_tools()["get_fund_holdings"](code)
                return {"fund_code": code, "holdings": [], "confidence": "missing"}

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return error_response(exc)
