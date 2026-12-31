"""Bölünme: resmi oran uygulanmalı, gerçek kayıp gizlenmemeli, portföy değeri korunmalı."""

import sys
import threading
from contextlib import nullcontext
from datetime import date, timedelta
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest
from fon_mcp import _db as market_db
from fon_mcp.tools import analytics

from fonekstra import _ocr, _split_verify, _splits
from fonekstra._service import FonekstraService
from fonekstra._settings import FonekstraSettings
from fonekstra._split_notice import price_factors
from fonekstra._split_verify import verify_pending

START = date(2026, 1, 1)


def _day(i: int) -> str:
    return (START + timedelta(days=i)).isoformat()


def _fill(code: str, prices: list[float], sizes: list[float], shares: list[float] | None = None) -> None:
    rows = [
        {
            "date": _day(i),
            "price": price,
            "portfolio_size": size,
            "share_count": shares[i] if shares else size / price,
            "person_count": 100,
        }
        for i, (price, size) in enumerate(zip(prices, sizes, strict=True))
    ]
    market_db.price_cache_set(code, rows)


def _column(code: str, table: str = "price_adj", column: str = "price") -> list[float]:
    with market_db.cursor() as con:
        rows = con.execute(
            f"SELECT {column} FROM {table} WHERE fund_code = ? ORDER BY date", [code]
        ).fetchall()
    return [round(r[0], 6) for r in rows]


@pytest.fixture
def service(tmp_path, monkeypatch):
    monkeypatch.setattr(_split_verify, "_CANDIDATE_GAP_S", 0)
    cfg = FonekstraSettings(
        portfolio_db=str(tmp_path / "p.sqlite"),
        market_db=str(tmp_path / "m.duckdb"),
        attachments_dir=str(tmp_path),
        sync_enabled=False,
    )
    with FonekstraService(cfg) as svc:
        svc.market_engine.kap_limiter.background_interval = 0
        yield svc


def test_official_ratio_keeps_the_day_return(service):
    # 10.000'e bölünme; o gün fon ayrıca %0,25 kazanmış.
    _fill("SPL", [340.0, 0.034085], [4e8, 4.01e8])
    assert _column("SPL") == [0.034, 0.034085]
    assert _column("SPL")[1] / _column("SPL")[0] - 1 == pytest.approx(0.0025, abs=1e-4)
    assert _column("SPL", "price_cache")[0] == 340.0  # ham veri değişmez
    # Birleştirme (ters yön).
    _fill("MRG", [0.01, 1.004], [1e9, 1.004e9])
    assert _column("MRG") == [1.0, 1.004]
    # Düzeltilmiş satırlarda fiyat x pay = büyüklük korunur.
    with market_db.cursor() as con:
        for price, shares, size in con.execute(
            "SELECT price, share_count, portfolio_size FROM price_adj"
        ).fetchall():
            assert price * shares == pytest.approx(size, rel=1e-6)
    # fon-mcp analizleri de düzeltilmiş fiyatı okur.
    with analytics.db.cursor() as con:
        first = con.execute(
            "SELECT price FROM price_cache WHERE fund_code = 'SPL' ORDER BY date LIMIT 1"
        ).fetchone()
    assert round(first[0], 6) == 0.034


def test_losses_unofficial_breaks_and_placeholders(service):
    # %90 gerçek kayıp: büyüklük fiyatla birlikte düşüyor.
    _fill("DUS", [1.0, 0.1], [1e9, 1e8])
    assert _column("DUS") == [1.0, 0.1]
    assert not _splits.events("DUS", _day(0), verified=False)
    # ÷3 resmi oran değil: düzeltilmez, uyarı olarak kaydedilir.
    _fill("SUP", [3.0, 1.0], [1e9, 1e9])
    assert _column("SUP") == [3.0, 1.0]
    assert [e["date"] for e in _splits.events("SUP", _day(0), verified=False)] == [_day(1)]
    # Pay kalmadığı günkü yer tutucu fiyat hesaba girmez.
    _fill("BOS", [40.0, 1.0, 40.4], [1e9, 0.01, 1e9], shares=[2.5e7, 0.01, 2.475e7])
    assert _column("BOS") == [40.0, 40.4]
    assert _column("BOS", "price_cache") == [40.0, 1.0, 40.4]


