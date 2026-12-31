"""Fiyat kırılmalarını KAP duyurusuyla doğrular; yalnızca arka planda çalışır.

Her aday için fonun kırılmadan önceki bildirimleri taranır: önce bildirim metni, sonra PDF
ekleri. Oran fiyat verisiyle uyuşursa kaydedilir ve hesaplar o resmi oranı kullanır.
Acelesi yoktur: istekler ortak KAP kuyruğundan aralıklı geçer (``_kap_queue``), turlar
küçüktür, fiyat senkronu bekletilmez.
MCP ve REST çağrıları KAP'a gitmez, yalnızca kaydedilen sonucu okur.
"""

from __future__ import annotations

import logging
import math
import re
import threading
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any

from fon_mcp._rate_limit import Priority
from kap_client import Kap

from fonekstra import _splits
from fonekstra._ocr import pdf_text
from fonekstra._split_notice import price_factors

logger = logging.getLogger(__name__)

_LOOKBACK = timedelta(days=75)
_LOOKAHEAD = timedelta(days=5)
_GROUPS = ("YF", "BYF", "EYF")
_MAX_DISCLOSURES = 8
_MAX_ATTACHMENTS = 2
_MATCH_TOLERANCE = 0.25
_SKIP = re.compile(
    r"(?i)portföy dağılım|gider|komisyon|risk ölç|finansal|performans|sorumluluk|iç ?tüzü"
)
_SUBJECT_ORDER = ("Genel Açıklama", "Değişiklik", "İzahname")
_BATCH = 5
_CANDIDATE_GAP_S = 10.0
_RETRY_AFTER_S = 60.0


def _match(factors: set[float], observed: float) -> float | None:
    """Fiyat verisiyle uyuşan tek oran; hiç yoksa veya birden fazlaysa ``None``."""
    hits = [f for f in factors if abs(math.log(observed / f)) < _MATCH_TOLERANCE]
    return hits[0] if len(hits) == 1 else None


def _rank(row: Any) -> tuple[int, int]:
    order = next(
        (i for i, key in enumerate(_SUBJECT_ORDER) if key in row.subject), len(_SUBJECT_ORDER)
    )
    return order, -row.index


def find_notice(
    engine: Any,
    code: str,
    day: date,
    observed: float,
    *,
    client_cls: Any = Kap,
    read_pdf: Callable[[bytes], tuple[str, str]] = pdf_text,
) -> tuple[float, int] | None:
    """``(fiyat katsayısı, bildirim no)``; duyuru bulunamazsa ``None``. KAP hatası yükselir."""

    def kap(fn: Callable[[Any], Any]) -> Any:
        return engine.call_kap(
            fn,
            client_cls=client_cls,
            priority=Priority.LOW,
            stop_event=engine.sync._stop_event,
        )

    # Fon listesi oturumda bir kez alınır.
    lists = engine.__dict__.setdefault("_fonekstra_kap_funds", {})
    for group in _GROUPS:
        if group not in lists:
            lists[group] = kap(lambda k, g=group: k.fetch_funds(g, include_liquidated=True))
        fund = next((f for f in lists[group] if f.code.upper() == code), None)
        if fund is not None:
            break
    else:
        return None

    # KAP, fon süzgecini fon grubu olmadan kabul etmiyor (HTTP 500).
    rows = kap(
        lambda k: k.fetch_fund_disclosures(
            day - _LOOKBACK, day + _LOOKAHEAD, fund_oids=[fund.oid], fund_group=group
        )
    )
    candidates = sorted((r for r in rows if not _SKIP.search(r.subject)), key=_rank)
    for row in candidates[:_MAX_DISCLOSURES]:
        body = kap(
            lambda k, i=row.index: k.fetch_disclosure_detail(i, as_text=True, use_export=True)
        )
        factor = _match(price_factors(body), observed)
        if factor is None and row.has_attachment:
            attachments = kap(lambda k, i=row.index: k.fetch_attachments(i))
            pdfs = [a for a in attachments if a.filename.lower().endswith(".pdf")]
            for attachment in pdfs[:_MAX_ATTACHMENTS]:
                raw = kap(lambda k, a=attachment: k.download_attachment(a))
                factor = _match(price_factors(read_pdf(raw)[0]), observed)
                if factor is not None:
                    break
        if factor is not None:
            return factor, row.index
    return None


