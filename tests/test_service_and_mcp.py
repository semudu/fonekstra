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
async def test_unified_mcp_exposes_69_tools_and_4_prompts(tmp_path) -> None:
    cfg = _make_cfg(tmp_path)
    with FonekstraService(cfg) as svc:
        mcp = create_fonekstra_mcp(svc)
        tools = await mcp.list_tools()
        names = {t.name for t in tools}
        assert len(tools) == 70  # 34 fon-mcp + 36 fonekstra
        assert "close_position" in names
        assert {
            "search_instruments",
            "get_instrument_detail",
            "find_funds_by_exposure",
            "get_portfolio_scorecard",
        }.issubset(names)
        assert {
            "get_portfolio_summary",
            "compare_portfolio_benchmarks",
            "get_portfolio_xray",
            "check_ips_compliance",
            "screen_market_funds",
            "simulate_fund_investment",
            "backtest_fund_portfolio",
            "find_similar_funds",
            "get_market_overview",
            "get_fund_full_dossier",
            "list_portfolio_managers",
            "get_manager_track_record",
            "get_new_funds",
            "get_fund_flows",
            "get_founders_summary",
            "compare_funds_detailed",
            "manage_personal_watchlist",
            "simulate_what_if_rebalance",
            "stress_test_portfolio",
        }.issubset(names)
        assert {
            "get_fund_profile",
            "get_fund_holdings",
            "get_fund_expenses",
            "get_expected_disclosures",
        }.issubset(names)

        prompts = await mcp.list_prompts()
        p_names = {p.name for p in prompts}
        assert {
            "portfolio_health_check",
            "build_portfolio_strategy",
            "fund_due_diligence",
            "rebalance_advisor",
        }.issubset(p_names)


