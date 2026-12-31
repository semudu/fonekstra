"""MCP istekleri yalnızca yerel veriden yanıtlanmalı."""

import json
from datetime import date, timedelta
from types import SimpleNamespace

import pytest
from fon_mcp import _db as market_db

from fonekstra._activity import get_telemetry_overview
from fonekstra._history_edge import repair_history_edge
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra._tefas_window import window_start, windowed
from fonekstra.mcp_tools import create_fonekstra_mcp


@pytest.fixture
def env(tmp_path, monkeypatch):
    service = FonekstraService(
        FonekstraSettings(
            portfolio_db=str(tmp_path / "p.sqlite"),
            market_db=str(tmp_path / "m.duckdb"),
            attachments_dir=str(tmp_path),
        )
    ).open()

    def _no_network(*_a, **_k):
        raise AssertionError("canlı çağrı yapıldı")

    import kap_client
    import tefas_client

    monkeypatch.setattr(tefas_client.Tefas, "__init__", _no_network)
    monkeypatch.setattr(kap_client.Kap, "__init__", _no_network)

    days = [date.today() - timedelta(days=i) for i in range(1500, -1, -1)]
    days = [d for d in days if d.weekday() < 5]
    market_db.fund_catalog_upsert(
        "YAT", [{"fund_code": "APT", "title": "Test", "date": days[-1].isoformat()}]
    )
    # Kapsama kaydı (price_fetch_ranges) bilerek yazılmıyor: eski kod bu durumda TEFAS'a giderdi.
    market_db.price_cache_set_bulk(
        [("APT", d.isoformat(), 1.0 + i / 1000, 1e9, 1e9, 1, "YAT") for i, d in enumerate(days)]
    )
    market_db.sync_state_upsert(
        "prices",
        "YAT",
        earliest_date=days[0].isoformat(),
        latest_date=days[-1].isoformat(),
        status="ok",
        rows_synced=len(days),
    )
    yield service, create_fonekstra_mcp(service), days
    service.close()


async def _call(mcp, tool, **args):
    return await mcp._tool_manager.call_tool(tool, args)


async def test_long_history_is_compact_and_local(env):
    _, mcp, days = env
    out = await _call(mcp, "get_fund_price_history", fund_code="APT", start_date=days[0].isoformat())
    assert out["data_status"]["complete"] is True
    assert out["total_available_points"] == len(days)
    assert len(out["entries"]) <= 120
    assert len(json.dumps(out, indent=2)) < 30_000


async def test_missing_history_returns_partial_with_warning(env):
    service, mcp, days = env
    start = (days[0] - timedelta(days=200)).isoformat()
    out = await _call(mcp, "get_fund_price_history", fund_code="APT", start_date=start)
    assert out["entries"]
    assert out["data_status"]["complete"] is False
    assert "Veri eksik" in out["data_status"]["warning"]
    assert service.market_engine.cfg.sync_backfill_days >= (date.today() - days[0]).days


@pytest.mark.parametrize(
    "tool,args",
    [
        ("get_fund_snapshot", {"fund_code": "APT"}),
        ("get_fund_allocation", {"fund_code": "APT"}),
        ("get_fund_disclosures", {"fund_code": "APT", "start_date": "2026-01-01", "end_date": "2026-02-01"}),
        ("get_fund_profile", {"fund_code": "APT", "refresh": True}),
        ("get_fund_holdings", {"fund_code": "APT"}),
        ("list_founders", {}),
        ("search_funds", {"founder_code": "AKP"}),
        ("get_fund_performance_summary", {"fund_code": "APT"}),
    ],
)
async def test_tools_never_go_live(env, tool, args):
    _, mcp, _ = env
    assert isinstance(await _call(mcp, tool, **args), dict)


async def test_refresh_keeps_local_data(env):
    _, mcp, days = env
    await _call(mcp, "refresh_fund", fund_code="APT")
    out = await _call(mcp, "get_fund_price_history", fund_code="APT", start_date=days[0].isoformat())
    assert out["total_available_points"] == len(days)


