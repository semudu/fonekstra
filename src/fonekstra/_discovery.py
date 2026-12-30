"""Discovery & comparison analytics over local DuckDB (new funds, flows, founders, compare)."""

from __future__ import annotations

import logging
import math
from datetime import date, timedelta
from typing import Any

from fon_mcp import _db as market_db

from fonekstra._screener import (
    _parse_alloc_assets,
    _round_opt,
    fetch_sparklines_1y,
    load_universe,
)

logger = logging.getLogger(__name__)


def get_new_funds(
    days: int = 90,
    *,
    fund_type: str | None = None,
    limit: int = 50,
) -> dict[str, Any]:
    """Find genuinely newly launched active funds, excluding backfill-floor artifacts."""
    eff_days = max(7, min(int(days), 730))
    eff_limit = max(1, min(int(limit), 200))
    ft_filter = fund_type.strip().upper() if fund_type and fund_type.strip().upper() not in {"ALL", "TUMU"} else None

    universe = load_universe()
    ref_str = str(universe["as_of_date"])
    ref_dt = date.fromisoformat(ref_str)
    cutoff_str = (ref_dt - timedelta(days=eff_days)).isoformat()

    # Compute backfill floor per fund_type from DuckDB so old funds aren't mislabeled as new
    floors: dict[str, str] = {}
    try:
        with market_db.cursor() as con:
            rows = con.execute(
                "SELECT COALESCE(fund_type, 'YAT'), CAST(MIN(date) AS VARCHAR) FROM price_cache GROUP BY 1"
            ).fetchall()
            for ft_val, min_dt in rows:
                if min_dt:
                    floors[str(ft_val).upper()] = (date.fromisoformat(str(min_dt)[:10]) + timedelta(days=15)).isoformat()
    except Exception as exc:
        logger.debug("New funds floor query failed: %s", exc)

    candidates: list[dict[str, Any]] = []
    for f in universe["funds"]:
        if f["is_liquidated"]:
            continue
        ft = str(f["fund_type"]).upper()
        if ft_filter and ft != ft_filter:
            continue
        first_dt = f.get("first_date")
        if not first_dt:
            continue
        floor_dt = floors.get(ft)
        if floor_dt and first_dt <= floor_dt:
            continue
        if first_dt < cutoff_str:
            continue
        candidates.append(f)

    candidates.sort(key=lambda x: (str(x["first_date"]), float(x["portfolio_size"] or 0.0)), reverse=True)
    selected = candidates[:eff_limit]
    codes = [str(x["fund_code"]) for x in selected]

    # Fetch first recorded price to compute return since launch
    first_prices: dict[str, float] = {}
    if codes:
        try:
            with market_db.cursor() as con:
                ph = ",".join("?" for _ in codes)
                rows = con.execute(
                    f"""
                    SELECT fund_code, ARG_MIN(price, date)
                    FROM price_cache
                    WHERE fund_code IN ({ph}) AND price IS NOT NULL AND price > 0
                    GROUP BY fund_code
                    """,
                    codes,
                ).fetchall()
                for code, px in rows:
                    if px is not None:
                        first_prices[str(code).upper()] = float(px)
        except Exception as exc:
            logger.debug("First price lookup failed: %s", exc)

    spark_map = fetch_sparklines_1y(codes, ref_str, max_points=24) if codes else {}
    items: list[dict[str, Any]] = []
    for f in selected:
        code = str(f["fund_code"])
        fp = first_prices.get(code)
        lp = f.get("latest_price")
        ret_launch = round((float(lp) / fp - 1.0) * 100.0, 2) if fp and lp and fp > 0 else None
        days_since = (ref_dt - date.fromisoformat(str(f["first_date"]))).days
        items.append(
            {
                "fund_code": code,
                "title": f["title"],
                "fund_type": f["fund_type"],
                "category": f["category"],
                "category_label": f["category_label"],
                "founder": f["founder"],
                "first_date": f["first_date"],
                "latest_date": f["latest_date"],
                "days_since_launch": days_since,
                "latest_price": lp,
                "ret_since_launch": ret_launch,
                "portfolio_size": f["portfolio_size"],
                "person_count": f["person_count"],
                "risk_value": f["risk_value"],
                "risk_source": f["risk_source"],
                "stopaj_bucket": f["stopaj_bucket"],
                "sparkline_1y": spark_map.get(code, []),
            }
        )

    return {
        "as_of_date": ref_str,
        "days": eff_days,
        "total": len(candidates),
        "items": items,
    }


