"""Tests for FIFO lot accounting, Brüt/Net P&L, tax rule precedence, and XIRR/TWR."""

from __future__ import annotations

from datetime import date

from fonekstra._db import PortfolioDB
from fonekstra._fifo import classify_fund_for_tax, compute_fund_fifo
from fonekstra._metrics import compute_twr_series, compute_xirr


def test_tax_rule_precedence_and_hsyf_classification(tmp_path) -> None:
    db = PortfolioDB(tmp_path / "portfolio.sqlite")
    db.open()
    try:
        pf = db.create_portfolio("Ana Portföy")
        pid = int(pf["id"])

        assert (
            classify_fund_for_tax({"title": "MARMARA HİSSE SENEDİ YOĞUN FON"}) == "equity_intensive"
        )
        assert classify_fund_for_tax({"title": "İŞ PORTFÖY EUROBOND FONU"}) == "fx_eurobond"
        assert classify_fund_for_tax({"title": "PARA PİYASASI FONU"}) == "standard"

        # Auto rules by buy date
        assert db.resolve_tax_rate(pid, "MAC", "2026-01-10", "equity_intensive") == (
            0.0,
            "auto_rule",
        )
        assert db.resolve_tax_rate(pid, "PPN", "2023-06-01", "standard") == (0.0, "auto_rule")
        assert db.resolve_tax_rate(pid, "PPN", "2024-06-01", "standard") == (7.5, "auto_rule")
        assert db.resolve_tax_rate(pid, "PPN", "2024-12-01", "standard") == (10.0, "auto_rule")
        assert db.resolve_tax_rate(pid, "PPN", "2025-03-01", "standard") == (15.0, "auto_rule")
        assert db.resolve_tax_rate(pid, "PPN", "2026-01-10", "standard") == (17.5, "auto_rule")

        # Global fund override beats auto_rule
        db.set_tax_override("PPN", 5.0, reason="Özel istisna")
        assert db.resolve_tax_rate(pid, "PPN", "2026-01-10", "standard") == (5.0, "fund_override")

        # Portfolio override beats global override
        db.set_tax_override("PPN", 0.0, portfolio_id=pid, reason="Şirket portföyü")
        assert db.resolve_tax_rate(pid, "PPN", "2026-01-10", "standard") == (
            0.0,
            "portfolio_override",
        )

        # Transaction override beats everything
        assert db.resolve_tax_rate(pid, "PPN", "2026-01-10", "standard", tx_override=12.5) == (
            12.5,
            "tx_override",
        )
    finally:
        db.close()


def test_fifo_lot_consumption_realized_and_unrealized_tax() -> None:
    txs = [
        # Lot 1: 100 units @ 1.00 (2024-06-01 -> 7.5%)
        {
            "id": 1,
            "tx_type": "BUY",
            "tx_date": "2024-06-01",
            "units": 100.0,
            "unit_price": 1.0,
            "fee_tl": 5.0,
        },
        # Lot 2: 100 units @ 2.00 (2025-08-01 -> 17.5%)
        {
            "id": 2,
            "tx_type": "BUY",
            "tx_date": "2025-08-01",
            "units": 100.0,
            "unit_price": 2.0,
            "fee_tl": 0.0,
        },
        # Sell 150 units @ 3.00 -> consumes 100 from Lot 1 + 50 from Lot 2
        {
            "id": 3,
            "tx_type": "SELL",
            "tx_date": "2026-01-10",
            "units": 150.0,
            "unit_price": 3.0,
            "fee_tl": 0.0,
        },
    ]

    def resolver(buy_date: str, _ovr: float | None) -> tuple[float, str]:
        return (7.5, "auto_rule") if buy_date < "2025-01-01" else (17.5, "auto_rule")

    res = compute_fund_fifo(
        "ABC", txs, current_price=4.0, as_of_date="2026-02-01", tax_resolver=resolver
    )
    # Realized: Lot 1 gain = 100*(3-1)=200, tax=15; Lot 2 gain = 50*(3-2)=50, tax=8.75
    assert res["realized_gross_pnl_tl"] == 250.0
    assert res["realized_tax_tl"] == 23.75
    assert res["realized_net_pnl_tl"] == 226.25
    # Remaining: 50 units @ 2.00, current=4.00 -> gross=100, tax=17.5, net=82.5
    assert res["open_units"] == 50.0
    assert res["cost_basis_tl"] == 100.0
    assert res["market_value_tl"] == 200.0
    assert res["unrealized_gross_pnl_tl"] == 100.0
    assert res["estimated_tax_tl"] == 17.5
    assert res["unrealized_net_pnl_tl"] == 82.5
    assert res["total_net_pnl_tl"] == 303.75  # 82.5 + 226.25 - 5 fee


def test_xirr_and_twr_metrics() -> None:
    # Invest 1000 on 2025-01-01, receive 1100 on 2026-01-01 -> ~10.0%
    xirr = compute_xirr([(date(2025, 1, 1), -1000.0), (date(2026, 1, 1), 1100.0)])
    assert xirr is not None
    assert 9.9 <= xirr <= 10.1
    assert compute_xirr([(date(2025, 1, 1), -100.0)]) is None

    txs = [
        {
            "id": 1,
            "fund_code": "AFT",
            "tx_type": "BUY",
            "tx_date": "2026-01-01",
            "units": 100.0,
            "unit_price": 1.0,
        },
    ]
    prices = {
        ("AFT", "2026-01-01"): 1.0,
        ("AFT", "2026-01-02"): 1.1,
        ("AFT", "2026-01-03"): 1.2,
    }
    twr = compute_twr_series(txs, lambda c, d: prices.get((c, d)), "2026-01-01", "2026-01-03")
    assert twr["twr_return_pct"] == 20.0
    assert twr["max_drawdown_pct"] == 0.0


def test_fifo_closed_position_holding_duration() -> None:
    txs = [
        # Lot 1: 100 units @ 1.00 on 2025-01-01 (cost = 100 TL)
        {
            "id": 1,
            "tx_type": "BUY",
            "tx_date": "2025-01-01",
            "units": 100.0,
            "unit_price": 1.0,
            "fee_tl": 0.0,
        },
        # Lot 2: 100 units @ 3.00 on 2025-04-01 (cost = 300 TL)
        {
            "id": 2,
            "tx_type": "BUY",
            "tx_date": "2025-04-01",
            "units": 100.0,
            "unit_price": 3.0,
            "fee_tl": 0.0,
        },
        # Sell all 200 units @ 4.00 on 2025-05-01
        # Lot 1 held 120 days (Jan 1 -> May 1), Lot 2 held 30 days (Apr 1 -> May 1)
        {
            "id": 3,
            "tx_type": "SELL",
            "tx_date": "2025-05-01",
            "units": 200.0,
            "unit_price": 4.0,
            "fee_tl": 0.0,
        },
    ]

    res = compute_fund_fifo(
        "TCD",
        txs,
        current_price=None,
        as_of_date="2026-02-01",
        tax_resolver=lambda _d, _o: (0.0, "auto_rule"),
    )
    assert res["open_units"] == 0.0
    assert res["first_buy_date"] == "2025-01-01"
    assert res["last_sell_date"] == "2025-05-01"
    assert res["realized_trades_count"] == 2
    assert res["total_span_days"] == 120
    assert [ev["holding_days"] for ev in res["realized_events"]] == [120, 30]
    assert [ev["cost_basis_tl"] for ev in res["realized_events"]] == [100.0, 300.0]
    # Cost-weighted avg = (100 * 120 + 300 * 30) / 400 = 21000 / 400 = 52.5
    assert res["realized_avg_holding_days"] == 52.5