def _paused_for(engine: Any) -> float:
    """Ortak KAP kuyruğunun arka plan için kalan bekleme süresi (saniye)."""
    return float(engine.kap_limiter.status().get("background_paused_s", 0.0))


def verify_pending(
    engine: Any,
    *,
    limit: int = _BATCH,
    failed: set[tuple[str, str]] | None = None,
    **kwargs: Any,
) -> tuple[int, bool]:
    """Bekleyen adayları sırayla doğrular.

    ``(doğrulanan sayısı, KAP erişimi sorunsuz mu)`` döndürür. ``failed`` içindeki adaylar
    atlanır; takılan bir aday diğerlerini bekletmez.
    """
    failed = set() if failed is None else failed
    pending = _splits.pending_checks(1000)
    if all((code, day) in failed for code, day, _ in pending):
        failed.clear()
    confirmed = 0
    todo = [p for p in pending if (p[0], p[1]) not in failed][:limit]
    for i, (code, day, observed) in enumerate(todo):
        if engine.sync._stop_event.wait(_CANDIDATE_GAP_S if i else 0):
            break
        try:
            found = find_notice(engine, code, date.fromisoformat(day), observed, **kwargs)
        except Exception as exc:
            # Sonuç kaydedilmez; bekleme süresinden sonra yeniden denenir.
            logger.warning("KAP doğrulaması ertelendi (%s %s): %s", code, day, exc)
            # Kuyruk duraklamışsa suç adayda değildir; sırasını korur.
            if not _paused_for(engine):
                failed.add((code, day))
            return confirmed, False
        _splits.record_check(code, day, *(found or (None, None)))
        logger.info(
            "KAP doğrulaması %s %s: %s",
            code,
            day,
            f"katsayı {found[0]:g}, bildirim {found[1]}" if found else "oran içeren duyuru yok",
        )
        confirmed += found is not None
    return confirmed, True


class SplitVerifier:
    """Doğrulamayı fiyat senkronunu bekletmeyen ayrı bir iş parçacığında yürütür.

    Bekleyen aday kaldıkça yaşar: KAP kesince bekler ve kaldığı yerden sürdürür.
    """

    def __init__(self, engine: Any) -> None:
        self._engine = engine
        self._thread: threading.Thread | None = None
        self._failed: set[tuple[str, str]] = set()

    def kick(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._thread = threading.Thread(target=self._run, daemon=True, name="split-verifier")
        self._thread.start()

    def _run(self) -> None:
        stop = self._engine.sync._stop_event
        try:
            while not stop.is_set():
                _, reachable = verify_pending(self._engine, failed=self._failed)
                if reachable:
                    if not _splits.pending_checks(1):
                        return
                    wait = _CANDIDATE_GAP_S
                else:
                    wait = max(_RETRY_AFTER_S, _paused_for(self._engine))
                if stop.wait(wait):
                    return
        except Exception:
            logger.exception("Split verification failed")


def install(engine: Any) -> None:
    """Her arka plan senkron turunda doğrulayıcıyı dürt.

    İlk kurulumda geçmiş dolarken turlar art arda döner, sonrasında günlük veriyle devam eder.
    """
    sync = engine.sync
    original = sync.run_once
    verifier = SplitVerifier(engine)

    def run_once(*args: Any, **kwargs: Any) -> dict[str, Any]:
        in_loop = threading.current_thread() is sync._thread
        # Turun başında: bekleyenler izleme listesinin bitmesini beklemesin (kuyruk ortak).
        if in_loop:
            verifier.kick()
        result = original(*args, **kwargs)
        # Turun sonunda: bu turda yazılan fiyatlarda çıkan yeni adaylar.
        if in_loop and not sync._stop_event.is_set():
            verifier.kick()
        return result

    sync.run_once = run_once
