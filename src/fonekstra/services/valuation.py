"""Portfolio valuation, FIFO summary enrichment, breakdown, calendar years, benchmarks & X-Ray."""

from __future__ import annotations

import logging
import threading
import time
from bisect import bisect_right
from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

from fonekstra._benchmarks import (
    compare_vs_benchmarks,
    get_normalized_benchmark_series,
    sync_benchmarks,
)
from fonekstra._fifo import classify_fund_for_tax, compute_fund_fifo
from fonekstra._fund_classifier import (
    classify_category,
    derive_flags,
    macro_asset_bucket,
)
from fonekstra._metrics import compute_twr_series, compute_xirr
from fonekstra._screener import _parse_alloc_assets, fetch_sparklines_1y
from fonekstra._splits import to_current_units
from fonekstra._xray import build_portfolio_xray, evaluate_ips_rules
from fonekstra.services.market_queries import (
    build_bulk_price_lookup,
    bulk_fund_meta,
    bulk_latest_prices,
    get_latest_price,
)

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.RLock()
_SUMMARY_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_BENCH_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_VALUATION_CACHE_TTL_S = 120.0


def _portfolio_cache_rev(service: FonekstraService, txs: list[dict[str, Any]]) -> tuple[Any, ...]:
    """Cheap revision key that invalidates immediately on any tx, tax override, or DB change."""
    tx_len = len(txs)
    last_id = int(txs[-1].get("id") or 0) if txs else 0
    last_dt = str(txs[-1].get("tx_date") or "")[:10] if txs else ""
    ovr = service.portfolio_db.list_tax_overrides()
    ovr_sig = tuple((o["portfolio_id"], o["fund_code"], o["tax_rate_pct"]) for o in ovr)
    return (id(service.portfolio_db), tx_len, last_id, last_dt, ovr_sig)


def _load_position_changes_and_allocs(
    open_codes: list[str],
) -> tuple[
    dict[str, tuple[float | None, float | None, float | None, str | None]],
    dict[str, dict[str, float]],
    str | None,
]:
    """Fetch 1D/1W/1M % changes, latest price date, and ``allocation_cache`` for *open_codes*."""
    changes: dict[str, tuple[float | None, float | None, float | None, str | None]] = {}
    allocs: dict[str, dict[str, float]] = {}
    market_latest_date: str | None = None
    if not open_codes:
        return changes, allocs, market_latest_date
    try:
        with market_db.cursor() as con:
            md_row = con.execute(
                "SELECT COALESCE((SELECT CAST(MAX(latest_date) AS VARCHAR) FROM fund_catalog), "
                "(SELECT CAST(MAX(date) AS VARCHAR) FROM price_cache))"
            ).fetchone()
            if md_row and md_row[0]:
                market_latest_date = str(md_row[0])[:10]
            ph = ",".join("?" for _ in open_codes)
            # Pull only the recent ~60-day window for open funds (a few hundred rows vs 2M scan)
            cutoff = (
                date.fromisoformat(market_latest_date) - timedelta(days=60)
                if market_latest_date
                else date.today() - timedelta(days=60)
            ).isoformat()
            rows = con.execute(
                f"""
                SELECT fund_code, CAST(date AS VARCHAR) AS d, price
                FROM price_adj
                WHERE fund_code IN ({ph})
                  AND date >= CAST(? AS DATE)
                  AND price IS NOT NULL AND price > 0
                ORDER BY fund_code, date ASC
                """,
                [*open_codes, cutoff],
            ).fetchall()

            by_code: dict[str, tuple[list[str], list[float]]] = {}
            for code, ds, px in rows:
                cu = str(code).upper()
                pair = by_code.get(cu)
                if pair is None:
                    pair = ([], [])
                    by_code[cu] = pair
                pair[0].append(str(ds)[:10])
                pair[1].append(float(px))

            for cu, (dates, prices) in by_code.items():
                if not dates:
                    continue
                max_dt_str = dates[-1]
                p_last = prices[-1]
                p_prev = prices[-2] if len(prices) >= 2 else None
                max_dt = date.fromisoformat(max_dt_str)
                cut_1w = (max_dt - timedelta(days=7)).isoformat()
                cut_1m = (max_dt - timedelta(days=30)).isoformat()
                idx_1w = bisect_right(dates, cut_1w) - 1
                idx_1m = bisect_right(dates, cut_1m) - 1
                p_1w = prices[idx_1w] if idx_1w >= 0 else None
                p_1m = prices[idx_1m] if idx_1m >= 0 else None
                d1 = round((p_last / p_prev - 1.0) * 100.0, 2) if p_prev and p_prev > 0 else None
                w1 = round((p_last / p_1w - 1.0) * 100.0, 2) if p_1w and p_1w > 0 else None
                m1 = round((p_last / p_1m - 1.0) * 100.0, 2) if p_1m and p_1m > 0 else None
                changes[cu] = (d1, w1, m1, max_dt_str)

            a_rows = con.execute(
                f"""
                SELECT fund_code, ARG_MAX(asset_json, date)
                FROM allocation_cache
                WHERE fund_code IN ({ph})
                GROUP BY fund_code
                """,
                open_codes,
            ).fetchall()
            for code, aj in a_rows:
                parsed = _parse_alloc_assets(aj)
                if parsed:
                    allocs[str(code).upper()] = parsed
    except Exception as exc:
        logger.debug("Open position changes/allocs lookup failed: %s", exc)
    return changes, allocs, market_latest_date


