"""Tests for TCMB CPI HTML parsing, atomic series replacement, and 5-way benchmarks."""

from __future__ import annotations

import pytest

from fonekstra._benchmarks import (
    compare_vs_benchmarks,
    import_cpi_csv,
    parse_tcmb_cpi_html,
)
from fonekstra._db import PortfolioDB

_SAMPLE_TCMB_HTML = """
<html><body>
<table>
  <tr>
    <th>Ay-Yıl</th>
    <th>TÜFE (Yıllık % Değişim)</th>
    <th>TÜFE (Aylık % Değişim)</th>
  </tr>
  <tr><td>03-2026</td><td>30.87</td><td>-0,50</td></tr>
  <tr><td>02-2026</td><td>31.53</td><td>2.00</td></tr>
  <tr><td>01-2026</td><td>30.65</td><td>5.00</td></tr>
  <tr><td>01-2026</td><td>30.65</td><td>99.00</td></tr>
  <tr><td>invalid</td><td>-</td><td>-</td></tr>
</table>
</body></html>
"""


def test_parse_tcmb_cpi_html_compounding_and_month_end_dates() -> None:
    pts = parse_tcmb_cpi_html(_SAMPLE_TCMB_HTML)
    assert len(pts) == 4
    # Anchor immediately precedes the earliest month (01-2026 -> 2025-12-31)
    assert pts[0] == ("2025-12-31", 100.0)
    assert pts[1] == ("2026-01-31", pytest.approx(105.0))
    assert pts[2] == ("2026-02-28", pytest.approx(105.0 * 1.02))
    assert pts[3] == ("2026-03-31", pytest.approx(105.0 * 1.02 * 0.995))


def test_benchmark_replace_series_avoids_mixed_bases(tmp_path) -> None:
    db = PortfolioDB(tmp_path / "portfolio.sqlite")
    db.open()
    try:
        db.benchmark_upsert_bulk(
            "CPI_TR",
            [("2025-12-31", 3514.23), ("2026-01-31", 3612.63)],
            source="tcmb_evds",
        )
        # Empty input must not wipe existing cache
        assert db.benchmark_replace_series("CPI_TR", [], source="tcmb_web") == 0
        assert db.benchmark_get_on_or_before("CPI_TR", "2026-01-31") == ("2026-01-31", 3612.63)

        # Non-empty replace atomically clears old base rows
        pts = parse_tcmb_cpi_html(_SAMPLE_TCMB_HTML)
        assert db.benchmark_replace_series("CPI_TR", pts, source="tcmb_web") == len(pts)
        rows = db.benchmark_get_range("CPI_TR", "2000-01-01", "2099-12-31")
        assert rows[0] == ("2025-12-31", 100.0)
        assert len(rows) == 4
    finally:
        db.close()


def test_five_way_benchmark_comparison_and_empty_cpi(tmp_path) -> None:
    db = PortfolioDB(tmp_path / "portfolio.sqlite")
    db.open()
    try:
        # With empty cache and refresh=False, CPI must honestly report unavailable
        empty_res = compare_vs_benchmarks(
            db,
            portfolio_gross_return_pct=10.0,
            start_date="2026-01-01",
            end_date="2026-03-31",
            refresh=False,
        )
        assert empty_res["benchmarks"]["CPI_TR"] == {"available": False, "return_pct": None}
        assert "real_gross_return_pct" not in empty_res

        # Populate CPI from parsed TCMB table + other benchmarks
        cpi_pts = parse_tcmb_cpi_html(_SAMPLE_TCMB_HTML)
        assert db.benchmark_replace_series("CPI_TR", cpi_pts, source="tcmb_web") == 4
        db.benchmark_upsert_bulk(
            "USD_TRY", [("2026-01-01", 40.0), ("2026-03-31", 48.0)], source="test"
        )
        db.benchmark_upsert_bulk(
            "EUR_TRY", [("2026-01-01", 44.0), ("2026-03-31", 52.8)], source="test"
        )
        db.benchmark_upsert_bulk(
            "GOLD_TRY", [("2026-01-01", 3000.0), ("2026-03-31", 4500.0)], source="test"
        )
        db.benchmark_upsert_bulk(
            "BIST100", [("2026-01-01", 10000.0), ("2026-03-31", 12000.0)], source="test"
        )

        res = compare_vs_benchmarks(
            db,
            portfolio_gross_return_pct=30.0,
            portfolio_net_return_pct=25.0,
            start_date="2026-01-01",
            end_date="2026-03-31",
            refresh=False,
        )
        assert res["benchmarks"]["USD_TRY"]["return_pct"] == 20.0
        assert res["benchmarks"]["GOLD_TRY"]["return_pct"] == 50.0
        assert res["benchmarks"]["BIST100"]["excess_gross_pct"] == 10.0
        assert res["benchmarks"]["CPI_TR"]["available"] is True
        assert res["real_gross_return_pct"] is not None
        assert res["real_net_return_pct"] < res["real_gross_return_pct"]

        # Update CPI via CSV
        cnt = import_cpi_csv(db, "date,value\n2026-04-30,110.50\n")
        assert cnt == 1
        assert db.benchmark_get_on_or_before("CPI_TR", "2026-05-15") == ("2026-04-30", 110.5)
    finally:
        db.close()
