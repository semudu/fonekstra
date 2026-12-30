"""100% local analytical tools engine: Lump-Sum, DCA, Portfolio Backtest, Risk/Return Map & Similar Funds."""

from __future__ import annotations

import logging
import math
import statistics
from bisect import bisect_left, bisect_right
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

from fonekstra._benchmarks import compare_vs_benchmarks, get_normalized_benchmark_series
from fonekstra._metrics import compute_xirr
from fonekstra._screener import load_universe

if TYPE_CHECKING:
    from fonekstra._db import PortfolioDB

logger = logging.getLogger(__name__)

_BENCH_KEYS = ("CPI_TR", "GOLD_TRY", "USD_TRY", "EUR_TRY", "BIST100")


def _add_months(dt: date, months: int, day_of_month: int) -> date:
    m_total = (dt.year * 12 + (dt.month - 1)) + months
    yr = m_total // 12
    mo = (m_total % 12) + 1
    return date(yr, mo, min(day_of_month, 28))


def _load_price_series(fund_code: str, start_date: str, end_date: str) -> list[tuple[str, float]]:
    code = fund_code.strip().upper()
    with market_db.cursor() as con:
        rows = con.execute(
            """
            SELECT CAST(date AS VARCHAR), price
            FROM price_cache
            WHERE fund_code = ?
              AND date BETWEEN CAST(? AS DATE) AND CAST(? AS DATE)
              AND price IS NOT NULL AND price > 0
            ORDER BY date ASC
            """,
            [code, start_date[:10], end_date[:10]],
        ).fetchall()
    return [(str(r[0])[:10], float(r[1])) for r in rows]


def _downsample_indices(n: int, max_points: int) -> list[int]:
    if n <= max_points:
        return list(range(n))
    step = (n - 1) / (max_points - 1)
    idxs = sorted({int(round(i * step)) for i in range(max_points)})
    if idxs[-1] != n - 1:
        idxs.append(n - 1)
    return idxs


def _max_drawdown(values: list[float]) -> float:
    peak = 0.0
    max_dd = 0.0
    for v in values:
        if v > peak:
            peak = v
        if peak > 0:
            dd = (v - peak) / peak * 100.0
            if dd < max_dd:
                max_dd = dd
    return round(max_dd, 2)


def _bench_lookup_builder(
    portfolio_db: PortfolioDB | None, key: str, start_date: str, end_date: str
) -> tuple[list[str], list[float], float | None]:
    if portfolio_db is None:
        return [], [], None
    # Seed initial value on or before start_date
    seed = portfolio_db.benchmark_get_on_or_before(key, start_date)
    pts = portfolio_db.benchmark_get_range(key, start_date, end_date)
    dates: list[str] = []
    vals: list[float] = []
    for d, v in pts:
        if v > 0:
            dates.append(d)
            vals.append(float(v))
    base_val = seed[1] if seed and seed[1] > 0 else (vals[0] if vals else None)
    return dates, vals, base_val


def _lookup_on_or_before(dates: list[str], vals: list[float], base: float | None, dt: str) -> float | None:
    if not dates:
        return base
    idx = bisect_right(dates, dt) - 1
    if idx >= 0:
        return vals[idx]
    return base


