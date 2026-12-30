"""DuckDB market queries, bulk price lookups, and official TEFAS profile enrichment."""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections.abc import Callable
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db
from fon_mcp._rate_limit import Priority
from fon_mcp._tefas_utils import fetch_with_fallback, to_business_day
from fon_mcp.tools import kap as kap_tools
from fon_mcp.tools import tefas as tefas_tools
from tefas_client import Tefas

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)


class MarketToolRegistry:
    """Internal helper to reuse fon-mcp's battle-tested tool functions in-process."""

    def __init__(self) -> None:
        self.tools: dict[str, Any] = {}

    def tool(self, **_kw: Any):
        def _deco(fn: Any) -> Any:
            self.tools[fn.__name__] = fn
            return fn

        return _deco


def create_market_tools() -> dict[str, Any]:
    reg = MarketToolRegistry()
    tefas_tools.register(reg)  # type: ignore[arg-type]
    kap_tools.register(reg)  # type: ignore[arg-type]
    return reg.tools


def bulk_latest_prices(fund_codes: list[str]) -> dict[str, float]:
    """Load latest cached prices for *fund_codes* in one DuckDB query."""
    codes = [c.strip().upper() for c in fund_codes if c.strip()]
    if not codes:
        return {}
    out: dict[str, float] = {}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT fund_code, price FROM (
                    SELECT fund_code, price,
                           ROW_NUMBER() OVER (PARTITION BY fund_code ORDER BY date DESC) AS rn
                    FROM price_cache
                    WHERE fund_code IN ({ph}) AND price IS NOT NULL AND price > 0
                )
                WHERE rn = 1
                """,
                codes,
            ).fetchall()
            for code, price in rows:
                out[str(code).upper()] = float(price)
    except Exception as exc:
        logger.debug("Bulk latest price lookup failed: %s", exc)
    for code in codes:
        if code in out:
            continue
        snap = market_db.snapshot_cache_get(code, 7 * 86400)
        if snap and snap.get("price"):
            out[code] = float(snap["price"])
    return out


def bulk_fund_meta(fund_codes: list[str]) -> dict[str, dict[str, Any]]:
    """Load fund metadata in one query, falling back to ``fund_catalog`` for titles/types."""
    codes = [c.strip().upper() for c in fund_codes if c.strip()]
    if not codes:
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT fund_code, title, category, is_equity_intensive,
                       founder, management_fee_annual, risk_value, tefas_status
                FROM fund_metadata
                WHERE fund_code IN ({ph})
                """,
                codes,
            ).fetchall()
            for code, title, category, is_eq, founder, mgmt_fee, risk, t_status in rows:
                out[str(code).upper()] = {
                    "fund_code": str(code).upper(),
                    "title": title,
                    "category": category,
                    "is_equity_intensive": is_eq,
                    "founder": founder,
                    "management_fee_annual": mgmt_fee,
                    "risk_value": risk,
                    "tefas_status": t_status,
                }

            missing = [c for c in codes if c not in out]
            if missing:
                ph_m = ",".join("?" for _ in missing)
                c_rows = con.execute(
                    f"SELECT fund_code, title, fund_type FROM fund_catalog WHERE fund_code IN ({ph_m})",
                    missing,
                ).fetchall()
                for code, title, ft in c_rows:
                    out[str(code).upper()] = {
                        "fund_code": str(code).upper(),
                        "title": title,
                        "fund_type": ft,
                    }
    except Exception as exc:
        logger.debug("Bulk fund meta lookup failed: %s", exc)
    return out


def build_bulk_price_lookup(
    fund_codes: list[str], end_date: str
) -> Callable[[str, str], float | None]:
    """Load entire price history for *fund_codes* once and return an O(log N) lookup."""
    codes = list({c.strip().upper() for c in fund_codes if c.strip()})
    series_map: dict[str, tuple[list[str], list[float]]] = {}
    if codes:
        try:
            with market_db.cursor() as con:
                ph = ",".join("?" for _ in codes)
                rows = con.execute(
                    f"""
                    SELECT fund_code, CAST(date AS VARCHAR) AS d, price
                    FROM price_cache
                    WHERE fund_code IN ({ph})
                      AND date <= CAST(? AS DATE)
                      AND price IS NOT NULL AND price > 0
                    ORDER BY fund_code, date ASC
                    """,
                    [*codes, end_date[:10]],
                ).fetchall()
            tmp_dates: dict[str, list[str]] = {}
            tmp_prices: dict[str, list[float]] = {}
            for code, ds, price in rows:
                cu = str(code).upper()
                tmp_dates.setdefault(cu, []).append(str(ds)[:10])
                tmp_prices.setdefault(cu, []).append(float(price))
            for cu, dlist in tmp_dates.items():
                series_map[cu] = (dlist, tmp_prices[cu])
        except Exception as exc:
            logger.debug("Bulk price lookup build failed: %s", exc)

    def _lookup(code: str, date_str: str) -> float | None:
        pair = series_map.get(code.strip().upper())
        if not pair:
            return None
        dates, prices = pair
        idx = bisect_right(dates, date_str[:10]) - 1
        if idx >= 0:
            return prices[idx]
        return None

    return _lookup