class _EdgeTefas:
    """TEFAS gibi: başlangıcı 5 yıl sınırından eski sorguya boş döner."""

    calls: list = []

    def __init__(self, **_kwargs):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def fetch(self, _code, *, start_date, end_date, fund_type):
        self.calls.append((fund_type, start_date, end_date))
        if start_date < window_start():
            return {}
        history = []
        day = start_date
        while day <= end_date:
            if day.weekday() < 5:
                history.append(
                    SimpleNamespace(
                        date=day,
                        price=1.0,
                        market_cap=1e9,
                        number_of_shares=1e9,
                        number_of_investors=1,
                    )
                )
            day += timedelta(days=1)
        return {"APT": SimpleNamespace(history=history, title="Test")}

    def fetch_allocations(self, _code, **_kwargs):
        return {}


async def test_history_edge_is_repaired_once(env):
    service, mcp, days = env
    engine = service.market_engine
    engine.tefas_limiter.min_interval = 0
    engine.sync._tefas_cls = _EdgeTefas
    _EdgeTefas.calls = []
    start = window_start().isoformat()
    market_db.sync_state_upsert("prices", "YAT", earliest_date="2000-01-01", status="ok")

    assert repair_history_edge(engine) > 0

    assert all(s >= window_start() for _, s, _ in _EdgeTefas.calls)
    out = await _call(
        mcp, "get_fund_price_history", fund_code="APT", start_date=start, resolution="daily"
    )
    assert out["summary"]["first_date"] <= (window_start() + timedelta(days=3)).isoformat()
    calls = len(_EdgeTefas.calls)
    assert repair_history_edge(engine) == 0
    assert len(_EdgeTefas.calls) == calls


async def test_request_older_than_source_limit_is_not_complete(env):
    service, mcp, days = env
    engine = service.market_engine
    # Sınır ile fixture verisi arasını doldur ki yanıtta yalnızca kaynak sınırı kalsın.
    between = [
        window_start() + timedelta(days=i) for i in range((days[0] - window_start()).days)
    ]
    market_db.price_cache_set_bulk(
        [("APT", d.isoformat(), 1.0, 1e9, 1e9, 1, "YAT") for d in between if d.weekday() < 5]
    )
    engine.tefas_limiter.min_interval = 0
    engine.sync._tefas_cls = _EdgeTefas
    market_db.sync_state_upsert("prices", "YAT", earliest_date="2000-01-01", status="ok")
    repair_history_edge(engine)

    out = await _call(mcp, "get_fund_price_history", fund_code="APT", start_date="2010-01-01")

    assert out["data_status"]["complete"] is False
    assert "alınamıyor" in out["data_status"]["warning"]


async def test_backfill_past_source_limit_keeps_edge_days(env):
    service, _, _ = env
    engine = service.market_engine
    engine.tefas_limiter.min_interval = 0
    engine.cfg.sync_backfill_days = 1830  # kaynak sınırının ötesinde bir hedef
    engine.sync._tefas_cls = windowed(_EdgeTefas)

    engine.sync.run_once(mode="backfill")

    with market_db.cursor() as con:
        first = con.execute("SELECT MIN(date)::VARCHAR FROM price_cache").fetchone()[0]
    assert first <= (window_start() + timedelta(days=3)).isoformat()


async def test_activity_shows_unfinished_fund_type(env):
    service, _, days = env
    today = days[-1].isoformat()
    market_db.sync_state_upsert("prices", "YAT", earliest_date="2000-01-01", status="ok")
    market_db.sync_state_upsert(
        "prices", "EMK", earliest_date=today, latest_date=today, status="ok"
    )

    targets = {t["key"]: t for t in get_telemetry_overview(service)["targets"]}

    prices = targets["tefas_prices"]
    assert prices["status"] != "done"
    assert prices["progress_pct"] < 100
    assert "YAT %100" in prices["detail"] and "EMK %0" in prices["detail"]
