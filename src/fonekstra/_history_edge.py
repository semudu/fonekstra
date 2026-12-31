"""TEFAS geçmiş sınırındaki günleri arka planda tamamlar.

TEFAS yaklaşık 5 yıllık geçmiş sunar ve başlangıcı bu sınırdan eski olan sorguya,
içinde geçerli günler olsa bile boş yanıt verir. fon-mcp backfill'i geriye doğru
28 günlük parçalarla ilerlediği için sınıra denk gelen parçayı boş alıp geçer.
Burada sınırdan başlayan ilk 8 hafta doğrudan çekilir.

TEKNİK BORÇ (TECH_DEBT.md): tek seferlik onarım. Yeni kayıplar `_tefas_window.windowed`
ile önleniyor; bu modül yalnızca önceden boşluk oluşmuş veritabanları içindir.
"""

from __future__ import annotations

import logging
import threading
from datetime import date, timedelta
from typing import Any

from fon_mcp import _db as market_db
from fon_mcp._rate_limit import Priority
from fon_mcp._sync import _extract_allocation_entries, _extract_price_rows
from tefas_client import RateLimitError as TefasRateLimitError

from fonekstra._tefas_window import window_start

logger = logging.getLogger(__name__)

EDGE_SPAN = timedelta(days=56)
_DATASET = "history_edge"
_CHUNK = timedelta(days=28)
# Sınır günü saat farkı yüzünden reddedilirse birkaç gün ileriden tekrar denenir.
_START_OFFSETS = (0, 1, 4)


def is_repaired(fund_type: str) -> bool:
    state = market_db.sync_state_get(_DATASET, fund_type)
    return bool(state and state["last_status"] == "complete")


def _fetch_edge(engine: Any, method: str, fund_type: str, today: date) -> list[tuple[date, Any]]:
    """Sınırdan itibaren EDGE_SPAN kadar veriyi parça parça çek."""
    sync = engine.sync

    def _call(start: date, end: date) -> Any:
        def _fetch(client: Any) -> Any:
            fetch = getattr(client, method)
            return fetch("", start_date=start, end_date=end, fund_type=fund_type)

        return engine.call_tefas(
            _fetch,
            client_cls=sync._tefas_cls,
            priority=Priority.LOW,
            stop_event=sync._stop_event,
        )

    oldest = window_start(today)
    last = oldest + EDGE_SPAN - timedelta(days=1)
    results: list[tuple[date, Any]] = []
    for offset in _START_OFFSETS:
        start = oldest + timedelta(days=offset)
        data = _call(start, start + _CHUNK - timedelta(days=1))
        if data:
            results.append((start, data))
            break
    if not results:
        return []
    start = results[0][0] + _CHUNK
    data = _call(start, last)
    if data:
        results.append((start, data))
    return results


def _repair_fund_type(engine: Any, fund_type: str, today: date) -> int:
    rows = 0
    prices = _fetch_edge(engine, "fetch", fund_type, today)
    for start, funds in prices:
        tuples, _, max_dt = _extract_price_rows(funds, fund_type)
        if tuples:
            market_db.price_cache_set_bulk(
                tuples, start_date=start.isoformat(), end_date=max_dt, fund_type=fund_type
            )
            rows += len(tuples)
    if not rows:
        return 0
    if engine.cfg.sync_allocation_backfill_enabled:
        for _, allocations in _fetch_edge(engine, "fetch_allocations", fund_type, today):
            entries, _, _ = _extract_allocation_entries(allocations)
            if entries:
                rows += market_db.allocation_cache_set_bulk(entries)
    return rows


def repair_history_edge(
    engine: Any, *, today: date | None = None, attempted: set[str] | None = None
) -> int:
    """Henüz tamamlanmamış fon türleri için sınır günlerini çek; yazılan satır sayısını döndür.

    ``attempted`` verilirse hiç veri döndürmeyen fon türü aynı süreçte tekrar denenmez.
    """
    day = today or date.today()
    total = 0
    for fund_type in [t.strip().upper() for t in engine.cfg.sync_fund_types]:
        if engine.sync._stop_event.is_set():
            break
        if is_repaired(fund_type) or (attempted is not None and fund_type in attempted):
            continue
        engine.sync._set_phase("backfill", f"history_edge:{fund_type}")
        try:
            rows = _repair_fund_type(engine, fund_type, day)
        except TefasRateLimitError:
            break
        except Exception as exc:
            logger.warning("History edge repair failed (%s): %s", fund_type, exc)
            continue
        if attempted is not None:
            attempted.add(fund_type)
        if rows:
            market_db.sync_state_upsert(
                _DATASET,
                fund_type,
                earliest_date=window_start(day).isoformat(),
                status="complete",
                rows_synced=rows,
            )
            total += rows
    return total


def install(engine: Any) -> None:
    """Sınır onarımını arka plan senkron döngüsünün her turuna ekle."""
    sync = engine.sync
    original = sync.run_once
    attempted: set[str] = set()

    def run_once(*args: Any, **kwargs: Any) -> dict[str, Any]:
        result = original(*args, **kwargs)
        in_loop = threading.current_thread() is sync._thread
        if in_loop and not result.get("rate_limited") and not sync._stop_event.is_set():
            try:
                repair_history_edge(engine, attempted=attempted)
            except Exception:
                logger.exception("History edge repair failed")
        return result

    sync.run_once = run_once
