"""Integration tests for fonekstra REST API (/api/v1/*) and static SPA serving."""

from __future__ import annotations

from fon_mcp import _db as market_db
from starlette.testclient import TestClient

from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra.web_api import create_fonekstra_app


def test_web_api_and_spa_end_to_end(tmp_path) -> None:
    fake_dist = tmp_path / "web_dist"
    fake_dist.mkdir()
    (fake_dist / "index.html").write_text(
        "<!doctype html><title>fonekstra</title>", encoding="utf-8"
    )

    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "portfolio.sqlite"),
        market_db=str(tmp_path / "market.duckdb"),
        attachments_dir=str(tmp_path / "attachments"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(
        svc,
        start_sync=False,
        run_warmup=False,
        web_dist_dir=fake_dist,
    )

    with TestClient(app) as client:
        # SPA index & health endpoint
        r_spa = client.get("/")
        assert r_spa.status_code == 200
        assert "fonekstra" in r_spa.text

        r_health = client.get("/health")
        assert r_health.status_code == 200
        assert r_health.json()["status"] == "ok"

        # Seed market price & CPI locally (no network)
        market_db.price_cache_set(
            "AFT",
            [
                {
                    "date": "2026-01-15",
                    "price": 1.0,
                    "portfolio_size": 1000,
                    "share_count": 1000,
                    "person_count": 10,
                },
                {
                    "date": "2026-11-20",
                    "price": 1.5,
                    "portfolio_size": 1500,
                    "share_count": 1000,
                    "person_count": 10,
                },
            ],
            start_date="2026-01-01",
            end_date="2026-11-20",
            fund_type="YAT",
        )
        svc.portfolio_db.benchmark_upsert_bulk(
            "CPI_TR", [("2025-12-31", 100.0), ("2026-10-31", 125.0)], source="test"
        )

        # Create portfolio
        r_pf = client.post("/api/v1/portfolios", json={"name": "Deneme", "description": "Test"})
        assert r_pf.status_code == 201
        assert r_pf.json()["name"] == "Deneme"

        # Record transaction
        r_tx = client.post(
            "/api/v1/transactions",
            json={
                "portfolio": "Deneme",
                "fund_code": "AFT",
                "tx_type": "BUY",
                "tx_date": "2026-01-15",
                "units": 1000,
                "unit_price": 1.0,
            },
        )
        assert r_tx.status_code == 201

        # Summary with FIFO lots
        r_sum = client.get("/api/v1/summary", params={"portfolio": "Deneme", "fetch_live": "false"})
        assert r_sum.status_code == 200
        s = r_sum.json()
        assert s["total_market_value_tl"] == 1500.0
        assert s["unrealized_gross_pnl_tl"] == 500.0
        assert s["net_cash_invested_tl"] == 1000.0
        assert s["open_positions_count"] == 1
        assert s["closed_positions_count"] == 0
        assert s["missing_price_funds"] == []
        assert len(s["positions"][0]["open_lots"]) == 1

        # Hydration status endpoint
        r_hyd = client.get("/api/v1/hydration/status")
        assert r_hyd.status_code == 200
        hr = r_hyd.json()["readiness"]
        assert hr["has_transactions"] is True
        assert hr["open_funds_count"] == 1
        assert hr["open_prices_ready"] == 1
        assert hr["is_valuation_ready"] is True

        # Activity log, data sources & target telemetry endpoint
        r_act = client.get("/api/v1/activity")
        assert r_act.status_code == 200
        act = r_act.json()
        assert "logs" in act
        assert len(act["sources"]) >= 8
        tel = act["telemetry"]
        assert tel["storage"]["market_distinct_funds"] == 1
        assert tel["storage"]["portfolio_tx_count"] == 1
        assert len(tel["targets"]) == 5
        assert tel["runtime"]["uptime_seconds"] is not None

        # Catalog search & historical price lookup for smart transaction entry
        with market_db.cursor() as con:
            con.execute(
                """
                INSERT INTO fund_catalog (fund_code, title, fund_type, price, portfolio_size, latest_date, cached_at)
                VALUES ('AFT', 'AK PORTFÖY YENİ TEKNOLOJİLER', 'YAT', 1.5, 5000000000.0, DATE '2026-11-20', CURRENT_TIMESTAMP)
                """
            )
        r_srch = client.get("/api/v1/funds/search", params={"q": "AFT"})
        assert r_srch.status_code == 200
        assert r_srch.json()["funds"][0]["fund_code"] == "AFT"

        r_px = client.get(
            "/api/v1/funds/AFT/price",
            params={"date": "2026-01-16", "fetch_live": "false"},
        )
        assert r_px.status_code == 200
        assert r_px.json()["price"] == 1.0
        assert r_px.json()["price_date"] == "2026-01-15"

        # Portfolio edit endpoint
        pf_id = r_pf.json()["id"]
        r_upd = client.patch(
            f"/api/v1/portfolios/{pf_id}",
            json={"name": "Uzun Vade", "description": "Güncel açıklama"},
        )
        assert r_upd.status_code == 200
        assert r_upd.json()["name"] == "Uzun Vade"
        assert r_upd.json()["description"] == "Güncel açıklama"

        # Screener, Fund Detail & Benchmark Series endpoints
        r_scr = client.get("/api/v1/funds/screener", params={"sort_by": "ret_1m", "limit": 10})
        assert r_scr.status_code == 200
        scr = r_scr.json()
        assert scr["total"] == 1
        assert scr["items"][0]["fund_code"] == "AFT"
        assert scr["items"][0]["ret_1m"] == 50.0

        r_det = client.get("/api/v1/funds/AFT/detail", params={"fetch_live": "false"})
        assert r_det.status_code == 200
        det = r_det.json()
        assert det["fund_code"] == "AFT"
        assert len(det["history"]) == 2
        assert len(det["user_transactions"]) == 1

        r_bs = client.get(
            "/api/v1/benchmarks/series",
            params={"start_date": "2026-01-01", "end_date": "2026-11-20"},
        )
        assert r_bs.status_code == 200
        assert len(r_bs.json()["CPI_TR"]) == 2

        # Benchmarks with chart series (using renamed portfolio)
        r_b = client.get(
            "/api/v1/benchmarks",
            params={"portfolio": "Uzun Vade", "start_date": "2026-01-01", "end_date": "2026-11-20"},
        )
        assert r_b.status_code == 200
        b = r_b.json()
        assert "portfolio_series" in b
        assert len(b["benchmark_series"]["CPI_TR"]) == 2
        assert b["benchmarks"]["CPI_TR"]["return_pct"] == 25.0

        # System status
        r_sys = client.get("/api/v1/system")
        assert r_sys.status_code == 200
        sys_data = r_sys.json()
        assert sys_data["portfolio_count"] == 1
        assert sys_data["transaction_count"] == 1
        assert sys_data["latest_cpi"]["date"] == "2026-10-31"

        # Recurring schedule config: read defaults, update live, verify bounds & telemetry
        r_sc = client.get("/api/v1/schedule")
        assert r_sc.status_code == 200
        assert r_sc.json()["schedule"]["daily_prices_market_min"] == 10
        assert r_sc.json()["schedule"]["kap_disclosures_hours"] == 6

        r_sc_up = client.patch(
            "/api/v1/schedule",
            json={
                "daily_prices_market_min": 5,
                "kap_disclosures_hours": 0,
                "auto_resolve_instruments": False,
                "holdings_scope": "portfolio",
                "holdings_history_months": 6,
            },
        )
        assert r_sc_up.status_code == 200
        sc_up = r_sc_up.json()["schedule"]
        assert sc_up["daily_prices_market_min"] == 5
        assert sc_up["kap_disclosures_hours"] == 0
        assert sc_up["auto_resolve_instruments"] is False
        assert sc_up["holdings_scope"] == "portfolio"
        assert sc_up["holdings_history_months"] == 6

        # Out-of-bounds interval or invalid scope rejected cleanly
        r_bad = client.patch("/api/v1/schedule", json={"daily_prices_market_min": 2})
        assert r_bad.status_code == 400
        r_bad_scope = client.patch("/api/v1/schedule", json={"holdings_scope": "invalid"})
        assert r_bad_scope.status_code == 400

        # Telemetry monitors reflect updated schedule immediately (5 ongoing monitors)
        act_mon = client.get("/api/v1/activity?limit=10").json()["telemetry"]["monitors"]
        mon_map = {m["key"]: m for m in act_mon}
        assert len(mon_map) == 5
        assert "profile_refresh" not in mon_map
        assert mon_map["kap_disclosures"]["status"] == "paused"
        assert mon_map["kap_disclosures"]["cadence"] == "Kapalı"
        assert mon_map["instrument_master"]["status"] == "paused"
