"""TEFAS'ın yaklaşık 5 yıllık geçmiş sınırı.

TEFAS, başlangıcı bu sınırdan eski olan sorguya, içinde geçerli günler olsa bile
boş yanıt verir. Arka plan senkronunun sorguları bu yüzden sınıra kırpılır.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Any

HISTORY_YEARS = 5


def window_start(today: date | None = None) -> date:
    """TEFAS'ın kabul ettiği en eski sorgu başlangıcı."""
    day = today or date.today()
    try:
        return day.replace(year=day.year - HISTORY_YEARS)
    except ValueError:  # 29 Şubat
        return day.replace(year=day.year - HISTORY_YEARS, day=28) + timedelta(days=1)


def windowed(tefas_cls: type) -> type:
    """Geçmiş sorgularının başlangıcını TEFAS sınırına kırpan alt sınıf."""

    class _Windowed(tefas_cls):  # type: ignore[misc, valid-type]
        def fetch(self, fund_code: Any = "", **kwargs: Any) -> Any:
            return _clamped(super().fetch, fund_code, kwargs)

        def fetch_allocations(self, fund_code: Any = "", **kwargs: Any) -> Any:
            return _clamped(super().fetch_allocations, fund_code, kwargs)

    return _Windowed


def _clamped(fetch: Any, fund_code: Any, kwargs: dict[str, Any]) -> Any:
    start, end = kwargs.get("start_date"), kwargs.get("end_date")
    if start is not None:
        start = max(start, window_start())
        if end is not None and start > end:
            return {}
        kwargs["start_date"] = start
    return fetch(fund_code, **kwargs)