def get_latest_price(fund_code: str, *, fetch_live: bool = True) -> float | None:
    code = fund_code.strip().upper()
    snap = market_db.snapshot_cache_get(code, 7 * 86400)
    if snap and snap.get("price"):
        return float(snap["price"])

    try:
        with market_db.cursor() as con:
            row = con.execute(
                "SELECT price FROM price_cache WHERE fund_code = ? AND price IS NOT NULL ORDER BY date DESC LIMIT 1",
                [code],
            ).fetchone()
        if row and row[0] is not None:
            return float(row[0])
    except Exception as exc:
        logger.debug("Latest cached price read failed for %s: %s", code, exc)

    if not fetch_live:
        return None

    try:
        end_dt = to_business_day(date.today())
        start_dt = to_business_day(end_dt - timedelta(days=7))
        funds = fetch_with_fallback(code, start_dt, end_dt)
        if code in funds and funds[code].history:
            latest = funds[code].latest()
            if latest and latest.price:
                entries = [
                    {
                        "date": h.date.isoformat(),
                        "price": h.price,
                        "portfolio_size": h.market_cap,
                        "share_count": h.number_of_shares,
                        "person_count": h.number_of_investors,
                    }
                    for h in funds[code].history
                ]
                market_db.price_cache_set(
                    code,
                    entries,
                    start_date=start_dt.isoformat(),
                    end_date=end_dt.isoformat(),
                )
                return float(latest.price)
    except Exception as exc:
        logger.debug("Live price fallback failed for %s: %s", code, exc)
    return None


def get_price_on_or_before(fund_code: str, date_str: str) -> float | None:
    code = fund_code.strip().upper()
    try:
        with market_db.cursor() as con:
            row = con.execute(
                "SELECT price FROM price_cache WHERE fund_code = ? AND date <= ? AND price IS NOT NULL ORDER BY date DESC LIMIT 1",
                [code, date_str[:10]],
            ).fetchone()
        if row and row[0] is not None:
            return float(row[0])
    except Exception as exc:
        logger.debug("Price-on-or-before read failed for %s: %s", code, exc)
    return None


def get_fund_meta(
    service: FonekstraService, fund_code: str, *, fetch_live: bool = False
) -> dict[str, Any] | None:
    code = fund_code.strip().upper()
    cached = market_db.fund_metadata_get(code, 30 * 86400)
    if cached is not None:
        return cached
    if not fetch_live:
        return None
    try:
        res = service.market_tools()["get_fund_profile"](code)
        return res if "error" not in res else None
    except Exception as exc:
        logger.debug("Metadata fetch failed for %s: %s", code, exc)
        return None


def enrich_tefas_details(
    service: FonekstraService, fund_code: str, *, priority: Priority = Priority.HIGH
) -> dict[str, Any] | None:
    """Fetch official TEFAS ``fetch_details`` (risk 1–7, status, valor, ISIN) and merge into DuckDB."""
    code = fund_code.strip().upper()
    if not code:
        return None
    existing = market_db.fund_metadata_get(code, 365 * 86400) or {}
    try:
        details = service.market_engine.call_tefas(
            lambda tefas, _c=code: tefas.fetch_details(_c),
            client_cls=Tefas,
            priority=priority,
        )
        merged: dict[str, Any] = {
            **existing,
            "fund_code": code,
            "title": existing.get("title") or details.title,
            "isin": details.isin_code or existing.get("isin"),
            "risk_value": details.risk_value if details.risk_value is not None else existing.get("risk_value"),
            "buy_valor": details.buy_valor if details.buy_valor is not None else existing.get("buy_valor"),
            "sell_valor": details.sell_valor if details.sell_valor is not None else existing.get("sell_valor"),
            "tefas_status": details.tefas_status or existing.get("tefas_status"),
            "kap_link": details.kap_link or existing.get("kap_link"),
            "interest_content": details.interest_content or existing.get("interest_content"),
            "start_time": details.start_time or existing.get("start_time"),
            "end_time": details.end_time or existing.get("end_time"),
            "min_buy_amount": details.min_buy_amount if details.min_buy_amount is not None else existing.get("min_buy_amount"),
            "max_buy_amount": details.max_buy_amount if details.max_buy_amount is not None else existing.get("max_buy_amount"),
            "min_sell_amount": details.min_sell_amount if details.min_sell_amount is not None else existing.get("min_sell_amount"),
            "max_sell_amount": details.max_sell_amount if details.max_sell_amount is not None else existing.get("max_sell_amount"),
            "entry_commission": details.entry_commission if details.entry_commission is not None else existing.get("entry_commission"),
            "exit_commission": details.exit_commission if details.exit_commission is not None else existing.get("exit_commission"),
            "tefas_details_enriched": True,
        }
        market_db.fund_metadata_set(code, merged)
        return merged
    except Exception as exc:
        logger.debug("TEFAS fetch_details failed for %s: %s", code, exc)
        return existing or None