def test_portfolio_survives_a_split(service):
    _fill("SPL", [100.0, 101.0, 0.0102, 0.0103], [1e9, 1.01e9, 1.02e9, 1.03e9])
    service.create_portfolio("P")
    service.record_transaction("P", "SPL", "BUY", _day(0), 10, 100.0)
    summary = service.get_portfolio_summary("P", fetch_live=False)
    position = summary["positions"][0]
    assert position["open_units"] == pytest.approx(100_000)
    assert position["market_value_tl"] == pytest.approx(1030.0)
    assert position["cost_basis_tl"] == pytest.approx(1000.0)
    # Bölünmeden sonra yeni birimle satış; kalan doğru hesaplanır.
    service.record_transaction("P", "SPL", "SELL", _day(2), 40_000, 0.0102)
    position = service.get_portfolio_summary("P", fetch_live=False)["positions"][0]
    assert position["open_units"] == pytest.approx(60_000)
    # Kayıtlar olduğu gibi kalır.
    assert [t["units"] for t in service.list_transactions(portfolio="P")] == [10, 40_000]
    # Eski tarihli ama zaten yeni birimle girilmiş kayıt ikinci kez çevrilmez.
    service.record_transaction("P", "SPL", "BUY", _day(1), 5_000, 0.0101)
    position = service.get_portfolio_summary("P", fetch_live=False)["positions"][0]
    assert position["open_units"] == pytest.approx(65_000)


def test_ratio_is_read_from_notice_wording():
    body = (
        "25.11.2022 gün sonunda ilan edilecek birim pay değerinin 10.000'e bölünmesi ve "
        "eşanlı olarak Fon'un toplam katılma payı sayısının 10.000 ile çarpılmak suretiyle"
    )
    assert price_factors(body) == {0.0001}
    # OCR tek bir yerde fazladan sıfır okuyabilir; ikisi de döner, veri seçer.
    scanned = body + " ve eşanlı olarak Fon’un birim pay değeri 100000’e bölünmek suretiyle"
    assert price_factors(scanned) == {0.0001, 0.00001}
    merge = (
        "toplam katılma payı sayısının 100'e bölünmesi ve eşanlı olarak "
        "birim pay değerinin 100 ile çarpılması"
    )
    assert price_factors(merge) == {100.0}
    assert price_factors("Portföyün en az %80'i ortaklık paylarına yatırılır.") == set()


def _fake_kap(body: str, fail: bool = False):
    class _Kap:
        def __init__(self, **_kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_args):
            return None

        def fetch_funds(self, _group, **_kwargs):
            return [SimpleNamespace(code="IKI", oid="oid-1")]

        def fetch_fund_disclosures(self, *_args, fund_oids, fund_group):
            if fail:
                raise RuntimeError("bağlantı koptu")
            assert fund_oids == ["oid-1"] and fund_group == "YF"
            return [SimpleNamespace(index=7, subject="Genel Açıklama", has_attachment=False)]

        def fetch_disclosure_detail(self, _index, **_kwargs):
            return body

    return _Kap


def test_kap_notice_confirms_a_ratio_the_data_alone_cannot(service):
    # 2'ye bölünme: fiyat verisi tek başına yetmez.
    _fill("IKI", [100.0, 50.5], [1e9, 1.01e9])
    engine = service.market_engine
    engine.kap_limiter._min_interval = 0
    assert _column("IKI") == [100.0, 50.5]

    # KAP erişilemezse sonuç kaydedilmez, aday bekler.
    assert verify_pending(engine, client_cls=_fake_kap("", fail=True)) == (0, False)
    assert [c[0] for c in _splits.pending_checks(5)] == ["IKI"]

    notice = "birim pay değerinin 2'ye bölünmesi ve toplam katılma payı sayısının 2 ile çarpılmak"
    assert verify_pending(engine, client_cls=_fake_kap(notice)) == (1, True)
    assert _column("IKI") == [50.0, 50.5]
    assert _splits.events("IKI", _day(0), verified=True)[0]["kap_url"].endswith("/7")
    assert _splits.pending_checks(5) == []
    # Tam yeniden kurulum KAP sonucunu korur.
    _splits.refresh()
    assert _column("IKI") == [50.0, 50.5]


