"""Tests for Turkish/English CSV import/export with deduplication and dry-run."""

from __future__ import annotations

from fonekstra._csv_io import export_transactions_csv, import_transactions_csv
from fonekstra._db import PortfolioDB


def test_csv_import_turkish_headers_dedupe_and_export(tmp_path) -> None:
    db = PortfolioDB(tmp_path / "portfolio.sqlite")
    db.open()
    try:
        csv_tr = (
            "\ufeffportföy;tarih;fon;işlem;adet;birim_fiyat;komisyon;stopaj;açıklama\n"
            "Emeklilik;02.05.2026;AFT;ALIM;1.000,5;1,25;2,50;;İlk alım\n"
            "Emeklilik;15/05/2026;MAC;AL;500;0,58;0;0;HSYF\n"
        )
        dry = import_transactions_csv(db, csv_tr, dry_run=True)
        assert dry["imported"] == 2
        assert dry["errors"] == []
        assert db.list_portfolios() == []

        imp1 = import_transactions_csv(db, csv_tr)
        assert imp1["imported"] == 2
        assert imp1["skipped_duplicates"] == 0

        # Re-importing exact same CSV skips duplicates
        imp2 = import_transactions_csv(db, csv_tr)
        assert imp2["imported"] == 0
        assert imp2["skipped_duplicates"] == 2

        out_csv = tmp_path / "exported.csv"
        exported = export_transactions_csv(db, portfolio_name="Emeklilik", output_path=out_csv)
        assert out_csv.exists()
        assert "portfolio,date,fund_code,type,units,price" in exported
        assert "AFT,BUY,1000.5,1.25,2.5" in exported
    finally:
        db.close()


def test_csv_import_headerless_rows(tmp_path) -> None:
    db = PortfolioDB(tmp_path / "portfolio.sqlite")
    db.open()
    try:
        raw = (
            "2020-09-29,AFT,BUY,131318,0.076151\n"
            "2020-10-02,TKF,BUY,1216,4.934173\n"
            "2020-10-12,AFT,BUY,24717,0.080914\n"
        )
        dry = import_transactions_csv(db, raw, default_portfolio="Ana Portföy", dry_run=True)
        assert dry["imported"] == 3
        assert dry["total_rows"] == 3
        assert dry["errors"] == []
        assert len(dry["preview"]) == 3

        imp = import_transactions_csv(db, raw, default_portfolio="Ana Portföy", dry_run=False)
        assert imp["imported"] == 3
        assert imp["errors"] == []
        assert len(db.list_transactions()) == 3
    finally:
        db.close()


def test_same_day_identical_split_orders_preserved_and_reimport_deduped(tmp_path) -> None:
    db = PortfolioDB(tmp_path / "portfolio.sqlite")
    db.open()
    try:
        raw = (
            "2021-07-30,TCD,BUY,14082,4.566135\n"
            "2021-08-18,TCD,SELL,7041,4.767253\n"
            "2021-08-18,TCD,SELL,7041,4.767253\n"
        )
        imp1 = import_transactions_csv(db, raw, default_portfolio="Ana Portföy", dry_run=False)
        assert imp1["imported"] == 3
        assert imp1["skipped_duplicates"] == 0
        txs = db.list_transactions()
        assert len(txs) == 3
        net_units = sum(t["units"] if t["tx_type"] == "BUY" else -t["units"] for t in txs)
        assert abs(net_units) < 1e-6

        # Re-importing the exact same CSV still skips all 3 rows as duplicates
        imp2 = import_transactions_csv(db, raw, default_portfolio="Ana Portföy", dry_run=False)
        assert imp2["imported"] == 0
        assert imp2["skipped_duplicates"] == 3
    finally:
        db.close()