def search_catalog_funds(query: str = "", *, limit: int = 25) -> list[dict[str, Any]]:
    """Instant local search over ``fund_catalog`` + ``fund_metadata`` in DuckDB."""
    q = query.strip().upper()
    lim = max(1, min(int(limit), 100))
    try:
        with market_db.cursor() as con:
            if q:
                rows = con.execute(
                    """
                    SELECT c.fund_code,
                           COALESCE(m.title, c.title) AS title,
                           c.fund_type,
                           c.price,
                           CAST(c.latest_date AS VARCHAR) AS latest_date,
                           c.portfolio_size,
                           m.founder,
                           m.management_fee_annual,
                           m.risk_value
                    FROM fund_catalog c
                    LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                    WHERE UPPER(c.fund_code) LIKE ?
                       OR UPPER(COALESCE(m.title, c.title)) LIKE ?
                       OR UPPER(COALESCE(m.founder, '')) LIKE ?
                    ORDER BY
                        CASE WHEN UPPER(c.fund_code) = ? THEN 0
                             WHEN UPPER(c.fund_code) LIKE ? THEN 1
                             ELSE 2 END,
                        COALESCE(c.portfolio_size, 0) DESC
                    LIMIT ?
                    """,
                    [f"%{q}%", f"%{q}%", f"%{q}%", q, f"{q}%", lim],
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT c.fund_code,
                           COALESCE(m.title, c.title) AS title,
                           c.fund_type,
                           c.price,
                           CAST(c.latest_date AS VARCHAR) AS latest_date,
                           c.portfolio_size,
                           m.founder,
                           m.management_fee_annual,
                           m.risk_value
                    FROM fund_catalog c
                    LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                    ORDER BY COALESCE(c.portfolio_size, 0) DESC
                    LIMIT ?
                    """,
                    [lim],
                ).fetchall()
        return [
            {
                "fund_code": str(r[0]).upper(),
                "title": str(r[1] or r[0]),
                "fund_type": str(r[2] or "YAT"),
                "price": float(r[3]) if r[3] is not None else None,
                "latest_date": str(r[4])[:10] if r[4] else None,
                "portfolio_size": float(r[5]) if r[5] is not None else None,
                "founder": str(r[6]) if r[6] else None,
                "management_fee_annual": float(r[7]) if r[7] is not None else None,
                "risk_value": int(r[8]) if r[8] is not None else None,
            }
            for r in rows
        ]
    except Exception as exc:
        logger.debug("Catalog search failed: %s", exc)
        return []


def get_fund_price_for_date(
    fund_code: str, tx_date: str, *, fetch_live: bool = True
) -> dict[str, Any]:
    """Lookup TEFAS unit price for *fund_code* on or immediately before *tx_date*."""
    code = fund_code.strip().upper()
    req_str = tx_date.strip()[:10]
    req_dt = date.fromisoformat(req_str)
    min_dt = (req_dt - timedelta(days=10)).isoformat()

    def _query_db() -> tuple[str, float] | None:
        try:
            with market_db.cursor() as con:
                row = con.execute(
                    """
                    SELECT CAST(date AS VARCHAR), price
                    FROM price_cache
                    WHERE fund_code = ?
                      AND date <= CAST(? AS DATE)
                      AND date >= CAST(? AS DATE)
                      AND price IS NOT NULL AND price > 0
                    ORDER BY date DESC
                    LIMIT 1
                    """,
                    [code, req_str, min_dt],
                ).fetchone()
            if row and row[1] is not None:
                return str(row[0])[:10], float(row[1])
        except Exception as exc:
            logger.debug("Cached price-for-date failed for %s: %s", code, exc)
        return None

    hit = _query_db()
    if hit is not None:
        return {
            "fund_code": code,
            "requested_date": req_str,
            "price_date": hit[0],
            "price": hit[1],
            "source": "cache",
        }

    if fetch_live:
        try:
            end_dt = to_business_day(min(req_dt, date.today()))
            start_dt = to_business_day(end_dt - timedelta(days=10))
            funds = fetch_with_fallback(code, start_dt, end_dt)
            if code in funds and funds[code].history:
                entries = [
                    {
                        "date": h.date.isoformat(),
                        "price": h.price,
                        "portfolio_size": h.market_cap,
                        "share_count": h.number_of_shares,
                        "person_count": h.number_of_investors,
                    }
                    for h in funds[code].history
                ]
                market_db.price_cache_set(
                    code,
                    entries,
                    start_date=start_dt.isoformat(),
                    end_date=end_dt.isoformat(),
                )
                hit = _query_db()
                if hit is not None:
                    return {
                        "fund_code": code,
                        "requested_date": req_str,
                        "price_date": hit[0],
                        "price": hit[1],
                        "source": "tefas_live",
                    }
        except Exception as exc:
            logger.debug(
                "Live price-for-date lookup failed for %s @ %s: %s", code, req_str, exc
            )

    return {
        "fund_code": code,
        "requested_date": req_str,
        "price_date": None,
        "price": None,
        "source": "not_found",
    }