def test_cio_analytics_rebalance_stress_and_dossier(tmp_path) -> None:
    from datetime import date, timedelta

    from fonekstra._cio_analytics import (
        get_fund_full_dossier,
        get_market_overview,
        simulate_what_if_rebalance,
        stress_test_portfolio,
    )
    from fonekstra._screener import invalidate_screener_cache

    cfg = _make_cfg(tmp_path)
    with FonekstraService(cfg) as svc:
        end_d = date(2026, 12, 20)
        dates = [end_d - timedelta(days=i) for i in range(400, -1, -5)]
        if dates[-1] != end_d:
            dates.append(end_d)

        def _seed(code: str, title: str, start_px: float, step: float, aum: float) -> None:
            rows = [
                {
                    "date": d.isoformat(),
                    "price": start_px + step * idx,
                    "portfolio_size": aum + 1_000_000.0 * idx,
                    "share_count": aum / (start_px + step * idx),
                    "person_count": 500 + 5 * idx,
                }
                for idx, d in enumerate(dates)
            ]
            market_db.price_cache_set(
                code, rows, start_date=dates[0].isoformat(), end_date=dates[-1].isoformat(), fund_type="YAT"
            )
            market_db.fund_catalog_upsert(
                "YAT",
                [{"fund_code": code, "title": title, "price": rows[-1]["price"], "portfolio_size": rows[-1]["portfolio_size"], "date": rows[-1]["date"]}],
            )

        _seed("AFT", "Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu", 1.0, 0.01, 200_000_000.0)
        _seed("CPT", "Rota Portföy Teknoloji Fonu", 2.0, 0.02, 150_000_000.0)
        _seed("TKM", "TEB Portföy Para Piyasası (TL) Fonu", 1.0, 0.005, 500_000_000.0)

        for fc, title, founder, fee in (
            ("AFT", "Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu", "Ak Portföy", 2.9),
            ("CPT", "Rota Portföy Teknoloji Fonu", "Rota Portföy", 2.5),
            ("TKM", "TEB Portföy Para Piyasası (TL) Fonu", "TEB Portföy", 1.0),
        ):
            market_db.fund_metadata_set(
                fc,
                {
                    "fund_code": fc,
                    "title": title,
                    "founder": founder,
                    "management_fee_annual": fee,
                    "is_equity_intensive": False,
                    "risk_value": 6 if fc != "TKM" else 1,
                },
            )

        market_db.holdings_report_save(
            {"report_id": "r1", "fund_code": "AFT", "report_date": "2026-11", "source_url": "u1", "parse_method": "pdf", "sum_weight_pct": 100.0, "confidence": "high"},
            [{"canonical_id": "NVDA", "ticker": "NVDA", "raw_name": "NVIDIA", "asset_class": "equity_foreign", "weight_pct": 80.0},
             {"canonical_id": "REPO", "raw_name": "Ters Repo", "asset_class": "repo", "weight_pct": 20.0}],
        )
        market_db.holdings_report_save(
            {"report_id": "r2", "fund_code": "CPT", "report_date": "2026-11", "source_url": "u2", "parse_method": "pdf", "sum_weight_pct": 100.0, "confidence": "high"},
            [{"canonical_id": "NVDA", "ticker": "NVDA", "raw_name": "NVIDIA", "asset_class": "equity_foreign", "weight_pct": 70.0},
             {"canonical_id": "AAPL", "ticker": "AAPL", "raw_name": "APPLE", "asset_class": "equity_foreign", "weight_pct": 30.0}],
        )
        market_db.holdings_report_save(
            {"report_id": "r3", "fund_code": "TKM", "report_date": "2026-11", "source_url": "u3", "parse_method": "pdf", "sum_weight_pct": 100.0, "confidence": "high"},
            [{"canonical_id": "REPO", "raw_name": "Ters Repo", "asset_class": "repo", "weight_pct": 100.0}],
        )

        # Record buys at earlier lower price so selling triggers real FIFO gain + 17.5% stopaj
        svc.record_transaction("CIO Test", "AFT", "BUY", "2026-01-15", 1000.0, 1.0)
        svc.record_transaction("CIO Test", "CPT", "BUY", "2026-01-15", 500.0, 2.0)
        svc.manage_ips_rules("CIO Test", "set", rule_type="max_ter_pct", max_pct=2.2)
        invalidate_screener_cache()

        # 1. Market overview
        ov = get_market_overview(svc, scope="YAT", top_n=5)
        assert ov["active_funds_count"] == 3
        assert len(ov["categories"]) >= 2
        assert len(ov["top_scored_overall"]) >= 1

        # 2. Compact full dossier (no raw daily history bloat)
        dos = get_fund_full_dossier(svc, "AFT", fetch_live=False)
        assert dos["fund_code"] == "AFT"
        assert "history" not in dos
        assert dos["history_span"]["points"] == len(dates)
        assert dos["scorecard"]["score"] is not None

        # 3. What-if rebalance: rotate 50% into TKM (reduces NVDA overlap, fees, and IPS breach!)
        reb = simulate_what_if_rebalance(
            svc,
            portfolio="CIO Test",
            target_weights={"AFT": 50.0, "TKM": 50.0},
            backtest_days=300,
        )
        assert reb["tax_impact"]["total_sell_tl"] > 0
        assert reb["tax_impact"]["total_estimated_stopaj_tl"] > 0
        assert reb["xray_comparison"]["after"]["weighted_management_fee_pct"] < reb["xray_comparison"]["before"]["weighted_management_fee_pct"]
        assert reb["ips_comparison"] is not None
        assert reb["ips_comparison"]["breaches_before"] == 1
        assert reb["ips_comparison"]["breaches_after"] == 0
        assert reb["backtest_comparison"]["after"] is not None

        # 4. Stress test
        st = stress_test_portfolio(svc, portfolio="CIO Test", days=300, custom_shocks={"equity_foreign": -10.0})
        assert len(st["scenarios"]) == 6  # 5 default + 1 custom
        glob_sc = next(s for s in st["scenarios"] if s["scenario"] == "global_equity_down_20pct")
        assert glob_sc["estimated_impact_pct"] < -10.0
        assert "max_drawdown_pct" in st["historical_stress"]