def compute_portfolio_breakdown(
    open_positions: list[dict[str, Any]],
    allocs_by_fund: dict[str, dict[str, float]] | None = None,
) -> dict[str, Any]:
    """Group open positions by category, macro asset class, and participation share."""
    total_mv = sum(float(p.get("market_value_tl") or 0.0) for p in open_positions)
    if total_mv <= 0:
        return {"by_category": [], "by_asset_class": [], "participation_pct": 0.0}

    by_cat: dict[str, float] = {}
    by_asset: dict[str, float] = {}
    participation_mv = 0.0
    alloc_map = allocs_by_fund or {}

    for p in open_positions:
        mv = float(p.get("market_value_tl") or 0.0)
        if mv <= 0:
            continue
        code = str(p.get("fund_code") or "").upper()
        cat_label = str(p.get("category_label") or "Diğer")
        by_cat[cat_label] = by_cat.get(cat_label, 0.0) + mv

        if p.get("is_participation"):
            participation_mv += mv

        fund_alloc = alloc_map.get(code)
        if fund_alloc:
            total_w = sum(fund_alloc.values()) or 100.0
            for ac, w in fund_alloc.items():
                bucket = macro_asset_bucket(ac)
                by_asset[bucket] = by_asset.get(bucket, 0.0) + mv * (w / total_w)
        else:
            by_asset[cat_label] = by_asset.get(cat_label, 0.0) + mv

    cat_rows = [
        {"label": k, "value_tl": round(v, 2), "pct": round(v / total_mv * 100.0, 2)}
        for k, v in sorted(by_cat.items(), key=lambda kv: kv[1], reverse=True)
    ]
    asset_rows = [
        {"label": k, "value_tl": round(v, 2), "pct": round(v / total_mv * 100.0, 2)}
        for k, v in sorted(by_asset.items(), key=lambda kv: kv[1], reverse=True)
    ]
    return {
        "by_category": cat_rows,
        "by_asset_class": asset_rows,
        "participation_pct": round(participation_mv / total_mv * 100.0, 2),
    }


