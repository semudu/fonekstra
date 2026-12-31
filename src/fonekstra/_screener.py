"""Fast DuckDB fund screener, sparklines, benchmark-beat facets, CSV export, and fund detail."""

from __future__ import annotations

import csv
import io
import json
import logging
import math
import statistics
import threading
import time
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

from fonekstra import _splits
from fonekstra._fund_classifier import (
    CATEGORY_DEFINITIONS,
    classify_category,
    compute_fund_score,
    compute_fund_score_breakdown,
    derive_flags,
    downsample_sparkline,
    estimate_stopaj_bucket,
    extract_founder,
    spk_risk_from_volatility,
    tefas_asset_label,
)

if TYPE_CHECKING:
    from fonekstra._db import PortfolioDB
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_ACTIVE_MAX_AGE_DAYS = 10
_UNIVERSE_CACHE_TTL_S = 180.0
_BENCH_KEYS = ("CPI_TR", "GOLD_TRY", "USD_TRY", "BIST100")

_SORTABLE_FIELDS = frozenset(
    {
        "portfolio_size",
        "person_count",
        "latest_price",
        "ret_1d",
        "ret_1w",
        "ret_1m",
        "ret_3m",
        "ret_6m",
        "ret_ytd",
        "ret_1y",
        "ret_3y",
        "ret_5y",
        "volatility_1y",
        "max_drawdown_1y",
        "sharpe_1y",
        "management_fee_annual",
        "risk_value",
        "score",
        "age_years",
        "fund_code",
    }
)

_cache_lock = threading.RLock()
_universe_cache: dict[str, Any] = {"key": None, "ts": 0.0, "payload": None}


def invalidate_screener_cache() -> None:
    """Clear the in-memory screener universe snapshot cache."""
    with _cache_lock:
        _universe_cache["key"] = None
        _universe_cache["ts"] = 0.0
        _universe_cache["payload"] = None


def _round_opt(val: Any, digits: int = 2) -> float | None:
    if val is None:
        return None
    f = float(val)
    if math.isnan(f) or math.isinf(f):
        return None
    return round(f, digits)


