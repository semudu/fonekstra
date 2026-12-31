"""Tüm KAP istekleri için tek kuyruk: arka plan sakin ilerler, KAP kesince geri çekilir.

Her HTTP isteği ``fon-mcp``nin öncelikli hız sınırlayıcısından geçer. Buradaki sürüm arka
plan isteklerini tek sıraya dizip aralarını açar. KAP bağlantıyı kesince (429 yerine
yanıtsız kapatıyor) arka planın tamamı giderek uzayan süreyle bekler; bu sırada istekler
bekletilmeden reddedilir ki fiyat senkronu takılmasın, sonraki turda yeniden denenir.
Kullanıcının ekrandan başlattığı istekler bu beklemeye girmez.
"""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import httpx
from fon_mcp._rate_limit import Priority, PriorityRateLimiter

logger = logging.getLogger(__name__)

_BACKGROUND_THREADS = ("fon-", "fonekstra-", "split-")
# Ölçülen: 5 sn arayla 400+ istekte tek kısa kesinti. Bekleme kısa başlar, kısa kalır.
_BACKOFF_START_S = 30.0
_BACKOFF_MAX_S = 300.0


class KapQueue(PriorityRateLimiter):
    def __init__(
        self,
        *,
        min_interval: float,
        background_interval: float,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        super().__init__("kap", min_interval=min_interval, clock=clock)
        self.background_interval = background_interval
        self._now = clock
        self._turn = threading.Lock()
        self._last_grant = float("-inf")
        self._paused_until = 0.0
        self._failures = 0

    def acquire(
        self,
        priority: Priority = Priority.HIGH,
        *,
        stop_event: threading.Event | None = None,
        timeout: float | None = None,
    ) -> bool:
        background = priority == Priority.LOW or threading.current_thread().name.startswith(
            _BACKGROUND_THREADS
        )
        if not background:
            granted = super().acquire(priority, stop_event=stop_event, timeout=timeout)
            if granted:
                self._last_grant = self._now()
            return granted

        with self._turn:
            if self._now() < self._paused_until:
                return False
            wait = self._last_grant + self.background_interval - self._now()
            if wait > 0 and (stop_event or threading.Event()).wait(wait):
                return False
            granted = super().acquire(Priority.LOW, stop_event=stop_event, timeout=timeout)
            if granted:
                self._last_grant = self._now()
            return granted

    def connection_failed(self) -> None:
        self._failures += 1
        pause = min(_BACKOFF_START_S * 2 ** (self._failures - 1), _BACKOFF_MAX_S)
        self._paused_until = self._now() + pause
        logger.warning("KAP bağlantıyı kesti; arka plan istekleri %.0f sn bekleyecek", pause)

    def connection_ok(self) -> None:
        self._failures = 0
        self._paused_until = 0.0

    def status(self) -> dict[str, Any]:
        out = super().status()
        out["background_interval"] = self.background_interval
        out["background_paused_s"] = round(max(0.0, self._paused_until - self._now()), 1)
        return out


def install(engine: Any, *, background_interval: float) -> None:
    """*engine*in KAP sınırlayıcısını tek kuyrukla değiştirir ve kesintileri izler."""
    queue = KapQueue(
        min_interval=engine.cfg.kap_min_interval_seconds,
        background_interval=background_interval,
    )
    engine.kap_limiter = queue
    original = engine.call_kap

    def call_kap(fn: Callable[[Any], Any], **kwargs: Any) -> Any:
        try:
            result = original(fn, **kwargs)
        except Exception as exc:
            if isinstance(exc.__cause__, httpx.HTTPError):
                queue.connection_failed()
            raise
        queue.connection_ok()
        return result

    engine.call_kap = call_kap