def compute_calendar_year_returns(
    txs: list[dict[str, Any]],
    bulk_lookup: Callable[[str, str], float | None],
    as_of_date: str,
) -> list[dict[str, Any]]:
    """Compute per-calendar-year value change (TL gain & Modified Dietz-like %) from transactions."""
    if not txs:
        return []
    first_year = int(str(txs[0]["tx_date"])[:4])
    last_year = int(as_of_date[:4])
    if first_year > last_year:
        return []

    tx_sorted = sorted(txs, key=lambda t: (str(t["tx_date"])[:10], int(t.get("id") or 0)))
    all_codes = sorted({str(t["fund_code"]).upper() for t in tx_sorted})

    def _portfolio_value_on(d_str: str) -> tuple[float, bool]:
        qty: dict[str, float] = {}
        last_tx_px: dict[str, float] = {}
        for t in tx_sorted:
            if str(t["tx_date"])[:10] > d_str:
                break
            c = str(t["fund_code"]).upper()
            u = float(t["units"])
            up = float(t["unit_price"])
            if up > 0:
                last_tx_px[c] = up
            qty[c] = qty.get(c, 0.0) + (u if str(t["tx_type"]).upper() == "BUY" else -u)
        total = 0.0
        used_fallback = False
        for c in all_codes:
            q = qty.get(c, 0.0)
            if q <= 1e-6:
                continue
            px = bulk_lookup(c, d_str)
            if px is None or px <= 0:
                fb = last_tx_px.get(c)
                if fb is not None and fb > 0:
                    px = fb
                    used_fallback = True
            if px is not None and px > 0:
                total += q * px
        return total, used_fallback

    results: list[dict[str, Any]] = []
    for yr in range(first_year, last_year + 1):
        start_cut = f"{yr - 1}-12-31"
        end_cut = as_of_date[:10] if yr == last_year else f"{yr}-12-31"
        if yr > first_year:
            v_start, fb_s = _portfolio_value_on(start_cut)
        else:
            v_start, fb_s = 0.0, False
        v_end, fb_e = _portfolio_value_on(end_cut)
        net_flow = 0.0
        for t in tx_sorted:
            td = str(t["tx_date"])[:10]
            if f"{yr}-01-01" <= td <= end_cut:
                amt = float(t["units"]) * float(t["unit_price"])
                fee = float(t.get("fee_tl") or 0.0)
                if str(t["tx_type"]).upper() == "BUY":
                    net_flow += amt + fee
                else:
                    net_flow -= amt - fee
        if v_start == 0.0 and v_end == 0.0 and abs(net_flow) < 1.0:
            continue
        gain_tl = round(v_end - v_start - net_flow, 2)
        denom = v_start + max(0.0, net_flow)
        ret_pct = round(gain_tl / denom * 100.0, 2) if denom > 1.0 else None
        results.append(
            {
                "year": yr,
                "in_progress": yr == last_year,
                "start_value_tl": round(v_start, 2),
                "net_flow_tl": round(net_flow, 2),
                "end_value_tl": round(v_end, 2),
                "gain_tl": gain_tl,
                "return_pct": ret_pct,
                "price_estimated": bool(fb_s or fb_e),
            }
        )
    return results


