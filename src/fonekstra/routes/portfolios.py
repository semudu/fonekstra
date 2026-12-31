"""Portfolio, transaction, benchmark, X-Ray, tax, IPS, journal, alert & watchlist routes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

import anyio
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from fonekstra._benchmarks import get_normalized_benchmark_series
from fonekstra.routes._helpers import error_response, opt_str, parse_bool, read_json

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService


def register(mcp_server: Any, service: FonekstraService) -> None:
    # ------------------------------------------------------------------
    # Portfolios
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/portfolios", methods=["GET"])
    async def api_list_portfolios(request: Request) -> JSONResponse:
        try:
            inc = parse_bool(request.query_params.get("include_archived"), False)
            items = await anyio.to_thread.run_sync(
                lambda: service.list_portfolios(include_archived=inc)
            )
            return JSONResponse({"portfolios": items, "count": len(items)})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/portfolios", methods=["POST"])
    async def api_create_portfolio(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            name = str(body.get("name") or "").strip()
            currency = str(body.get("currency") or "TRY").strip()
            description = str(body.get("description") or "").strip()
            item = await anyio.to_thread.run_sync(
                lambda: service.create_portfolio(name, currency=currency, description=description)
            )
            return JSONResponse(item, status_code=201)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/portfolios/{portfolio_id:int}", methods=["PATCH"])
    async def api_update_portfolio(request: Request) -> JSONResponse:
        try:
            pid = int(request.path_params["portfolio_id"])
            body = await read_json(request)

            def _update() -> dict[str, Any]:
                item = service.portfolio_db.update_portfolio(
                    pid,
                    name=body.get("name"),
                    description=body.get("description"),
                    currency=body.get("currency"),
                )
                service.security.seal_snapshot(service.portfolio_db)
                return item

            return JSONResponse(await anyio.to_thread.run_sync(_update))
        except Exception as exc:
            return error_response(exc)

    # ------------------------------------------------------------------
    # Summary, Benchmarks & X-Ray
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/summary", methods=["GET"])
    async def api_summary(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            data = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_summary(
                    opt_str(qp.get("portfolio")),
                    as_of_date=opt_str(qp.get("as_of_date")),
                    fetch_live=parse_bool(qp.get("fetch_live"), False),
                    include_lots=parse_bool(qp.get("include_lots"), True),
                )
            )
            return JSONResponse(data)
        except Exception as exc:
            return error_response(exc)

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
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/benchmarks", methods=["GET"])
    async def api_benchmarks(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            data = await anyio.to_thread.run_sync(
                lambda: service.compare_portfolio_benchmarks(
                    opt_str(qp.get("portfolio")),
                    start_date=opt_str(qp.get("start_date")),
                    end_date=opt_str(qp.get("end_date")),
                    refresh=parse_bool(qp.get("refresh"), False),
                    fetch_live=parse_bool(qp.get("fetch_live"), False),
                    include_series=True,
                )
            )
            return JSONResponse(data)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/xray", methods=["GET"])
    async def api_xray(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            data = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_xray(
                    opt_str(qp.get("portfolio")),
                    fetch_live=parse_bool(qp.get("fetch_live"), False),
                )
            )
            return JSONResponse(data)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/portfolio/scorecard", methods=["GET"])
    async def api_portfolio_scorecard(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            mode_val = (qp.get("mode") or "net").strip().lower()
            if mode_val not in ("net", "gross"):
                mode_val = "net"
            data = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_scorecard(
                    opt_str(qp.get("portfolio")),
                    mode=mode_val,
                    fetch_live=parse_bool(qp.get("fetch_live"), False),
                )
            )
            return JSONResponse(data)
        except Exception as exc:
            return error_response(exc)

    # ------------------------------------------------------------------
    # Transactions & CSV
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/transactions", methods=["GET"])
    async def api_list_transactions(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            items = await anyio.to_thread.run_sync(
                lambda: service.list_transactions(
                    portfolio=opt_str(qp.get("portfolio")),
                    fund_code=opt_str(qp.get("fund_code")),
                    start_date=opt_str(qp.get("start_date")),
                    end_date=opt_str(qp.get("end_date")),
                )
            )
            return JSONResponse({"transactions": items, "count": len(items)})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions", methods=["POST"])
    async def api_add_transaction(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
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
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions/{tx_id:int}", methods=["DELETE"])
    async def api_delete_transaction(request: Request) -> JSONResponse:
        try:
            tx_id = int(request.path_params["tx_id"])
            res = await anyio.to_thread.run_sync(lambda: service.delete_transaction(tx_id))
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions", methods=["DELETE"])
    async def api_clear_transactions(request: Request) -> JSONResponse:
        try:
            portfolio = opt_str(request.query_params.get("portfolio"))
            res = await anyio.to_thread.run_sync(lambda: service.clear_transactions(portfolio))
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions/import-csv", methods=["POST"])
    async def api_import_csv(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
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
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/transactions/export-csv", methods=["GET"])
    async def api_export_csv(request: Request) -> Response:
        try:
            portfolio = opt_str(request.query_params.get("portfolio"))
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
            return error_response(exc)

    # ------------------------------------------------------------------
    # Watchlist
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/watchlist", methods=["GET"])
    async def api_list_watchlist(_request: Request) -> JSONResponse:
        try:
            res = await anyio.to_thread.run_sync(service.list_watchlist)
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/watchlist", methods=["POST"])
    async def api_add_watchlist(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            code = str(body.get("fund_code") or "").strip().upper()
            notes = str(body.get("notes") or "")
            res = await anyio.to_thread.run_sync(lambda: service.add_watchlist(code, notes=notes))
            return JSONResponse(res, status_code=201)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/watchlist/{fund_code}", methods=["DELETE"])
    async def api_remove_watchlist(request: Request) -> JSONResponse:
        try:
            code = str(request.path_params["fund_code"]).strip().upper()
            res = await anyio.to_thread.run_sync(lambda: service.remove_watchlist(code))
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    # ------------------------------------------------------------------
    # Tax Rules & Overrides
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/tax", methods=["GET"])
    async def api_list_tax(request: Request) -> JSONResponse:
        try:
            portfolio = opt_str(request.query_params.get("portfolio"))
            data = await anyio.to_thread.run_sync(
                lambda: service.list_tax_rules(portfolio=portfolio)
            )
            return JSONResponse(data)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/tax/override", methods=["POST"])
    async def api_set_tax_override(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            fund_code = str(body.get("fund_code") or "").strip().upper()
            if not fund_code:
                raise ValueError("fund_code zorunludur")
            raw_rate = body.get("tax_rate_pct")
            rate = float(raw_rate) if raw_rate not in (None, "") else None
            portfolio = opt_str(body.get("portfolio"))
            reason = str(body.get("reason") or "")
            res = await anyio.to_thread.run_sync(
                lambda: service.set_tax_override(
                    fund_code, rate, portfolio=portfolio, reason=reason
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    # ------------------------------------------------------------------
    # IPS Strategy Rules
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/ips", methods=["GET"])
    async def api_get_ips(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            portfolio = opt_str(qp.get("portfolio"))
            fetch_live = parse_bool(qp.get("fetch_live"), False)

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
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/ips", methods=["POST"])
    async def api_upsert_ips(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            portfolio = opt_str(str(body.get("portfolio") or ""))
            if not portfolio:
                raise ValueError("portfolio zorunludur")
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_ips_rules(
                    portfolio,
                    action="set",
                    rule_type=str(body.get("rule_type") or "").strip(),
                    target_key=str(body.get("target_key") or "").strip(),
                    min_pct=float(body["min_pct"]) if body.get("min_pct") not in (None, "") else None,
                    target_pct=(
                        float(body["target_pct"]) if body.get("target_pct") not in (None, "") else None
                    ),
                    max_pct=float(body["max_pct"]) if body.get("max_pct") not in (None, "") else None,
                    notes=str(body.get("notes") or ""),
                )
            )
            return JSONResponse(res, status_code=201)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/ips/{rule_id:int}", methods=["DELETE"])
    async def api_delete_ips(request: Request) -> JSONResponse:
        try:
            rule_id = int(request.path_params["rule_id"])

            def _del() -> dict[str, Any]:
                removed = service.portfolio_db.delete_ips_rule(rule_id)
                if removed:
                    service.security.seal_snapshot(service.portfolio_db)
                return {"rule_id": rule_id, "removed": removed}

            return JSONResponse(await anyio.to_thread.run_sync(_del))
        except Exception as exc:
            return error_response(exc)

    # ------------------------------------------------------------------
    # Decision Journal & Alerts
    # ------------------------------------------------------------------

    @mcp_server.custom_route("/api/v1/journal", methods=["GET"])
    async def api_list_journal(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_journal(
                    action="list",
                    portfolio=opt_str(qp.get("portfolio")),
                    fund_code=opt_str(qp.get("fund_code")),
                    limit=int(qp.get("limit") or 50),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/journal", methods=["POST"])
    async def api_add_journal(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_journal(
                    action="add",
                    portfolio=opt_str(body.get("portfolio")),
                    title=str(body.get("title") or ""),
                    fund_code=opt_str(body.get("fund_code")),
                    decision_type=str(body.get("decision_type") or "NOTE"),
                    rationale=str(body.get("rationale") or ""),
                    entry_date=opt_str(body.get("entry_date")),
                    expected_review_date=opt_str(body.get("expected_review_date")),
                )
            )
            return JSONResponse(res, status_code=201)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/journal/{entry_id:int}", methods=["PATCH"])
    async def api_update_journal_outcome(request: Request) -> JSONResponse:
        try:
            entry_id = int(request.path_params["entry_id"])
            body = await read_json(request)
            res = await anyio.to_thread.run_sync(
                lambda: service.manage_journal(
                    action="update_outcome",
                    entry_id=entry_id,
                    outcome_notes=str(body.get("outcome_notes") or ""),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/alerts/seen", methods=["POST"])
    async def api_alerts_seen(request: Request) -> JSONResponse:
        try:
            body = await read_json(request)
            ids = body.get("ids")
            if not isinstance(ids, list):
                raise ValueError("ids bir liste olmalıdır")
            kept = await anyio.to_thread.run_sync(lambda: service.mark_alerts_seen(ids))
            return JSONResponse({"seen_ids": kept})
        except Exception as exc:
            return error_response(exc)

    @mcp_server.custom_route("/api/v1/alerts", methods=["GET"])
    async def api_alerts(request: Request) -> JSONResponse:
        try:
            qp = request.query_params
            res = await anyio.to_thread.run_sync(
                lambda: service.get_portfolio_alerts(
                    opt_str(qp.get("portfolio")),
                    days_back=int(qp.get("days_back") or 45),
                    fetch_live=parse_bool(qp.get("fetch_live"), False),
                )
            )
            return JSONResponse(res)
        except Exception as exc:
            return error_response(exc)
