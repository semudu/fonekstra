"""Integration tests for FonekstraService and unified 50-tool FastMCP server."""

from __future__ import annotations

import pytest
from fon_mcp import _db as market_db

from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.mcp_tools import create_fonekstra_mcp


def _make_cfg(tmp_path) -> FonekstraSettings:
    return FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )


def test_full_portfolio_xray_ips_journal_and_portable_export(tmp_path) -> None:
    cfg = _make_cfg(tmp_path)
    with FonekstraService(cfg) as svc:
        # Seed market DuckDB prices, metadata, and parsed holdings (zero network!)
        market_db.price_cache_set(
            "AFT",
            [
                {
                    "date": "2026-11-20",
                    "price": 2.0,
                    "portfolio_size": 1000,
                    "share_count": 500,
                    "person_count": 10,
                }
            ],
            start_date="2026-11-01",
            end_date="2026-11-20",
            fund_type="YAT",
        )
        market_db.price_cache_set(
            "CPT",
            [
                {
                    "date": "2026-11-20",
                    "price": 4.0,
                    "portfolio_size": 1000,
                    "share_count": 250,
                    "person_count": 10,
                }
            ],
            start_date="2026-11-01",
            end_date="2026-11-20",
            fund_type="YAT",
        )
        market_db.fund_metadata_set(
            "AFT",
            {
                "title": "AK PORTFÖY TEKNOLOJİ",
                "founder": "Ak Portföy",
                "management_fee_annual": 2.9,
                "is_equity_intensive": False,
            },
        )
        market_db.fund_metadata_set(
            "CPT",
            {
                "title": "ROTA PORTFÖY TEKNOLOJİ",
                "founder": "Rota Portföy",
                "management_fee_annual": 2.5,
                "is_equity_intensive": False,
            },
        )
        market_db.holdings_report_save(
            {
                "report_id": "r_aft",
                "fund_code": "AFT",
                "report_date": "2026-10",
                "source_url": "https://example.com/aft.pdf",
                "parse_method": "deterministic_spk_template_a",
                "sum_weight_pct": 100.0,
                "confidence": "high",
            },
            [
                {
                    "canonical_id": "US67066G1040",
                    "isin": "US67066G1040",
                    "ticker": "NVDA",
                    "raw_name": "NVIDIA",
                    "asset_class": "equity_foreign",
                    "weight_pct": 60.0,
                },
                {
                    "canonical_id": "REPO",
                    "raw_name": "Ters Repo",
                    "asset_class": "repo",
                    "weight_pct": 40.0,
                },
            ],
        )
        market_db.holdings_report_save(
            {
                "report_id": "r_cpt",
                "fund_code": "CPT",
                "report_date": "2026-10",
                "source_url": "https://example.com/cpt.pdf",
                "parse_method": "deterministic_spk_template_b",
                "sum_weight_pct": 100.0,
                "confidence": "high",
            },
            [
                {
                    "canonical_id": "US67066G1040",
                    "isin": "US67066G1040",
                    "ticker": "NVDA",
                    "raw_name": "NVIDIA",
                    "asset_class": "equity_foreign",
                    "weight_pct": 50.0,
                },
                {
                    "canonical_id": "AKBNK",
                    "ticker": "AKBNK",
                    "raw_name": "AKBANK",
                    "asset_class": "equity_domestic",
                    "weight_pct": 50.0,
                },
            ],
        )

        # Record transactions (auto-creates portfolio and adds to fon-mcp watchlist)
        svc.record_transaction("Ana Portföy", "AFT", "BUY", "2026-01-15", 500, 1.0)
        svc.record_transaction("Ana Portföy", "CPT", "BUY", "2026-02-01", 250, 2.0)
        wl_codes = {w["fund_code"] for w in market_db.watchlist_list()}
        assert {"AFT", "CPT"}.issubset(wl_codes)

        # Summary: AFT MV=1000 (cost 500, gross +500), CPT MV=1000 (cost 500, gross +500)
        summary = svc.get_portfolio_summary("Ana Portföy", fetch_live=False, include_lots=True)
        assert summary["total_cost_basis_tl"] == 1000.0
        assert summary["total_market_value_tl"] == 2000.0
        assert summary["unrealized_gross_pnl_tl"] == 1000.0
        assert summary["estimated_tax_tl"] == 175.0  # 17.5% on 1000
        assert summary["unrealized_net_pnl_tl"] == 825.0

        # X-Ray overlap (NVDA min(60, 50) = 50% overlap, weighted eff = 55%)
        xray = svc.get_portfolio_xray("Ana Portföy", fetch_live=False)
        assert xray["pairs"][0]["overlap_pct"] == 50.0
        assert xray["cost_analysis"]["weighted_management_fee_pct"] == 2.7
        nvda = next(i for i in xray["top_instruments"] if i["canonical_id"] == "US67066G1040")
        assert nvda["effective_weight_pct"] == 55.0

        # IPS rules & breach detection
        svc.manage_ips_rules("Ana Portföy", "set", rule_type="max_single_stock_pct", max_pct=30.0)
        svc.manage_ips_rules("Ana Portföy", "set", rule_type="max_ter_pct", max_pct=3.5)
        ips = svc.check_ips_compliance("Ana Portföy", fetch_live=False)
        assert ips["breaches"] == 1
        assert ips["all_compliant"] is False

        # Decision journal
        j = svc.manage_journal("add", portfolio="Ana Portföy", fund_code="AFT", title="AI tezi")
        assert j["entry"]["fund_code"] == "AFT"
        assert svc.manage_journal("list", portfolio="Ana Portföy")["count"] == 1

        # Portable market warehouse export excludes personal data
        out_zip = tmp_path / "market_pkg.zip"
        exp = svc.export_market_warehouse(out_zip)
        assert out_zip.exists()
        assert "watchlist" not in exp["tables"]
        assert exp["tables"]["fund_holdings_report"] == 2


@pytest.mark.asyncio
async def test_unified_mcp_exposes_50_tools(tmp_path) -> None:
    cfg = _make_cfg(tmp_path)
    with FonekstraService(cfg) as svc:
        mcp = create_fonekstra_mcp(svc)
        tools = await mcp.list_tools()
        names = {t.name for t in tools}
        assert len(tools) == 50  # 34 fon-mcp + 16 fonekstra
        assert {
            "get_portfolio_summary",
            "compare_portfolio_benchmarks",
            "get_portfolio_xray",
            "check_ips_compliance",
        }.issubset(names)
        assert {
            "get_fund_profile",
            "get_fund_holdings",
            "get_fund_expenses",
            "get_expected_disclosures",
        }.issubset(names)
