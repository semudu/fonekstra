"""MCP isteklerini yalnızca yerel veritabanından yanıtlatan koruma katmanı.

``local_only()`` bloğu içinde (yalnızca o isteğin bağlamında):

* TEFAS/KAP çağrıları yapılmaz, ``LiveCallBlocked`` yükselir,
* cache TTL'leri yok sayılır (eski veri, hiç veri olmamasından iyidir).

Arka plan senkron thread'leri kendi boş bağlamlarında çalıştığı için etkilenmez.
"""

from __future__ import annotations

import functools
import inspect
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from typing import Any

from fon_mcp import _db as market_db

_FOREVER_SECONDS = 10**10
_missed: ContextVar[list[str] | None] = ContextVar("fonekstra_local_only", default=None)


class LiveCallBlocked(RuntimeError):
    """Yerel veri yetmediği için canlı TEFAS/KAP çağrısı gerekiyordu."""


@contextmanager
def local_only() -> Iterator[list[str]]:
    """Bloğu yerel-veri modunda çalıştır; engellenen kaynakları listeler."""
    missed: list[str] = []
    token = _missed.set(missed)
    try:
        yield missed
    finally:
        _missed.reset(token)


def _guard_call(source: str, fn: Any) -> Any:
    @functools.wraps(fn)
    def _wrapper(*args: Any, **kwargs: Any) -> Any:
        missed = _missed.get()
        if missed is not None:
            missed.append(source)
            raise LiveCallBlocked(f"{source} verisi yerel veritabanında yok")
        return fn(*args, **kwargs)

    return _wrapper


def _ignore_ttl(fn: Any) -> Any:
    sig = inspect.signature(fn)

    @functools.wraps(fn)
    def _wrapper(*args: Any, **kwargs: Any) -> Any:
        if _missed.get() is None:
            return fn(*args, **kwargs)
        bound = sig.bind(*args, **kwargs)
        bound.arguments["ttl_seconds"] = _FOREVER_SECONDS
        return fn(*bound.args, **bound.kwargs)

    _wrapper._fonekstra_local = True  # type: ignore[attr-defined]
    return _wrapper


def _patch_db() -> None:
    for name, fn in list(vars(market_db).items()):
        if not inspect.isfunction(fn) or getattr(fn, "_fonekstra_local", False):
            continue
        if name == "price_cache_missing_ranges":

            def _missing(*args: Any, __fn: Any = fn, **kwargs: Any) -> Any:
                return [] if _missed.get() is not None else __fn(*args, **kwargs)

            _missing._fonekstra_local = True  # type: ignore[attr-defined]
            setattr(market_db, name, _missing)
        elif "ttl_seconds" in inspect.signature(fn).parameters:
            setattr(market_db, name, _ignore_ttl(fn))


def install(engine: Any) -> None:
    """Korumayı *engine* üzerine (bir kez) kur."""
    _patch_db()
    if getattr(engine, "_fonekstra_local_guard", False):
        return
    engine.call_tefas = _guard_call("TEFAS", engine.call_tefas)
    engine.call_kap = _guard_call("KAP", engine.call_kap)

    # Arka plan aynı anahtarı çekiyorsa yerel istek onu beklememeli.
    flight = engine.singleflight
    original_do = flight.do

    def _do(key: str, fn: Any) -> Any:
        return fn() if _missed.get() is not None else original_do(key, fn)

    flight.do = _do
    engine._fonekstra_local_guard = True