def test_initial_download_triggers_verification(service, monkeypatch):
    seen = threading.Event()
    monkeypatch.setattr(_split_verify, "verify_pending", lambda _engine, **_kw: (seen.set(), (0, True))[1])
    sync = service.market_engine.sync
    monkeypatch.setattr(sync, "_thread", threading.current_thread())
    monkeypatch.setattr(sync, "_sync_tail", lambda _today: {"rate_limited": False})
    sync.run_once(mode="tail")
    assert seen.wait(5)


def _scanned_pdf(line: str) -> bytes:
    """Metin katmanı olmayan, yalnızca resim içeren tek sayfalık PDF."""
    with pymupdf.open() as source:
        source.new_page(width=600, height=120).insert_text((20, 60), line, fontsize=16)
        picture = source[0].get_pixmap(dpi=200).tobytes("png")
    with pymupdf.open() as scanned:
        scanned.new_page(width=600, height=120).insert_image((0, 0, 600, 120), stream=picture)
        return scanned.tobytes()


def test_scanned_notice_is_read_with_the_system_ocr():
    # İşaretsiz yazım: oran kuralı OCR'ın Türkçe harfleri düşürmesine dayanmalı.
    text, how = _ocr.pdf_text(_scanned_pdf("birim pay degerinin 10.000'e bolunmesi"))
    if how == "none":
        pytest.skip("Bu sistemde OCR motoru yok")
    assert how == "ocr"
    assert price_factors(text) == {0.0001}


def test_linux_uses_tesseract_when_installed(monkeypatch):
    calls = []

    def _run(command, **_kwargs):
        calls.append(command)
        out = b"List of available languages:\neng\ntur\n" if "--list-langs" in command else b"okunan"
        return SimpleNamespace(returncode=0, stdout=out, stderr=b"")

    monkeypatch.setattr(_ocr.sys, "platform", "linux")
    monkeypatch.setattr(_ocr.shutil, "which", lambda name: f"/usr/bin/{name}")
    monkeypatch.setattr(_ocr.subprocess, "run", _run)
    assert _ocr._ocr_images([Path("page0.png")]) == "okunan"
    assert calls[-1][-2:] == ["-l", "tur"]
    monkeypatch.setattr(_ocr.shutil, "which", lambda _name: None)
    assert _ocr._ocr_images([Path("page0.png")]) == ""


def test_macos_uses_vision_with_supported_languages(monkeypatch):
    chosen = []

    class _Request:
        @classmethod
        def alloc(cls):
            return cls()

        def init(self):
            return self

        def setRecognitionLevel_(self, _level):
            pass

        def setUsesLanguageCorrection_(self, _on):
            pass

        def supportedRecognitionLanguagesAndReturnError_(self, _error):
            return ["en-US", "fr-FR"], None

        def setRecognitionLanguages_(self, languages):
            chosen.extend(languages)

        def results(self):
            line = SimpleNamespace(string=lambda: "okunan")
            return [SimpleNamespace(topCandidates_=lambda _n: [line])]

    class _Handler(_Request):
        def initWithURL_options_(self, _url, _options):
            return self

        def performRequests_error_(self, _requests, _error):
            return True, None

    vision = SimpleNamespace(
        VNRecognizeTextRequest=_Request,
        VNImageRequestHandler=_Handler,
        VNRequestTextRecognitionLevelAccurate=0,
    )
    monkeypatch.setitem(sys.modules, "Vision", vision)
    monkeypatch.setitem(sys.modules, "Foundation", SimpleNamespace(
        NSURL=SimpleNamespace(fileURLWithPath_=lambda p: p)))
    monkeypatch.setitem(sys.modules, "objc", SimpleNamespace(autorelease_pool=nullcontext))
    monkeypatch.setattr(_ocr.sys, "platform", "darwin")
    assert _ocr._ocr_images([Path("page0.png")]) == "okunan"
    assert chosen == ["en-US"]


def test_verifier_resumes_after_kap_drops(service, monkeypatch):
    results = [(0, False), (1, True)]
    calls = []

    def _verify(_engine, **_kwargs):
        calls.append(1)
        return results.pop(0)

    monkeypatch.setattr(_split_verify, "verify_pending", _verify)
    monkeypatch.setattr(_split_verify, "_RETRY_AFTER_S", 0)
    monkeypatch.setattr(_splits, "pending_checks", lambda _limit: [])
    verifier = _split_verify.SplitVerifier(service.market_engine)
    verifier.kick()
    verifier._thread.join(5)
    assert len(calls) == 2
