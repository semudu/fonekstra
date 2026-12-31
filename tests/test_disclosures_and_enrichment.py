"""Tests for KAP disclosure classification, notifications, real 12M allocation labels, and 12M PDF enricher."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from unittest.mock import MagicMock

from fon_mcp import _db as market_db
from starlette.testclient import TestClient

from fonekstra._disclosures import classify_disclosure
from fonekstra._enrichment import BackgroundEnricher
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.web_api import create_fonekstra_app


def test_classify_disclosure_categories() -> None:
    assert classify_disclosure("Portföy Dağılım Raporu") == {
        "category": "pdr",
        "category_label": "Portföy Dağılımı",
        "is_important": True,
    }
    assert classify_disclosure("İzahname Değişikliği") == {
        "category": "prospectus_fee",
        "category_label": "İzahname & Ücret",
        "is_important": True,
    }
    assert classify_disclosure("Özel Durum Açıklaması (Genel)")["category"] == "special_event"
    assert classify_disclosure("Performans Sunum Raporu")["category"] == "performance_dividend"
    assert classify_disclosure("Borsa Dışı Ters Repo İşlemi")["category"] == "noise"
    assert classify_disclosure("Borsa Dışı Ters Repo İşlemi")["is_important"] is False
    assert classify_disclosure("Sorumluluk Beyanı")["is_important"] is False


def test_disclosures_notifications_and_real_allocation_history(tmp_path: Path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    with TestClient(app) as client:
        today = date.today()
        d1 = (today - timedelta(days=5)).isoformat()
        d2 = (today - timedelta(days=35)).isoformat()

        market_db.price_cache_set(
            "TKM",
            [
                {"date": d2, "price": 0.22, "portfolio_size": 100e6, "person_count": 1000},
                {"date": d1, "price": 0.24, "portfolio_size": 120e6, "person_count": 1100},
            ],
            start_date=d2,
            end_date=d1,
        )
        market_db.allocation_cache_set(
            "TKM", d2, {"tr": 40.0, "vmtl": 25.0, "khtl": 20.0, "dt": 15.0}
        )
        market_db.allocation_cache_set(
            "TKM", d1, {"tr": 45.0, "vmtl": 20.0, "khtl": 20.0, "dt": 15.0}
        )

        # Seed disclosure_fts with a mix of important, noise, and watchlist disclosures
        market_db.fts_index_disclosure(
            {
                "index": 1001,
                "fund_code": "TKM",
                "company_name": "TEB Portföy",
                "subject": "Portföy Dağılım Raporu",
                "summary": "Aylık portföy dağılım raporu yayımlandı.",
                "publish_date": d1,
                "url": "https://www.kap.org.tr/tr/Bildirim/1001",
            }
        )
        market_db.fts_index_disclosure(
            {
                "index": 1002,
                "fund_code": "TKM",
                "company_name": "TEB Portföy",
                "subject": "Borsa Dışı Ters Repo İşlemi",
                "summary": "Günlük rutin ters repo.",
                "publish_date": d1,
                "url": "https://www.kap.org.tr/tr/Bildirim/1002",
            }
        )
        market_db.fts_index_disclosure(
            {
                "index": 1003,
                "fund_code": "AFT",
                "company_name": "Ak Portföy",
                "subject": "İzahname Tadili",
                "summary": "Yönetim ücreti değişikliği hakkında.",
                "publish_date": d1,
                "url": "https://www.kap.org.tr/tr/Bildirim/1003",
            }
        )

        # Create portfolio holding TKM and watchlist holding AFT
        svc.create_portfolio("Ana", description="")
        svc.record_transaction("Ana", "TKM", "BUY", d2, 1000, 0.22)
        svc.add_watchlist("AFT", notes="Teknoloji")

        # 1. Detail returns individual TEFAS instrument names in allocation_history (not 2 coarse buckets!)
        r_det = client.get("/api/v1/funds/TKM/detail", params={"fetch_live": "false"})
        assert r_det.status_code == 200
        det = r_det.json()
        assert len(det["allocation_history"]) >= 2
        latest_buckets = det["allocation_history"][-1]["buckets"]
        assert "Ters Repo" in latest_buckets
        assert "Vadeli Mevduat (TL)" in latest_buckets
        assert "Katılım Hesabı (TL)" in latest_buckets
        assert "Devlet İç Borçlanma Araçları" in latest_buckets
        assert len(latest_buckets) == 4

        # 2. Detail includes classified recent_disclosures with noise filtered out
        assert len(det["recent_disclosures"]) == 1
        assert det["recent_disclosures"][0]["category"] == "pdr"

        # 3. Single-fund disclosures endpoint
        r_disc = client.get("/api/v1/funds/TKM/disclosures", params={"fetch_live": "false"})
        assert r_disc.status_code == 200
        disc_data = r_disc.json()
        assert disc_data["count"] == 1
        assert disc_data["disclosures"][0]["subject"] == "Portföy Dağılım Raporu"

        # 4. Portfolio alerts include both portfolio (TKM) and watchlist (AFT), excluding noise
        r_al = client.get("/api/v1/alerts", params={"days_back": 30, "fetch_live": "false"})
        assert r_al.status_code == 200
        al = r_al.json()
        assert "TKM" in al["portfolio_funds"]
        assert "AFT" in al["watchlist_funds"]
        codes_found = {it["fund_code"]: it for it in al["recent_important"]}
        assert "TKM" in codes_found
        assert codes_found["TKM"]["scope"] == "portfolio"
        assert codes_found["TKM"]["category"] == "pdr"
        assert "AFT" in codes_found
        assert codes_found["AFT"]["scope"] == "watchlist"
        assert codes_found["AFT"]["category"] == "prospectus_fee"
        assert all(it["category"] != "noise" for it in al["recent_important"])

        # 5. BackgroundEnricher 12M holdings step stops cleanly when KAP has fewer than 12 reports
        with market_db.cursor() as con:
            con.execute(
                """
                INSERT INTO fund_holdings_report
                    (report_id, fund_code, report_date, source_url, parse_method,
                     sum_weight_pct, item_count, confidence, parser_version, parsed_at)
                VALUES ('r1', 'TKM', ?, 'https://kap/1', 'pdf', 100.0, 5, 'high', 1, CURRENT_TIMESTAMP)
                """,
                [d1],
            )
        enricher = BackgroundEnricher(svc)
        mock_holdings = MagicMock(
            return_value={"error": "report_index=1 geçersiz (geçerli aralık: 0..0).", "fund_code": "TKM"}
        )
        svc.market_tools = lambda: {"get_fund_holdings": mock_holdings}  # type: ignore[method-assign]
        assert enricher._enrich_one_holdings_step(["TKM"], target_months=12) is False
        assert "TKM" in enricher._exhausted_holdings
        # Calling again must not hit KAP again
        mock_holdings.reset_mock()
        assert enricher._enrich_one_holdings_step(["TKM"], target_months=12) is False
        assert mock_holdings.call_count == 0

        # 6. Event-driven KAP reaction: new prospectus/fee disclosure triggers get_fund_profile(refresh=True) once
        mock_profile = MagicMock(return_value={"fund_code": "AFT", "tefas_status": "Kapalı"})
        svc.market_tools = lambda: {"get_fund_profile": mock_profile}  # type: ignore[method-assign]
        enricher._react_to_new_disclosures("AFT")
        mock_profile.assert_called_once_with("AFT", refresh=True)
        # Second call for same disclosure index must NOT re-fetch
        mock_profile.reset_mock()
        enricher._react_to_new_disclosures("AFT")
        assert mock_profile.call_count == 0


def test_holdings_candidates_never_stall_past_60_exempt_funds(tmp_path: Path) -> None:
    """Regression: 70+ PDR-exempt top-AUM funds must NOT starve funds #71+ and persist across restarts."""
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    with FonekstraService(cfg) as svc:
        today_s = date.today().isoformat()
        with market_db.cursor() as con:
            for i in range(75):
                code = f"F{i:02d}"
                aum = float((100 - i) * 1_000_000)
                con.execute(
                    """
                    INSERT INTO fund_catalog (fund_code, title, fund_type, price, portfolio_size, latest_date, cached_at)
                    VALUES (?, ?, 'YAT', 1.0, ?, CAST(? AS DATE), CURRENT_TIMESTAMP)
                    """,
                    [code, f"Test Fon {i}", aum, today_s],
                )

        enricher = BackgroundEnricher(svc)
        # Mark the top 70 largest-AUM funds as PDR-exempt (persisted in DuckDB)
        for i in range(70):
            enricher._persist_no_pdr(f"F{i:02d}")

        cands = enricher._query_market_holdings_candidates(target_months=12, limit=10)
        cand_codes = [c for c, _cnt in cands]
        assert cand_codes == ["F70", "F71", "F72", "F73", "F74"]

        # Simulate server restart with a brand-new BackgroundEnricher instance
        enricher2 = BackgroundEnricher(svc)
        cands2 = enricher2._query_market_holdings_candidates(target_months=12, limit=10)
        assert [c for c, _cnt in cands2] == ["F70", "F71", "F72", "F73", "F74"]
        assert len(enricher2.no_pdr_funds()) == 70