def simulate_lump_sum(
    portfolio_db: PortfolioDB | None,
    fund_code: str,
    amount_tl: float,
    start_date: str,
    end_date: str | None = None,
) -> dict[str, Any]:
    """Simulate investing *amount_tl* into *fund_code* on *start_date* vs benchmarks."""
    code = fund_code.strip().upper()
    amt = float(amount_tl)
    if not code:
        raise ValueError("fund_code zorunludur")
    if amt <= 0:
        raise ValueError("Tutar 0'dan büyük olmalıdır")
    s_date = start_date.strip()[:10]
    e_date = (end_date or date.today().isoformat()).strip()[:10]

    rows = _load_price_series(code, s_date, e_date)
    if len(rows) < 2:
        raise ValueError(f"{code} için seçilen aralıkta yeterli fiyat verisi bulunamadı.")

    actual_start, start_px = rows[0]
    actual_end, end_px = rows[-1]
    units = amt / start_px
    fund_vals = [units * px for _d, px in rows]
    final_val = fund_vals[-1]
    nom_pnl = final_val - amt
    nom_ret_pct = (final_val / amt - 1.0) * 100.0
    span_days = max(1, (date.fromisoformat(actual_end) - date.fromisoformat(actual_start)).days)
    cagr_pct = (
        round(((final_val / amt) ** (365.25 / span_days) - 1.0) * 100.0, 2)
        if span_days >= 90 and final_val > 0
        else None
    )

    alternatives: dict[str, Any] = {}
    bench_lookups: dict[str, tuple[list[str], list[float], float | None]] = {}
    for key in _BENCH_KEYS:
        dlist, vlist, bval = _bench_lookup_builder(portfolio_db, key, actual_start, actual_end)
        bench_lookups[key] = (dlist, vlist, bval)
        end_b = _lookup_on_or_before(dlist, vlist, bval, actual_end)
        if bval and end_b and bval > 0:
            ratio = end_b / bval
            alt_val = amt * ratio
            alternatives[key] = {
                "available": True,
                "final_value_tl": round(alt_val, 2),
                "return_pct": round((ratio - 1.0) * 100.0, 2),
                "diff_tl": round(final_val - alt_val, 2),
            }
        else:
            alternatives[key] = {"available": False, "final_value_tl": None, "return_pct": None, "diff_tl": None}

    cpi_alt = alternatives.get("CPI_TR", {})
    real_val: float | None = None
    real_ret_pct: float | None = None
    if cpi_alt.get("available") and cpi_alt.get("final_value_tl"):
        cpi_ratio = float(cpi_alt["final_value_tl"]) / amt
        if cpi_ratio > 0:
            real_val = round(final_val / cpi_ratio, 2)
            real_ret_pct = round(((final_val / amt) / cpi_ratio - 1.0) * 100.0, 2)

    idxs = _downsample_indices(len(rows), 180)
    series: list[dict[str, Any]] = []
    for i in idxs:
        d_str = rows[i][0]
        pt: dict[str, Any] = {
            "date": d_str,
            "fund_tl": round(fund_vals[i], 2),
        }
        for key in ("GOLD_TRY", "USD_TRY", "BIST100", "CPI_TR"):
            dlist, vlist, bval = bench_lookups[key]
            cur_b = _lookup_on_or_before(dlist, vlist, bval, d_str)
            pt[f"{key.lower()}_tl"] = round(amt * (cur_b / bval), 2) if (bval and cur_b and bval > 0) else None
        series.append(pt)

    return {
        "fund_code": code,
        "amount_tl": round(amt, 2),
        "start_date": actual_start,
        "end_date": actual_end,
        "start_price": round(start_px, 6),
        "end_price": round(end_px, 6),
        "units": round(units, 4),
        "final_value_tl": round(final_val, 2),
        "nominal_pnl_tl": round(nom_pnl, 2),
        "nominal_return_pct": round(nom_ret_pct, 2),
        "cagr_pct": cagr_pct,
        "real_value_tl": real_val,
        "real_return_pct": real_ret_pct,
        "max_drawdown_pct": _max_drawdown(fund_vals),
        "alternatives": alternatives,
        "series": series,
    }


