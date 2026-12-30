"""Tests for local analytical tools engine (Lump-Sum, DCA, Backtest, Risk/Return Map & Similar Funds)."""

from __future__ import annotations

import math
from datetime import date, timedelta

from fon_mcp import _db as market_db
from starlette.testclient import TestClient

from fonekstra._screener import invalidate_screener_cache
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra._tools_engine import (
    backtest_portfolio,
    find_similar_funds,
    get_risk_return_map,
    simulate_dca,
    simulate_lump_sum,
)
from fonekstra.web_api import create_fonekstra_app


def _seed(code: str, title: str, dates: list[date], prices: list[float], aum: float = 5e8) -> None:
    rows = [
        {"date": d.isoformat(), "price": p, "portfolio_size": aum, "share_count": aum / p, "person_count": 5000}
        for d, p in zip(dates, prices)
    ]
    market_db.price_cache_set(code, rows, start_date=dates[0].isoformat(), end_date=dates[-1].isoformat(), fund_type="YAT")
    market_db.fund_catalog_upsert("YAT", [{"fund_code": code, "title": title, "price": prices[-1], "portfolio_size": aum, "date": dates[-1].isoformat()}])


def test_tools_engine_and_rest_routes(tmp_path) -> None:
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p.sqlite"),
        market_db=str(tmp_path / "m.duckdb"),
        attachments_dir=str(tmp_path / "att"),
        tefas_min_interval_seconds=0.0,
        kap_min_interval_seconds=0.0,
    )
    svc = FonekstraService(cfg)
    app = create_fonekstra_app(svc, start_sync=False, run_warmup=False)
    invalidate_screener_cache()

    with TestClient(app) as client:
        end_dt = date(2026, 12, 20)
        dates = [end_dt - timedelta(days=i) for i in range(400, -1, -2)]
        if dates[-1] != end_dt:
            dates.append(end_dt)

        # Deterministic oscillating series so correlation is exact (~1.0 vs ~-1.0)
        p_a = [1.0 * math.exp(0.0012 * i + 0.04 * math.sin(i * 0.45)) for i in range(len(dates))]
        p_b = [2.0 * math.exp(0.0012 * i + 0.04 * math.sin(i * 0.45)) for i in range(len(dates))]  # +1.0 corr
        p_c = [1.5 * math.exp(0.0008 * i - 0.04 * math.sin(i * 0.45)) for i in range(len(dates))]  # negative corr

        _seed("AAA", "Ak Portföy Hisse Senedi Fonu", dates, p_a, 8e8)
        _seed("BBB", "İş Portföy Hisse Senedi Fonu", dates, p_b, 6e8)
        _seed("CCC", "Garanti Portföy Altın Fonu", dates, p_c, 7e8)

        # Benchmarks (include mid-point so monthly CPI lookup sees rising inflation)
        svc.portfolio_db.benchmark_upsert_bulk(
            "CPI_TR",
            [
                (dates[0].isoformat(), 100.0),
                (dates[len(dates) // 2].isoformat(), 115.0),
                (dates[-1].isoformat(), 130.0),
            ],
            source="test",
        )
        svc.portfolio_db.benchmark_upsert_bulk(
            "GOLD_TRY", [(dates[0].isoformat(), 1000.0), (dates[-1].isoformat(), 1200.0)], source="test"
        )
        svc.portfolio_db.benchmark_upsert_bulk(
            "USD_TRY", [(dates[0].isoformat(), 30.0), (dates[-1].isoformat(), 36.0)], source="test"
        )
        svc.create_portfolio("TestPf")
        svc.record_transaction("TestPf", "AAA", "BUY", dates[0].isoformat(), 1000, p_a[0])
        invalidate_screener_cache()

        # 1. Lump Sum
        ls = simulate_lump_sum(svc.portfolio_db, "AAA", 100_000, dates[0].isoformat(), dates[-1].isoformat())
        expected_final = 100_000 * (p_a[-1] / p_a[0])
        assert abs(ls["final_value_tl"] - expected_final) < 1.0
        assert ls["alternatives"]["CPI_TR"]["return_pct"] == 30.0
        assert ls["real_return_pct"] is not None

        # 2. DCA
        dca = simulate_dca(svc.portfolio_db, "AAA", 10_000, dates[0].isoformat(), dates[-1].isoformat(), inflation_adjust=True)
        assert dca["months_count"] >= 12
        assert dca["total_invested_tl"] > dca["months_count"] * 10_000  # adjusted upward with CPI
        assert dca["final_value_tl"] > 0

        # 3. Backtest (none vs monthly rebalance)
        bt_none = backtest_portfolio(
            svc.portfolio_db,
            [{"fund_code": "AAA", "weight_pct": 60}, {"fund_code": "CCC", "weight_pct": 40}],
            dates[0].isoformat(),
            dates[-1].isoformat(),
            initial_capital_tl=100_000,
            rebalance="none",
        )
        bt_mo = backtest_portfolio(
            svc.portfolio_db,
            [{"fund_code": "AAA", "weight_pct": 60}, {"fund_code": "CCC", "weight_pct": 40}],
            dates[0].isoformat(),
            dates[-1].isoformat(),
            initial_capital_tl=100_000,
            rebalance="monthly",
        )
        assert bt_none["rebalance_count"] == 0
        assert bt_mo["rebalance_count"] >= 10
        assert bt_none["final_value_tl"] > 100_000

        # 4. Risk/Return Map
        rr = get_risk_return_map(scope="YAT", min_aum=1e7, held_codes={"AAA"}, portfolio_db=svc.portfolio_db)
        assert rr["count"] == 3
        aaa_pt = next(p for p in rr["points"] if p["fund_code"] == "AAA")
        assert aaa_pt["is_held"] is True

        # 5. Similar funds correlation
        sim = find_similar_funds("AAA", days=365, limit=5)
        assert sim["most_similar"][0]["fund_code"] == "BBB"
        assert sim["most_similar"][0]["correlation"] > 0.99
        assert sim["best_diversifiers"][0]["fund_code"] == "CCC"
        assert sim["best_diversifiers"][0]["correlation"] < -0.5

        # 6. REST routes
        assert client.post("/api/v1/tools/lump-sum", json={"fund_code": "AAA", "amount_tl": 50000, "start_date": dates[0].isoformat()}).status_code == 200
        assert client.post("/api/v1/tools/dca", json={"fund_code": "AAA", "monthly_amount_tl": 5000, "start_date": dates[0].isoformat()}).status_code == 200
        assert client.post("/api/v1/tools/backtest", json={"allocations": [{"fund_code": "AAA", "weight_pct": 50}, {"fund_code": "CCC", "weight_pct": 50}], "start_date": dates[0].isoformat(), "rebalance": "monthly"}).status_code == 200
        assert client.get("/api/v1/tools/risk-return-map?scope=YAT&min_aum=1000000").status_code == 200
        assert client.get("/api/v1/tools/similar/AAA?days=365").status_code == 200
