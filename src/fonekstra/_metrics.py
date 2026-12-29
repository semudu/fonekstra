"""Portfolio performance math: XIRR and Time-Weighted Return (TWR) series."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any


def compute_xirr(cashflows: list[tuple[date, float]]) -> float | None:
    """Compute annualized XIRR (%) via bracketed bisection with Newton refinement.

    Negative amounts represent outflows (buys); positive amounts represent
    inflows (sells and terminal portfolio market value).
    """
    if len(cashflows) < 2:
        return None
    has_pos = any(amt > 0 for _, amt in cashflows)
    has_neg = any(amt < 0 for _, amt in cashflows)
    if not (has_pos and has_neg):
        return None

    ordered = sorted(cashflows, key=lambda x: x[0])
    d0 = ordered[0][0]
    span_days = (ordered[-1][0] - d0).days
    if span_days < 1:
        return None

    times = [(dt - d0).days / 365.0 for dt, _ in ordered]
    amounts = [float(amt) for _, amt in ordered]

    def npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 0:
            return float("inf")
        total = 0.0
        for t, a in zip(times, amounts):
            total += a / (base**t)
        return total

    def d_npv(rate: float) -> float:
        base = 1.0 + rate
        if base <= 0:
            return 0.0
        total = 0.0
        for t, a in zip(times, amounts):
            if t != 0:
                total -= t * a / (base ** (t + 1.0))
        return total

    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    for _ in range(20):
        if f_lo * f_hi <= 0:
            break
        hi *= 2.0
        f_hi = npv(hi)
        if hi > 1e6:
            return None

    if f_lo * f_hi > 0:
        return None

    guess = 0.1
    for _ in range(100):
        mid = 0.5 * (lo + hi)
        f_mid = npv(mid)
        if abs(f_mid) < 1e-8 or abs(hi - lo) < 1e-9:
            return round(mid * 100.0, 2)
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
        # Try one guarded Newton step if inside bracket
        df = d_npv(guess)
        if abs(df) > 1e-12:
            cand = guess - npv(guess) / df
            if lo < cand < hi:
                guess = cand
            else:
                guess = mid
        else:
            guess = mid

    return round(0.5 * (lo + hi) * 100.0, 2)


def compute_twr_series(
    transactions: list[dict[str, Any]],
    price_lookup: Callable[[str, str], float | None],
    start_date: str,
    end_date: str,
) -> dict[str, Any]:
    """Compute daily Time-Weighted Return (TWR) index, max drawdown, and volatility."""
    start_dt = date.fromisoformat(start_date[:10])
    end_dt = date.fromisoformat(end_date[:10])
    if start_dt > end_dt or not transactions:
        return {
            "start_date": start_date[:10],
            "end_date": end_date[:10],
            "twr_return_pct": 0.0,
            "max_drawdown_pct": 0.0,
            "annualized_volatility_pct": 0.0,
            "points": [],
        }

    by_date: dict[str, list[dict[str, Any]]] = {}
    holdings: dict[str, float] = {}
    last_price: dict[str, float] = {}

    for tx in sorted(transactions, key=lambda t: (str(t["tx_date"])[:10], int(t.get("id", 0)))):
        td = str(tx["tx_date"])[:10]
        if td < start_date[:10]:
            fc = str(tx["fund_code"]).upper()
            sign = 1.0 if str(tx["tx_type"]).upper() == "BUY" else -1.0
            holdings[fc] = max(0.0, holdings.get(fc, 0.0) + sign * float(tx["units"]))
            last_price[fc] = float(tx["unit_price"])
        elif td <= end_date[:10]:
            by_date.setdefault(td, []).append(tx)

    index_val = 100.0
    peak_idx = 100.0
    max_dd = 0.0
    prev_val: float | None = None
    daily_returns: list[float] = []
    points: list[dict[str, Any]] = []

    cur = start_dt
    while cur <= end_dt:
        ds = cur.isoformat()
        day_cf = 0.0
        for tx in by_date.get(ds, []):
            fc = str(tx["fund_code"]).upper()
            units = float(tx["units"])
            up = float(tx["unit_price"])
            if str(tx["tx_type"]).upper() == "BUY":
                holdings[fc] = holdings.get(fc, 0.0) + units
                day_cf += units * up
            else:
                holdings[fc] = max(0.0, holdings.get(fc, 0.0) - units)
                day_cf -= units * up
            last_price[fc] = up

        # Value open holdings
        mv = 0.0
        for fc, qty in holdings.items():
            if qty <= 1e-10:
                continue
            px = price_lookup(fc, ds)
            if px is not None and px > 0:
                last_price[fc] = px
            use_px = last_price.get(fc, 0.0)
            mv += qty * use_px

        if prev_val is not None and prev_val > 1e-8:
            r_t = (mv - day_cf) / prev_val - 1.0
            if -0.9 < r_t < 5.0:
                index_val *= 1.0 + r_t
                daily_returns.append(r_t)
                peak_idx = max(peak_idx, index_val)
                dd = (index_val - peak_idx) / peak_idx * 100.0
                if dd < max_dd:
                    max_dd = dd

        if mv > 0 or points:
            points.append(
                {
                    "date": ds,
                    "value_tl": round(mv, 2),
                    "twr_index": round(index_val, 4),
                }
            )
            prev_val = mv

        cur += timedelta(days=1)

    vol_pct = 0.0
    if len(daily_returns) >= 2:
        mean_r = sum(daily_returns) / len(daily_returns)
        var = sum((r - mean_r) ** 2 for r in daily_returns) / (len(daily_returns) - 1)
        vol_pct = math.sqrt(var) * math.sqrt(252.0) * 100.0

    return {
        "start_date": start_date[:10],
        "end_date": end_date[:10],
        "twr_return_pct": round(index_val - 100.0, 2),
        "max_drawdown_pct": round(max_dd, 2),
        "annualized_volatility_pct": round(vol_pct, 2),
        "points": points,
    }
