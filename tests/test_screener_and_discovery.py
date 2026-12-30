"""Tests for deterministic fund classifier, next-gen screener, discovery, watchlist, and vault snapshots."""

from __future__ import annotations

from datetime import date, timedelta

from fon_mcp import _db as market_db
from starlette.testclient import TestClient

from fonekstra._db import PortfolioDB
from fonekstra._discovery import (
    compare_funds_local,
    get_founders_summary,
    get_fund_flows,
    get_new_funds,
)
from fonekstra._fund_classifier import (
    classify_category,
    compute_fund_score,
    estimate_stopaj_bucket,
    extract_founder,
    spk_risk_from_volatility,
)
from fonekstra._screener import invalidate_screener_cache, screen_funds
from fonekstra._security import SecurityManager
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.web_api import create_fonekstra_app


def test_classifier_helpers() -> None:
    assert classify_category("Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu", "YAT")[0] == "yabanci_hisse"
    assert classify_category("İş Portföy Altın Fonu", "YAT")[0] == "altin_gumus"
    assert classify_category("Ak Portföy Altıncı Serbest (Döviz) Fon", "YAT")[0] == "serbest"
    assert classify_category("Deniz Portföy Para Piyasası (TL) Fonu", "YAT")[0] == "para_piyasasi"
    assert classify_category("Tera Portföy Birinci Serbest Fon", "YAT")[0] == "serbest"
    assert classify_category("Ak Portföy Hisse Senedi (TL) Fonu (HSYF)", "YAT")[0] == "hisse"
    assert classify_category("Kuveyt Türk Portföy Katılım Fonu", "YAT")[0] == "katilim"
    assert classify_category("X Girişim Sermayesi Yatırım Fonu", "YAT")[0] == "gsyf"
    assert classify_category("Y Gayrimenkul Yatırım Fonu", "YAT")[0] == "gyf"

    f1 = extract_founder("AK PORTFÖY YENİ TEKNOLOJİLER YABANCI HİSSE SENEDİ FONU")
    f2 = extract_founder("irrelevant", metadata_founder="AK PORTFÖY YÖNETİMİ A.Ş.")
    assert f1 == f2 == "Ak Portföy"
    assert extract_founder("Garanti Emeklilik ve Hayat A.Ş. Hisse Senedi EYF") == "Garanti Emeklilik ve Hayat A.Ş."

    assert spk_risk_from_volatility(0.3) == 1
    assert spk_risk_from_volatility(1.5) == 2
    assert spk_risk_from_volatility(4.0) == 3
    assert spk_risk_from_volatility(8.0) == 4
    assert spk_risk_from_volatility(12.0) == 5
    assert spk_risk_from_volatility(20.0) == 6
    assert spk_risk_from_volatility(35.0) == 7

    assert estimate_stopaj_bucket("EMK", False, "hisse", False) == "bes"
    assert estimate_stopaj_bucket("YAT", True, "hisse", False) == "0"
    assert estimate_stopaj_bucket("YAT", False, "para_piyasasi", False) == "17.5"

    sc = compute_fund_score(45.0, 10.0, -5.0, 30.0)
    assert sc is not None and 50 <= sc <= 99
    assert compute_fund_score(None, 10.0, -5.0, 30.0) is None


def test_db_watchlist_bounds_and_seal_snapshot(tmp_path) -> None:
    db_path = tmp_path / "portfolio.sqlite"
    db = PortfolioDB(db_path)
    db.open()
    try:
        db.add_watchlist("geh", notes="BES takip")
        db.add_watchlist("AFT")
        items = db.list_watchlist()
        assert len(items) == 2
        assert db.is_watchlisted("GEH") is True
        assert db.remove_watchlist("GEH") is True
        assert db.is_watchlisted("GEH") is False

        db.benchmark_upsert_bulk(
            "CPI_TR", [("2024-12-31", 100.0), ("2025-12-31", 130.0)], source="test"
        )
        assert db.benchmark_get_latest("CPI_TR") == ("2025-12-31", 130.0)
        assert db.benchmark_get_bounds("CPI_TR") == ("2024-12-31", "2025-12-31", 2)

        sec = SecurityManager(db_path)
        sec.enable_password("supersecret1", db)
        db.add_watchlist("YAY")
        sec.seal_snapshot(db)
        assert sec.enc_path.is_file()
        enc_bytes = sec.enc_path.read_bytes()
        assert len(enc_bytes) > 64
        sec.lock(db)
        assert not db_path.exists()
        sec.unlock("supersecret1", db)
        assert db.is_watchlisted("YAY") is True
    finally:
        db.close()


