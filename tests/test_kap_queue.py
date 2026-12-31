"""Tek KAP kuyruğu: arka plan aralıklı ilerler, kesintide birlikte geri çekilir."""

import threading

import httpx
import pytest
from fon_mcp._rate_limit import Priority

from fonekstra import _kap_queue


class _Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Stop(threading.Event):
    """Beklemeyi gerçekten uyumadan saati ileri alarak taklit eder."""

    def __init__(self, clock: _Clock) -> None:
        super().__init__()
        self.clock, self.waits = clock, []

    def wait(self, timeout=None):
        self.waits.append(timeout)
        self.clock.now += timeout
        return False


def test_background_is_spaced_and_interactive_is_not():
    clock = _Clock()
    queue = _kap_queue.KapQueue(min_interval=0, background_interval=5, clock=clock)
    stop = _Stop(clock)
    assert queue.acquire(Priority.LOW, stop_event=stop)
    assert queue.acquire(Priority.LOW, stop_event=stop)
    assert stop.waits == [5]
    assert queue.acquire(Priority.HIGH, stop_event=stop)
    assert stop.waits == [5]


def test_dropped_connections_back_off_only_the_background():
    clock = _Clock()
    queue = _kap_queue.KapQueue(min_interval=0, background_interval=0, clock=clock)
    queue.connection_failed()
    assert not queue.acquire(Priority.LOW)
    assert queue.acquire(Priority.HIGH)
    clock.now += 31
    assert queue.acquire(Priority.LOW)
    queue.connection_failed()  # art arda kesilince süre uzar
    assert queue.status()["background_paused_s"] == 60
    for _ in range(10):
        queue.connection_failed()
    assert queue.status()["background_paused_s"] == 300  # üst sınır
    queue.connection_ok()
    assert queue.acquire(Priority.LOW)


def test_only_network_errors_pause_the_queue():
    error: list[BaseException] = []

    def _call(_fn, **_kwargs):
        raise error[0]

    class _Engine:
        cfg = type("Cfg", (), {"kap_min_interval_seconds": 0})()
        call_kap = staticmethod(_call)

    engine = _Engine()
    _kap_queue.install(engine, background_interval=0)
    http_500 = RuntimeError("HTTP 500")
    dropped = RuntimeError("request failed")
    dropped.__cause__ = httpx.RemoteProtocolError("Server disconnected")
    for exc, paused in ((http_500, False), (dropped, True)):
        error[:] = [exc]
        with pytest.raises(RuntimeError):
            engine.call_kap(None)
        assert (engine.kap_limiter.status()["background_paused_s"] > 0) is paused