def get_portfolio_summary(
    service: FonekstraService,
    portfolio: int | str | None = None,
    *,
    as_of_date: str | None = None,
    fetch_live: bool = True,
    include_lots: bool = False,
) -> dict[str, Any]:
    """Compute portfolio valuation, FIFO gross/net P&L, estimated stopaj, XIRR, and breakdown."""
    as_of_str = (as_of_date or date.today().isoformat())[:10]
    as_of_dt = date.fromisoformat(as_of_str)

    if portfolio is not None:
        pf = service.resolve_portfolio(portfolio)
        txs = to_current_units(
            service.portfolio_db.list_transactions(portfolio_id=int(pf["id"]), end_date=as_of_str)
        )
        scope_name = pf["name"]
        scope_pid = int(pf["id"])
    else:
        txs = to_current_units(service.portfolio_db.list_transactions(end_date=as_of_str))
        scope_name = "Tüm Portföyler"
        scope_pid = 0

    if not txs:
        return {
            "portfolio": scope_name,
            "portfolio_id": scope_pid,
            "as_of_date": as_of_str,
            "total_cost_basis_tl": 0.0,
            "total_market_value_tl": 0.0,
            "net_cash_invested_tl": 0.0,
            "unrealized_gross_pnl_tl": 0.0,
            "unrealized_gross_return_pct": 0.0,
            "estimated_tax_tl": 0.0,
            "unrealized_net_pnl_tl": 0.0,
            "unrealized_net_return_pct": 0.0,
            "realized_gross_pnl_tl": 0.0,
            "realized_tax_tl": 0.0,
            "realized_net_pnl_tl": 0.0,
            "total_fees_tl": 0.0,
            "total_gross_pnl_tl": 0.0,
            "total_net_pnl_tl": 0.0,
            "xirr_gross_pct": None,
            "xirr_net_pct": None,
            "open_positions_count": 0,
            "closed_positions_count": 0,
            "missing_price_funds": [],
            "breakdown": {"by_category": [], "by_asset_class": [], "participation_pct": 0.0},
            "period_kpis": {
                "day": {"pnl_tl": 0.0, "return_pct": None},
                "week": {"pnl_tl": 0.0, "return_pct": None},
                "month": {"pnl_tl": 0.0, "return_pct": None},
            },
            "positions": [],
        }

    cache_key: tuple[Any, ...] | None = None
    if not fetch_live:
        cache_key = (scope_pid, as_of_str, bool(include_lots), _portfolio_cache_rev(service, txs))
        now_m = time.monotonic()
        with _CACHE_LOCK:
            hit = _SUMMARY_CACHE.get(cache_key)
            if hit is not None and (now_m - hit[0]) < _VALUATION_CACHE_TTL_S:
                return hit[1]

    groups: dict[tuple[int, str], list[dict[str, Any]]] = {}
    open_codes: set[str] = set()
    all_codes: set[str] = set()
    for tx in txs:
        code = str(tx["fund_code"]).upper()
        key = (int(tx["portfolio_id"]), code)
        groups.setdefault(key, []).append(tx)
        all_codes.add(code)

    for (_pid, code), grp_txs in groups.items():
        net_qty = sum(
            float(t["units"]) if str(t["tx_type"]).upper() == "BUY" else -float(t["units"])
            for t in grp_txs
        )
        if net_qty > 1e-6:
            open_codes.add(code)

    open_list = sorted(open_codes)
    price_cache_mem: dict[str, float | None] = dict(bulk_latest_prices(open_list))
    meta_cache_mem: dict[str, dict[str, Any] | None] = dict(bulk_fund_meta(list(all_codes)))

    if fetch_live and open_codes:
        missing_open_prices = [c for c in open_codes if not price_cache_mem.get(c)]
        if len(missing_open_prices) > 1:
            try:
                service.market_engine.sync.run_once(mode="tail")
                price_cache_mem.update(bulk_latest_prices(missing_open_prices))
            except Exception as exc:
                logger.debug("Bulk tail refresh skipped: %s", exc)
        for code in open_list:
            if not price_cache_mem.get(code):
                price_cache_mem[code] = get_latest_price(code, fetch_live=True)
            meta_existing = meta_cache_mem.get(code)
            if not meta_existing or "management_fee_annual" not in meta_existing:
                fetched = service.get_fund_meta(code, fetch_live=True)
                if fetched:
                    meta_cache_mem[code] = fetched

    changes_map, allocs_map, market_latest_date = _load_position_changes_and_allocs(open_list)
    spark_map = fetch_sparklines_1y(open_list, as_of_str, max_points=24) if open_list else {}

    tax_resolve = service.portfolio_db.build_tax_resolver()
    fund_agg: dict[str, dict[str, Any]] = {}
    for (pid, code), grp_txs in groups.items():
        meta = meta_cache_mem.get(code)
        fund_class = classify_fund_for_tax(meta)

        def _resolver(
            buy_date: str,
            tx_override: float | None,
            _pid: int = pid,
            _code: str = code,
            _fc: str = fund_class,
        ) -> tuple[float, str]:
            return tax_resolve(_pid, _code, buy_date, _fc, tx_override=tx_override)

        res = compute_fund_fifo(
            code,
            grp_txs,
            current_price=price_cache_mem.get(code) if code in open_codes else None,
            as_of_date=as_of_dt,
            tax_resolver=_resolver,
        )

        title = str((meta or {}).get("title") or code)
        ft = str((meta or {}).get("fund_type") or "YAT").upper()
        fund_alloc = allocs_map.get(code)
        cat_key, cat_label = classify_category(
            title, ft, fund_alloc, metadata_category=(meta or {}).get("category")
        )
        flags = derive_flags(
            title, ft, fund_alloc, is_equity_intensive_meta=(meta or {}).get("is_equity_intensive")
        )
        d1_pct, w1_pct, m1_pct, latest_dt = changes_map.get(code, (None, None, None, None))

        if code not in fund_agg:
            fund_agg[code] = {
                **res,
                "tax_class": fund_class,
                "title": title,
                "category": cat_key,
                "category_label": cat_label,
                "is_participation": flags["is_participation"],
                "daily_change_pct": d1_pct if code in open_codes else None,
                "weekly_change_pct": w1_pct if code in open_codes else None,
                "monthly_change_pct": m1_pct if code in open_codes else None,
                "latest_date": latest_dt if code in open_codes else None,
                "has_today_price": (
                    bool(latest_dt and market_latest_date and latest_dt == market_latest_date)
                    if code in open_codes
                    else None
                ),
                "sparkline_1y": spark_map.get(code, []) if code in open_codes else [],
            }
        else:
            agg = fund_agg[code]
            for field in (
                "open_units",
                "cost_basis_tl",
                "market_value_tl",
                "unrealized_gross_pnl_tl",
                "estimated_tax_tl",
                "unrealized_net_pnl_tl",
                "realized_gross_pnl_tl",
                "realized_tax_tl",
                "realized_net_pnl_tl",
                "total_fees_tl",
                "total_net_pnl_tl",
            ):
                agg[field] = round(float(agg[field]) + float(res[field]), 2)
            agg["avg_cost_price"] = (
                round(agg["cost_basis_tl"] / agg["open_units"], 6)
                if agg["open_units"] > 1e-10
                else 0.0
            )
            agg["open_lots"].extend(res["open_lots"])
            agg["realized_events"].extend(res["realized_events"])
            fb_candidates = [d for d in (agg.get("first_buy_date"), res.get("first_buy_date")) if d]
            agg["first_buy_date"] = min(fb_candidates) if fb_candidates else None
            ls_candidates = [d for d in (agg.get("last_sell_date"), res.get("last_sell_date")) if d]
            agg["last_sell_date"] = max(ls_candidates) if ls_candidates else None
            re_evs = agg["realized_events"]
            agg["realized_trades_count"] = len(re_evs)
            if re_evs:
                tot_rc = sum(float(ev.get("cost_basis_tl") or 0.0) for ev in re_evs)
                if tot_rc > 1e-10:
                    agg["realized_avg_holding_days"] = round(
                        sum(
                            float(ev.get("cost_basis_tl") or 0.0)
                            * float(ev.get("holding_days") or 0.0)
                            for ev in re_evs
                        )
                        / tot_rc,
                        1,
                    )
                else:
                    agg["realized_avg_holding_days"] = round(
                        sum(float(ev.get("holding_days") or 0.0) for ev in re_evs) / len(re_evs),
                        1,
                    )
            else:
                agg["realized_avg_holding_days"] = None
            if agg["first_buy_date"] and agg["last_sell_date"] and agg["open_units"] <= 1e-10:
                agg["total_span_days"] = max(
                    0,
                    (
                        date.fromisoformat(agg["last_sell_date"])
                        - date.fromisoformat(agg["first_buy_date"])
                    ).days,
                )
            elif agg["first_buy_date"]:
                agg["total_span_days"] = max(
                    0, (as_of_dt - date.fromisoformat(agg["first_buy_date"])).days
                )
            else:
                agg["total_span_days"] = None

    positions = sorted(
        fund_agg.values(), key=lambda p: p.get("market_value_tl", 0.0), reverse=True
    )
    total_cost = round(sum(float(p["cost_basis_tl"]) for p in positions), 2)
    total_mv = round(sum(float(p["market_value_tl"]) for p in positions), 2)
    un_gross = round(sum(float(p["unrealized_gross_pnl_tl"]) for p in positions), 2)
    est_tax = round(sum(float(p["estimated_tax_tl"]) for p in positions), 2)
    un_net = round(sum(float(p["unrealized_net_pnl_tl"]) for p in positions), 2)
    re_gross = round(sum(float(p["realized_gross_pnl_tl"]) for p in positions), 2)
    re_tax = round(sum(float(p["realized_tax_tl"]) for p in positions), 2)
    re_net = round(sum(float(p["realized_net_pnl_tl"]) for p in positions), 2)
    total_fees = round(sum(float(p["total_fees_tl"]) for p in positions), 2)
    total_gross = round(un_gross + re_gross - total_fees, 2)
    total_net = round(un_net + re_net - total_fees, 2)

    open_positions = [p for p in positions if float(p.get("open_units") or 0) > 1e-6]
    open_count = len(open_positions)
    closed_count = len(positions) - open_count
    missing_price_funds = sorted(
        str(p["fund_code"]) for p in open_positions if not p.get("price_available")
    )

    for p in positions:
        p["weight_pct"] = (
            round(float(p["market_value_tl"]) / total_mv * 100.0, 2) if total_mv > 0 else 0.0
        )
        p["is_tax_exempt"] = bool(
            float(p.get("estimated_tax_tl") or 0.0) <= 0.0
            and (
                p.get("tax_class") == "equity_intensive"
                or float(p.get("unrealized_gross_pnl_tl") or 0.0) <= 0.0
            )
        )
        if not include_lots:
            p.pop("open_lots", None)
            p.pop("realized_events", None)

    cashflows_gross: list[tuple[date, float]] = []
    net_cash_invested = 0.0
    for tx in txs:
        dt = date.fromisoformat(str(tx["tx_date"])[:10])
        amt = float(tx["units"]) * float(tx["unit_price"])
        fee = float(tx.get("fee_tl") or 0.0)
        if str(tx["tx_type"]).upper() == "BUY":
            cashflows_gross.append((dt, -(amt + fee)))
            net_cash_invested += amt + fee
        else:
            cashflows_gross.append((dt, amt - fee))
            net_cash_invested -= amt - fee
    cashflows_net = list(cashflows_gross)
    if total_mv > 0:
        cashflows_gross.append((as_of_dt, total_mv))
        cashflows_net.append((as_of_dt, max(0.0, total_mv - est_tax)))

    breakdown = compute_portfolio_breakdown(open_positions, allocs_map)

    def _window_kpi(field_name: str) -> dict[str, Any]:
        delta_tl = 0.0
        base_mv = 0.0
        for p in open_positions:
            mv = float(p.get("market_value_tl") or 0.0)
            pct = p.get(field_name)
            if mv <= 0 or pct is None:
                continue
            factor = 1.0 + float(pct) / 100.0
            if factor <= 0.01:
                continue
            prev_mv = mv / factor
            delta_tl += mv - prev_mv
            base_mv += prev_mv
        return {
            "pnl_tl": round(delta_tl, 2),
            "return_pct": round(delta_tl / base_mv * 100.0, 2) if base_mv > 0 else None,
        }

    period_kpis = {
        "day": _window_kpi("daily_change_pct"),
        "week": _window_kpi("weekly_change_pct"),
        "month": _window_kpi("monthly_change_pct"),
    }

    result = {
        "portfolio": scope_name,
        "portfolio_id": scope_pid,
        "as_of_date": as_of_str,
        "total_cost_basis_tl": total_cost,
        "total_market_value_tl": total_mv,
        "net_cash_invested_tl": round(net_cash_invested, 2),
        "unrealized_gross_pnl_tl": un_gross,
        "unrealized_gross_return_pct": round(un_gross / total_cost * 100.0, 2)
        if total_cost > 0
        else 0.0,
        "estimated_tax_tl": est_tax,
        "unrealized_net_pnl_tl": un_net,
        "unrealized_net_return_pct": round(un_net / total_cost * 100.0, 2)
        if total_cost > 0
        else 0.0,
        "realized_gross_pnl_tl": re_gross,
        "realized_tax_tl": re_tax,
        "realized_net_pnl_tl": re_net,
        "total_fees_tl": total_fees,
        "total_gross_pnl_tl": total_gross,
        "total_net_pnl_tl": total_net,
        "xirr_gross_pct": compute_xirr(cashflows_gross),
        "xirr_net_pct": compute_xirr(cashflows_net),
        "open_positions_count": open_count,
        "closed_positions_count": closed_count,
        "missing_price_funds": missing_price_funds,
        "breakdown": breakdown,
        "period_kpis": period_kpis,
        "positions": positions,
    }
    if cache_key is not None:
        with _CACHE_LOCK:
            if len(_SUMMARY_CACHE) > 24:
                _SUMMARY_CACHE.clear()
            _SUMMARY_CACHE[cache_key] = (time.monotonic(), result)
    return result