def _seed_series(code: str, title: str, ft: str, dates: list[date], prices: list[float], aums: list[float], investors: list[int]) -> None:
    rows = [
        {
            "date": d.isoformat(),
            "price": p,
            "portfolio_size": a,
            "share_count": a / p if p > 0 else 0,
            "person_count": i,
        }
        for d, p, a, i in zip(dates, prices, aums, investors)
    ]
    market_db.price_cache_set(code, rows, start_date=dates[0].isoformat(), end_date=dates[-1].isoformat(), fund_type=ft)
    market_db.fund_catalog_upsert(
        ft,
        [
            {
                "fund_code": code,
                "title": title,
                "price": prices[-1],
                "portfolio_size": aums[-1],
                "date": dates[-1].isoformat(),
            }
        ],
    )


def test_screener_discovery_and_routes(tmp_path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    invalidate_screener_cache()

    with TestClient(app) as client:
        today = date(2026, 12, 20)
        # 400 days of history ending on `today`
        days_400 = [today - timedelta(days=i) for i in range(400, -1, -5)]
        if days_400[-1] != today:
            days_400.append(today)

        # Active fund 1 (Ak Portföy) with official risk_value=6 in fund_metadata
        p_aft = [1.0 + 0.005 * i for i in range(len(days_400))]
        a_aft = [100_000_000.0 + 2_000_000.0 * i for i in range(len(days_400))]
        i_aft = [1000 + 20 * i for i in range(len(days_400))]
        _seed_series("AFT", "Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu", "YAT", days_400, p_aft, a_aft, i_aft)
        market_db.fund_metadata_set(
            "AFT",
            {
                "fund_code": "AFT",
                "title": "Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu",
                "founder": "AK PORTFÖY YÖNETİMİ A.Ş.",
                "risk_value": 6,
                "management_fee_annual": 2.9,
            },
        )

        # Active fund 2 (İş Portföy, BES EMK)
        p_geh = [1.0 + 0.003 * i for i in range(len(days_400))]
        a_geh = [50_000_000.0 + 500_000.0 * i for i in range(len(days_400))]
        i_geh = [500 + 5 * i for i in range(len(days_400))]
        _seed_series("GEH", "Garanti Emeklilik ve Hayat A.Ş. Hisse Senedi EYF", "EMK", days_400, p_geh, a_geh, i_geh)

        # Stale / liquidated fund (last price 90 days ago!)
        stale_days = [d for d in days_400 if d <= today - timedelta(days=90)]
        p_old = [2.0 + 0.01 * i for i in range(len(stale_days))]
        a_old = [999_000_000.0 for _ in stale_days]
        i_old = [50_000 for _ in stale_days]
        _seed_series("OLD", "Eski Tasfiye Fon", "YAT", stale_days, p_old, a_old, i_old)

        # Brand new fund launched 30 days ago (well after backfill floor!)
        new_days = [d for d in days_400 if d >= today - timedelta(days=30)]
        p_new = [1.0 + 0.02 * i for i in range(len(new_days))]
        a_new = [10_000_000.0 + 5_000_000.0 * i for i in range(len(new_days))]
        i_new = [100 + 100 * i for i in range(len(new_days))]
        _seed_series("NEW", "Tera Portföy Para Piyasası (TL) Fonu", "YAT", new_days, p_new, a_new, i_new)

        # Benchmarks so "beats" thresholds populate
        svc.portfolio_db.benchmark_upsert_bulk(
            "CPI_TR",
            [( (today - timedelta(days=365)).isoformat(), 100.0), (today.isoformat(), 120.0)],
            source="test",
        )
        invalidate_screener_cache()

        # 1. Active screener excludes stale OLD fund & prioritizes official risk_value
        res = screen_funds(scope="ALL", portfolio_db=svc.portfolio_db)
        codes = [x["fund_code"] for x in res["items"]]
        assert "OLD" not in codes
        assert "AFT" in codes and "GEH" in codes and "NEW" in codes
        assert res["summary"]["liquidated_funds"] == 1
        aft_row = next(x for x in res["items"] if x["fund_code"] == "AFT")
        assert aft_row["risk_value"] == 6
        assert aft_row["risk_source"] == "official"
        assert aft_row["founder"] == "Ak Portföy"
        assert len(aft_row["sparkline_1y"]) > 5
        assert aft_row["ret_1d"] is not None
        assert res["benchmark_thresholds"]["CPI_TR"] == 20.0

        # 2. Liquidated scope returns OLD with NULL ret_1m/ret_1w (no fake 0.0%!)
        liq = screen_funds(scope="LIQUIDATED")
        assert len(liq["items"]) == 1
        assert liq["items"][0]["fund_code"] == "OLD"
        assert liq["items"][0]["ret_1m"] is None
        assert liq["items"][0]["ret_1w"] is None
        assert liq["items"][0]["ret_1d"] is None

        # 3. New funds excludes backfill-floor AFT/GEH, includes NEW
        nf = get_new_funds(days=60)
        nf_codes = [x["fund_code"] for x in nf["items"]]
        assert nf_codes == ["NEW"]
        assert nf["items"][0]["ret_since_launch"] is not None

        # 4. Price-adjusted net cash flows
        fl = get_fund_flows(days=30)
        assert fl["summary"]["funds_analyzed"] >= 2
        aft_fl = next(x for x in fl["items"] if x["fund_code"] == "AFT")
        expected_flow = aft_fl["aum_end_tl"] - aft_fl["aum_start_tl"] * (p_aft[-1] / p_aft[-7])
        assert abs(aft_fl["net_flow_tl"] - expected_flow) / max(1.0, abs(expected_flow)) < 0.05

        # 5. Founders summary
        fnd = get_founders_summary()
        assert fnd["total_founders"] >= 2

        # 6. Compare funds local
        cmp = compare_funds_local(["AFT", "GEH"], days=365)
        assert cmp["fund_codes"] == ["AFT", "GEH"]
        assert cmp["correlation_matrix"]["AFT"]["AFT"] == 1.0
        assert len(cmp["series"]["AFT"]) > 10

        # 7. REST API smoke tests
        assert client.get("/api/v1/funds/screener?scope=YAT").status_code == 200
        exp = client.get("/api/v1/funds/screener/export?scope=YAT")
        assert exp.status_code == 200
        assert "Kod,Unvan" in exp.text
        assert client.get("/api/v1/funds/new?days=60").json()["items"][0]["fund_code"] == "NEW"
        assert client.get("/api/v1/funds/flows?days=30").status_code == 200
        assert client.get("/api/v1/funds/founders").status_code == 200
        assert client.get("/api/v1/funds/compare?codes=AFT,GEH").status_code == 200

        # 8. Watchlist API
        assert client.post("/api/v1/watchlist", json={"fund_code": "AFT"}).status_code == 201
        wl = client.get("/api/v1/watchlist").json()
        assert wl["count"] == 1 and wl["items"][0]["fund_code"] == "AFT"
        assert client.delete("/api/v1/watchlist/AFT").status_code == 200
        assert client.get("/api/v1/watchlist").json()["count"] == 0

        # 9. Compact /api/v1/system
        sys_res = client.get("/api/v1/system")
        assert sys_res.status_code == 200
        assert "sync_state" not in sys_res.json()["market_status"]
        assert len(sys_res.text) < 4096


def test_calendar_years_fallback_and_period_kpis(tmp_path) -> None:
    from fonekstra.services.valuation import compute_calendar_year_returns

    # Simulate transactions in 2020-2021 where TEFAS DuckDB has NO prices (returns None)
    txs = [
        {"id": 1, "portfolio_id": 1, "fund_code": "AFT", "tx_type": "BUY", "tx_date": "2020-10-01", "units": 1000.0, "unit_price": 0.10, "fee_tl": 0.0},
        {"id": 2, "portfolio_id": 1, "fund_code": "AFT", "tx_type": "BUY", "tx_date": "2021-06-01", "units": 1000.0, "unit_price": 0.15, "fee_tl": 0.0},
        {"id": 3, "portfolio_id": 1, "fund_code": "AFT", "tx_type": "BUY", "tx_date": "2022-03-01", "units": 500.0, "unit_price": 0.25, "fee_tl": 0.0},
    ]

    def _lookup(code: str, dt: str) -> float | None:
        if dt >= "2022-01-14":
            return 0.40
        return None

    years = compute_calendar_year_returns(txs, _lookup, "2022-12-31")
    y2020 = next(y for y in years if y["year"] == 2020)
    y2021 = next(y for y in years if y["year"] == 2021)
    y2022 = next(y for y in years if y["year"] == 2022)
    assert y2020["end_value_tl"] == 100.0
    assert y2020["return_pct"] == 0.0
    assert y2020["price_estimated"] is True
    assert y2021["end_value_tl"] == 300.0
    assert y2021["gain_tl"] == 50.0
    assert y2022["end_value_tl"] == 1000.0
    assert y2022["gain_tl"] > 0

    # Summary period_kpis check
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p2.sqlite"),
        market_db=str(tmp_path / "m2.duckdb"),
        attachments_dir=str(tmp_path / "att2"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    with svc:
        d_end = date(2026, 12, 20)
        d_list = [d_end - timedelta(days=i) for i in (40, 10, 2, 0)]
        _seed_series("TKM", "TEB Portföy Para Piyasası", "YAT", d_list, [1.0, 1.03, 1.04, 1.05], [1e8]*4, [1000]*4)
        svc.create_portfolio("KpiTest")
        svc.record_transaction("KpiTest", "TKM", "BUY", d_list[0].isoformat(), 1000, 1.0)
        sm = svc.get_portfolio_summary("KpiTest", as_of_date=d_end.isoformat(), fetch_live=False)
        assert sm["period_kpis"]["day"]["pnl_tl"] > 0
        assert sm["period_kpis"]["week"]["pnl_tl"] > 0
        assert sm["period_kpis"]["month"]["pnl_tl"] > 0


def test_score_breakdown_managers_and_rich_fund_detail(tmp_path) -> None:
    import json

    from fonekstra._fund_classifier import compute_fund_score_breakdown, tefas_asset_label
    from fonekstra._managers import get_manager_detail, list_portfolio_managers

    # TEFAS Turkish labels
    assert tefas_asset_label("yhs") == "Yabancı Hisse Senedi"
    assert tefas_asset_label("tr") == "Ters Repo"
    assert tefas_asset_label("yyf") == "Yatırım Fonu Katılma Payı"
    assert tefas_asset_label("unknown_code") == "UNKNOWN_CODE"

    # Score breakdown formula + strengths/weaknesses
    bd = compute_fund_score_breakdown(55.0, 12.0, -4.0, 35.0)
    assert bd is not None
    assert bd["score"] == compute_fund_score(55.0, 12.0, -4.0, 35.0)
    assert bd["excess_vs_cat_pp"] == 20.0
    assert len(bd["strengths"]) >= 2

    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p3.sqlite"),
        market_db=str(tmp_path / "m3.duckdb"),
        attachments_dir=str(tmp_path / "att3"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    invalidate_screener_cache()

    with TestClient(app) as client:
        end_d = date(2026, 12, 20)
        dates = [end_d - timedelta(days=i) for i in range(400, -1, -5)]
        if dates[-1] != end_d:
            dates.append(end_d)
        p1 = [1.0 + 0.008 * i for i in range(len(dates))]
        a1 = [100_000_000.0 + 3_000_000.0 * i for i in range(len(dates))]
        i1 = [1000 + 25 * i for i in range(len(dates))]
        _seed_series("AFT", "Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu", "YAT", dates, p1, a1, i1)

        p2 = [1.0 + 0.005 * i for i in range(len(dates))]
        a2 = [80_000_000.0 + 1_000_000.0 * i for i in range(len(dates))]
        i2 = [700 + 10 * i for i in range(len(dates))]
        _seed_series("AFA", "Ak Portföy Amerika Yabancı Hisse Senedi Fonu", "YAT", dates, p2, a2, i2)

        mgr_payload = [
            {
                "name": "EMRE TAYFUR",
                "appointed_date": "20251110000000",
                "experience_years": "10",
                "recent_roles": "2025-Devam Ak Portföy Yönetimi A.Ş. / Yabancı Hisse",
                "licenses": "SPF Düzey 3 Lisansı, SPF Türev Araçları Lisansı",
            }
        ]
        for fc, title in (
            ("AFT", "Ak Portföy Yeni Teknolojiler Yabancı Hisse Senedi Fonu"),
            ("AFA", "Ak Portföy Amerika Yabancı Hisse Senedi Fonu"),
        ):
            market_db.fund_metadata_set(
                fc,
                {
                    "fund_code": fc,
                    "title": title,
                    "founder": "AK PORTFÖY YÖNETİMİ A.Ş.",
                    "risk_value": 6,
                    "tefas_status": "İşlem Görüyor",
                    "management_fee_annual": 2.9,
                    "portfolio_managers": mgr_payload,
                },
            )

        # Seed allocation cache for 2 months
        with market_db.cursor() as con:
            con.execute(
                "INSERT INTO allocation_cache VALUES (?, ?, ?, NOW()), (?, ?, ?, NOW())",
                [
                    "AFT",
                    (end_d - timedelta(days=35)).isoformat(),
                    json.dumps({"yhs": 95.0, "tr": 5.0}),
                    "AFT",
                    end_d.isoformat(),
                    json.dumps({"yhs": 98.0, "tr": 2.0}),
                ],
            )
            # Seed 2 monthly holdings reports for MoM delta check
            con.execute(
                """
                INSERT INTO fund_holdings_report
                    (report_id, fund_code, report_date, source_url, parse_method, sum_weight_pct, item_count, confidence, parsed_at)
                VALUES
                    ('r_oct', 'AFT', '2026-10-31', 'https://kap.example/oct', 'pdf', 100.0, 2, 'high', NOW()),
                    ('r_nov', 'AFT', '2026-11-30', 'https://kap.example/nov', 'pdf', 100.0, 2, 'high', NOW())
                """
            )
            con.execute(
                """
                INSERT INTO fund_holding_item
                    (report_id, fund_code, canonical_id, isin, ticker, raw_name, asset_class, weight_pct)
                VALUES
                    ('r_oct', 'AFT', 'NVDA', NULL, 'NVDA', 'NVIDIA CORP', 'equity_foreign', 8.0),
                    ('r_oct', 'AFT', 'INTC', NULL, 'INTC', 'INTEL CORP', 'equity_foreign', 2.0),
                    ('r_nov', 'AFT', 'NVDA', NULL, 'NVDA', 'NVIDIA CORP', 'equity_foreign', 10.5),
                    ('r_nov', 'AFT', 'AMD', NULL, 'AMD', 'AMD INC', 'equity_foreign', 3.0)
                """
            )

        invalidate_screener_cache()

        # Rich fund detail checks
        d_res = client.get("/api/v1/funds/AFT/detail?fetch_live=false")
        assert d_res.status_code == 200
        d = d_res.json()
        assert d["allocation_named"][0]["label"] == "Yabancı Hisse Senedi"
        assert len(d["allocation_history"]) == 2
        assert d["scorecard"]["score"] is not None
        assert d["scorecard"]["score_breakdown"]["score"] == d["scorecard"]["score"]
        assert d["scorecard"]["category_rank"] == 1
        assert d["scorecard"]["category_total"] == 2
        assert len(d["cash_flow"]["monthly"]) >= 6
        assert len(d["holdings_history"]) == 2
        nov_rep = d["holdings_history"][0]
        nvda = next(h for h in nov_rep["holdings"] if h["canonical_id"] == "NVDA")
        amd = next(h for h in nov_rep["holdings"] if h["canonical_id"] == "AMD")
        assert nvda["delta_pct"] == 2.5
        assert amd["is_new"] is True
        assert any(ex["canonical_id"] == "INTC" for ex in nov_rep["exited_holdings"])

        # Manager directory & track record checks
        ml = list_portfolio_managers()
        assert ml["total_managers"] == 1
        assert ml["items"][0]["name"] == "Emre Tayfur"
        assert ml["items"][0]["active_fund_count"] == 2
        assert ml["items"][0]["experience_years"] == 10
        md = get_manager_detail("emre tayfur")
        assert md is not None
        assert len(md["funds"]) == 2
        assert md["funds"][0]["appointed_date"] == "2025-11-10"

        # HTTP routes
        assert client.get("/api/v1/managers").status_code == 200
        m_http = client.get("/api/v1/managers/Emre%20Tayfur")
        assert m_http.status_code == 200
        assert m_http.json()["active_fund_count"] == 2
        assert client.get("/api/v1/managers/Olmayan%20Kisi").status_code == 404


def test_background_enricher_pause_resume_and_freshness_telemetry(tmp_path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p4.sqlite"),
        market_db=str(tmp_path / "m4.duckdb"),
        attachments_dir=str(tmp_path / "att4"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    with TestClient(app) as client:
        today = date(2026, 12, 20)
        dates = [today - timedelta(days=i) for i in (10, 5, 0)]
        _seed_series("AFT", "Ak Portföy Yeni Teknolojiler", "YAT", dates, [1.0, 1.1, 1.2], [1e8] * 3, [1000] * 3)
        # Lagging fund (2 days behind market latest date)
        lag_dates = [today - timedelta(days=i) for i in (10, 5, 2)]
        _seed_series("LAG", "Gecikmeli Fon", "YAT", lag_dates, [1.0, 1.01, 1.02], [5e7] * 3, [500] * 3)
        market_db.fund_metadata_set(
            "AFT",
            {
                "fund_code": "AFT",
                "title": "Ak Portföy Yeni Teknolojiler",
                "founder": "AK PORTFÖY",
                "risk_value": 6,
            },
        )
        svc.create_portfolio("FreshTest")
        svc.record_transaction("FreshTest", "AFT", "BUY", dates[0].isoformat(), 100, 1.0)
        svc.record_transaction("FreshTest", "LAG", "BUY", dates[0].isoformat(), 100, 1.0)

        # Readiness freshness fields
        rd = client.get("/api/v1/hydration/status").json()["readiness"]
        assert rd["market_latest_date"] == today.isoformat()
        assert rd["market_active_total"] == 2
        assert rd["market_today_priced"] == 1
        assert rd["open_today_priced"] == 1
        assert rd["market_profiles_ready"] == 1
        assert rd["market_tefas_details_ready"] == 1
        assert "enricher" in rd

        # Per-position freshness flags in summary
        sm = client.get("/api/v1/summary?fetch_live=false").json()
        pos_map = {p["fund_code"]: p for p in sm["positions"]}
        assert pos_map["AFT"]["has_today_price"] is True
        assert pos_map["LAG"]["has_today_price"] is False
        assert pos_map["LAG"]["latest_date"] == (today - timedelta(days=2)).isoformat()

        # Pause & Resume routes (safe without starting network calls)
        p_res = client.post("/api/v1/enrichment/pause")
        assert p_res.status_code == 200
        assert p_res.json()["paused"] is True
        assert p_res.json()["phase"] == "paused"

        # Activity telemetry includes unified market_profiles target card + freshness summary
        act = client.get("/api/v1/activity?limit=20").json()
        target_keys = {t["key"] for t in act["telemetry"]["targets"]}
        assert "market_profiles" in target_keys
        assert act["telemetry"]["freshness"]["market_today_pct"] == 50.0
        assert act["telemetry"]["runtime"]["enricher"]["paused"] is True

        # Clean resume check via direct flag test (stop immediately to avoid network calls)
        r_res = client.post("/api/v1/enrichment/resume")
        assert r_res.status_code == 200
        assert r_res.json()["paused"] is False
        svc.enricher.stop(timeout=2.0)

        # Regression: funds with founder (even 0 managers, like FSU) or tefas_status (even risk=None, like ONS)
        # must NOT be re-selected in an infinite retry loop!
        market_db.fund_metadata_set(
            "FSU",
            {
                "fund_code": "FSU",
                "title": "Tera Fon Sepeti",
                "founder": "TERA PORTFÖY",
                "risk_value": 6,
                "tefas_status": "Kapalı",
                "portfolio_managers": [],
            },
        )
        market_db.fund_metadata_set(
            "ONS",
            {
                "fund_code": "ONS",
                "title": "İş Onikinci Serbest",
                "founder": "İŞ PORTFÖY",
                "risk_value": None,
                "tefas_status": "TEFAS'ta işlem görüyor",
                "portfolio_managers": [{"name": "ALİ VELİ"}],
            },
        )
        _seed_series("FSU", "Tera Fon Sepeti", "YAT", dates, [1.0, 1.0, 1.0], [1e7] * 3, [100] * 3)
        _seed_series("ONS", "İş Onikinci Serbest", "YAT", dates, [1.0, 1.0, 1.0], [1e7] * 3, [100] * 3)

        missing_kap = svc.enricher._query_missing_kap(None, limit=20)
        missing_tefas = svc.enricher._query_missing_tefas(None, limit=20)
        assert "FSU" not in missing_kap
        assert "ONS" not in missing_kap
        assert "FSU" not in missing_tefas
        assert "ONS" not in missing_tefas
        assert "LAG" in missing_kap
        assert "LAG" in missing_tefas

        # Readiness counts ONS (tefas_status set, risk_value=None) as TEFAS-details-ready
        rd2 = client.get("/api/v1/hydration/status").json()["readiness"]
        assert rd2["market_tefas_details_ready"] == 3  # AFT, FSU, ONS