def get_fund_flows(
    days: int = 30,
    *,
    fund_type: str | None = None,
    direction: str = "all",
    limit: int = 30,
) -> dict[str, Any]:
    """Compute price-adjusted net cash flows and investor count deltas from DuckDB."""
    eff_days = max(1, min(int(days), 365))
    eff_limit = max(1, min(int(limit), 100))
    ft_filter = fund_type.strip().upper() if fund_type and fund_type.strip().upper() not in {"ALL", "TUMU"} else None
    dir_norm = direction.strip().lower()

    universe = load_universe()
    ref_str = str(universe["as_of_date"])
    ref_dt = date.fromisoformat(ref_str)
    start_str = (ref_dt - timedelta(days=eff_days)).isoformat()
    uni_map = {str(f["fund_code"]): f for f in universe["funds"] if not f["is_liquidated"]}

    flow_rows: list[dict[str, Any]] = []
    try:
        with market_db.cursor() as con:
            rows = con.execute(
                """
                SELECT
                    fund_code,
                    CAST(MAX(date) AS VARCHAR) AS end_date,
                    ARG_MAX(price, date) AS price_end,
                    ARG_MAX(portfolio_size, date) AS aum_end,
                    ARG_MAX(person_count, date) AS inv_end,
                    ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS price_start,
                    ARG_MAX(portfolio_size, date) FILTER (WHERE date <= CAST(? AS DATE)) AS aum_start,
                    ARG_MAX(person_count, date) FILTER (WHERE date <= CAST(? AS DATE)) AS inv_start
                FROM price_cache
                WHERE price IS NOT NULL AND price > 0 AND portfolio_size IS NOT NULL
                GROUP BY fund_code
                """,
                [start_str, start_str, start_str],
            ).fetchall()
        for r in rows:
            code = str(r[0]).upper()
            meta = uni_map.get(code)
            if not meta:
                continue
            if ft_filter and str(meta["fund_type"]).upper() != ft_filter:
                continue
            end_dt, p_end, a_end, i_end, p_start, a_start, i_start = r[1], r[2], r[3], r[4], r[5], r[6], r[7]
            if not end_dt or str(end_dt)[:10] <= start_str:
                continue
            if p_end is None or p_start is None or a_end is None or a_start is None:
                continue
            if float(p_start) <= 0 or float(a_start) <= 0:
                continue
            # True net cash flow excluding market appreciation
            net_flow_tl = float(a_end) - float(a_start) * (float(p_end) / float(p_start))
            flow_pct = (net_flow_tl / float(a_start)) * 100.0
            inv_delta = (int(i_end) - int(i_start)) if (i_end is not None and i_start is not None) else None
            flow_rows.append(
                {
                    "fund_code": code,
                    "title": meta["title"],
                    "fund_type": meta["fund_type"],
                    "category": meta["category"],
                    "category_label": meta["category_label"],
                    "founder": meta["founder"],
                    "aum_start_tl": round(float(a_start), 2),
                    "aum_end_tl": round(float(a_end), 2),
                    "net_flow_tl": round(net_flow_tl, 2),
                    "flow_pct": _round_opt(flow_pct, 2),
                    "investor_delta": inv_delta,
                    "person_count": int(i_end) if i_end is not None else None,
                    "risk_value": meta["risk_value"],
                    "ret_1m": meta["ret_1m"],
                }
            )
    except Exception as exc:
        logger.exception("Fund flows query failed: %s", exc)
        return {"as_of_date": ref_str, "days": eff_days, "items": [], "top_inflows": [], "top_outflows": [], "error": str(exc)}

    inflows = sorted([x for x in flow_rows if x["net_flow_tl"] > 0], key=lambda x: x["net_flow_tl"], reverse=True)
    outflows = sorted([x for x in flow_rows if x["net_flow_tl"] < 0], key=lambda x: x["net_flow_tl"])

    if dir_norm == "outflow":
        items = outflows[:eff_limit]
    elif dir_norm == "inflow":
        items = inflows[:eff_limit]
    else:
        items = sorted(flow_rows, key=lambda x: abs(x["net_flow_tl"]), reverse=True)[:eff_limit]

    total_in = sum(x["net_flow_tl"] for x in inflows)
    total_out = sum(x["net_flow_tl"] for x in outflows)
    return {
        "as_of_date": ref_str,
        "start_date": start_str,
        "days": eff_days,
        "summary": {
            "total_inflow_tl": round(total_in, 2),
            "total_outflow_tl": round(total_out, 2),
            "net_market_flow_tl": round(total_in + total_out, 2),
            "funds_analyzed": len(flow_rows),
        },
        "items": items,
        "top_inflows": inflows[:eff_limit],
        "top_outflows": outflows[:eff_limit],
    }