def compare_portfolio_benchmarks(
    service: FonekstraService,
    portfolio: int | str | None = None,
    *,
    start_date: str | None = None,
    end_date: str | None = None,
    refresh: bool = False,
    fetch_live: bool = True,
    include_series: bool = False,
) -> dict[str, Any]:
    txs = to_current_units(service.list_transactions(portfolio=portfolio))
    if not txs:
        return {"error": "Kıyaslama için portföyde en az 1 işlem bulunmalıdır."}

    earliest_tx_date = str(txs[0]["tx_date"])[:10]
    s_date = (start_date or earliest_tx_date)[:10]
    e_date = (end_date or date.today().isoformat())[:10]

    bench_cache_key: tuple[Any, ...] | None = None
    if not refresh and not fetch_live:
        bench_cache_key = (
            str(portfolio or ""),
            s_date,
            e_date,
            bool(include_series),
            _portfolio_cache_rev(service, txs),
        )
        now_m = time.monotonic()
        with _CACHE_LOCK:
            hit = _BENCH_CACHE.get(bench_cache_key)
            if hit is not None and (now_m - hit[0]) < _VALUATION_CACHE_TTL_S:
                return hit[1]

    held_codes = list({str(t["fund_code"]).upper() for t in txs})
    bulk_lookup = build_bulk_price_lookup(held_codes, e_date)
    twr = compute_twr_series(txs, bulk_lookup, s_date, e_date)
    summary = get_portfolio_summary(service, portfolio, as_of_date=e_date, fetch_live=fetch_live)

    gross_pct = (
        twr["twr_return_pct"]
        if twr["points"] and abs(twr["twr_return_pct"]) > 0
        else summary["unrealized_gross_return_pct"]
    )
    net_pct = (
        summary["unrealized_net_return_pct"]
        if not twr["points"]
        else gross_pct
        - max(0.0, summary["unrealized_gross_return_pct"] - summary["unrealized_net_return_pct"])
    )

    if refresh:
        sync_benchmarks(
            service.portfolio_db,
            min(s_date, earliest_tx_date),
            e_date,
            evds_api_key=service.cfg.evds_api_key,
        )

    comp = compare_vs_benchmarks(
        service.portfolio_db,
        portfolio_gross_return_pct=gross_pct,
        portfolio_net_return_pct=net_pct,
        start_date=s_date,
        end_date=e_date,
        refresh=False,
        evds_api_key=service.cfg.evds_api_key,
    )
    comp["portfolio"] = summary["portfolio"]
    comp["twr_max_drawdown_pct"] = twr["max_drawdown_pct"]
    comp["twr_annualized_volatility_pct"] = twr["annualized_volatility_pct"]
    if include_series:
        peak = 0.0
        pf_series: list[dict[str, Any]] = []
        for pt in twr["points"]:
            idx_val = float(pt["twr_index"])
            if idx_val > peak:
                peak = idx_val
            dd = round((idx_val - peak) / peak * 100.0, 2) if peak > 0 else 0.0
            pf_series.append(
                {
                    "date": pt["date"],
                    "value_tl": pt["value_tl"],
                    "index": idx_val,
                    "drawdown_pct": dd,
                }
            )
        comp["portfolio_series"] = pf_series
        comp["benchmark_series"] = get_normalized_benchmark_series(
            service.portfolio_db, s_date, e_date
        )
        comp["calendar_years"] = compute_calendar_year_returns(txs, bulk_lookup, e_date)
    if bench_cache_key is not None:
        with _CACHE_LOCK:
            if len(_BENCH_CACHE) > 24:
                _BENCH_CACHE.clear()
            _BENCH_CACHE[bench_cache_key] = (time.monotonic(), comp)
    return comp


