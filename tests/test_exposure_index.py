"""Eski indeks, yenisi kurulurken bekletmeden verilmeli."""

import threading

from fonekstra import _exposure


def test_expired_index_is_served_while_rebuilding(monkeypatch):
    release, started = threading.Event(), threading.Event()

    def _slow_build(sig):
        started.set()
        release.wait(5)
        return {}

    old = {"APT": {}}
    monkeypatch.setattr(_exposure, "_INDEX_CACHE", (0.0, -1, old))
    monkeypatch.setattr(_exposure, "_build_exposure_index", _slow_build)
    monkeypatch.setattr(_exposure, "ensure_instrument_schema", lambda: None)

    class _Cursor:
        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def execute(self, *_args):
            return self

        def fetchone(self):
            return (1,)

    monkeypatch.setattr(_exposure.market_db, "cursor", _Cursor)

    assert _exposure._load_all_fund_exposures() is old
    assert started.wait(5)
    assert _exposure._load_all_fund_exposures() is old  # ikinci derleme baslamaz
    release.set()
    assert _exposure._BUILD_LOCK.acquire(timeout=5)
    _exposure._BUILD_LOCK.release()