def get_founders_summary(fund_type: str | None = None) -> dict[str, Any]:
    """Group active funds by normalized founder / PYŞ."""
    ft_filter = fund_type.strip().upper() if fund_type and fund_type.strip().upper() not in {"ALL", "TUMU"} else None
    universe = load_universe()
    groups: dict[str, list[dict[str, Any]]] = {}

    for f in universe["funds"]:
        if f["is_liquidated"]:
            continue
        if ft_filter and str(f["fund_type"]).upper() != ft_filter:
            continue
        founder = f.get("founder") or "Diğer / Bilinmeyen"
        groups.setdefault(str(founder), []).append(f)

    items: list[dict[str, Any]] = []
    for founder, flist in groups.items():
        total_aum = sum(float(x["portfolio_size"] or 0.0) for x in flist)
        total_inv = sum(int(x["person_count"] or 0) for x in flist)
        rets_1y = [float(x["ret_1y"]) for x in flist if x.get("ret_1y") is not None]
        rets_1m = [float(x["ret_1m"]) for x in flist if x.get("ret_1m") is not None]
        top_funds = sorted(flist, key=lambda x: float(x["portfolio_size"] or 0.0), reverse=True)[:3]
        items.append(
            {
                "founder": founder,
                "fund_count": len(flist),
                "total_aum_tl": round(total_aum, 2),
                "total_investors": total_inv,
                "avg_ret_1y": round(sum(rets_1y) / len(rets_1y), 2) if rets_1y else None,
                "avg_ret_1m": round(sum(rets_1m) / len(rets_1m), 2) if rets_1m else None,
                "top_funds": [
                    {"fund_code": t["fund_code"], "title": t["title"], "portfolio_size": t["portfolio_size"]}
                    for t in top_funds
                ],
            }
        )

    items.sort(key=lambda x: x["total_aum_tl"], reverse=True)
    return {
        "as_of_date": universe["as_of_date"],
        "total_founders": len(items),
        "items": items,
    }


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 10 or n != len(ys):
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
    dx = math.sqrt(sum((x - mx) ** 2 for x in xs))
    dy = math.sqrt(sum((y - my) ** 2 for y in ys))
    if dx == 0 or dy == 0:
        return None
    return round(num / (dx * dy), 3)


