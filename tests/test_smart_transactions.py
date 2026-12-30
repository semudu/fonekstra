"""Tests for smart MCP/service transaction recording (amount_tl, küsürat, auto TEFAS price, close_position)."""

from __future__ import annotations

from pathlib import Path

from fon_mcp import _db as market_db

from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings


def test_smart_record_transaction_amount_units_date_dry_run_and_close(tmp_path: Path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    with FonekstraService(cfg) as svc:
        svc.create_portfolio("Ana Portföy")

        # Seed historical TEFAS prices in DuckDB
        market_db.price_cache_set(
            "AFT",
            [
                {"date": "2026-12-28", "price": 0.850000, "portfolio_size": 1e9, "person_count": 50000},
                {"date": "2026-12-30", "price": 0.849200, "portfolio_size": 1e9, "person_count": 50000},
            ],
            start_date="2026-12-28",
            end_date="2026-12-30",
        )

        # 1. Dry-run preview: 100.000 TL'lik AFT al (bugünkü fiyat 0.849200)
        prev = svc.record_transaction(
            None,
            "AFT",
            "ALIS",
            "2026-12-30",
            amount_tl=100_000.0,
            fetch_live=False,
            dry_run=True,
        )
        assert prev["dry_run"] is True
        assert prev["portfolio_name"] == "Ana Portföy"
        assert prev["tx_type"] == "BUY"
        assert prev["units"] == 117_757.0  # floor(100000 / 0.8492) = 117757
        assert prev["actual_amount_tl"] == round(117_757 * 0.8492, 2)  # 99999.24
        assert prev["remainder_tl"] == round(100_000.0 - prev["actual_amount_tl"], 2)  # 0.76
        assert prev["price_date"] == "2026-12-30"
        assert prev["price_source"] == "cache"
        assert len(svc.list_transactions()) == 0  # dry_run did not write

        # 2. Commit 100.000 TL'lik AFT alış
        buy1 = svc.record_transaction(
            None,
            "AFT",
            "BUY",
            "2026-12-30",
            amount_tl=100_000.0,
            fetch_live=False,
        )
        assert buy1["dry_run"] is False
        assert buy1["units"] == 117_757.0
        assert buy1["remainder_tl"] == 0.76
        assert buy1["open_units_after"] == 117_757.0

        # 3. 28 Aralık fiyatından 10.000 adet AFT alış (unit_price otomatik 0.85)
        buy2 = svc.record_transaction(
            None,
            "AFT",
            "ALIS",
            "2026-12-28",
            units=10_000,
            fetch_live=False,
        )
        assert buy2["unit_price"] == 0.85
        assert buy2["price_date"] == "2026-12-28"
        assert buy2["actual_amount_tl"] == 8_500.0
        assert buy2["open_units_after"] == 127_757.0

        # 4. 50.000 TL'lik AFT satış (30 Aralık fiyatından)
        sell1 = svc.record_transaction(
            None,
            "AFT",
            "SATIS",
            "2026-12-30",
            amount_tl=50_000.0,
            fetch_live=False,
        )
        assert sell1["tx_type"] == "SELL"
        assert sell1["units"] == 58_878.0  # floor(50000 / 0.8492)
        assert sell1["remainder_tl"] == round(50_000.0 - round(58_878 * 0.8492, 2), 2)
        assert sell1["open_units_after"] == 68_879.0
        assert sell1["closed_full_position"] is False

        # 5. Pozisyonu komple kapat
        closed = svc.record_transaction(
            None,
            "AFT",
            "SELL",
            "2026-12-30",
            close_position=True,
            fetch_live=False,
        )
        assert closed["tx_type"] == "SELL"
        assert closed["units"] == 68_879.0
        assert closed["open_units_before"] == 68_879.0
        assert closed["open_units_after"] == 0.0
        assert closed["closed_full_position"] is True
