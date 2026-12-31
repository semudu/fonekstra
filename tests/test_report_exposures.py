"""Seçilen portföy raporunun yoğunlaşması o raporun kalemlerinden gelir."""

from pathlib import Path

from fon_mcp import _db as market_db

from fonekstra._screener import attach_report_exposures, load_holdings_history
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings


def _report(con, fund: str, day: str, items: list[tuple[str, str, float]]) -> None:
    rid = f"{fund}-{day}"
    con.execute(
        "INSERT INTO fund_holdings_report (report_id, fund_code, report_date, source_url,"
        " parse_method, sum_weight_pct, item_count, confidence, parsed_at)"
        " VALUES (?, ?, ?, '', 'test', 100, ?, 'high', CURRENT_TIMESTAMP)",
        [rid, fund, day, len(items)],
    )
    for ident, asset_class, weight in items:
        con.execute(
            "INSERT INTO fund_holding_item (report_id, fund_code, canonical_id, ticker,"
            " raw_name, asset_class, weight_pct) VALUES (?, ?, ?, ?, ?, ?, ?)",
            [rid, fund, ident, ident, ident, asset_class, weight],
        )


def test_each_report_has_its_own_breakdown(tmp_path: Path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    with FonekstraService(cfg):
        with market_db.cursor() as con:
            _report(con, "AAA", "2026-10-31", [("BONDX", "bond_gov", 80), ("REPO", "repo", 20)])
            _report(con, "AAA", "2026-11-30", [("REPO", "repo", 100)])
        latest, older = attach_report_exposures(load_holdings_history("AAA"))

    def classes(report):
        return {r["key"]: r["pct"] for r in report["exposure_breakdown"]["asset_classes"]}

    assert classes(latest) == {"repo": 100.0}
    assert classes(older) == {"bond_gov": 80.0, "repo": 20.0}