def _parse_alloc_assets(raw_json: str | None) -> dict[str, float] | None:
    if not raw_json:
        return None
    try:
        parsed = json.loads(raw_json)
    except (ValueError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    # allocation_cache stores either {"assets": {...}} or flat {code: pct}
    src = parsed.get("assets") if isinstance(parsed.get("assets"), dict) else parsed
    out: dict[str, float] = {}
    for k, v in src.items():
        if v is None:
            continue
        try:
            fv = float(v)
            if fv > 0:
                out[str(k)] = fv
        except (TypeError, ValueError):
            continue
    return out or None


def fetch_sparklines_1y(fund_codes: list[str], ref_str: str, *, max_points: int = 28) -> dict[str, list[float]]:
    """Fetch downsampled 1-year price sparklines for *fund_codes* in one DuckDB query."""
    codes = list({c.strip().upper() for c in fund_codes if c.strip()})
    if not codes:
        return {}
    ref_dt = date.fromisoformat(ref_str[:10])
    d_start = (ref_dt - timedelta(days=365)).isoformat()
    out: dict[str, list[float]] = {}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT fund_code, price
                FROM price_adj
                WHERE fund_code IN ({ph})
                  AND date >= CAST(? AS DATE)
                  AND price IS NOT NULL AND price > 0
                ORDER BY fund_code, date ASC
                """,
                [*codes, d_start],
            ).fetchall()
        grouped: dict[str, list[float]] = {}
        for code, px in rows:
            grouped.setdefault(str(code).upper(), []).append(float(px))
        for code, vals in grouped.items():
            out[code] = downsample_sparkline(vals, max_points=max_points)
    except Exception as exc:
        logger.debug("Sparkline fetch failed: %s", exc)
    return out


def _compute_benchmark_1y_returns(portfolio_db: PortfolioDB | None, ref_str: str) -> dict[str, float | None]:
    if portfolio_db is None:
        return {k: None for k in _BENCH_KEYS}
    ref_dt = date.fromisoformat(ref_str[:10])
    start_str = (ref_dt - timedelta(days=365)).isoformat()
    out: dict[str, float | None] = {}
    for key in _BENCH_KEYS:
        try:
            end_pt = portfolio_db.benchmark_get_on_or_before(key, ref_str)
            start_pt = portfolio_db.benchmark_get_on_or_before(key, start_str)
            if end_pt and start_pt and start_pt[1] > 0:
                out[key] = round((end_pt[1] / start_pt[1] - 1.0) * 100.0, 2)
            else:
                out[key] = None
        except Exception as exc:
            logger.debug("Benchmark 1Y threshold failed for %s: %s", key, exc)
            out[key] = None
    return out


def load_universe(*, force_refresh: bool = False) -> dict[str, Any]:
    """Load and enrich the full fund universe from DuckDB with a lock-free fast-path cache."""
    db_sig = getattr(market_db, "_db_path", None) or "__default__"
    now_m = time.monotonic()
    if not force_refresh:
        with _cache_lock:
            if (
                _universe_cache["key"] == db_sig
                and _universe_cache["payload"] is not None
                and (now_m - float(_universe_cache["ts"])) < _UNIVERSE_CACHE_TTL_S
            ):
                return _universe_cache["payload"]

    try:
        with market_db.cursor() as con:
            meta_row = con.execute(
                "SELECT CAST(MAX(date) AS VARCHAR) FROM price_adj"
            ).fetchone()
            ref_str = str(meta_row[0])[:10] if meta_row and meta_row[0] else date.today().isoformat()
            cache_key = db_sig

            ref_dt = date.fromisoformat(ref_str)
            active_cutoff = (ref_dt - timedelta(days=_ACTIVE_MAX_AGE_DAYS)).isoformat()
            d_1w = (ref_dt - timedelta(days=7)).isoformat()
            d_1m = (ref_dt - timedelta(days=30)).isoformat()
            d_3m = (ref_dt - timedelta(days=90)).isoformat()
            d_6m = (ref_dt - timedelta(days=180)).isoformat()
            d_ytd = f"{ref_dt.year}-01-01"
            d_1y = (ref_dt - timedelta(days=365)).isoformat()
            d_3y = (ref_dt - timedelta(days=1095)).isoformat()
            d_5y = (ref_dt - timedelta(days=1825)).isoformat()

            alloc_cutoff = (ref_dt - timedelta(days=45)).isoformat()

            rows = con.execute(
                """
                WITH latest_pc AS (
                    SELECT
                        fund_code,
                        ARG_MAX(price, date) AS latest_price,
                        CAST(MAX(date) AS VARCHAR) AS latest_date,
                        CAST(MIN(date) AS VARCHAR) AS first_date,
                        COUNT(*) AS obs_count,
                        ARG_MAX(portfolio_size, date) AS portfolio_size,
                        ARG_MAX(person_count, date) AS person_count,
                        ARG_MAX(fund_type, date) AS pc_fund_type,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_1w,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_1m,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_3m,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_6m,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_ytd,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_1y,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_3y,
                        ARG_MAX(price, date) FILTER (WHERE date <= CAST(? AS DATE)) AS p_5y
                    FROM price_adj
                    WHERE price IS NOT NULL AND price > 0
                    GROUP BY fund_code
                ),
                prev_pc AS (
                    SELECT fund_code, price AS p_prev FROM (
                        SELECT
                            fund_code,
                            price,
                            ROW_NUMBER() OVER (PARTITION BY fund_code ORDER BY date DESC) AS rn
                        FROM price_adj
                        WHERE price IS NOT NULL AND price > 0 AND date >= CAST(? AS DATE)
                    )
                    WHERE rn = 2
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
                    FROM price_adj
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
                latest_alloc AS (
                    SELECT fund_code, ARG_MAX(asset_json, date) AS asset_json
                    FROM allocation_cache
                    WHERE date >= CAST(? AS DATE)
                    GROUP BY fund_code
                )
                SELECT
                    l.fund_code,
                    COALESCE(m.title, c.title, l.fund_code) AS title,
                    COALESCE(c.fund_type, l.pc_fund_type, 'YAT') AS fund_type,
                    l.latest_price,
                    l.latest_date,
                    l.first_date,
                    l.obs_count,
                    COALESCE(l.portfolio_size, c.portfolio_size) AS portfolio_size,
                    l.person_count,
                    m.founder AS meta_founder,
                    m.category AS meta_category,
                    m.management_fee_annual,
                    m.risk_value AS meta_risk_value,
                    m.is_equity_intensive AS meta_is_eq_int,
                    m.tefas_status,
                    la.asset_json,
                    CASE WHEN pp.p_prev > 0 THEN (l.latest_price / pp.p_prev - 1.0) * 100.0 END AS ret_1d,
                    CASE WHEN l.latest_date > ? AND l.p_1w > 0 THEN (l.latest_price / l.p_1w - 1.0) * 100.0 END AS ret_1w,
                    CASE WHEN l.latest_date > ? AND l.p_1m > 0 THEN (l.latest_price / l.p_1m - 1.0) * 100.0 END AS ret_1m,
                    CASE WHEN l.latest_date > ? AND l.p_3m > 0 THEN (l.latest_price / l.p_3m - 1.0) * 100.0 END AS ret_3m,
                    CASE WHEN l.latest_date > ? AND l.p_6m > 0 THEN (l.latest_price / l.p_6m - 1.0) * 100.0 END AS ret_6m,
                    CASE WHEN l.latest_date > ? AND l.p_ytd > 0 THEN (l.latest_price / l.p_ytd - 1.0) * 100.0 END AS ret_ytd,
                    CASE WHEN l.latest_date > ? AND l.p_1y > 0 THEN (l.latest_price / l.p_1y - 1.0) * 100.0 END AS ret_1y,
                    CASE WHEN l.latest_date > ? AND l.p_3y > 0 THEN (l.latest_price / l.p_3y - 1.0) * 100.0 END AS ret_3y,
                    CASE WHEN l.latest_date > ? AND l.p_5y > 0 THEN (l.latest_price / l.p_5y - 1.0) * 100.0 END AS ret_5y,
                    r.volatility_1y,
                    r.max_drawdown_1y
                FROM latest_pc l
                LEFT JOIN fund_catalog c ON c.fund_code = l.fund_code
                LEFT JOIN fund_metadata m ON m.fund_code = l.fund_code
                LEFT JOIN prev_pc pp ON pp.fund_code = l.fund_code
                LEFT JOIN risk_1y r ON r.fund_code = l.fund_code
                LEFT JOIN latest_alloc la ON la.fund_code = l.fund_code
                """,
                [
                    d_1w,
                    d_1m,
                    d_3m,
                    d_6m,
                    d_ytd,
                    d_1y,
                    d_3y,
                    d_5y,
                    (ref_dt - timedelta(days=45)).isoformat(),
                    d_1y,
                    alloc_cutoff,
                    d_1w,
                    d_1m,
                    d_3m,
                    d_6m,
                    d_ytd,
                    d_1y,
                    d_3y,
                    d_5y,
                ],
            ).fetchall()

        funds: list[dict[str, Any]] = []
        cat_rets_1y: dict[str, list[float]] = {}
        founders_set: set[str] = set()
        fund_types_set: set[str] = set()

        for r in rows:
            code = str(r[0]).upper()
            title = str(r[1] or code)
            ft = str(r[2] or "YAT").upper()
            latest_dt_str = str(r[4])[:10] if r[4] else None
            first_dt_str = str(r[5])[:10] if r[5] else None
            age_years: float | None = None
            if first_dt_str:
                try:
                    age_years = round((ref_dt - date.fromisoformat(first_dt_str)).days / 365.25, 2)
                except ValueError:
                    age_years = None

            is_liquidated = bool(latest_dt_str and latest_dt_str < active_cutoff)
            has_today_price = bool(latest_dt_str == ref_str)
            alloc_assets = _parse_alloc_assets(r[15])
            cat_key, cat_label = classify_category(title, ft, alloc_assets, metadata_category=r[10])
            flags = derive_flags(title, ft, alloc_assets, is_equity_intensive_meta=r[13])
            founder = extract_founder(title, metadata_founder=r[9])

            vol_1y = _round_opt(r[25], 2)
            max_dd_1y = _round_opt(r[26], 2)
            ret_1y = _round_opt(r[22], 2)
            if r[12] is not None:
                risk_value = int(r[12])
                risk_source = "official"
            else:
                risk_value = spk_risk_from_volatility(vol_1y)
                risk_source = "estimated" if risk_value is not None else "missing"

            sharpe_1y: float | None = None
            if ret_1y is not None and vol_1y is not None and vol_1y >= 0.5:
                sharpe_1y = round(ret_1y / vol_1y, 2)

            stopaj_bucket = estimate_stopaj_bucket(
                ft, flags["is_equity_intensive"], cat_key, flags["is_free"]
            )

            if not is_liquidated:
                fund_types_set.add(ft)
                if founder:
                    founders_set.add(founder)
                if ret_1y is not None:
                    cat_rets_1y.setdefault(cat_key, []).append(ret_1y)

            funds.append(
                {
                    "fund_code": code,
                    "title": title,
                    "fund_type": ft,
                    "category": cat_key,
                    "category_label": cat_label,
                    "founder": founder,
                    "latest_price": _round_opt(r[3], 6),
                    "latest_date": latest_dt_str,
                    "first_date": first_dt_str,
                    "age_years": age_years,
                    "is_liquidated": is_liquidated,
                    "has_today_price": has_today_price,
                    "portfolio_size": _round_opt(r[7], 2),
                    "person_count": int(r[8]) if r[8] is not None else None,
                    "management_fee_annual": _round_opt(r[11], 2),
                    "risk_value": risk_value,
                    "risk_source": risk_source,
                    "tefas_status": str(r[14]) if r[14] else None,
                    "is_equity_intensive": flags["is_equity_intensive"],
                    "is_participation": flags["is_participation"],
                    "is_free": flags["is_free"],
                    "is_foreign": flags["is_foreign"],
                    "is_index": flags["is_index"],
                    "stopaj_bucket": stopaj_bucket,
                    "ret_1d": _round_opt(r[16], 2) if not is_liquidated else None,
                    "ret_1w": _round_opt(r[17], 2),
                    "ret_1m": _round_opt(r[18], 2),
                    "ret_3m": _round_opt(r[19], 2),
                    "ret_6m": _round_opt(r[20], 2),
                    "ret_ytd": _round_opt(r[21], 2),
                    "ret_1y": ret_1y,
                    "ret_3y": _round_opt(r[23], 2),
                    "ret_5y": _round_opt(r[24], 2),
                    "volatility_1y": vol_1y,
                    "max_drawdown_1y": max_dd_1y,
                    "sharpe_1y": sharpe_1y,
                    "score": None,
                }
            )

        cat_medians: dict[str, float | None] = {
            ck: round(float(statistics.median(vals)), 2) for ck, vals in cat_rets_1y.items() if vals
        }
        for f in funds:
            if not f["is_liquidated"]:
                f["score"] = compute_fund_score(
                    f["ret_1y"],
                    f["volatility_1y"],
                    f["max_drawdown_1y"],
                    cat_medians.get(f["category"]),
                )

        payload = {
            "as_of_date": ref_str,
            "funds": funds,
            "cat_medians_1y": cat_medians,
            "founders": sorted(founders_set),
            "fund_types": sorted(fund_types_set) or ["YAT"],
        }
        with _cache_lock:
            _universe_cache["key"] = cache_key
            _universe_cache["ts"] = now_m
            _universe_cache["payload"] = payload
        return payload
    except Exception as exc:
        logger.exception("Screener universe load failed: %s", exc)
        return {
            "as_of_date": date.today().isoformat(),
            "funds": [],
            "cat_medians_1y": {},
            "founders": [],
            "fund_types": ["YAT"],
            "error": str(exc),
        }


def _matches_scope(item: dict[str, Any], scope: str) -> bool:
    if scope == "LIQUIDATED":
        return bool(item["is_liquidated"])
    if item["is_liquidated"]:
        return False
    if scope == "ALL":
        return True
    return str(item["fund_type"]).upper() == scope


def _compute_beats(
    item: dict[str, Any],
    bench_1y: dict[str, float | None],
    cat_medians: dict[str, float | None],
) -> dict[str, float | None]:
    r1y = item.get("ret_1y")
    out: dict[str, float | None] = {}
    for k in _BENCH_KEYS:
        thr = bench_1y.get(k)
        out[k] = round(r1y - thr, 2) if r1y is not None and thr is not None else None
    cat_med = cat_medians.get(str(item.get("category")))
    out["CATEGORY"] = round(r1y - cat_med, 2) if r1y is not None and cat_med is not None else None
    return out


def screen_funds(
    query: str = "",
    *,
    scope: str | None = None,
    fund_type: str | None = None,
    category: str | None = None,
    founder: str | None = None,
    risk_values: list[int] | None = None,
    min_aum: float | None = None,
    max_aum: float | None = None,
    min_investors: int | None = None,
    min_age_years: float | None = None,
    stopaj: str | None = None,
    participation: bool | None = None,
    free_fund: bool | None = None,
    foreign: bool | None = None,
    index_fund: bool | None = None,
    today_only: bool = False,
    tefas_status: str | None = None,
    beat: list[str] | None = None,
    portfolio_db: PortfolioDB | None = None,
    sort_by: str = "portfolio_size",
    sort_desc: bool = True,
    limit: int = 50,
    offset: int = 0,
    include_sparkline: bool = True,
) -> dict[str, Any]:
    """Screen, facet, rank, and enrich all TEFAS/BEFAS funds from the cached universe."""
    universe = load_universe()
    ref_str = str(universe["as_of_date"])
    all_funds: list[dict[str, Any]] = universe["funds"]
    cat_medians: dict[str, float | None] = universe["cat_medians_1y"]
    bench_1y = _compute_benchmark_1y_returns(portfolio_db, ref_str)

    # Resolve scope (backward-compatible with legacy fund_type arg)
    eff_scope = (scope or fund_type or "ALL").strip().upper()
    if eff_scope not in {"YAT", "EMK", "BYF", "ALL", "LIQUIDATED"}:
        eff_scope = "ALL"

    # Summary counts across full universe
    active_all = [f for f in all_funds if not f["is_liquidated"]]
    liquidated_count = len(all_funds) - len(active_all)
    total_aum = sum(float(f["portfolio_size"] or 0.0) for f in active_all)
    today_count = sum(1 for f in active_all if f["has_today_price"])

    # Scope pool (before category/beat filters, used for live category counts)
    scope_pool = [f for f in all_funds if _matches_scope(f, eff_scope)]

    cat_count_map: dict[str, int] = {k: 0 for k, _lbl, _col in CATEGORY_DEFINITIONS}
    for f in scope_pool:
        ck = str(f["category"])
        cat_count_map[ck] = cat_count_map.get(ck, 0) + 1
    category_counts = [
        {"key": k, "label": lbl, "color": col, "count": cat_count_map.get(k, 0)}
        for k, lbl, col in CATEGORY_DEFINITIONS
    ]

    # Benchmark outperformance counts on scope pool
    beat_counts: dict[str, int] = {k: 0 for k in (*_BENCH_KEYS, "CATEGORY")}
    for f in scope_pool:
        r1y = f.get("ret_1y")
        if r1y is None:
            continue
        for k in _BENCH_KEYS:
            thr = bench_1y.get(k)
            if thr is not None and r1y > thr:
                beat_counts[k] += 1
        cmed = cat_medians.get(str(f["category"]))
        if cmed is not None and r1y > cmed:
            beat_counts["CATEGORY"] += 1

    # Apply filters
    q = query.strip().upper()
    cat_filter = category.strip().lower() if category and category.strip() else None
    founder_filter = founder.strip().lower() if founder and founder.strip() else None
    risk_set = set(risk_values) if risk_values else None
    stopaj_filter = stopaj.strip().lower() if stopaj and stopaj.strip() else None
    ts_filter = tefas_status.strip().lower() if tefas_status and tefas_status.strip() else None
    beat_keys = [b.strip().upper() for b in (beat or []) if b and b.strip()]

    filtered: list[dict[str, Any]] = []
    for f in scope_pool:
        if q:
            hay = f"{f['fund_code']} {f['title']} {f['founder'] or ''}".upper()
            if q not in hay:
                continue
        if cat_filter and str(f["category"]).lower() != cat_filter:
            continue
        if founder_filter and str(f["founder"] or "").lower() != founder_filter:
            continue
        if risk_set is not None and f["risk_value"] not in risk_set:
            continue
        if min_aum is not None and min_aum > 0:
            if (f["portfolio_size"] or 0.0) < min_aum:
                continue
        if max_aum is not None and max_aum > 0:
            if (f["portfolio_size"] or 0.0) > max_aum:
                continue
        if min_investors is not None and min_investors > 0:
            if (f["person_count"] or 0) < min_investors:
                continue
        if min_age_years is not None and min_age_years > 0:
            if f["age_years"] is None or f["age_years"] < min_age_years:
                continue
        if stopaj_filter and stopaj_filter != "all":
            if f["stopaj_bucket"] != stopaj_filter:
                continue
        if participation is not None and bool(f["is_participation"]) != participation:
            continue
        if free_fund is not None and bool(f["is_free"]) != free_fund:
            continue
        if foreign is not None and bool(f["is_foreign"]) != foreign:
            continue
        if index_fund is not None and bool(f["is_index"]) != index_fund:
            continue
        if today_only and not f["has_today_price"]:
            continue
        if ts_filter == "open":
            st = str(f["tefas_status"] or "").upper()
            if st and "KAPALI" in st and "AÇIK" not in st and "ACIK" not in st:
                continue
        elif ts_filter == "closed":
            st = str(f["tefas_status"] or "").upper()
            if "KAPALI" not in st:
                continue

        if beat_keys:
            r1y = f.get("ret_1y")
            if r1y is None:
                continue
            ok = True
            for bk in beat_keys:
                thr = cat_medians.get(str(f["category"])) if bk == "CATEGORY" else bench_1y.get(bk)
                if thr is None or r1y <= thr:
                    ok = False
                    break
            if not ok:
                continue

        filtered.append(f)

    # Sort with NULLS LAST regardless of sort direction
    eff_sort = sort_by if sort_by in _SORTABLE_FIELDS else "portfolio_size"
    non_null = [f for f in filtered if f.get(eff_sort) is not None]
    nulls = [f for f in filtered if f.get(eff_sort) is None]
    if eff_sort == "fund_code":
        non_null.sort(key=lambda x: str(x["fund_code"]), reverse=sort_desc)
    else:
        non_null.sort(key=lambda x: (float(x[eff_sort]), str(x["fund_code"])), reverse=sort_desc)
    ordered = non_null + nulls

    eff_limit = max(1, min(int(limit), 5000))
    eff_offset = max(0, int(offset))
    page_items = ordered[eff_offset : eff_offset + eff_limit]

    spark_map: dict[str, list[float]] = {}
    if include_sparkline and page_items:
        spark_map = fetch_sparklines_1y([str(x["fund_code"]) for x in page_items], ref_str)

    out_items = [
        {
            **item,
            "beats": _compute_beats(item, bench_1y, cat_medians),
            "sparkline_1y": spark_map.get(str(item["fund_code"]), []) if include_sparkline else [],
        }
        for item in page_items
    ]

    result: dict[str, Any] = {
        "items": out_items,
        "total": len(filtered),
        "as_of_date": ref_str,
        "scope": eff_scope,
        "founders": universe["founders"],
        "fund_types": universe["fund_types"],
        "summary": {
            "total_active_funds": len(active_all),
            "liquidated_funds": liquidated_count,
            "total_aum_tl": round(total_aum, 2),
            "today_priced_count": today_count,
            "scope_total": len(scope_pool),
            "scope_today_count": sum(1 for f in scope_pool if f["has_today_price"]),
        },
        "category_counts": category_counts,
        "benchmark_thresholds": {
            "CPI_TR": bench_1y.get("CPI_TR"),
            "GOLD_TRY": bench_1y.get("GOLD_TRY"),
            "USD_TRY": bench_1y.get("USD_TRY"),
            "BIST100": bench_1y.get("BIST100"),
            "counts": beat_counts,
        },
    }
    if "error" in universe:
        result["error"] = universe["error"]
    return result


def export_screener_csv(**kwargs: Any) -> str:
    """Export filtered screener rows as a clean UTF-8 Turkish-header CSV string."""
    res = screen_funds(**{**kwargs, "limit": 5000, "offset": 0, "include_sparkline": False})
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "Kod",
            "Unvan",
            "Tür",
            "Kategori",
            "Kurucu",
            "Son Tarih",
            "Fiyat",
            "1G %",
            "1H %",
            "1A %",
            "3A %",
            "6A %",
            "YBB %",
            "1Y %",
            "3Y %",
            "5Y %",
            "Risk",
            "Risk Kaynağı",
            "Volatilite %",
            "Max DD %",
            "Sharpe",
            "Skor",
            "Büyüklük TL",
            "Yatırımcı",
            "Yönetim Ücreti %",
            "Stopaj",
        ]
    )
    for f in res["items"]:
        writer.writerow(
            [
                f["fund_code"],
                f["title"],
                f["fund_type"],
                f["category_label"],
                f["founder"] or "",
                f["latest_date"] or "",
                f["latest_price"] if f["latest_price"] is not None else "",
                f["ret_1d"] if f["ret_1d"] is not None else "",
                f["ret_1w"] if f["ret_1w"] is not None else "",
                f["ret_1m"] if f["ret_1m"] is not None else "",
                f["ret_3m"] if f["ret_3m"] is not None else "",
                f["ret_6m"] if f["ret_6m"] is not None else "",
                f["ret_ytd"] if f["ret_ytd"] is not None else "",
                f["ret_1y"] if f["ret_1y"] is not None else "",
                f["ret_3y"] if f["ret_3y"] is not None else "",
                f["ret_5y"] if f["ret_5y"] is not None else "",
                f["risk_value"] if f["risk_value"] is not None else "",
                f["risk_source"],
                f["volatility_1y"] if f["volatility_1y"] is not None else "",
                f["max_drawdown_1y"] if f["max_drawdown_1y"] is not None else "",
                f["sharpe_1y"] if f["sharpe_1y"] is not None else "",
                f["score"] if f["score"] is not None else "",
                f["portfolio_size"] if f["portfolio_size"] is not None else "",
                f["person_count"] if f["person_count"] is not None else "",
                f["management_fee_annual"] if f["management_fee_annual"] is not None else "",
                f["stopaj_bucket"],
            ]
        )
    return buf.getvalue()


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

    ret_1d: float | None = None
    if len(history) >= 2:
        prev_px = float(history[-2]["price"])
        if prev_px > 0:
            ret_1d = round((latest_px / prev_px - 1.0) * 100.0, 2)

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
    sortino_1y: float | None = None
    positive_days_pct: float | None = None
    if len(daily_rets) >= 10:
        mean_r = sum(daily_rets) / len(daily_rets)
        var = sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
        vol_1y = round(math.sqrt(var) * math.sqrt(252.0) * 100.0, 2)
        pos_days = sum(1 for r in daily_rets if r > 0)
        positive_days_pct = round(pos_days / len(daily_rets) * 100.0, 1)
        neg_sq = [r * r for r in daily_rets if r < 0]
        if neg_sq:
            down_vol = math.sqrt(sum(neg_sq) / len(daily_rets)) * math.sqrt(252.0) * 100.0
            if down_vol >= 0.5:
                r1y_tmp = _ret(365)
                if r1y_tmp is not None:
                    sortino_1y = round(r1y_tmp / down_vol, 2)

    ret_1y_val = _ret(365)
    sharpe_1y: float | None = None
    if ret_1y_val is not None and vol_1y is not None and vol_1y >= 0.5:
        sharpe_1y = round(ret_1y_val / vol_1y, 2)

    # Monthly returns (best / worst month) & calendar year returns
    month_ends: dict[str, float] = {}
    year_ends: dict[int, float] = {}
    for row in history:
        d_str = row["date"]
        px = float(row["price"])
        month_ends[d_str[:7]] = px
        year_ends[int(d_str[:4])] = px

    best_month: dict[str, Any] | None = None
    worst_month: dict[str, Any] | None = None
    sorted_months = sorted(month_ends.items())
    if len(sorted_months) >= 2:
        monthly_rets: list[tuple[str, float]] = []
        for idx in range(1, len(sorted_months)):
            m_key, m_px = sorted_months[idx]
            _prev_key, prev_px = sorted_months[idx - 1]
            if prev_px > 0:
                monthly_rets.append((m_key, round((m_px / prev_px - 1.0) * 100.0, 2)))
        if monthly_rets:
            bm = max(monthly_rets, key=lambda x: x[1])
            wm = min(monthly_rets, key=lambda x: x[1])
            best_month = {"month": bm[0], "return_pct": bm[1]}
            worst_month = {"month": wm[0], "return_pct": wm[1]}

    calendar_years: list[dict[str, Any]] = []
    sorted_years = sorted(year_ends.items())
    if len(sorted_years) >= 2:
        for idx in range(1, len(sorted_years)):
            yr, yr_px = sorted_years[idx]
            _py, prev_px = sorted_years[idx - 1]
            if prev_px > 0:
                calendar_years.append(
                    {
                        "year": yr,
                        "return_pct": round((yr_px / prev_px - 1.0) * 100.0, 2),
                        "in_progress": yr == latest_dt.year,
                    }
                )

    return {
        "latest_date": latest["date"],
        "latest_price": round(latest_px, 6),
        "portfolio_size": latest.get("portfolio_size"),
        "person_count": latest.get("person_count"),
        "ret_1d": ret_1d,
        "ret_1w": _ret(7),
        "ret_1m": _ret(30),
        "ret_3m": _ret(90),
        "ret_6m": _ret(180),
        "ret_ytd": _ret(None, ytd=True),
        "ret_1y": ret_1y_val,
        "ret_3y": _ret(1095),
        "ret_5y": _ret(1825),
        "volatility_1y": vol_1y,
        "sharpe_1y": sharpe_1y,
        "sortino_1y": sortino_1y,
        "positive_days_pct": positive_days_pct,
        "best_month": best_month,
        "worst_month": worst_month,
        "calendar_years": calendar_years,
        "max_drawdown_1y": round(max_dd_1y, 2) if h1y else None,
        "max_drawdown_all": round(max_dd_all, 2),
    }


def _compute_monthly_cash_flows(history: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute price-adjusted monthly net cash flows and investor count deltas."""
    if len(history) < 2:
        return {
            "summary": {
                "net_flow_30d_tl": None,
                "net_flow_90d_tl": None,
                "net_flow_1y_tl": None,
                "investor_delta_30d": None,
                "investor_delta_90d": None,
                "investor_delta_1y": None,
            },
            "monthly": [],
        }

    # Cumulative daily price-adjusted net flow anchored at 0
    latest_dt = date.fromisoformat(history[-1]["date"])
    monthly_bucket: dict[str, dict[str, Any]] = {}
    daily_points: list[tuple[str, float, int | None]] = []
    cum_flow = 0.0

    for i in range(1, len(history)):
        prev = history[i - 1]
        cur = history[i]
        p_prev = float(prev["price"])
        p_cur = float(cur["price"])
        a_prev = prev.get("portfolio_size")
        a_cur = cur.get("portfolio_size")
        i_cur = cur.get("person_count")
        flow = 0.0
        has_flow = False
        if a_prev is not None and a_cur is not None and p_prev > 0:
            flow = float(a_cur) - float(a_prev) * (p_cur / p_prev)
            cum_flow += flow
            has_flow = True
        d_str = str(cur["date"])
        daily_points.append((d_str, cum_flow, int(i_cur) if i_cur is not None else None))

        ym = d_str[:7]
        b = monthly_bucket.get(ym)
        if b is None:
            b = {
                "month": ym,
                "net_flow_tl": 0.0,
                "end_aum_tl": None,
                "start_investors": int(prev["person_count"]) if prev.get("person_count") is not None else None,
                "end_investors": None,
                "has_flow": False,
            }
            monthly_bucket[ym] = b
        if has_flow:
            b["net_flow_tl"] += flow
            b["has_flow"] = True
        if a_cur is not None:
            b["end_aum_tl"] = float(a_cur)
        if i_cur is not None:
            b["end_investors"] = int(i_cur)

    def _window_stats(days: int) -> tuple[float | None, int | None]:
        cut = (latest_dt - timedelta(days=days)).isoformat()
        anchor_cum: float | None = None
        anchor_inv: int | None = None
        for ds, cf, inv in daily_points:
            if ds <= cut:
                anchor_cum = cf
                if inv is not None:
                    anchor_inv = inv
            else:
                break
        if anchor_cum is None:
            return None, None
        net_f = round(daily_points[-1][1] - anchor_cum, 2)
        last_inv = history[-1].get("person_count")
        inv_d = (int(last_inv) - anchor_inv) if (last_inv is not None and anchor_inv is not None) else None
        return net_f, inv_d

    nf30, id30 = _window_stats(30)
    nf90, id90 = _window_stats(90)
    nf365, id365 = _window_stats(365)

    all_months = sorted(monthly_bucket.keys())[-18:]
    running = 0.0
    monthly_out: list[dict[str, Any]] = []
    for ym in all_months:
        b = monthly_bucket[ym]
        nf = round(b["net_flow_tl"], 2) if b["has_flow"] else 0.0
        running += nf
        inv_delta = (
            b["end_investors"] - b["start_investors"]
            if (b["end_investors"] is not None and b["start_investors"] is not None)
            else None
        )
        monthly_out.append(
            {
                "month": ym,
                "net_flow_tl": nf,
                "cumulative_flow_tl": round(running, 2),
                "end_aum_tl": round(b["end_aum_tl"], 2) if b["end_aum_tl"] is not None else None,
                "end_investors": b["end_investors"],
                "investor_delta": inv_delta,
            }
        )

    return {
        "summary": {
            "net_flow_30d_tl": nf30,
            "net_flow_90d_tl": nf90,
            "net_flow_1y_tl": nf365,
            "investor_delta_30d": id30,
            "investor_delta_90d": id90,
            "investor_delta_1y": id365,
        },
        "monthly": monthly_out,
    }


def _load_allocation_history(con: Any, fund_code: str, *, months: int = 12) -> list[dict[str, Any]]:
    """Return up to *months* monthly TEFAS instrument-level snapshots from ``allocation_cache``."""
    try:
        rows = con.execute(
            """
            SELECT
                SUBSTR(CAST(date AS VARCHAR), 1, 7) AS ym,
                CAST(MAX(date) AS VARCHAR) AS max_dt,
                ARG_MAX(asset_json, date) AS aj
            FROM allocation_cache
            WHERE fund_code = ?
            GROUP BY 1
            ORDER BY 1 DESC
            LIMIT ?
            """,
            [fund_code, int(months)],
        ).fetchall()
    except Exception as exc:
        logger.debug("Allocation history failed for %s: %s", fund_code, exc)
        return []

    out: list[dict[str, Any]] = []
    for ym, max_dt, aj in reversed(rows):
        parsed = _parse_alloc_assets(aj)
        if not parsed:
            continue
        buckets: dict[str, float] = {}
        for k, v in parsed.items():
            label = tefas_asset_label(k)
            buckets[label] = round(buckets.get(label, 0.0) + float(v), 2)
        out.append({"month": str(ym), "date": str(max_dt)[:10], "buckets": buckets})
    return out


def load_holdings_history(fund_code: str, *, limit: int = 12) -> list[dict[str, Any]]:
    """Load deduplicated historical KAP holdings reports with month-over-month weight deltas."""
    code = fund_code.strip().upper()
    reports: list[dict[str, Any]] = []
    raw_reports: list[tuple[tuple[Any, ...], list[dict[str, Any]]]] = []
    try:
        with market_db.cursor() as con:
            r_rows = con.execute(
                """
                SELECT report_id, report_date, source_url, parse_method,
                       sum_weight_pct, item_count, confidence
                FROM fund_holdings_report
                WHERE fund_code = ?
                ORDER BY COALESCE(report_date, '') DESC, parsed_at DESC
                LIMIT ?
                """,
                [code, int(limit) * 2],
            ).fetchall()

            seen_dates: set[str] = set()
            selected_rows: list[tuple[Any, ...]] = []
            for r in r_rows:
                r_date = str(r[1] or r[0])[:10]
                if r_date in seen_dates:
                    continue
                seen_dates.add(r_date)
                selected_rows.append(r)
                if len(selected_rows) >= int(limit):
                    break

            if selected_rows:
                rids = [str(r[0]) for r in selected_rows]
                ph = ",".join("?" for _ in rids)
                all_i_rows = con.execute(
                    f"""
                    SELECT report_id, canonical_id, isin, ticker, raw_name, asset_class, weight_pct
                    FROM fund_holding_item
                    WHERE report_id IN ({ph})
                    ORDER BY report_id, COALESCE(weight_pct, 0) DESC
                    """,
                    rids,
                ).fetchall()
                items_by_rid: dict[str, list[dict[str, Any]]] = {}
                for ir in all_i_rows:
                    items_by_rid.setdefault(str(ir[0]), []).append(
                        {
                            "canonical_id": str(ir[1]),
                            "isin": ir[2],
                            "ticker": ir[3],
                            "raw_name": ir[4],
                            "name": ir[4] or ir[3] or ir[1],
                            "asset_class": str(ir[5] or "other"),
                            "weight_pct": round(float(ir[6]), 2) if ir[6] is not None else 0.0,
                        }
                    )
                for r in selected_rows:
                    raw_reports.append((r, items_by_rid.get(str(r[0]), [])))
    except Exception as exc:
        logger.debug("Holdings history load failed for %s: %s", code, exc)
        return []

    # Enrich all reports' holdings OUTSIDE market_db.cursor() in a SINGLE batched lookup
    if raw_reports:
        from fonekstra._instruments import enrich_holding_items

        flat_items: list[dict[str, Any]] = []
        slices: list[tuple[int, int]] = []
        for _r, its in raw_reports:
            start = len(flat_items)
            flat_items.extend(its)
            slices.append((start, len(flat_items)))
        enriched_flat = enrich_holding_items(flat_items) if flat_items else []
        for (r, _its), (s, e) in zip(raw_reports, slices, strict=True):
            items = enriched_flat[s:e]
            reports.append(
                {
                    "report_id": str(r[0]),
                    "fund_code": code,
                    "report_date": str(r[1])[:10] if r[1] else None,
                    "source_url": r[2],
                    "parse_method": r[3],
                    "sum_weight_pct": round(float(r[4]), 2) if r[4] is not None else None,
                    "item_count": int(r[5] or len(items)),
                    "confidence": str(r[6] or "unknown"),
                    "holdings": items,
                    "exited_holdings": [],
                }
            )

    # Annotate month-over-month deltas relative to the immediately preceding report
    for idx in range(len(reports) - 1):
        cur_rep = reports[idx]
        prev_rep = reports[idx + 1]
        prev_map: dict[str, dict[str, Any]] = {
            it["canonical_id"]: it for it in prev_rep["holdings"]
        }
        cur_ids: set[str] = set()
        for it in cur_rep["holdings"]:
            cid = it["canonical_id"]
            cur_ids.add(cid)
            prev_it = prev_map.get(cid)
            if prev_it is not None:
                pw = float(prev_it["weight_pct"])
                it["prev_weight_pct"] = pw
                it["delta_pct"] = round(float(it["weight_pct"]) - pw, 2)
                it["is_new"] = False
            else:
                it["prev_weight_pct"] = None
                it["delta_pct"] = None
                it["is_new"] = True

        exited = [
            {
                "canonical_id": pit["canonical_id"],
                "ticker": pit.get("ticker"),
                "name": pit.get("name") or pit.get("raw_name") or pit["canonical_id"],
                "asset_class": pit.get("asset_class") or "other",
                "prev_weight_pct": pit["weight_pct"],
            }
            for cid, pit in prev_map.items()
            if cid not in cur_ids and float(pit.get("weight_pct") or 0.0) >= 0.5
        ]
        exited.sort(key=lambda x: x["prev_weight_pct"], reverse=True)
        cur_rep["exited_holdings"] = exited[:10]

    return reports


def attach_report_exposures(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Give every report its own sector/country/class breakdown, so the UI follows the selection."""
    from fonekstra._exposure import compute_fund_exposure_breakdown

    for idx, report in enumerate(history):
        report["exposure_breakdown"] = compute_fund_exposure_breakdown(
            report["fund_code"],
            max_depth=2,
            prefetched_items=report["holdings"],
            # En güncel rapor alt fonların da güncel halini kullanır.
            as_of=report["report_date"] if idx else None,
        )
    return history


def _unverified_breaks(code: str, history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not history:
        return []
    try:
        return _splits.events(code, history[0]["date"], verified=False)
    except Exception as exc:
        logger.debug("Price break lookup failed for %s: %s", code, exc)
        return []


def get_fund_detail(
    service: FonekstraService,
    fund_code: str,
    *,
    fetch_live: bool = True,
    with_report_exposures: bool = False,
) -> dict[str, Any]:
    """Build complete local-first detail payload for a single TEFAS/KAP fund."""
    code = fund_code.strip().upper()
    if not code:
        raise ValueError("fund_code boş olamaz")

    profile = service.get_fund_meta(code, fetch_live=fetch_live) or {}
    t_status = str(profile.get("tefas_status") or "")
    t_low = t_status.lower()
    is_tefas_traded = "görüyor" in t_low and "görmüyor" not in t_low
    needs_tefas = (profile.get("risk_value") is None and not t_status) or (
        is_tefas_traded
        and not profile.get("start_time")
        and not profile.get("tefas_details_enriched")
    )
    if fetch_live and needs_tefas:
        enriched = service.enrich_tefas_details(code)
        if enriched:
            profile = enriched

    catalog_row: dict[str, Any] = {}
    history: list[dict[str, Any]] = []
    allocation: dict[str, Any] | None = None
    allocation_date: str | None = None
    allocation_history: list[dict[str, Any]] = []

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
                FROM price_adj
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
                allocation = _parse_alloc_assets(a_row[1])

            allocation_history = _load_allocation_history(con, code, months=12)
    except Exception as exc:
        logger.debug("Fund detail DB read failed for %s: %s", code, exc)

    holdings_history = load_holdings_history(code, limit=12)
    holdings_report = (
        holdings_history[0] if holdings_history else market_db.holdings_report_latest(code)
    )
    # Fiyat eğrisiyle aynı pay biriminde (bölünme öncesi işlemler çevrilir).
    user_txs = _splits.to_current_units(service.portfolio_db.list_transactions(fund_code=code))
    metrics = _compute_metrics_from_history(history)
    if not metrics and catalog_row:
        metrics = {
            "latest_date": catalog_row.get("latest_date"),
            "latest_price": catalog_row.get("price"),
            "portfolio_size": catalog_row.get("portfolio_size"),
        }

    title = str(profile.get("title") or catalog_row.get("title") or code)
    ft = str(catalog_row.get("fund_type") or "YAT").upper()
    cat_key, cat_label = classify_category(
        title, ft, allocation, metadata_category=profile.get("category")
    )
    flags = derive_flags(
        title, ft, allocation, is_equity_intensive_meta=profile.get("is_equity_intensive")
    )
    founder = extract_founder(title, metadata_founder=profile.get("founder"))
    if profile.get("risk_value") is not None:
        risk_value = int(profile["risk_value"])
        risk_source = "official"
    else:
        risk_value = spk_risk_from_volatility(metrics.get("volatility_1y"))
        risk_source = "estimated" if risk_value is not None else "missing"
    stopaj_bucket = estimate_stopaj_bucket(
        ft, flags["is_equity_intensive"], cat_key, flags["is_free"]
    )
    is_watchlisted = service.portfolio_db.is_watchlisted(code)

    # Readable Turkish TEFAS allocation list
    allocation_named: list[dict[str, Any]] = []
    if allocation:
        for ak, av in sorted(allocation.items(), key=lambda kv: kv[1], reverse=True):
            allocation_named.append(
                {
                    "code": ak,
                    "label": tefas_asset_label(ak),
                    "pct": round(float(av), 2),
                }
            )

    # Scorecard: score breakdown + category rank + 1Y benchmark beats
    uni = load_universe()
    peers = [
        f
        for f in uni.get("funds", [])
        if not f.get("is_liquidated")
        and f.get("fund_type") == ft
        and f.get("category") == cat_key
        and f.get("ret_1y") is not None
    ]
    peer_rets = [float(p["ret_1y"]) for p in peers]
    cat_median_1y = round(statistics.median(peer_rets), 2) if peer_rets else None
    category_total = len(peers)
    peers_sorted = sorted(peers, key=lambda p: float(p["ret_1y"]), reverse=True)
    category_rank: int | None = None
    for idx_p, p in enumerate(peers_sorted, start=1):
        if str(p.get("fund_code")).upper() == code:
            category_rank = idx_p
            break
    category_percentile = (
        round((1.0 - (category_rank - 1) / max(1, category_total)) * 100.0, 0)
        if category_rank is not None and category_total > 0
        else None
    )

    ret_1y_for_score = metrics.get("ret_1y")
    score_breakdown = compute_fund_score_breakdown(
        ret_1y_for_score,
        metrics.get("volatility_1y"),
        metrics.get("max_drawdown_1y"),
        cat_median_1y,
    )

    ref_str = str(metrics.get("latest_date") or uni.get("as_of_date") or date.today().isoformat())
    bench_1y = _compute_benchmark_1y_returns(
        None if service.security.is_locked() else service.portfolio_db, ref_str
    )
    beats: dict[str, dict[str, Any]] = {}
    for bkey, bret in bench_1y.items():
        if ret_1y_for_score is not None and bret is not None:
            diff = round(float(ret_1y_for_score) - float(bret), 2)
            beats[bkey] = {
                "benchmark_ret_1y": bret,
                "fund_ret_1y": ret_1y_for_score,
                "diff_pp": diff,
                "beat": diff >= 0,
            }
        else:
            beats[bkey] = {
                "benchmark_ret_1y": bret,
                "fund_ret_1y": ret_1y_for_score,
                "diff_pp": None,
                "beat": None,
            }
    if ret_1y_for_score is not None and cat_median_1y is not None:
        cat_diff = round(float(ret_1y_for_score) - float(cat_median_1y), 2)
        beats["CATEGORY"] = {
            "benchmark_ret_1y": cat_median_1y,
            "fund_ret_1y": ret_1y_for_score,
            "diff_pp": cat_diff,
            "beat": cat_diff >= 0,
        }
    else:
        beats["CATEGORY"] = {
            "benchmark_ret_1y": cat_median_1y,
            "fund_ret_1y": ret_1y_for_score,
            "diff_pp": None,
            "beat": None,
        }

    scorecard = {
        "score": score_breakdown["score"] if score_breakdown else None,
        "score_breakdown": score_breakdown,
        "category_rank": category_rank,
        "category_total": category_total,
        "category_percentile": category_percentile,
        "sharpe_1y": metrics.get("sharpe_1y"),
        "sortino_1y": metrics.get("sortino_1y"),
        "positive_days_pct": metrics.get("positive_days_pct"),
        "best_month": metrics.get("best_month"),
        "worst_month": metrics.get("worst_month"),
        "calendar_years": metrics.get("calendar_years") or [],
        "beats": beats,
    }

    cash_flow = _compute_monthly_cash_flows(history)

    from fonekstra._disclosures import load_fund_disclosures_local
    from fonekstra._exposure import compute_fund_exposure_breakdown

    recent_disclosures = load_fund_disclosures_local(code, days_back=365, limit=15)
    latest_items = (
        holdings_report.get("holdings")
        if isinstance(holdings_report, dict) and holdings_report.get("holdings")
        else None
    )
    exposure_breakdown = (
        compute_fund_exposure_breakdown(code, max_depth=2, prefetched_items=latest_items)
        if latest_items
        else None
    )

    return {
        "fund_code": code,
        "title": title,
        "fund_type": ft,
        "category": cat_key,
        "category_label": cat_label,
        "founder": founder,
        "risk_value": risk_value,
        "risk_source": risk_source,
        "stopaj_bucket": stopaj_bucket,
        "is_watchlisted": is_watchlisted,
        "profile": profile,
        "metrics": metrics,
        "scorecard": scorecard,
        "cash_flow": cash_flow,
        "history": history,
        "allocation_date": allocation_date,
        "allocation": allocation,
        "allocation_named": allocation_named,
        "allocation_history": allocation_history,
        "holdings_report": holdings_report,
        "holdings_history": attach_report_exposures(holdings_history) if with_report_exposures else holdings_history,
        "exposure_breakdown": exposure_breakdown,
        "recent_disclosures": recent_disclosures,
        "user_transactions": user_txs,
        "unverified_price_breaks": _unverified_breaks(code, history),
    }