def get_portfolio_xray(
    service: FonekstraService,
    portfolio: int | str | None = None,
    *,
    fetch_live: bool = False,
) -> dict[str, Any]:
    summary = get_portfolio_summary(service, portfolio, fetch_live=fetch_live)
    open_pos = [p for p in summary["positions"] if p.get("market_value_tl", 0) > 0]
    holdings_by_fund: dict[str, list[dict[str, Any]]] = {}
    metadata_by_fund: dict[str, dict[str, Any]] = {}
    expenses_by_fund: dict[str, dict[str, Any]] = {}

    mt = service.market_tools() if fetch_live else {}
    for p in open_pos:
        code = str(p["fund_code"]).upper()
        hr = market_db.holdings_report_latest(code)
        if hr is None and fetch_live:
            try:
                hr = mt["get_fund_holdings"](code)
            except Exception as exc:
                logger.debug("Holdings live fetch skipped for %s: %s", code, exc)
                hr = None
        if hr and hr.get("holdings"):
            holdings_by_fund[code] = hr["holdings"]

        meta = service.get_fund_meta(code, fetch_live=fetch_live)
        if meta:
            metadata_by_fund[code] = meta

        if fetch_live:
            try:
                exp = mt["get_fund_expenses"](code)
                if "error" not in exp:
                    expenses_by_fund[code] = exp
            except Exception as exc:
                logger.debug("Expenses fetch skipped for %s: %s", code, exc)

    from fonekstra._instruments import enrich_holding_items

    enriched_holdings = {
        c: enrich_holding_items(items) for c, items in holdings_by_fund.items()
    }
    xray = build_portfolio_xray(open_pos, enriched_holdings, metadata_by_fund, expenses_by_fund)
    xray["portfolio"] = summary["portfolio"]
    return xray


def check_ips_compliance(
    service: FonekstraService, portfolio: int | str, *, fetch_live: bool = False
) -> dict[str, Any]:
    pf = service.resolve_portfolio(portfolio)
    rules = service.portfolio_db.list_ips_rules(int(pf["id"]))
    if not rules:
        return {
            "portfolio": pf["name"],
            "total_rules": 0,
            "breaches": 0,
            "all_compliant": True,
            "checks": [],
        }
    summary = get_portfolio_summary(service, int(pf["id"]), fetch_live=fetch_live)
    xray = get_portfolio_xray(service, int(pf["id"]), fetch_live=fetch_live)
    report = evaluate_ips_rules(rules, summary, xray)
    report["portfolio"] = pf["name"]
    return report


def get_portfolio_alerts(
    service: FonekstraService,
    portfolio: int | str | None = None,
    *,
    days_back: int = 45,
    fetch_live: bool = False,
) -> dict[str, Any]:
    from fonekstra._disclosures import get_portfolio_notifications

    return get_portfolio_notifications(
        service,
        portfolio,
        days_back=days_back,
        fetch_live=fetch_live,
    )
