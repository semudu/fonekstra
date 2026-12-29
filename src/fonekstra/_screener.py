"""Fast DuckDB fund screener and rich single-fund detail builder."""

from __future__ import annotations

import json
import logging
import math
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_SORTABLE_COLUMNS = frozenset(
    {
        "portfolio_size",
        "person_count",
        "latest_price",
        "ret_1m",
        "ret_3m",
        "ret_6m",
        "ret_ytd",
        "ret_1y",
        "ret_3y",
        "volatility_1y",
        "max_drawdown_1y",
        "management_fee_annual",
        "risk_value",
        "fund_code",
    }
)


def _round_opt(val: Any, digits: int = 2) -> float | None:
    if val is None:
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def screen_funds(
    query: str = "",
    *,
    fund_type: str | None = None,
    founder: str | None = None,
    min_aum: float | None = None,
    sort_by: str = "portfolio_size",
    sort_desc: bool = True,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Screen and rank all TEFAS funds in ``market.duckdb`` using a single SQL query."""
    eff_sort = sort_by if sort_by in _SORTABLE_COLUMNS else "portfolio_size"
    direction = "DESC" if sort_desc else "ASC"
    eff_limit = max(1, min(int(limit), 200))
    eff_offset = max(0, int(offset))

    q = query.strip().upper()
    ft = fund_type.strip().upper() if fund_type and fund_type.strip() else None
    fnd = founder.strip() if founder and founder.strip() else None

    try:
        with market_db.cursor() as con:
            max_row = con.execute("SELECT CAST(MAX(date) AS VARCHAR) FROM price_cache").fetchone()
            ref_str = str(max_row[0])[:10] if max_row and max_row[0] else date.today().isoformat()
            ref_dt = date.fromisoformat(ref_str)

            d_1m = (ref_dt - timedelta(days=30)).isoformat()
            d_3m = (ref_dt - timedelta(days=90)).isoformat()
            d_6m = (ref_dt - timedelta(days=180)).isoformat()
            d_ytd = f"{ref_dt.year}-01-01"
            d_1y = (ref_dt - timedelta(days=365)).isoformat()
            d_3y = (ref_dt - timedelta(days=1095)).isoformat()

            where_parts: list[str] = []
            params: list[Any] = [d_1m, d_3m, d_6m, d_ytd, d_1y, d_3y, d_1y]

            if q:
                where_parts.append(
                    "(UPPER(b.fund_code) LIKE ? OR UPPER(COALESCE(b.title, '')) LIKE ? OR UPPER(COALESCE(b.founder, '')) LIKE ?)"
                )
                params.extend([f"%{q}%", f"%{q}%", f"%{q}%"])
            if ft and ft != "ALL":
                where_parts.append("UPPER(b.fund_type) = ?")
                params.append(ft)
            if fnd:
                where_parts.append("b.founder = ?")
                params.append(fnd)
            if min_aum is not None and min_aum > 0:
                where_parts.append("COALESCE(b.portfolio_size, 0) >= ?")
                params.append(float(min_aum))

            where_sql = f"WHERE {' AND '.join(where_parts)}" if where_parts else ""

            base_cte = """
                WITH latest_pc AS (
                    SELECT
                        fund_code,
                        ARG_MAX(price, date) AS latest_price,
                        CAST(MAX(date) AS VARCHAR) AS latest_date,
                        ARG_MAX(portfolio_size, date) AS portfolio_size,
                        ARG_MAX(person_count, date) AS person_count,
                        ARG_MAX(fund_type, date) AS pc_fund_type,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_1m,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_3m,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_6m,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_ytd,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_1y,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_3y
                    FROM price_cache
                    WHERE price IS NOT NULL AND price > 0
                    GROUP BY fund_code
                ),
                risk_1y_raw AS (
                    SELECT
                        fund_code,
                        date,
                        price,
                        LAG(price) OVER (PARTITION BY fund_code ORDER BY date) AS prev_price,
                        MAX(price) OVER (
                            PARTITION BY fund_code ORDER BY date
                            ROWS BETWEEN UNBOUNDED PRECEDING AND CURRENT ROW
                        ) AS running_peak
                    FROM price_cache
                    WHERE price IS NOT NULL AND price > 0 AND date >= CAST(? AS DATE)
                ),
                risk_1y AS (
                    SELECT
                        fund_code,
                        CASE
                            WHEN COUNT(*) >= 10
                            THEN STDDEV_SAMP((price / NULLIF(prev_price, 0)) - 1.0) * SQRT(252.0) * 100.0
                            ELSE NULL
                        END AS volatility_1y,
                        MIN((price - running_peak) / NULLIF(running_peak, 0)) * 100.0 AS max_drawdown_1y
                    FROM risk_1y_raw
                    WHERE prev_price IS NOT NULL
                    GROUP BY fund_code
                ),
                joined AS (
                    SELECT
                        l.fund_code,
                        COALESCE(m.title, c.title, l.fund_code) AS title,
                        COALESCE(c.fund_type, l.pc_fund_type, 'YAT') AS fund_type,
                        l.latest_price,
                        l.latest_date,
                        COALESCE(l.portfolio_size, c.portfolio_size) AS portfolio_size,
                        l.person_count,
                        m.founder,
                        m.management_fee_annual,
                        m.risk_value,
                        m.is_equity_intensive,
                        CASE WHEN l.p_1m > 0 THEN (l.latest_price / l.p_1m - 1.0) * 100.0 END AS ret_1m,
                        CASE WHEN l.p_3m > 0 THEN (l.latest_price / l.p_3m - 1.0) * 100.0 END AS ret_3m,
                        CASE WHEN l.p_6m > 0 THEN (l.latest_price / l.p_6m - 1.0) * 100.0 END AS ret_6m,
                        CASE WHEN l.p_ytd > 0 THEN (l.latest_price / l.p_ytd - 1.0) * 100.0 END AS ret_ytd,
                        CASE WHEN l.p_1y > 0 THEN (l.latest_price / l.p_1y - 1.0) * 100.0 END AS ret_1y,
                        CASE WHEN l.p_3y > 0 THEN (l.latest_price / l.p_3y - 1.0) * 100.0 END AS ret_3y,
                        r.volatility_1y,
                        r.max_drawdown_1y
                    FROM latest_pc l
                    LEFT JOIN fund_catalog c ON c.fund_code = l.fund_code
                    LEFT JOIN fund_metadata m ON m.fund_code = l.fund_code
                    LEFT JOIN risk_1y r ON r.fund_code = l.fund_code
                )
            """

            total_row = con.execute(
                f"{base_cte} SELECT COUNT(*) FROM joined b {where_sql}",
                params,
            ).fetchone()
            total = int(total_row[0]) if total_row else 0

            rows = con.execute(
                f"""
                {base_cte}
                SELECT
                    b.fund_code, b.title, b.fund_type, b.latest_price, b.latest_date,
                    b.portfolio_size, b.person_count, b.founder, b.management_fee_annual,
                    b.risk_value, b.is_equity_intensive,
                    b.ret_1m, b.ret_3m, b.ret_6m, b.ret_ytd, b.ret_1y, b.ret_3y,
                    b.volatility_1y, b.max_drawdown_1y
                FROM joined b
                {where_sql}
                ORDER BY b.{eff_sort} {direction} NULLS LAST, b.fund_code ASC
                LIMIT ? OFFSET ?
                """,
                [*params, eff_limit, eff_offset],
            ).fetchall()

            founders = [
                str(r[0])
                for r in con.execute(
                    "SELECT DISTINCT founder FROM fund_metadata WHERE founder IS NOT NULL AND TRIM(founder) <> '' ORDER BY founder"
                ).fetchall()
            ]
            fund_types = [
                str(r[0])
                for r in con.execute(
                    "SELECT DISTINCT fund_type FROM fund_catalog WHERE fund_type IS NOT NULL ORDER BY fund_type"
                ).fetchall()
            ]

        items = [
            {
                "fund_code": str(r[0]).upper(),
                "title": str(r[1] or r[0]),
                "fund_type": str(r[2] or "YAT"),
                "latest_price": _round_opt(r[3], 6),
                "latest_date": str(r[4])[:10] if r[4] else None,
                "portfolio_size": _round_opt(r[5], 2),
                "person_count": int(r[6]) if r[6] is not None else None,
                "founder": str(r[7]) if r[7] else None,
                "management_fee_annual": _round_opt(r[8], 2),
                "risk_value": int(r[9]) if r[9] is not None else None,
                "is_equity_intensive": bool(r[10]) if r[10] is not None else None,
                "ret_1m": _round_opt(r[11], 2),
                "ret_3m": _round_opt(r[12], 2),
                "ret_6m": _round_opt(r[13], 2),
                "ret_ytd": _round_opt(r[14], 2),
                "ret_1y": _round_opt(r[15], 2),
                "ret_3y": _round_opt(r[16], 2),
                "volatility_1y": _round_opt(r[17], 2),
                "max_drawdown_1y": _round_opt(r[18], 2),
            }
            for r in rows
        ]
        return {
            "items": items,
            "total": total,
            "as_of_date": ref_str,
            "founders": founders,
            "fund_types": fund_types or ["YAT"],
        }
    except Exception as exc:
        logger.exception("Fund screener query failed: %s", exc)
        return {
            "items": [],
            "total": 0,
            "as_of_date": date.today().isoformat(),
            "founders": [],
            "fund_types": [],
            "error": str(exc),
        }


def _compute_metrics_from_history(history: list[dict[str, Any]]) -> dict[str, Any]:
    if not history:
        return {}
    latest = history[-1]
    latest_dt = date.fromisoformat(latest["date"])
    latest_px = float(latest["price"])

    def _anchor(target: date) -> float | None:
        t_str = target.isoformat()
        found: float | None = None
        for row in history:
            if row["date"] <= t_str:
                found = float(row["price"])
            else:
                break
        return found

    def _ret(days: int | None, ytd: bool = False) -> float | None:
        tgt = date(latest_dt.year, 1, 1) if ytd else (latest_dt - timedelta(days=days or 0))
        base = _anchor(tgt)
        if base is None or base <= 0:
            return None
        return round((latest_px / base - 1.0) * 100.0, 2)

    # Drawdown & volatility
    peak_all = 0.0
    max_dd_all = 0.0
    for row in history:
        px = float(row["price"])
        if px > peak_all:
            peak_all = px
        if peak_all > 0:
            dd = (px - peak_all) / peak_all * 100.0
            if dd < max_dd_all:
                max_dd_all = dd

    cut_1y = (latest_dt - timedelta(days=365)).isoformat()
    h1y = [row for row in history if row["date"] >= cut_1y]
    peak_1y = 0.0
    max_dd_1y = 0.0
    daily_rets: list[float] = []
    for i, row in enumerate(h1y):
        px = float(row["price"])
        if px > peak_1y:
            peak_1y = px
        if peak_1y > 0:
            dd = (px - peak_1y) / peak_1y * 100.0
            if dd < max_dd_1y:
                max_dd_1y = dd
        if i > 0:
            prev = float(h1y[i - 1]["price"])
            if prev > 0:
                daily_rets.append(px / prev - 1.0)

    vol_1y: float | None = None
    if len(daily_rets) >= 10:
        mean_r = sum(daily_rets) / len(daily_rets)
        var = sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
        vol_1y = round(math.sqrt(var) * math.sqrt(252.0) * 100.0, 2)

    return {
        "latest_date": latest["date"],
        "latest_price": round(latest_px, 6),
        "portfolio_size": latest.get("portfolio_size"),
        "person_count": latest.get("person_count"),
        "ret_1m": _ret(30),
        "ret_3m": _ret(90),
        "ret_6m": _ret(180),
        "ret_ytd": _ret(None, ytd=True),
        "ret_1y": _ret(365),
        "ret_3y": _ret(1095),
        "ret_5y": _ret(1825),
        "volatility_1y": vol_1y,
        "max_drawdown_1y": round(max_dd_1y, 2) if h1y else None,
        "max_drawdown_all": round(max_dd_all, 2),
    }


def get_fund_detail(
    service: FonekstraService,
    fund_code: str,
    *,
    fetch_live: bool = True,
) -> dict[str, Any]:
    """Build complete local-first detail payload for a single TEFAS/KAP fund."""
    code = fund_code.strip().upper()
    if not code:
        raise ValueError("fund_code boş olamaz")

    profile = service._get_fund_meta(code, fetch_live=fetch_live) or {}
    catalog_row: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    allocation: dict[str, Any] | None = None
    allocation_date: str | None = None

    try:
        with market_db.cursor() as con:
            c_row = con.execute(
                "SELECT title, fund_type, price, portfolio_size, CAST(latest_date AS VARCHAR) FROM fund_catalog WHERE fund_code = ?",
                [code],
            ).fetchone()
            if c_row:
                catalog_row = {
                    "title": c_row[0],
                    "fund_type": c_row[1],
                    "price": float(c_row[2]) if c_row[2] is not None else None,
                    "portfolio_size": float(c_row[3]) if c_row[3] is not None else None,
                    "latest_date": str(c_row[4])[:10] if c_row[4] else None,
                }

            h_rows = con.execute(
                """
                SELECT CAST(date AS VARCHAR), price, portfolio_size, person_count
                FROM price_cache
                WHERE fund_code = ? AND price IS NOT NULL AND price > 0
                ORDER BY date ASC
                """,
                [code],
            ).fetchall()
            for ds, px, ps, pc in h_rows:
                history.append(
                    {
                        "date": str(ds)[:10],
                        "price": float(px),
                        "portfolio_size": float(ps) if ps is not None else None,
                        "person_count": int(pc) if pc is not None else None,
                    }
                )

            a_row = con.execute(
                """
                SELECT CAST(date AS VARCHAR), asset_json
                FROM allocation_cache
                WHERE fund_code = ?
                ORDER BY date DESC
                LIMIT 1
                """,
                [code],
            ).fetchone()
            if a_row and a_row[1]:
                allocation_date = str(a_row[0])[:10]
                parsed_alloc = json.loads(a_row[1])
                if isinstance(parsed_alloc, dict):
                    allocation = {
                        str(k): round(float(v), 2)
                        for k, v in parsed_alloc.items()
                        if v is not None and float(v) > 0
                    }
    except Exception as exc:
        logger.debug("Fund detail DB read failed for %s: %s", code, exc)

    holdings_report = market_db.holdings_report_latest(code)
    user_txs = service.portfolio_db.list_transactions(fund_code=code)
    metrics = _compute_metrics_from_history(history)
    if not metrics and catalog_row:
        metrics = {
            "latest_date": catalog_row.get("latest_date"),
            "latest_price": catalog_row.get("price"),
            "portfolio_size": catalog_row.get("portfolio_size"),
        }

    return {
        "fund_code": code,
        "title": profile.get("title") or catalog_row.get("title") or code,
        "fund_type": catalog_row.get("fund_type") or "YAT",
        "profile": profile,
        "metrics": metrics,
        "history": history,
        "allocation_date": allocation_date,
        "allocation": allocation,
        "holdings_report": holdings_report,
        "user_transactions": user_txs,
    }