def compare_funds_local(fund_codes: list[str], *, days: int = 365) -> dict[str, Any]:
    """Compare 2–5 funds side by side using local DuckDB prices, allocations & KAP holdings."""
    codes = list(dict.fromkeys([c.strip().upper() for c in fund_codes if c and c.strip()]))
    if len(codes) < 2 or len(codes) > 5:
        raise ValueError("Karşılaştırma için 2 ile 5 arasında fon kodu verilmelidir")

    universe = load_universe()
    ref_str = str(universe["as_of_date"])
    ref_dt = date.fromisoformat(ref_str)
    start_str = (ref_dt - timedelta(days=max(7, min(int(days), 1825)))).isoformat()
    uni_map = {str(f["fund_code"]): f for f in universe["funds"]}

    series_raw: dict[str, dict[str, float]] = {c: {} for c in codes}
    allocs: dict[str, dict[str, float] | None] = {c: None for c in codes}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT fund_code, CAST(date AS VARCHAR), price
                FROM price_cache
                WHERE fund_code IN ({ph})
                  AND date >= CAST(? AS DATE)
                  AND price IS NOT NULL AND price > 0
                ORDER BY date ASC
                """,
                [*codes, start_str],
            ).fetchall()
            for code, ds, px in rows:
                series_raw[str(code).upper()][str(ds)[:10]] = float(px)

            a_rows = con.execute(
                f"""
                SELECT fund_code, ARG_MAX(asset_json, date)
                FROM allocation_cache
                WHERE fund_code IN ({ph})
                GROUP BY fund_code
                """,
                codes,
            ).fetchall()
            for code, aj in a_rows:
                allocs[str(code).upper()] = _parse_alloc_assets(aj)
    except Exception as exc:
        logger.exception("Compare funds query failed: %s", exc)
        raise

    all_dates = sorted({d for mp in series_raw.values() for d in mp})
    normalized_series: dict[str, list[dict[str, Any]]] = {}
    daily_rets: dict[str, dict[str, float]] = {}

    for c in codes:
        mp = series_raw[c]
        if not mp:
            normalized_series[c] = []
            daily_rets[c] = {}
            continue
        sorted_d = sorted(mp.keys())
        base = mp[sorted_d[0]]
        pts: list[dict[str, Any]] = []
        rets: dict[str, float] = {}
        prev_px: float | None = None
        for d in sorted_d:
            px = mp[d]
            pts.append({"date": d, "index": round((px / base) * 100.0, 2), "price": round(px, 6)})
            if prev_px is not None and prev_px > 0:
                rets[d] = px / prev_px - 1.0
            prev_px = px
        normalized_series[c] = pts
        daily_rets[c] = rets

    # Pairwise correlation matrix
    corr_matrix: dict[str, dict[str, float | None]] = {}
    for a in codes:
        corr_matrix[a] = {}
        for b in codes:
            if a == b:
                corr_matrix[a][b] = 1.0
                continue
            common_dates = sorted(set(daily_rets[a].keys()) & set(daily_rets[b].keys()))
            xs = [daily_rets[a][d] for d in common_dates]
            ys = [daily_rets[b][d] for d in common_dates]
            corr_matrix[a][b] = _pearson(xs, ys)

    # Cached KAP holdings overlap
    holdings_weights: dict[str, dict[str, float]] = {}
    for c in codes:
        hr = market_db.holdings_report_latest(c)
        if hr and hr.get("holdings"):
            holdings_weights[c] = {
                str(h.get("canonical_id") or h.get("ticker") or h.get("raw_name") or ""): float(h.get("weight_pct") or 0.0)
                for h in hr["holdings"]
                if h.get("weight_pct")
            }

    overlap_matrix: dict[str, dict[str, float | None]] = {}
    for a in codes:
        overlap_matrix[a] = {}
        for b in codes:
            if a == b:
                overlap_matrix[a][b] = 100.0 if a in holdings_weights else None
                continue
            ha, hb = holdings_weights.get(a), holdings_weights.get(b)
            if not ha or not hb:
                overlap_matrix[a][b] = None
            else:
                shared = sum(min(w, hb[k]) for k, w in ha.items() if k in hb)
                overlap_matrix[a][b] = round(shared, 2)

    funds_meta = [
        uni_map.get(c)
        or {
            "fund_code": c,
            "title": c,
            "fund_type": "YAT",
            "category": "diger",
            "category_label": "Diğer",
            "founder": None,
        }
        for c in codes
    ]

    return {
        "as_of_date": ref_str,
        "start_date": start_str,
        "dates": all_dates,
        "fund_codes": codes,
        "funds": funds_meta,
        "series": normalized_series,
        "allocations": allocs,
        "correlation_matrix": corr_matrix,
        "overlap_matrix": overlap_matrix,
    }