def simulate_dca(
    portfolio_db: PortfolioDB | None,
    fund_code: str,
    monthly_amount_tl: float,
    start_date: str,
    end_date: str | None = None,
    *,
    day_of_month: int = 1,
    inflation_adjust: bool = False,
) -> dict[str, Any]:
    """Simulate recurring monthly investments (DCA) into *fund_code* vs Gold & USD DCA."""
    code = fund_code.strip().upper()
    m_amt = float(monthly_amount_tl)
    if not code:
        raise ValueError("fund_code zorunludur")
    if m_amt <= 0:
        raise ValueError("Aylık tutar 0'dan büyük olmalıdır")
    dom = max(1, min(int(day_of_month), 28))
    s_date = start_date.strip()[:10]
    e_date = (end_date or date.today().isoformat()).strip()[:10]

    rows = _load_price_series(code, s_date, e_date)
    if len(rows) < 2:
        raise ValueError(f"{code} için seçilen aralıkta yeterli fiyat verisi bulunamadı.")

    p_dates = [r[0] for r in rows]
    p_vals = [r[1] for r in rows]
    actual_start = p_dates[0]
    actual_end = p_dates[-1]
    end_dt = date.fromisoformat(actual_end)
    start_dt = date.fromisoformat(actual_start)

    cpi_d, cpi_v, cpi_base = _bench_lookup_builder(portfolio_db, "CPI_TR", actual_start, actual_end)
    gold_d, gold_v, gold_base = _bench_lookup_builder(portfolio_db, "GOLD_TRY", actual_start, actual_end)
    usd_d, usd_v, usd_base = _bench_lookup_builder(portfolio_db, "USD_TRY", actual_start, actual_end)

    total_invested = 0.0
    total_units = 0.0
    gold_units = 0.0
    usd_units = 0.0
    cashflows: list[tuple[date, float]] = []
    series: list[dict[str, Any]] = []
    months_count = 0

    k = 0
    while True:
        target = _add_months(start_dt, k, dom)
        k += 1
        if target < start_dt:
            continue
        if target > end_dt:
            break
        t_str = target.isoformat()
        idx = bisect_left(p_dates, t_str)
        if idx >= len(p_dates):
            break
        tx_date_str = p_dates[idx]
        tx_px = p_vals[idx]

        contrib = m_amt
        if inflation_adjust and cpi_base and cpi_base > 0:
            cur_cpi = _lookup_on_or_before(cpi_d, cpi_v, cpi_base, tx_date_str)
            if cur_cpi and cur_cpi > 0:
                contrib = m_amt * (cur_cpi / cpi_base)

        total_invested += contrib
        total_units += contrib / tx_px
        cashflows.append((date.fromisoformat(tx_date_str), -contrib))
        months_count += 1

        g_px = _lookup_on_or_before(gold_d, gold_v, gold_base, tx_date_str)
        if g_px and g_px > 0:
            gold_units += contrib / g_px
        u_px = _lookup_on_or_before(usd_d, usd_v, usd_base, tx_date_str)
        if u_px and u_px > 0:
            usd_units += contrib / u_px

        series.append(
            {
                "date": tx_date_str,
                "invested_tl": round(total_invested, 2),
                "fund_value_tl": round(total_units * tx_px, 2),
                "gold_value_tl": round(gold_units * g_px, 2) if (g_px and gold_units > 0) else None,
                "usd_value_tl": round(usd_units * u_px, 2) if (u_px and usd_units > 0) else None,
            }
        )

    if months_count == 0:
        raise ValueError("Seçilen tarih aralığında en az 1 aylık alım günü bulunamadı.")

    last_px = p_vals[-1]
    final_val = total_units * last_px
    cashflows.append((end_dt, final_val))

    end_gold = _lookup_on_or_before(gold_d, gold_v, gold_base, actual_end)
    end_usd = _lookup_on_or_before(usd_d, usd_v, usd_base, actual_end)
    end_cpi = _lookup_on_or_before(cpi_d, cpi_v, cpi_base, actual_end)

    nom_pnl = final_val - total_invested
    nom_ret_pct = (final_val / total_invested - 1.0) * 100.0 if total_invested > 0 else 0.0
    gold_final = round(gold_units * end_gold, 2) if (end_gold and gold_units > 0) else None
    usd_final = round(usd_units * end_usd, 2) if (end_usd and usd_units > 0) else None

    real_ret_pct: float | None = None
    if cpi_base and end_cpi and cpi_base > 0 and end_cpi > 0:
        cpi_ratio = end_cpi / cpi_base
        real_ret_pct = round(((1.0 + nom_ret_pct / 100.0) / cpi_ratio - 1.0) * 100.0, 2)

    # Append final valuation date if newer than last contribution date
    if series and series[-1]["date"] < actual_end:
        series.append(
            {
                "date": actual_end,
                "invested_tl": round(total_invested, 2),
                "fund_value_tl": round(final_val, 2),
                "gold_value_tl": gold_final,
                "usd_value_tl": usd_final,
            }
        )

    return {
        "fund_code": code,
        "monthly_amount_tl": round(m_amt, 2),
        "inflation_adjust": inflation_adjust,
        "start_date": actual_start,
        "end_date": actual_end,
        "months_count": months_count,
        "total_invested_tl": round(total_invested, 2),
        "final_value_tl": round(final_val, 2),
        "nominal_pnl_tl": round(nom_pnl, 2),
        "nominal_return_pct": round(nom_ret_pct, 2),
        "avg_cost_price": round(total_invested / total_units, 6) if total_units > 0 else 0.0,
        "latest_price": round(last_px, 6),
        "total_units": round(total_units, 4),
        "xirr_pct": compute_xirr(cashflows),
        "real_return_pct": real_ret_pct,
        "gold_final_value_tl": gold_final,
        "usd_final_value_tl": usd_final,
        "series": series,
    }


