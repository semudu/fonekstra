"""Deterministic FIFO lot accounting and Brüt/Net P&L engine."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from typing import Any

TaxResolver = Callable[[str, float | None], tuple[float, str]]


@dataclass
class _Lot:
    buy_date: str
    units: float
    cost_price: float
    tax_override: float | None


def classify_fund_for_tax(meta: dict[str, Any] | None) -> str:
    """Classify a fund into ``equity_intensive``, ``fx_eurobond``, or ``standard``."""
    if not meta:
        return "standard"
    if meta.get("is_equity_intensive"):
        return "equity_intensive"
    title = str(meta.get("title") or "").upper()
    category = str(meta.get("category") or "").upper()
    combined = f"{title} {category}"
    if "HİSSE SENEDİ YOĞUN" in combined or "HISSE SENEDI YOGUN" in combined:
        return "equity_intensive"
    if any(kw in combined for kw in ("EUROBOND", "DÖVİZ", "DOVIZ", "YABANCI")):
        return "fx_eurobond"
    return "standard"


def compute_fund_fifo(
    fund_code: str,
    transactions: list[dict[str, Any]],
    *,
    current_price: float | None,
    as_of_date: date | str | None = None,
    tax_resolver: TaxResolver,
) -> dict[str, Any]:
    """Compute FIFO open lots, realized/unrealized gross & net P&L, and estimated stopaj."""
    code = fund_code.strip().upper()
    as_of_dt = (
        date.fromisoformat(as_of_date[:10])
        if isinstance(as_of_date, str)
        else (as_of_date or date.today())
    )

    ordered = sorted(
        transactions,
        key=lambda t: (
            str(t["tx_date"])[:10],
            0 if t["tx_type"] == "BUY" else 1,
            int(t.get("id", 0)),
        ),
    )

    lots: deque[_Lot] = deque()
    realized_events: list[dict[str, Any]] = []
    realized_gross = 0.0
    realized_tax = 0.0
    total_fees = 0.0
    first_buy_date: str | None = None
    last_sell_date: str | None = None

    for tx in ordered:
        tx_type = str(tx["tx_type"]).upper()
        tx_date = str(tx["tx_date"])[:10]
        units = float(tx["units"])
        unit_price = float(tx["unit_price"])
        fee = float(tx.get("fee_tl") or 0.0)
        tx_override = tx.get("tax_rate_override")
        tx_override_f = float(tx_override) if tx_override is not None else None
        total_fees += fee

        if tx_type == "BUY":
            if first_buy_date is None or tx_date < first_buy_date:
                first_buy_date = tx_date
            lots.append(
                _Lot(
                    buy_date=tx_date,
                    units=units,
                    cost_price=unit_price,
                    tax_override=tx_override_f,
                )
            )
            continue

        if last_sell_date is None or tx_date > last_sell_date:
            last_sell_date = tx_date

        # SELL: consume oldest lots first
        remaining = units
        sale_cost = 0.0
        sale_gross = 0.0
        sale_tax = 0.0
        while remaining > 1e-10 and lots:
            head = lots[0]
            take = min(head.units, remaining)
            lot_cost = take * head.cost_price
            lot_proceeds = take * unit_price
            lot_gain = lot_proceeds - lot_cost
            eff_override = tx_override_f if tx_override_f is not None else head.tax_override
            rate_pct, tax_src = tax_resolver(head.buy_date, eff_override)
            lot_tax = max(0.0, lot_gain) * rate_pct / 100.0

            sale_cost += lot_cost
            sale_gross += lot_gain
            sale_tax += lot_tax

            head.units -= take
            remaining -= take
            if head.units <= 1e-10:
                lots.popleft()

            lot_holding_days = max(
                0, (date.fromisoformat(tx_date) - date.fromisoformat(head.buy_date)).days
            )
            realized_events.append(
                {
                    "buy_date": head.buy_date,
                    "sell_date": tx_date,
                    "holding_days": lot_holding_days,
                    "units": round(take, 6),
                    "cost_price": round(head.cost_price, 6),
                    "sell_price": round(unit_price, 6),
                    "cost_basis_tl": round(lot_cost, 2),
                    "gross_pnl_tl": round(lot_gain, 2),
                    "tax_rate_pct": round(rate_pct, 4),
                    "tax_source": tax_src,
                    "tax_tl": round(lot_tax, 2),
                    "net_pnl_tl": round(lot_gain - lot_tax, 2),
                }
            )

        realized_gross += sale_gross
        realized_tax += sale_tax

    # Open lots valuation
    open_units = sum(lot.units for lot in lots)
    cost_basis = sum(lot.units * lot.cost_price for lot in lots)
    avg_cost = (cost_basis / open_units) if open_units > 1e-10 else 0.0
    eff_price = float(current_price) if current_price is not None else avg_cost

    market_value = 0.0
    unrealized_gross = 0.0
    estimated_tax = 0.0
    weighted_days_num = 0.0
    open_lots_out: list[dict[str, Any]] = []

    for lot in lots:
        if lot.units <= 1e-10:
            continue
        lot_cost = lot.units * lot.cost_price
        lot_mv = lot.units * eff_price
        lot_gain = lot_mv - lot_cost
        rate_pct, tax_src = tax_resolver(lot.buy_date, lot.tax_override)
        lot_tax = max(0.0, lot_gain) * rate_pct / 100.0
        holding_days = max(0, (as_of_dt - date.fromisoformat(lot.buy_date)).days)

        market_value += lot_mv
        unrealized_gross += lot_gain
        estimated_tax += lot_tax
        weighted_days_num += lot_mv * holding_days

        open_lots_out.append(
            {
                "buy_date": lot.buy_date,
                "holding_days": holding_days,
                "units": round(lot.units, 6),
                "cost_price": round(lot.cost_price, 6),
                "cost_basis_tl": round(lot_cost, 2),
                "market_value_tl": round(lot_mv, 2),
                "gross_pnl_tl": round(lot_gain, 2),
                "tax_rate_pct": round(rate_pct, 4),
                "tax_source": tax_src,
                "estimated_tax_tl": round(lot_tax, 2),
                "net_pnl_tl": round(lot_gain - lot_tax, 2),
            }
        )

    unrealized_net = unrealized_gross - estimated_tax
    realized_net = realized_gross - realized_tax
    gross_ret_pct = (unrealized_gross / cost_basis * 100.0) if cost_basis > 1e-10 else 0.0
    net_ret_pct = (unrealized_net / cost_basis * 100.0) if cost_basis > 1e-10 else 0.0
    weighted_avg_days = (weighted_days_num / market_value) if market_value > 1e-10 else 0.0

    realized_trades_count = len(realized_events)
    realized_avg_holding_days: float | None = None
    if realized_events:
        total_realized_cost = sum(float(ev.get("cost_basis_tl") or 0.0) for ev in realized_events)
        if total_realized_cost > 1e-10:
            realized_avg_holding_days = round(
                sum(
                    float(ev.get("cost_basis_tl") or 0.0) * float(ev.get("holding_days") or 0.0)
                    for ev in realized_events
                )
                / total_realized_cost,
                1,
            )
        else:
            realized_avg_holding_days = round(
                sum(float(ev.get("holding_days") or 0.0) for ev in realized_events)
                / realized_trades_count,
                1,
            )

    total_span_days: int | None = None
    if first_buy_date and last_sell_date and open_units <= 1e-10:
        total_span_days = max(
            0, (date.fromisoformat(last_sell_date) - date.fromisoformat(first_buy_date)).days
        )
    elif first_buy_date:
        total_span_days = max(0, (as_of_dt - date.fromisoformat(first_buy_date)).days)

    return {
        "fund_code": code,
        "open_units": round(open_units, 6),
        "avg_cost_price": round(avg_cost, 6),
        "cost_basis_tl": round(cost_basis, 2),
        "current_price": round(eff_price, 6) if current_price is not None else None,
        "price_available": current_price is not None,
        "market_value_tl": round(market_value, 2),
        "unrealized_gross_pnl_tl": round(unrealized_gross, 2),
        "unrealized_gross_return_pct": round(gross_ret_pct, 2),
        "estimated_tax_tl": round(estimated_tax, 2),
        "unrealized_net_pnl_tl": round(unrealized_net, 2),
        "unrealized_net_return_pct": round(net_ret_pct, 2),
        "realized_gross_pnl_tl": round(realized_gross, 2),
        "realized_tax_tl": round(realized_tax, 2),
        "realized_net_pnl_tl": round(realized_net, 2),
        "total_fees_tl": round(total_fees, 2),
        "total_net_pnl_tl": round(unrealized_net + realized_net - total_fees, 2),
        "weighted_avg_holding_days": round(weighted_avg_days, 1),
        "first_buy_date": first_buy_date,
        "last_sell_date": last_sell_date,
        "realized_avg_holding_days": realized_avg_holding_days,
        "total_span_days": total_span_days,
        "realized_trades_count": realized_trades_count,
        "open_lots": open_lots_out,
        "realized_events": realized_events,
    }
