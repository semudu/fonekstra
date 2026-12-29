"""REST API (/api/v1/*) + static SPA serving alongside unified MCP (/mcp)."""

from __future__ import annotations

import json
import logging
import mimetypes
import tempfile
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import anyio
from fon_mcp import create_http_app
from starlette.applications import Starlette
from starlette.middleware.cors import CORSMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from fonekstra._activity import (
    get_data_sources_summary,
    get_recent_logs,
    get_telemetry_overview,
    install_activity_handler,
)
from fonekstra._benchmarks import get_normalized_benchmark_series
from fonekstra._screener import get_fund_detail, screen_funds
from fonekstra._service import FonekstraService
from fonekstra.mcp_tools import create_fonekstra_mcp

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


def _parse_bool(raw: str | None, default: bool = False) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "evet", "on"}


def _opt_str(raw: str | None) -> str | None:
    if raw is None:
        return None
    val = raw.strip()
    return val if val and val.lower() not in {"all", "tumu"} else None


async def _read_json(request: Request) -> dict[str, Any]:
    raw = await request.body()
    if not raw.strip():
        return {}
    parsed = json.loads(raw)
    if not isinstance(parsed, dict):
        raise ValueError("JSON object expected")
    return parsed


def _error_response(exc: Exception) -> JSONResponse:
    if isinstance(exc, ValueError):
        msg = str(exc)
        status = 404 if "bulunamadı" in msg.lower() else 400
        return JSONResponse({"error": msg}, status_code=status)
    logger.exception("Web API error: %s", exc)
    return JSONResponse({"error": str(exc)}, status_code=500)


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

    # ------------------------------------------------------------------
    # Portfolios
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/portfolios", methods=["GET"])
    async def api_list_portfolios(request: Request) -> JSONResponse:
        try:
            inc = _parse_bool(request.query_params.get("include_archived"), False)
            items = await anyio.to_thread.run_sync(
                lambda: service.list_portfolios(include_archived=inc)
            )
            return JSONResponse({"portfolios": items, "count": len(items)})
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/portfolios", methods=["POST"])
    async def api_create_portfolio(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            name = str(body.get("name") or "").strip()
            currency = str(body.get("currency") or "TRY").strip()
            description = str(body.get("description") or "").strip()
            item = await anyio.to_thread.run_sync(
                lambda: service.create_portfolio(name, currency=currency, description=description)
            )
            return JSONResponse(item, status_code=201)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/portfolios/{portfolio_id:int}", methods=["PATCH"])
    async def api_update_portfolio(request: Request) -> JSONResponse:
        try:
            pid = int(request.path_params["portfolio_id"])
            body = await _read_json(request)
            item = await anyio.to_thread.run_sync(
                lambda: service.portfolio_db.update_portfolio(
                    pid,
                    name=body.get("name"),
                    description=body.get("description"),
                    currency=body.get("currency"),
                )
            )
            return JSONResponse(item)
        except Exception as exc:
            return _error_response(exc)

    # ------------------------------------------------------------------
    # Summary, Benchmarks & X-Ray
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/summary", methods=["GET"])
    async def api_summary(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            portfolio = _opt_str(qp.get("portfolio"))
            as_of_date = _opt_str(qp.get("as_of_date"))
            fetch_live = _parse_bool(qp.get("fetch_live"), False)
            include_lots = _parse_bool(qp.get("include_lots"), True)
            data = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_summary(
                    portfolio,
                    as_of_date=as_of_date,
                    fetch_live=fetch_live,
                    include_lots=include_lots,
                )
            )
            return JSONResponse(data)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/benchmarks", methods=["GET"])
    async def api_benchmarks(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            portfolio = _opt_str(qp.get("portfolio"))
            start_date = _opt_str(qp.get("start_date"))
            end_date = _opt_str(qp.get("end_date"))
            refresh = _parse_bool(qp.get("refresh"), False)
            fetch_live = _parse_bool(qp.get("fetch_live"), False)
            data = await anyio.to_thread.run_sync(
                lambda: service.compare_portfolio_benchmarks(
                    portfolio,
                    start_date=start_date,
                    end_date=end_date,
                    refresh=refresh,
                    fetch_live=fetch_live,
                    include_series=True,
                )
            )
            return JSONResponse(data)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/xray", methods=["GET"])
    async def api_xray(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            portfolio = _opt_str(qp.get("portfolio"))
            fetch_live = _parse_bool(qp.get("fetch_live"), False)
            data = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_xray(portfolio, fetch_live=fetch_live)
            )
            return JSONResponse(data)
        except Exception as exc:
            return _error_response(exc)

    # ------------------------------------------------------------------
    # Transactions & CSV
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/transactions", methods=["GET"])
    async def api_list_transactions(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            items = await anyio.to_thread.run_sync(
                lambda: service.list_transactions(
                    portfolio=_opt_str(qp.get("portfolio")),
                    fund_code=_opt_str(qp.get("fund_code")),
                    start_date=_opt_str(qp.get("start_date")),
                    end_date=_opt_str(qp.get("end_date")),
                )
            )
            return JSONResponse({"transactions": items, "count": len(items)})
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions", methods=["POST"])
    async def api_add_transaction(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            portfolio = body.get("portfolio")
            if not portfolio:
                raise ValueError("portfolio zorunludur")
            raw_override = body.get("tax_rate_override")
            tax_ovr = float(raw_override) if raw_override not in (None, "") else None
            tx = await anyio.to_thread.run_sync(
                lambda: service.record_transaction(
                    portfolio,
                    str(body.get("fund_code") or ""),
                    str(body.get("tx_type") or "BUY"),
                    str(body.get("tx_date") or ""),
                    float(body.get("units") or 0),
                    float(body.get("unit_price") or 0),
                    fee_tl=float(body.get("fee_tl") or 0),
                    tax_rate_override=tax_ovr,
                    notes=str(body.get("notes") or ""),
                    external_ref=body.get("external_ref"),
                )
            )
            return JSONResponse(tx, status_code=201)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions/{tx_id:int}", methods=["DELETE"])
    async def api_delete_transaction(request: Request) -> JSONResponse:
        try:
            tx_id = int(request.path_params["tx_id"])
            res = await anyio.to_thread.run_sync(lambda: service.delete_transaction(tx_id))
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions", methods=["DELETE"])
    async def api_clear_transactions(request: Request) -> JSONResponse:
        try:
            portfolio = _opt_str(request.query_params.get("portfolio"))

            def _clear() -> dict[str, Any]:
                pid = (
                    int(service._resolve_portfolio(portfolio)["id"])
                    if portfolio is not None
                    else None
                )
                deleted = service.portfolio_db.clear_transactions(portfolio_id=pid)
                return {"portfolio": portfolio or "ALL", "deleted": deleted}

            return JSONResponse(await anyio.to_thread.run_sync(_clear))
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions/import-csv", methods=["POST"])
    async def api_import_csv(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            csv_text = str(body.get("csv_text") or "")
            if not csv_text.strip():
                raise ValueError("csv_text boş olamaz")
            default_pf = (
                str(body.get("default_portfolio") or "Ana Portföy").strip() or "Ana Portföy"
            )
            dry_run = bool(body.get("dry_run", True))
            dedupe = bool(body.get("dedupe", True))
            res = await anyio.to_thread.run_sync(
                lambda: service.import_csv(
                    csv_text,
                    default_portfolio=default_pf,
                    dry_run=dry_run,
                    dedupe=dedupe,
                )
            )
            if not dry_run and res.get("imported", 0) > 0:
                service.hydrator.start(include_backfill=True)
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions/export-csv", methods=["GET"])
    async def api_export_csv(request: Request) -> Response:
        try:
            portfolio = _opt_str(request.query_params.get("portfolio"))
            csv_text = await anyio.to_thread.run_sync(
                lambda: service.export_csv(portfolio=portfolio)
            )
            filename = f"fonekstra-{portfolio}.csv" if portfolio else "fonekstra-islemler.csv"
            safe_name = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in filename)
            return Response(
                content=csv_text.encode("utf-8-sig"),
                media_type="text/csv; charset=utf-8",
                headers={"Content-Disposition": f'attachment; filename="{safe_name}"'},
            )
        except Exception as exc:
            return _error_response(exc)

    # ------------------------------------------------------------------
    # Tax Rules & Overrides
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/tax", methods=["GET"])
    async def api_list_tax(request: Request) -> JSONResponse:
        try:
            portfolio = _opt_str(request.query_params.get("portfolio"))
            data = await anyio.to_thread.run_sync(
                lambda: service.list_tax_rules(portfolio=portfolio)
            )
            return JSONResponse(data)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/tax/override", methods=["POST"])
    async def api_set_tax_override(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            fund_code = str(body.get("fund_code") or "").strip().upper()
            if not fund_code:
                raise ValueError("fund_code zorunludur")
            raw_rate = body.get("tax_rate_pct")
            rate = float(raw_rate) if raw_rate not in (None, "") else None
            portfolio = _opt_str(body.get("portfolio"))
            reason = str(body.get("reason") or "")
            res = await anyio.to_thread.run_sync(
                lambda: service.set_tax_override(
                    fund_code, rate, portfolio=portfolio, reason=reason
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    # ------------------------------------------------------------------
    # IPS Strategy Rules
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/ips", methods=["GET"])
    async def api_get_ips(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            portfolio = _opt_str(qp.get("portfolio"))
            fetch_live = _parse_bool(qp.get("fetch_live"), False)

            def _load() -> dict[str, Any]:
                if not portfolio:
                    all_pfs = service.list_portfolios()
                    if not all_pfs:
                        return {"portfolio": None, "rules": [], "compliance": None}
                    pf_name = str(all_pfs[0]["name"])
                else:
                    pf_name = portfolio
                rules_res = service.manage_ips_rules(pf_name, action="list")
                comp_res = service.check_ips_compliance(pf_name, fetch_live=fetch_live)
                return {
                    "portfolio": rules_res["portfolio"],
                    "rules": rules_res["rules"],
                    "compliance": comp_res,
                }

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/ips", methods=["POST"])
    async def api_upsert_ips(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            portfolio = _opt_str(str(body.get("portfolio") or ""))
            if not portfolio:
                raise ValueError("portfolio zorunludur")
            rule_type = str(body.get("rule_type") or "").strip()
            target_key = str(body.get("target_key") or "").strip()
            min_pct = float(body["min_pct"]) if body.get("min_pct") not in (None, "") else None
            target_pct = (
                float(body["target_pct"]) if body.get("target_pct") not in (None, "") else None
            )
            max_pct = float(body["max_pct"]) if body.get("max_pct") not in (None, "") else None
            notes = str(body.get("notes") or "")
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_ips_rules(
                    portfolio,
                    action="set",
                    rule_type=rule_type,
                    target_key=target_key,
                    min_pct=min_pct,
                    target_pct=target_pct,
                    max_pct=max_pct,
                    notes=notes,
                )
            )
            return JSONResponse(res, status_code=201)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/ips/{rule_id:int}", methods=["DELETE"])
    async def api_delete_ips(request: Request) -> JSONResponse:
        try:
            rule_id = int(request.path_params["rule_id"])
            removed = await anyio.to_thread.run_sync(
                lambda: service.portfolio_db.delete_ips_rule(rule_id)
            )
            return JSONResponse({"rule_id": rule_id, "removed": removed})
        except Exception as exc:
            return _error_response(exc)

    # ------------------------------------------------------------------
    # Decision Journal
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/journal", methods=["GET"])
    async def api_list_journal(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            limit = int(qp.get("limit") or 50)
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_journal(
                    action="list",
                    portfolio=_opt_str(qp.get("portfolio")),
                    fund_code=_opt_str(qp.get("fund_code")),
                    limit=limit,
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/journal", methods=["POST"])
    async def api_add_journal(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_journal(
                    action="add",
                    portfolio=_opt_str(body.get("portfolio")),
                    title=str(body.get("title") or ""),
                    fund_code=_opt_str(body.get("fund_code")),
                    decision_type=str(body.get("decision_type") or "NOTE"),
                    rationale=str(body.get("rationale") or ""),
                    entry_date=_opt_str(body.get("entry_date")),
                    expected_review_date=_opt_str(body.get("expected_review_date")),
                )
            )
            return JSONResponse(res, status_code=201)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/journal/{entry_id:int}", methods=["PATCH"])
    async def api_update_journal_outcome(request: Request) -> JSONResponse:
        try:
            entry_id = int(request.path_params["entry_id"])
            body = await _read_json(request)
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_journal(
                    action="update_outcome",
                    entry_id=entry_id,
                    outcome_notes=str(body.get("outcome_notes") or ""),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    # ------------------------------------------------------------------
    # Alerts, System & Portable Market Warehouse
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/alerts", methods=["GET"])
    async def api_alerts(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            portfolio = _opt_str(qp.get("portfolio"))
            days_back = int(qp.get("days_back") or 30)
            res = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_alerts(portfolio, days_back=days_back)
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/system", methods=["GET"])
    async def api_system(_request: Request) -> JSONResponse:
        try:
            res = await anyio.to_thread.run_sync(service.get_system_status)
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/hydration/status", methods=["GET"])
    async def api_hydration_status(_request: Request) -> JSONResponse:
        try:
            res = await anyio.to_thread.run_sync(service.hydrator.status)
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/hydration/start", methods=["POST"])
    async def api_hydration_start(request: Request) -> JSONResponse:
        try:
            body = await _read_json(request)
            include_backfill = bool(body.get("include_backfill", True))
            res = await anyio.to_thread.run_sync(
                lambda: service.hydrator.start(include_backfill=include_backfill)
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/activity", methods=["GET"])
    async def api_activity(request: Request) -> JSONResponse:
        try:
            limit = int(request.query_params.get("limit") or 120)

            def _load() -> dict[str, Any]:
                return {
                    "logs": get_recent_logs(limit=limit),
                    "sources": get_data_sources_summary(service),
                    "hydration": service.hydrator.status(),
                    "telemetry": get_telemetry_overview(
                        service, uptime_seconds=time.monotonic() - started_at
                    ),
                }

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return _error_response(exc)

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
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/price", methods=["GET"])
    async def api_fund_price_for_date(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            dt = str(request.query_params.get("date") or "").strip()
            if not dt:
                raise ValueError("date parametresi zorunludur (YYYY-MM-DD)")
            fetch_live = _parse_bool(request.query_params.get("fetch_live"), True)
            res = await anyio.to_thread.run_sync(
                lambda: service.get_fund_price_for_date(code, dt, fetch_live=fetch_live)
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/screener", methods=["GET"])
    async def api_funds_screener(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            min_aum_raw = qp.get("min_aum")
            min_aum = float(min_aum_raw) if min_aum_raw not in (None, "") else None
            res = await anyio.to_thread.run_sync(
                lambda: screen_funds(
                    qp.get("q") or "",
                    fund_type=qp.get("fund_type"),
                    founder=qp.get("founder"),
                    min_aum=min_aum,
                    sort_by=qp.get("sort_by") or "portfolio_size",
                    sort_desc=_parse_bool(qp.get("sort_desc"), True),
                    limit=int(qp.get("limit") or 50),
                    offset=int(qp.get("offset") or 0),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/detail", methods=["GET"])
    async def api_fund_detail(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            fetch_live = _parse_bool(request.query_params.get("fetch_live"), True)
            res = await anyio.to_thread.run_sync(
                lambda: get_fund_detail(service, code, fetch_live=fetch_live)
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/funds/{fund_code}/holdings", methods=["GET"])
    async def api_fund_holdings(request: Request) -> JSONResponse:
        try:
            from fon_mcp import _db as market_db

            code = str(request.path_params["fund_code"]).strip().upper()
            fetch_live = _parse_bool(request.query_params.get("fetch_live"), True)

            def _load() -> dict[str, Any]:
                cached = market_db.holdings_report_latest(code)
                if cached is not None:
                    return cached
                if fetch_live:
                    return service._market_tools()["get_fund_holdings"](code)
                return {"fund_code": code, "holdings": [], "confidence": "missing"}

            return JSONResponse(await anyio.to_thread.run_sync(_load))
        except Exception as exc:
            return _error_response(exc)

    @mcp_server.custom_route("/api/v1/benchmarks/series", methods=["GET"])
    async def api_benchmarks_series(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            start_date = str(qp.get("start_date") or "").strip()
            end_date = str(qp.get("end_date") or "").strip()
            if not start_date or not end_date:
                raise ValueError("start_date ve end_date zorunludur")
            res = await anyio.to_thread.run_sync(
                lambda: get_normalized_benchmark_series(service.portfolio_db, start_date, end_date)
            )
            return JSONResponse(res)
        except Exception as exc:
            return _error_response(exc)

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
            return _error_response(exc)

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
            return _error_response(exc)

    # ------------------------------------------------------------------
    # Build Starlette app with MCP + CORS + SPA static fallback
    # ------------------------------------------------------------------

    app = create_http_app(
        service.market_engine,
        mcp_server=mcp_server,
        start_sync=start_sync,
        run_warmup=run_warmup,
    )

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
                return FileResponse(candidate, media_type=media_type)
        return FileResponse(index_file, media_type="text/html; charset=utf-8")

    app.router.routes.append(Route("/", _serve_spa, methods=["GET"]))
    app.router.routes.append(Route("/{full_path:path}", _serve_spa, methods=["GET"]))

    orig_lifespan = app.router.lifespan_context

    @asynccontextmanager
    async def _combined_lifespan(starlette_app: Starlette) -> AsyncIterator[None]:
        service.portfolio_db.open()
        try:
            async with orig_lifespan(starlette_app):
                yield
        finally:
            service.portfolio_db.close()

    app.router.lifespan_context = _combined_lifespan
    return app