def backtest_portfolio(
    portfolio_db: PortfolioDB | None,
    allocations: list[dict[str, Any]],
    start_date: str,
    end_date: str | None = None,
    *,
    initial_capital_tl: float = 100_000.0,
    rebalance: str = "none",
) -> dict[str, Any]:
    """Backtest a custom 1–10 fund basket with optional periodic rebalancing."""
    if not allocations or len(allocations) > 10:
        raise ValueError("Sepet 1 ile 10 arasında fon içermelidir")
    cap = float(initial_capital_tl)
    if cap <= 0:
        raise ValueError("Başlangıç sermayesi 0'dan büyük olmalıdır")

    reb = rebalance.strip().lower()
    if reb not in {"none", "monthly", "quarterly", "yearly"}:
        raise ValueError("rebalance 'none', 'monthly', 'quarterly' veya 'yearly' olmalıdır")

    weights_raw: dict[str, float] = {}
    for item in allocations:
        c = str(item.get("fund_code") or "").strip().upper()
        w = float(item.get("weight_pct") or 0.0)
        if not c or w <= 0:
            continue
        weights_raw[c] = weights_raw.get(c, 0.0) + w
    if not weights_raw:
        raise ValueError("En az 1 geçerli fon ve pozitif ağırlık girilmelidir")

    w_sum = sum(weights_raw.values())
    weights = {c: w / w_sum for c, w in weights_raw.items()}
    codes = sorted(weights.keys())
    s_date = start_date.strip()[:10]
    e_date = (end_date or date.today().isoformat()).strip()[:10]

    series_by_code: dict[str, dict[str, float]] = {}
    missing_codes: list[str] = []
    for c in codes:
        rows = _load_price_series(c, s_date, e_date)
        if not rows:
            missing_codes.append(c)
        else:
            series_by_code[c] = {d: px for d, px in rows}
    if missing_codes:
        raise ValueError(f"Seçilen aralıkta fiyat verisi bulunmayan fon(lar): {', '.join(missing_codes)}")

    actual_start = max(min(mp.keys()) for mp in series_by_code.values())
    all_dates = sorted({d for mp in series_by_code.values() for d in mp if d >= actual_start})
    if len(all_dates) < 5:
        raise ValueError("Tüm fonlar için ortak tarih aralığı çok kısa (<5 işlem günü).")
    actual_end = all_dates[-1]

    last_px: dict[str, float] = {}
    units: dict[str, float] = {}
    # Seed prices on actual_start
    for c in codes:
        mp = series_by_code[c]
        if actual_start in mp:
            last_px[c] = mp[actual_start]
        else:
            first_d = next((d for d in sorted(mp.keys()) if d <= actual_start), None)
            if first_d is not None:
                last_px[c] = mp[first_d]
        units[c] = (cap * weights[c]) / last_px[c]

    values: list[float] = []
    daily_rets: list[float] = []
    rebalance_count = 0
    prev_period_key: tuple[int, int] | None = None

    def _period_key(d_str: str) -> tuple[int, int]:
        dt = date.fromisoformat(d_str)
        if reb == "monthly":
            return (dt.year, dt.month)
        if reb == "quarterly":
            return (dt.year, (dt.month - 1) // 3)
        return (dt.year, 0)

    for idx, d_str in enumerate(all_dates):
        for c in codes:
            px = series_by_code[c].get(d_str)
            if px is not None and px > 0:
                last_px[c] = px
        total_val = sum(units[c] * last_px[c] for c in codes)

        if reb != "none":
            pk = _period_key(d_str)
            if prev_period_key is not None and pk != prev_period_key and total_val > 0:
                for c in codes:
                    units[c] = (total_val * weights[c]) / last_px[c]
                rebalance_count += 1
            prev_period_key = pk

        if idx > 0 and values[-1] > 0:
            daily_rets.append(total_val / values[-1] - 1.0)
        values.append(total_val)

    final_val = values[-1]
    total_ret_pct = (final_val / cap - 1.0) * 100.0
    span_days = max(1, (date.fromisoformat(actual_end) - date.fromisoformat(actual_start)).days)
    cagr_pct = (
        round(((final_val / cap) ** (365.25 / span_days) - 1.0) * 100.0, 2)
        if span_days >= 90 and final_val > 0
        else None
    )
    vol_pct: float | None = None
    sharpe: float | None = None
    if len(daily_rets) >= 10:
        mean_r = sum(daily_rets) / len(daily_rets)
        var = sum((r - mean_r) ** 2 for r in daily_rets) / (len(daily_rets) - 1)
        vol_val = math.sqrt(var) * math.sqrt(252.0) * 100.0
        vol_pct = round(vol_val, 2)
        if vol_val >= 0.5 and cagr_pct is not None:
            sharpe = round(cagr_pct / vol_val, 2)
        elif vol_val >= 0.5:
            sharpe = round(total_ret_pct / vol_val, 2)

    final_weights = [
        {
            "fund_code": c,
            "target_pct": round(weights[c] * 100.0, 2),
            "final_pct": round((units[c] * last_px[c]) / final_val * 100.0, 2) if final_val > 0 else 0.0,
            "final_value_tl": round(units[c] * last_px[c], 2),
        }
        for c in sorted(codes, key=lambda k: weights[k], reverse=True)
    ]

    bench_comp: dict[str, Any] | None = None
    bench_series: dict[str, Any] = {}
    if portfolio_db is not None:
        bench_comp = compare_vs_benchmarks(
            portfolio_db,
            portfolio_gross_return_pct=total_ret_pct,
            portfolio_net_return_pct=total_ret_pct,
            start_date=actual_start,
            end_date=actual_end,
            refresh=False,
        )
        bench_series = get_normalized_benchmark_series(portfolio_db, actual_start, actual_end)

    idxs = _downsample_indices(len(all_dates), 220)
    peak = 0.0
    series_out: list[dict[str, Any]] = []
    for i in idxs:
        v = values[i]
        if v > peak:
            peak = v
        dd = round((v - peak) / peak * 100.0, 2) if peak > 0 else 0.0
        series_out.append(
            {
                "date": all_dates[i],
                "value_tl": round(v, 2),
                "index": round((v / cap) * 100.0, 2),
                "drawdown_pct": dd,
            }
        )

    return {
        "start_date": actual_start,
        "end_date": actual_end,
        "initial_capital_tl": round(cap, 2),
        "final_value_tl": round(final_val, 2),
        "total_return_pct": round(total_ret_pct, 2),
        "cagr_pct": cagr_pct,
        "real_return_pct": bench_comp.get("real_gross_return_pct") if bench_comp else None,
        "volatility_pct": vol_pct,
        "max_drawdown_pct": _max_drawdown(values),
        "sharpe": sharpe,
        "rebalance": reb,
        "rebalance_count": rebalance_count,
        "final_weights": final_weights,
        "benchmarks": bench_comp.get("benchmarks") if bench_comp else {},
        "benchmark_series": bench_series,
        "series": series_out,
    }


def get_risk_return_map(
    *,
    scope: str = "YAT",
    category: str | None = None,
    min_aum: float = 10_000_000.0,
    period: str = "ret_1y",
    held_codes: set[str] | None = None,
    portfolio_db: PortfolioDB | None = None,
) -> dict[str, Any]:
    """Return all active funds positioned on (volatility_1y, return) for scatter visualization."""
    eff_scope = (scope or "YAT").strip().upper()
    eff_period = period if period in {"ret_1y", "ret_ytd", "ret_3y", "ret_6m", "ret_1m"} else "ret_1y"
    cat_filter = category.strip().lower() if category and category.strip() else None
    held_set = {c.upper() for c in (held_codes or set())}

    universe = load_universe()
    ref_str = str(universe["as_of_date"])

    points: list[dict[str, Any]] = []
    vols: list[float] = []
    rets: list[float] = []

    for f in universe["funds"]:
        if f["is_liquidated"]:
            continue
        if eff_scope != "ALL" and str(f["fund_type"]).upper() != eff_scope:
            continue
        if cat_filter and str(f["category"]).lower() != cat_filter:
            continue
        aum = float(f["portfolio_size"] or 0.0)
        if min_aum > 0 and aum < min_aum:
            continue
        vol = f.get("volatility_1y")
        ret = f.get(eff_period)
        if vol is None or ret is None:
            continue
        v_f = float(vol)
        r_f = float(ret)
        if v_f > 120 or abs(r_f) > 500:
            continue
        vols.append(v_f)
        rets.append(r_f)
        points.append(
            {
                "fund_code": f["fund_code"],
                "title": f["title"],
                "fund_type": f["fund_type"],
                "category": f["category"],
                "category_label": f["category_label"],
                "founder": f["founder"],
                "volatility_1y": round(v_f, 2),
                "return_pct": round(r_f, 2),
                "portfolio_size": round(aum, 2),
                "risk_value": f["risk_value"],
                "score": f["score"],
                "is_held": str(f["fund_code"]).upper() in held_set,
            }
        )

    bench_refs: dict[str, float | None] = {}
    if eff_period == "ret_1y" and portfolio_db is not None:
        start_1y = (date.fromisoformat(ref_str) - timedelta(days=365)).isoformat()
        for key in ("CPI_TR", "GOLD_TRY", "USD_TRY", "BIST100"):
            e_pt = portfolio_db.benchmark_get_on_or_before(key, ref_str)
            s_pt = portfolio_db.benchmark_get_on_or_before(key, start_1y)
            bench_refs[key] = (
                round((e_pt[1] / s_pt[1] - 1.0) * 100.0, 2)
                if e_pt and s_pt and s_pt[1] > 0
                else None
            )

    return {
        "as_of_date": ref_str,
        "scope": eff_scope,
        "period": eff_period,
        "count": len(points),
        "median_vol": round(float(statistics.median(vols)), 2) if vols else None,
        "median_ret": round(float(statistics.median(rets)), 2) if rets else None,
        "benchmark_refs": bench_refs,
        "points": points,
    }


def find_similar_funds(
    fund_code: str,
    *,
    days: int = 365,
    limit: int = 10,
) -> dict[str, Any]:
    """Find most similarly moving & best diversifying funds using DuckDB daily return ``CORR``."""
    code = fund_code.strip().upper()
    if not code:
        raise ValueError("fund_code zorunludur")
    eff_days = max(30, min(int(days), 1825))
    eff_limit = max(3, min(int(limit), 30))

    universe = load_universe()
    ref_str = str(universe["as_of_date"])
    ref_dt = date.fromisoformat(ref_str)
    start_str = (ref_dt - timedelta(days=eff_days)).isoformat()
    uni_map = {str(f["fund_code"]): f for f in universe["funds"] if not f["is_liquidated"]}

    corr_rows: list[tuple[str, float, int]] = []
    try:
        with market_db.cursor() as con:
            rows = con.execute(
                """
                WITH rets AS (
                    SELECT
                        fund_code,
                        date,
                        (price / NULLIF(LAG(price) OVER (PARTITION BY fund_code ORDER BY date), 0)) - 1.0 AS ret
                    FROM price_cache
                    WHERE date >= CAST(? AS DATE) AND price IS NOT NULL AND price > 0
                ),
                target AS (
                    SELECT date, ret FROM rets WHERE fund_code = ? AND ret IS NOT NULL
                )
                SELECT
                    r.fund_code,
                    CORR(t.ret, r.ret) AS corr_val,
                    COUNT(*) AS overlap_days
                FROM rets r
                INNER JOIN target t ON t.date = r.date
                WHERE r.fund_code <> ? AND r.ret IS NOT NULL
                GROUP BY r.fund_code
                HAVING COUNT(*) >= 15
                """,
                [start_str, code, code],
            ).fetchall()
        for c_other, corr_v, cnt in rows:
            if corr_v is None:
                continue
            fv = float(corr_v)
            if math.isnan(fv) or math.isinf(fv):
                continue
            cu = str(c_other).upper()
            if cu in uni_map:
                corr_rows.append((cu, round(fv, 3), int(cnt)))
    except Exception as exc:
        logger.exception("Similar funds correlation failed for %s: %s", code, exc)
        raise

    if not corr_rows:
        raise ValueError(f"{code} için yeterli ortak fiyat günü bulunamadı.")

    # Optional KAP holdings overlap for returned top/bottom items only
    target_hr = market_db.holdings_report_latest(code)
    target_hw: dict[str, float] = {}
    if target_hr and target_hr.get("holdings"):
        target_hw = {
            str(h.get("canonical_id") or h.get("ticker") or h.get("raw_name") or ""): float(h.get("weight_pct") or 0.0)
            for h in target_hr["holdings"]
            if h.get("weight_pct")
        }

    def _enrich(entry: tuple[str, float, int]) -> dict[str, Any]:
        cu, corr_v, cnt = entry
        m = uni_map[cu]
        overlap_pct: float | None = None
        if target_hw:
            hr = market_db.holdings_report_latest(cu)
            if hr and hr.get("holdings"):
                hw = {
                    str(h.get("canonical_id") or h.get("ticker") or h.get("raw_name") or ""): float(h.get("weight_pct") or 0.0)
                    for h in hr["holdings"]
                    if h.get("weight_pct")
                }
                overlap_pct = round(sum(min(w, hw[k]) for k, w in target_hw.items() if k in hw), 2)
        return {
            "fund_code": cu,
            "title": m["title"],
            "fund_type": m["fund_type"],
            "category": m["category"],
            "category_label": m["category_label"],
            "founder": m["founder"],
            "correlation": corr_v,
            "overlap_days": cnt,
            "holdings_overlap_pct": overlap_pct,
            "ret_1y": m["ret_1y"],
            "volatility_1y": m["volatility_1y"],
            "portfolio_size": m["portfolio_size"],
            "risk_value": m["risk_value"],
            "score": m["score"],
        }

    most_sim = [_enrich(x) for x in sorted(corr_rows, key=lambda x: x[1], reverse=True)[:eff_limit]]
    best_div = [_enrich(x) for x in sorted(corr_rows, key=lambda x: x[1])[:eff_limit]]

    target_meta = uni_map.get(code) or {"fund_code": code, "title": code, "category_label": "—"}
    return {
        "as_of_date": ref_str,
        "days": eff_days,
        "target": {
            "fund_code": code,
            "title": target_meta.get("title", code),
            "category": target_meta.get("category"),
            "category_label": target_meta.get("category_label"),
            "founder": target_meta.get("founder"),
            "ret_1y": target_meta.get("ret_1y"),
            "volatility_1y": target_meta.get("volatility_1y"),
            "risk_value": target_meta.get("risk_value"),
        },
        "compared_count": len(corr_rows),
        "most_similar": most_sim,
        "best_diversifiers": best_div,
    }
