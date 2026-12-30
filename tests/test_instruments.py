"""Tests for Security Master (instrument_master + alias), multi-source resolution, reverse lookup, and X-Ray sectors."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from fon_mcp import _db as market_db
from starlette.testclient import TestClient

from fonekstra._exposure import compute_fund_exposure_breakdown
from fonekstra._instruments import (
    _build_record_from_sources,
    _clean_yahoo_ticker_candidates,
    _decode_tr_bond_isin,
    _decode_viop_code,
    _parse_openfigi_bond_fields,
    _upsert_instrument,
    ensure_instrument_schema,
    resolve_unresolved_instruments,
)
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.web_api import create_fonekstra_app


def test_deterministic_decoders_tr_bond_viop_and_openfigi() -> None:
    dibs = _decode_tr_bond_isin("TRT160431T35")
    assert dibs is not None
    assert dibs["asset_class"] == "bond_gov"
    assert dibs["maturity_date"] == "2031-04-16"
    assert dibs["currency"] == "TRY"

    viop = _decode_viop_code("F_XU0301226")
    assert viop is not None
    assert "BIST 30" in viop["name"]
    assert viop["asset_class"] == "derivative"

    coupon, mat, rtype = _parse_openfigi_bond_fields("TURKEY 9.375 01/19/33 10Y", None)
    assert coupon == 9.375
    assert mat == "2033-01-19"
    assert rtype == "Sabit Kupon"

    f_coupon, f_mat, f_type = _parse_openfigi_bond_fields("TURKGB F 01/09/30 4Y", "TURKGB Float 01/09/30")
    assert f_coupon is None
    assert f_mat == "2030-01-09"
    assert f_type == "Değişken (TLREF / Float)"

    c_coupon, c_mat, c_type = _parse_openfigi_bond_fields("TURKGB 3 05/28/31 CPI", "TURKGB 3 05/28/31")
    assert c_coupon == 3.0
    assert c_mat == "2031-05-28"
    assert c_type == "TÜFE Endeksli (CPI)"

    g_coupon, g_mat, g_type = _parse_openfigi_bond_fields("TURKGD 0.8 01/27/27 GOLD", "TURKGD 0.8 01/27/27")
    assert g_coupon == 0.8
    assert g_mat == "2027-01-27"
    assert g_type == "Altına Endeksli (Altın)"

    # TRF corporate bill & XS EMTN misclassified as 'other'/'fund' must route cleanly to BOND:*
    trf_rec, _ = _build_record_from_sources(
        canonical_id="TRFCOLA42713",
        isin="TRFCOLA42713",
        ticker=None,
        raw_name="COCA-COLA ICECEK",
        asset_class="other",
        figi={"name": "COCA-COLA ICECEK AS", "ticker": "CCOLAT F 04/29/27 364", "marketSector": "Corp"},
    )
    assert trf_rec["canonical_key"] == "BOND:TRFCOLA42713"
    assert trf_rec["asset_class"] == "bond_corp"
    assert trf_rec["rate_type"] == "Değişken (TLREF / Float)"
    assert trf_rec["maturity_date"] == "2027-04-29"

    emtn_rec, _ = _build_record_from_sources(
        canonical_id="XS3305321815",
        isin="XS3305321815",
        ticker=None,
        raw_name="BARCLAYS",
        asset_class="fund",
        figi={"name": "BARCLAYS BANK PLC", "ticker": "BACR 6.3 06/20/27 EMTN", "marketSector": "Corp"},
    )
    assert emtn_rec["canonical_key"] == "BOND:XS3305321815"
    assert emtn_rec["asset_class"] == "eurobond"
    assert emtn_rec["coupon_pct"] == 6.3
    assert emtn_rec["maturity_date"] == "2027-06-20"

    dep_rec, _ = _build_record_from_sources(
        canonical_id="3AYAKADARVD-T TC ZİRAAT",
        isin=None,
        ticker=None,
        raw_name="3AyaKadarVD-T TC ZİRAAT",
        asset_class="other",
    )
    assert dep_rec["asset_class"] == "deposit"

    # Build record from OpenFIGI + Yahoo for US3696043013 -> GE Aerospace
    rec, aliases = _build_record_from_sources(
        canonical_id="US3696043013",
        isin="US3696043013",
        ticker=None,
        raw_name="US3696043013",
        asset_class="equity_foreign",
        yahoo={
            "symbol": "GE",
            "longname": "GE Aerospace",
            "exchDisp": "NYSE",
            "sectorDisp": "Industrials",
            "industryDisp": "Aerospace & Defense",
            "quoteType": "EQUITY",
        },
    )
    assert rec["canonical_key"] == "EQ:GE"
    assert rec["display_ticker"] == "GE"
    assert rec["name"] == "GE Aerospace"
    assert rec["sector"] == "Industrials"
    assert ("US3696043013", "isin") in aliases
    assert ("GE", "ticker") in aliases


def test_instrument_deduplication_reverse_lookup_and_xray_sectors(tmp_path: Path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p_inst.sqlite"),
        market_db=str(tmp_path / "m_inst.duckdb"),
        attachments_dir=str(tmp_path / "att_inst"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)

    with TestClient(app) as client:
        today = date.today().isoformat()
        market_db.price_cache_set(
            "AFA",
            [{"date": today, "price": 1.2, "portfolio_size": 5e9, "person_count": 50000}],
            start_date=today,
            end_date=today,
        )
        market_db.price_cache_set(
            "YAY",
            [{"date": today, "price": 2.0, "portfolio_size": 3e9, "person_count": 30000}],
            start_date=today,
            end_date=today,
        )
        with market_db.cursor() as con:
            con.execute(
                "INSERT INTO fund_catalog (fund_code, title, fund_type, price, portfolio_size, latest_date, cached_at) "
                "VALUES ('AFA', 'Ak Portföy Amerika Hisse', 'YAT', 1.2, 5e9, CAST(? AS DATE), CURRENT_TIMESTAMP), "
                "('YAY', 'Yapı Kredi Teknoloji Hisse', 'YAT', 2.0, 3e9, CAST(? AS DATE), CURRENT_TIMESTAMP)",
                [today, today],
            )

        # AFA holds MSFT without ISIN; YAY holds MSFT with ISIN US5949181045!
        # AFA also holds TRT160431T35 (DİBS)
        market_db.holdings_report_save(
            {
                "report_id": "rep-afa-1",
                "fund_code": "AFA",
                "report_date": "2026-11",
                "source_url": "https://kap/afa-1",
                "parse_method": "pdf",
                "sum_weight_pct": 100.0,
                "confidence": "high",
            },
            [
                {
                    "canonical_id": "MSFT",
                    "isin": None,
                    "ticker": "MSFT",
                    "raw_name": "MSFT US USD MICROSOF",
                    "asset_class": "equity_foreign",
                    "weight_pct": 60.0,
                },
                {
                    "canonical_id": "TRT160431T35",
                    "isin": "TRT160431T35",
                    "ticker": None,
                    "raw_name": "HAZİNE 16/04/31",
                    "asset_class": "bond_gov",
                    "weight_pct": 40.0,
                },
            ],
        )
        market_db.holdings_report_save(
            {
                "report_id": "rep-yay-1",
                "fund_code": "YAY",
                "report_date": "2026-11",
                "source_url": "https://kap/yay-1",
                "parse_method": "pdf",
                "sum_weight_pct": 100.0,
                "confidence": "high",
            },
            [
                {
                    "canonical_id": "US5949181045",
                    "isin": "US5949181045",
                    "ticker": "MSFT",
                    "raw_name": "US5949181045",
                    "asset_class": "equity_foreign",
                    "weight_pct": 50.0,
                },
            ],
        )

        # Seed canonical EQ:MSFT linking BOTH aliases (MSFT and US5949181045)
        ensure_instrument_schema()
        with market_db.cursor() as con:
            _upsert_instrument(
                con,
                {
                    "canonical_key": "EQ:MSFT",
                    "isin": "US5949181045",
                    "yahoo_symbol": "MSFT",
                    "display_ticker": "MSFT",
                    "name": "Microsoft Corporation",
                    "asset_class": "equity_foreign",
                    "security_type": "Yabancı Hisse",
                    "sector": "Technology",
                    "exchange": "NASDAQ",
                    "country": "US",
                    "currency": "USD",
                    "resolved_source": "yahoo",
                },
                [("MSFT", "ticker"), ("US5949181045", "isin")],
            )

        # Resolve remaining local-only instruments (TRT160431T35) with allow_network=False
        res_loc = resolve_unresolved_instruments(limit=10, allow_network=False)
        assert res_loc["resolved"] >= 1

        # Create portfolio holding equal MV in AFA and YAY
        svc.create_portfolio("TestPf", description="")
        svc.record_transaction("TestPf", "AFA", "BUY", today, 1000, 1.2)  # MV 1200
        svc.record_transaction("TestPf", "YAY", "BUY", today, 600, 2.0)  # MV 1200

        # 1. X-Ray must unify MSFT (AFA) + US5949181045 (YAY) -> 50% overlap & 55% effective weight!
        xr = client.get("/api/v1/xray", params={"portfolio": "TestPf", "fetch_live": "false"}).json()
        assert xr["pairs"][0]["overlap_pct"] == 50.0
        msft_top = next(i for i in xr["top_instruments"] if i["canonical_id"] == "EQ:MSFT")
        assert msft_top["effective_weight_pct"] == 55.0
        assert msft_top["name"] == "Microsoft Corporation"
        assert msft_top["sector_tr"] == "Teknoloji"
        assert xr["sector_exposure"]["Teknoloji"] == 55.0
        assert xr["fixed_income_summary"] is not None
        assert xr["fixed_income_summary"]["total_weight_pct"] == 20.0

        # 2. Instrument search finds both Microsoft and the Turkish DİBS
        s_res = client.get("/api/v1/instruments/search", params={"q": "Microsoft"}).json()
        assert s_res["count"] == 1
        assert s_res["items"][0]["canonical_key"] == "EQ:MSFT"
        assert s_res["items"][0]["fund_count"] == 2

        # 3. Reverse lookup: get_instrument_detail returns BOTH AFA and YAY!
        d_res = client.get(
            "/api/v1/instruments/EQ:MSFT", params={"include_chart": "false"}
        ).json()
        assert d_res["name"] == "Microsoft Corporation"
        assert d_res["fund_count"] == 2
        holder_codes = [h["fund_code"] for h in d_res["held_by_funds"]]
        assert set(holder_codes) == {"AFA", "YAY"}
        assert all(h["in_portfolio"] is True for h in d_res["held_by_funds"])


def test_ric_bloomberg_fund_code_cleaning_and_recursive_lookthrough(tmp_path: Path) -> None:
    # 1. RIC & Bloomberg suffix normalization
    assert "ANT" in _clean_yahoo_ticker_candidates("ANT.O", "ANT.O US03703U1079", "equity_foreign")
    assert "UBSG.SW" in _clean_yahoo_ticker_candidates("UBSG", "UBSG SW EQUITY CHF", "equity_foreign")

    # Leading domestic fund code matching (YZT-AK PORTFÖY -> FUND:YZT)
    rec, aliases = _build_record_from_sources(
        canonical_id="YZT-AK PORTFÖY",
        isin=None,
        ticker=None,
        raw_name="YZT-AK PORTFÖY",
        asset_class="fund",
        fund_lookup_by_code={"YZT": "Ak Portföy Yeni Teknolojiler Fon Sepeti"},
    )
    assert rec["canonical_key"] == "FUND:YZT"
    assert rec["linked_fund_code"] == "YZT"
    assert rec["resolved_source"] == "fund_catalog"
    assert ("YZT", "fund_code") in aliases

    # 2. Recursive Fund-of-Funds look-through (KAP PDF + TEFAS allocation fallback) & exposure search API
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p_exp.sqlite"),
        market_db=str(tmp_path / "m_exp.duckdb"),
        attachments_dir=str(tmp_path / "att_exp"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)

    with TestClient(app) as client:
        today = date.today().isoformat()
        for fc, title in (
            ("FSU", "Tera Portföy Fon Sepeti Fonu"),
            ("YAY", "Yapı Kredi Teknoloji Hisse Fonu"),
            ("PKT", "Para Piyasası Katılım Fonu"),
        ):
            market_db.price_cache_set(
                fc,
                [{"date": today, "price": 1.5, "portfolio_size": 2e9, "person_count": 10000}],
                start_date=today,
                end_date=today,
            )
            with market_db.cursor() as con:
                con.execute(
                    "INSERT INTO fund_catalog (fund_code, title, fund_type, price, portfolio_size, latest_date, cached_at) "
                    "VALUES (?, ?, 'YAT', 1.5, 2e9, CAST(? AS DATE), CURRENT_TIMESTAMP)",
                    [fc, title, today],
                )

        # YAY holds 80% ANT (Technology, US) + 20% Repo
        market_db.holdings_report_save(
            {
                "report_id": "rep-yay-exp",
                "fund_code": "YAY",
                "report_date": "2026-12-25",
                "source_url": "https://kap/yay",
                "parse_method": "pdf",
                "sum_weight_pct": 100.0,
                "confidence": "high",
            },
            [
                {
                    "canonical_id": "US03703U1079",
                    "isin": "US03703U1079",
                    "ticker": "ANT.O",
                    "raw_name": "ANT.O US03703U1079",
                    "asset_class": "equity_foreign",
                    "weight_pct": 80.0,
                },
                {
                    "canonical_id": "REPO",
                    "raw_name": "Ters Repo",
                    "asset_class": "repo",
                    "weight_pct": 20.0,
                },
            ],
        )

        # PKT has NO KAP PDF, only TEFAS allocation_cache (100% BIST Hisse)
        market_db.allocation_cache_set("PKT", today, {"HS": 100.0})

        # FSU (Fund-of-Funds) holds 50% YAY (PDF look-through) + 50% PKT (TEFAS alloc fallback)
        market_db.holdings_report_save(
            {
                "report_id": "rep-fsu-exp",
                "fund_code": "FSU",
                "report_date": "2026-12-25",
                "source_url": "https://kap/fsu",
                "parse_method": "pdf",
                "sum_weight_pct": 100.0,
                "confidence": "high",
            },
            [
                {
                    "canonical_id": "YAY-YAPI KREDİ",
                    "isin": None,
                    "ticker": None,
                    "raw_name": "YAY-YAPI KREDİ",
                    "asset_class": "fund",
                    "weight_pct": 50.0,
                },
                {
                    "canonical_id": "PKT",
                    "isin": None,
                    "ticker": "PKT",
                    "raw_name": "PKT FONU",
                    "asset_class": "fund",
                    "weight_pct": 50.0,
                },
            ],
        )

        # Seed canonical EQ:ANT and resolve domestic fund holdings locally (no network)
        ensure_instrument_schema()
        with market_db.cursor() as con:
            _upsert_instrument(
                con,
                {
                    "canonical_key": "EQ:ANT",
                    "isin": "US03703U1079",
                    "yahoo_symbol": "ANT",
                    "display_ticker": "ANT",
                    "name": "Anthropic, PBC",
                    "asset_class": "equity_foreign",
                    "security_type": "Yabancı Hisse",
                    "sector": "Technology",
                    "exchange": "NASDAQ",
                    "country": "US",
                    "currency": "USD",
                    "resolved_source": "yahoo",
                },
                [("US03703U1079", "isin"), ("ANT", "ticker")],
            )
        resolve_unresolved_instruments(fund_code="FSU", limit=10, allow_network=False)

        # Direct breakdown check on FSU: 50% * 80% = 40% Teknoloji (US, indirect ANT) + 50% BIST Hisse (Dolaylı, TR)
        bd = compute_fund_exposure_breakdown("FSU")
        assert len(bd["lookthrough_funds"]) == 2
        lf_sources = {x["fund_code"]: x["source"] for x in bd["lookthrough_funds"]}
        assert lf_sources == {"YAY": "kap_pdf", "PKT": "tefas_alloc"}

        sec_map = {s["label"]: s["pct"] for s in bd["sectors"]}
        assert sec_map["Teknoloji"] == 40.0
        assert sec_map["BIST Hisse (Dolaylı)"] == 50.0
        ant_inst = next(i for i in bd["lookthrough_instruments"] if i["canonical_key"] == "EQ:ANT")
        assert ant_inst["indirect_pct"] == 40.0
        assert ant_inst["direct_pct"] == 0.0

        # Facets & exposure search REST endpoints
        facets = client.get("/api/v1/instruments/facets").json()
        assert facets["parsed_funds_count"] == 2
        assert any(s["label"] == "Teknoloji" and s["fund_count"] == 2 for s in facets["sectors"])

        by_sec = client.get(
            "/api/v1/funds/by-exposure", params={"sector": "Teknoloji", "min_weight_pct": 30}
        ).json()
        assert [x["fund_code"] for x in by_sec["items"]] == ["YAY", "FSU"]
        assert by_sec["items"][0]["exposure_pct"] == 80.0
        assert by_sec["items"][1]["exposure_pct"] == 40.0
        assert by_sec["items"][1]["has_lookthrough"] is True

        by_inst = client.get(
            "/api/v1/funds/by-exposure", params={"instrument": "ANT", "min_weight_pct": 10}
        ).json()
        assert [x["fund_code"] for x in by_inst["items"]] == ["YAY", "FSU"]
        assert "dolaylı %40.0" in by_inst["items"][1]["match_summary"]

        # Portfolio-as-a-Fund scorecard endpoint (score, risk, look-through sectors, attribution, X-Ray)
        svc.create_portfolio("ScorePf", description="")
        svc.record_transaction("ScorePf", "FSU", "BUY", today, 1000, 1.0)
        svc.record_transaction("ScorePf", "YAY", "BUY", today, 1000, 1.2)
        sc = client.get("/api/v1/portfolio/scorecard", params={"portfolio": "ScorePf", "mode": "net"}).json()
        assert sc["has_open_positions"] is True
        assert 1 <= sc["score"] <= 99
        assert sc["score_breakdown"]["fund_quality"]["weight"] == 30
        assert sc["lookthrough_exposure"]["covered_pdf_pct"] == 100.0
        assert sc["lookthrough_exposure"]["lookthrough_funds_expanded"] >= 2
        pf_sec_map = {s["label"]: s["pct"] for s in sc["lookthrough_exposure"]["sectors"]}
        assert pf_sec_map["Teknoloji"] > 50.0  # 50% YAY (80%) + 50% FSU (40% indirect) = 60%!
        assert len(sc["attribution"]["total"]) == 2
        assert sc["cost_and_liquidity"]["liquidity_buckets"]
        assert sc["xray"] is not None


