"""Okundu bilgisi yeniden acilista korunmali."""

from fonekstra._service import FonekstraService, _with_older_as_seen
from fonekstra._settings import FonekstraSettings


def test_seen_alerts_survive_restart(tmp_path):
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p.sqlite"),
        market_db=str(tmp_path / "m.duckdb"),
        attachments_dir=str(tmp_path),
    )
    with FonekstraService(cfg) as service:
        service.mark_alerts_seen(["disc:1", "disc:2"])
        service.mark_alerts_seen(["disc:2", "pdr:APT:2026-11-30"])
    with FonekstraService(cfg) as service:
        seen = service.get_portfolio_alerts()["seen_ids"]
    assert seen == ["disc:1", "disc:2", "pdr:APT:2026-11-30"]


def test_older_disclosures_arriving_later_are_not_new() -> None:
    items = [{"id": "disc:90"}, {"id": "disc:100"}, {"id": "disc:120"}, {"id": "other:1"}]
    seen = _with_older_as_seen(["disc:100"], items)
    assert seen == ["disc:100", "disc:90"]
    assert _with_older_as_seen([], items) == []
