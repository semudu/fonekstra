"""In-memory ring buffer for transparent background activity logs and data source metadata."""

from __future__ import annotations

import logging
import math
import threading
import time
from collections import deque
from datetime import date, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)
_MAX_LOGS = 300
_logs_lock = threading.RLock()
_logs: deque[dict[str, Any]] = deque(maxlen=_MAX_LOGS)
_installed = False

_telemetry_stats_lock = threading.RLock()
_telemetry_stats_cache: dict[str, Any] = {"key": None, "ts": 0.0, "data": None}
_TELEMETRY_STATS_TTL_S = 15.0


def _classify_source(logger_name: str, msg: str) -> str:
    low = msg.lower()
    if "_enrichment" in logger_name or "zenginleştirme" in low:
        return "Zenginleştirme"
    if "tefas.gov.tr" in low or "tefas" in low:
        return "TEFAS"
    if "kap.org.tr" in low or "kap" in low:
        return "KAP"
    if "tcmb.gov.tr" in low or "evds" in low or "tüfe" in low:
        return "TCMB"
    if "yahoo.com" in low or "benchmark" in low:
        return "Yahoo"
    if "_sync" in logger_name or "sync" in low:
        return "Sync"
    if "_hydration" in logger_name or "hidrasyon" in low:
        return "Hidrasyon"
    return "Sistem"


def _humanize_message(logger_name: str, msg: str) -> str | None:
    if logger_name == "uvicorn.access":
        return None
    if logger_name == "httpx":
        if "fonGnlBlgSiraliGetir" in msg:
            return "TEFAS toplu fiyat verisi çekildi (HTTP 200)"
        if "dagilimSiraliGetirT" in msg:
            return "TEFAS fon varlık dağılımları çekildi (HTTP 200)"
        if "fonProfilBilgiGetir" in msg or "fonBilgiGetir" in msg:
            return "TEFAS fon profil/detay bilgisi çekildi"
        if "Tuketici+Fiyatlari" in msg:
            return "TCMB resmi aylık TÜFE tablosu güncellendi"
        if "kurlar/today.xml" in msg:
            return "TCMB günlük döviz kurları (USD/EUR) güncellendi"
        if "query1.finance.yahoo.com" in msg:
            for sym, lbl in (
                ("TRY=X", "USD/TRY"),
                ("EURTRY=X", "EUR/TRY"),
                ("XU100.IS", "BIST 100"),
                ("GC=F", "Ons Altın"),
            ):
                if sym in msg:
                    return f"Yahoo Finance {lbl} serisi güncellendi"
        if "kap.org.tr" in msg:
            if "/fon-bilgileri/genel/" in msg:
                slug = msg.split("/fon-bilgileri/genel/")[-1].split('"')[0].split(" ")[0]
                return f"KAP fon genel bilgileri çekildi ({slug[:32]})"
            if "/Attachment/" in msg or "/file/download/" in msg:
                return "KAP portföy dağılım raporu PDF'i indirildi"
            if "memberDisclosureQuery" in msg or "disclosure" in msg:
                return "KAP bildirim listesi sorgulandı"
            return "KAP verisi çekildi"
    return msg


class _ActivityLogHandler(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        try:
            raw_msg = record.getMessage()
            text = _humanize_message(record.name, raw_msg)
            if not text:
                return
            entry = {
                "time": datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
                "date": datetime.fromtimestamp(record.created).strftime("%Y-%m-%d"),
                "level": record.levelname,
                "source": _classify_source(record.name, raw_msg),
                "message": text,
            }
            with _logs_lock:
                _logs.append(entry)
        except Exception:
            pass


def install_activity_handler() -> None:
    """Attach the ring-buffer log handler once to capture background work transparently."""
    global _installed
    with _logs_lock:
        if _installed:
            return
        handler = _ActivityLogHandler(level=logging.INFO)
        root = logging.getLogger()
        root.addHandler(handler)
        _installed = True


def record_activity(source: str, message: str, *, level: str = "INFO") -> None:
    now = datetime.now()
    with _logs_lock:
        _logs.append(
            {
                "time": now.strftime("%H:%M:%S"),
                "date": now.strftime("%Y-%m-%d"),
                "level": level,
                "source": source,
                "message": message,
            }
        )


def get_recent_logs(limit: int = 120) -> list[dict[str, Any]]:
    with _logs_lock:
        items = list(_logs)
    return list(reversed(items[-max(1, min(limit, _MAX_LOGS)) :]))


def _get_cached_market_stats(open_funds: list[str] | None = None) -> dict[str, Any]:
    """Return DuckDB table counts/date bounds with a 15s TTL cache so 3s UI polling is <1ms."""
    of_tuple = tuple(sorted(c.upper() for c in (open_funds or [])))
    db_sig = getattr(market_db, "_db_path", None) or "__default__"
    now_m = time.monotonic()
    with _telemetry_stats_lock:
        if (
            _telemetry_stats_cache["key"] == (db_sig, of_tuple)
            and _telemetry_stats_cache["data"] is not None
            and (now_m - float(_telemetry_stats_cache["ts"])) < _TELEMETRY_STATS_TTL_S
        ):
            return _telemetry_stats_cache["data"]

    stats: dict[str, Any] = {
        "price_rows": 0,
        "distinct_funds": 0,
        "distinct_days": 0,
        "date_min": None,
        "date_max": None,
        "catalog_funds": 0,
        "alloc_rows": 0,
        "alloc_min": None,
        "alloc_max": None,
        "profile_count": 0,
        "holdings_count": 0,
        "holdings_distinct_funds": 0,
        "open_holdings_ready": 0,
        "open_holdings_found_set": set(),
        "inst_resolved": 0,
    }
    try:
        with market_db.cursor() as con:
            pr = con.execute(
                """
                SELECT COUNT(*),
                       COUNT(DISTINCT fund_code),
                       COUNT(DISTINCT date),
                       CAST(MIN(date) AS VARCHAR),
                       CAST(MAX(date) AS VARCHAR)
                FROM price_cache
                """
            ).fetchone()
            if pr:
                stats["price_rows"] = int(pr[0] or 0)
                stats["distinct_funds"] = int(pr[1] or 0)
                stats["distinct_days"] = int(pr[2] or 0)
                stats["date_min"] = str(pr[3])[:10] if pr[3] else None
                stats["date_max"] = str(pr[4])[:10] if pr[4] else None

            stats["catalog_funds"] = int(
                con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0
            )
            ar = con.execute(
                "SELECT COUNT(*), CAST(MIN(date) AS VARCHAR), CAST(MAX(date) AS VARCHAR) FROM allocation_cache"
            ).fetchone()
            if ar:
                stats["alloc_rows"] = int(ar[0] or 0)
                stats["alloc_min"] = str(ar[1])[:10] if ar[1] else None
                stats["alloc_max"] = str(ar[2])[:10] if ar[2] else None
            stats["profile_count"] = int(
                con.execute("SELECT COUNT(*) FROM fund_metadata").fetchone()[0] or 0
            )
            hr = con.execute(
                "SELECT COUNT(*), COUNT(DISTINCT UPPER(fund_code)) FROM fund_holdings_report"
            ).fetchone()
            if hr:
                stats["holdings_count"] = int(hr[0] or 0)
                stats["holdings_distinct_funds"] = int(hr[1] or 0)

            try:
                stats["inst_resolved"] = int(
                    con.execute("SELECT COUNT(*) FROM instrument_master").fetchone()[0] or 0
                )
            except Exception:
                stats["inst_resolved"] = 0

            if of_tuple:
                ph = ",".join("?" for _ in of_tuple)
                oh_rows = con.execute(
                    f"SELECT DISTINCT UPPER(fund_code) FROM fund_holdings_report WHERE UPPER(fund_code) IN ({ph})",
                    list(of_tuple),
                ).fetchall()
                found = {str(x[0]).upper() for x in oh_rows}
                stats["open_holdings_found_set"] = found
                stats["open_holdings_ready"] = len(found)
    except Exception as exc:
        logger.debug("Cached market stats query failed: %s", exc)

    with _telemetry_stats_lock:
        _telemetry_stats_cache["key"] = (db_sig, of_tuple)
        _telemetry_stats_cache["ts"] = now_m
        _telemetry_stats_cache["data"] = stats
    return stats


def _history_progress(
    coverage: dict[str, dict[str, Any]], *, allocations: bool, tolerance_days: int
) -> dict[str, Any]:
    """Fon türlerinin geçmiş kapsamasını tek ilerleme değerinde birleştir."""
    prefix = "allocations_" if allocations else ""
    flag = "is_allocations_backfill_complete" if allocations else "is_backfill_complete"
    span = 1
    covered: dict[str, int] = {}
    for fund_type, row in coverage.items():
        first = date.fromisoformat(row["target_earliest"])
        last = date.fromisoformat(row["target_latest"])
        span = max(1, (last - first).days)
        have_first = row.get(f"{prefix}earliest_date")
        have_last = row.get(f"{prefix}latest_date")
        days = 0
        if have_first and have_last:
            days = (
                min(date.fromisoformat(have_last), last)
                - max(date.fromisoformat(have_first), first)
            ).days
        days = max(0, min(span, days))
        if row.get(flag) or (have_first and span - days <= tolerance_days):
            days = span
        covered[fund_type] = days
    total = span * max(1, len(covered))
    done = bool(covered) and all(d == span for d in covered.values())
    completed = span if done else min(span - 1, sum(covered.values()) // max(1, len(covered)))
    return {
        "done": done,
        "completed": completed,
        "target": span,
        "remaining": span - completed,
        "progress_pct": 100.0 if done else math.floor(sum(covered.values()) / total * 1000) / 10,
        "remaining_by_type": [span - d for d in covered.values()] or [span],
        "by_type": " · ".join(f"{ft} %{d * 100 // span}" for ft, d in covered.items()),
    }


def get_data_sources_summary(service: FonekstraService) -> list[dict[str, Any]]:
    """Return transparent provenance metadata for every external data source."""
    sources: list[dict[str, Any]] = []
    open_funds: list[str] = []
    if not service.security.is_locked():
        from fonekstra._hydration import compute_open_and_closed_funds

        open_funds, _closed, _earliest = compute_open_and_closed_funds(
            service.portfolio_db.list_transactions()
        )
    st = _get_cached_market_stats(open_funds)
    price_rows = st["price_rows"]
    price_min = st["date_min"]
    price_max = st["date_max"]
    catalog_rows = st["catalog_funds"]
    alloc_rows = st["alloc_rows"]
    meta_rows = st["profile_count"]
    holdings_rows = st["holdings_count"]

    sources.append(
        {
            "key": "tefas_prices",
            "name": "TEFAS Günlük Fiyatlar & Fon Kataloğu",
            "origin": "tefas.gov.tr (resmi)",
            "rows": price_rows,
            "extra": f"{catalog_rows} fon katalogda",
            "range": f"{price_min} → {price_max}" if price_min and price_max else "Henüz yok",
            "storage": "market.duckdb",
        }
    )
    sources.append(
        {
            "key": "tefas_allocations",
            "name": "TEFAS Varlık Dağılımları",
            "origin": "tefas.gov.tr (resmi)",
            "rows": alloc_rows,
            "extra": "Hisse / Altın / Repo / Tahvil",
            "range": price_max or "Henüz yok",
            "storage": "market.duckdb",
        }
    )
    sources.append(
        {
            "key": "kap_profiles",
            "name": "KAP Fon Profilleri & Portföy PDF (X-Ray)",
            "origin": "kap.org.tr (resmi)",
            "rows": meta_rows,
            "extra": f"{holdings_rows} ayrıştırılmış portföy raporu",
            "range": "Aylık / Anlık",
            "storage": "market.duckdb",
        }
    )

    for key, name, origin in (
        ("CPI_TR", "Resmi Aylık TÜFE (Enflasyon)", "tcmb.gov.tr (anahtarsız resmi tablo)"),
        ("USD_TRY", "USD / TRY Kuru", "Yahoo Finance + TCMB today.xml"),
        ("EUR_TRY", "EUR / TRY Kuru", "Yahoo Finance + TCMB today.xml"),
        ("GOLD_TRY", "Gram Altın (TL)", "Ons Altın (GC=F) × USD/TRY / 31.1035"),
        ("BIST100", "BIST 100 Endeksi", "Yahoo Finance (XU100.IS)"),
    ):
        bounds = (
            None
            if service.security.is_locked()
            else service.portfolio_db.benchmark_get_bounds(key)
        )
        latest = (
            None
            if service.security.is_locked() or bounds is None
            else service.portfolio_db.benchmark_get_latest(key)
        )
        sources.append(
            {
                "key": key.lower(),
                "name": name,
                "origin": origin,
                "rows": bounds[2] if bounds else 0,
                "extra": f"Son değer: {latest[1]:.2f}" if latest else "Bekleniyor",
                "range": f"{bounds[0]} → {bounds[1]}" if bounds else "Henüz yok",
                "storage": "portfolio.sqlite",
            }
        )

    return sources


def _file_sizes_sum(paths: list[Path]) -> int:
    total = 0
    for p in paths:
        try:
            if p.is_file():
                total += p.stat().st_size
        except OSError as exc:
            logger.debug("Stat skipped for %s: %s", p, exc)
    return total


def _dir_size(path: Path) -> tuple[int, int]:
    count = 0
    total = 0
    try:
        if path.is_dir():
            for child in path.rglob("*"):
                if child.is_file():
                    count += 1
                    try:
                        total += child.stat().st_size
                    except OSError as exc:
                        logger.debug("Stat skipped for %s: %s", child, exc)
    except OSError as exc:
        logger.debug("Dir scan skipped for %s: %s", path, exc)
    return count, total


def get_telemetry_overview(
    service: FonekstraService,
    *,
    uptime_seconds: float | None = None,
    hydration: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Return transparent DB sizes, coverage metrics, target/completed/remaining/ETA, and runtime stats."""
    hyd = (
        hydration
        if hydration is not None
        else (
            {
                "running": False,
                "stage": "locked",
                "elapsed_seconds": None,
                "readiness": {
                    "has_transactions": False,
                    "open_funds_count": 0,
                    "open_profiles_ready": 0,
                    "benchmarks_ready": 0,
                    "benchmarks_total": 5,
                },
            }
            if service.security.is_locked()
            else service.hydrator.status()
        )
    )
    r = hyd["readiness"]
    sync_st = service.market_engine.sync.status()
    cfg = service.market_engine.cfg

    market_path = Path(service.cfg.market_db).expanduser()
    pf_path = Path(service.cfg.portfolio_db).expanduser()
    att_path = Path(service.cfg.attachments_dir).expanduser()

    market_bytes = _file_sizes_sum([market_path, Path(str(market_path) + ".wal")])
    pf_bytes = _file_sizes_sum([pf_path, Path(str(pf_path) + "-wal"), Path(str(pf_path) + "-shm")])
    att_files, att_bytes = _dir_size(att_path)

    price_rows = 0
    distinct_funds = 0
    distinct_days = 0
    date_min: str | None = None
    date_max: str | None = None
    catalog_funds = 0
    alloc_rows = 0
    alloc_min: str | None = None
    alloc_max: str | None = None
    profile_count = 0
    holdings_count = 0
    holdings_distinct_funds = 0
    open_holdings_ready = 0
    open_holdings_found_set: set[str] = set()
    open_funds: list[str] = []

    open_funds = []
    if not service.security.is_locked():
        from fonekstra._hydration import compute_open_and_closed_funds

        open_funds, _closed, _earliest = compute_open_and_closed_funds(
            service.portfolio_db.list_transactions()
        )
    st = _get_cached_market_stats(open_funds)
    price_rows = st["price_rows"]
    distinct_funds = st["distinct_funds"]
    distinct_days = st["distinct_days"]
    date_min = st["date_min"]
    date_max = st["date_max"]
    catalog_funds = st["catalog_funds"]
    alloc_rows = st["alloc_rows"]
    alloc_min = st["alloc_min"]
    alloc_max = st["alloc_max"]
    profile_count = st["profile_count"]
    holdings_count = st["holdings_count"]
    holdings_distinct_funds = st["holdings_distinct_funds"]
    open_holdings_ready = st["open_holdings_ready"]
    open_holdings_found_set = set(st["open_holdings_found_set"])
    inst_resolved = st["inst_resolved"]

    tx_count = 0 if service.security.is_locked() else len(service.portfolio_db.list_transactions())
    bench_rows = 0
    if not service.security.is_locked():
        for key in ("CPI_TR", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100"):
            b = service.portfolio_db.benchmark_get_bounds(key)
            if b is not None:
                bench_rows += b[2]

    # Compute targets / completed / remaining / ETA
    chunk_days = max(1, int(cfg.sync_bulk_chunk_days))
    tefas_interval = float(cfg.tefas_min_interval_seconds)
    kap_interval = max(1.5, float(cfg.kap_min_interval_seconds))
    sync_phase = str(sync_st.get("current_phase") or "idle")
    sync_scope = str(sync_st.get("current_scope") or "")
    coverage = sync_st.get("coverage") or {}

    def _history_task(progress: dict[str, Any], dataset: str, tail_phase: str) -> tuple[str, float]:
        if progress["done"]:
            return "done", 0.0
        requests = sum(math.ceil(d / chunk_days) for d in progress["remaining_by_type"])
        active = sync_phase == tail_phase or (
            sync_phase == "backfill"
            and sync_scope.startswith((f"{dataset}:", "history_edge:"))
        )
        return ("running" if active else "pending"), round(requests * tefas_interval, 0)

    # 1. TEFAS prices (fon türü bazında; tek bir türün eksiği de görünür)
    price = _history_progress(coverage, allocations=False, tolerance_days=20)
    price_status, price_eta = _history_task(price, "prices", "tail_prices")

    # 2. TEFAS allocations
    alloc = _history_progress(coverage, allocations=True, tolerance_days=10)
    alloc_status, alloc_eta = _history_task(alloc, "allocations", "tail_allocations")

    # 3. Open portfolio profiles ready count (shown inside unified Fon Profilleri card)
    open_cnt = int(r.get("open_funds_count") or 0)
    prof_done = int(r.get("open_profiles_ready") or 0)

    # 4. KAP holdings PDFs (X-Ray) — respects user's holdings_scope ('all' vs 'portfolio')
    sched_now = service.get_schedule_config()
    h_scope = str(sched_now.get("holdings_scope") or "all").lower()
    h_months = int(sched_now.get("holdings_history_months") or 12)
    no_pdr_all = service.enricher.no_pdr_funds() | service.hydrator.no_pdr_funds()
    no_pdr_open = sorted((set(open_funds) & no_pdr_all) - open_holdings_found_set)
    hold_done_open = open_holdings_ready + len(no_pdr_open)

    # 5. Benchmarks
    b_done = int(r.get("benchmarks_ready") or 0)
    b_tot = int(r.get("benchmarks_total") or 5)
    b_rem = max(0, b_tot - b_done)
    b_pct = round(b_done / b_tot * 100.0, 1) if b_tot > 0 else 100.0
    b_status = "done" if b_rem == 0 else ("running" if hyd["stage"] == "benchmarks" else "pending")

    # 6. Unified Market Profiles & TEFAS Details (fetched together per fund)
    enricher_st = service.enricher.status()
    mkt_active = int(r.get("market_active_total") or 0)
    mkt_today = int(r.get("market_today_priced") or 0)
    mkt_today_pct = round(mkt_today / mkt_active * 100.0, 0) if mkt_active > 0 else 0.0
    open_today = int(r.get("open_today_priced") or 0)
    mkt_prof_done = int(r.get("market_profiles_ready") or profile_count)
    mkt_tefas_done = int(r.get("market_tefas_details_ready") or 0)
    mkt_done = min(mkt_prof_done, mkt_tefas_done) if (mkt_prof_done and mkt_tefas_done) else max(mkt_prof_done, mkt_tefas_done)
    mkt_rem = max(0, mkt_active - mkt_done)
    mkt_pct = round(mkt_done / mkt_active * 100.0, 1) if mkt_active > 0 else 100.0
    mkt_status = (
        "done"
        if mkt_active > 0 and mkt_rem == 0
        else (
            "running"
            if enricher_st.get("running")
            and not enricher_st.get("paused")
            and enricher_st.get("phase") in ("kap_profiles", "tefas_details", "holdings", "disclosures")
            else "pending"
        )
    )
    measured_spf = enricher_st.get("avg_sec_per_fund")
    sec_per_fund = (
        float(measured_spf)
        if measured_spf is not None and float(measured_spf) > 0
        else max(12.0, tefas_interval + kap_interval + 1.0)
    )

    if h_scope == "all" and mkt_active > 0:
        hold_target = mkt_active
        hold_done_eff = min(mkt_active, holdings_distinct_funds + len(no_pdr_all))
    else:
        hold_target = open_cnt
        hold_done_eff = hold_done_open
    hold_rem = max(0, hold_target - hold_done_eff)
    hold_pct = round(hold_done_eff / hold_target * 100.0, 1) if hold_target > 0 else 100.0
    measured_hold_spf = enricher_st.get("holdings_avg_sec_per_fund")
    hold_sec_per_fund = (
        float(measured_hold_spf)
        if measured_hold_spf is not None and float(measured_hold_spf) > 0
        else max(10.0, kap_interval * 4.0 + 6.0)
    )
    hold_status = (
        "running"
        if hyd["stage"] == "open_holdings"
        or (
            enricher_st.get("running")
            and not enricher_st.get("paused")
            and (
                enricher_st.get("holdings_running")
                or enricher_st.get("phase") == "holdings"
            )
        )
        else ("done" if hold_rem == 0 else "pending")
    )

    targets = [
        {
            "key": "tefas_prices",
            "group": "market",
            "title": "Günlük Fiyat Geçmişi",
            "source": "tefas.gov.tr",
            "target_desc": (
                "Son 5 yıl (TEFAS resmi yayın sınırı) · tüm fonlar"
                if price["target"] >= 1800
                else f"Son {price['target']} gün · tüm fonlar"
            ),
            "completed": price["completed"],
            "target": price["target"],
            "remaining": price["remaining"],
            "unit": "gün",
            "progress_pct": price["progress_pct"],
            "eta_seconds": price_eta,
            "status": price_status,
            "detail": (
                price["by_type"]
                if not price["done"]
                else f"{distinct_funds} fon · {distinct_days} işlem günü · {price_rows:,} satır".replace(
                    ",", "."
                )
            ),
        },
        {
            "key": "tefas_allocations",
            "group": "market",
            "title": "Varlık Dağılımı Geçmişi",
            "source": "tefas.gov.tr",
            "target_desc": f"Son {alloc['target']} günlük varlık dağılımı · tüm fonlar",
            "completed": alloc["completed"],
            "target": alloc["target"],
            "remaining": alloc["remaining"],
            "unit": "gün",
            "progress_pct": alloc["progress_pct"],
            "eta_seconds": alloc_eta,
            "status": alloc_status,
            "detail": (
                alloc["by_type"]
                if not alloc["done"]
                else f"{alloc_rows:,} kayıt".replace(",", ".")
                + (f" ({alloc_min} → {alloc_max})" if alloc_min and alloc_max else "")
            ),
        },
        {
            "key": "benchmarks",
            "group": "market",
            "title": "Piyasa Göstergeleri",
            "source": "TCMB + Yahoo",
            "target_desc": "TÜFE, USD, EUR, Gram Altın, BIST 100",
            "completed": b_done,
            "target": b_tot,
            "remaining": b_rem,
            "unit": "seri",
            "progress_pct": b_pct,
            "eta_seconds": round(b_rem * 1.5, 0),
            "status": b_status,
            "detail": f"{bench_rows:,} toplam veri noktası".replace(",", "."),
        },
        {
            "key": "market_profiles",
            "group": "market",
            "title": "Fon Profilleri",
            "source": "KAP + TEFAS",
            "target_desc": "Ücret, valör, risk, strateji ve yöneticiler",
            "completed": mkt_done,
            "target": mkt_active,
            "remaining": mkt_rem,
            "unit": "fon",
            "progress_pct": mkt_pct,
            "eta_seconds": round(mkt_rem * sec_per_fund, 0),
            "status": mkt_status,
            "active_fund": enricher_st.get("current_fund") if mkt_status == "running" else None,
            "detail": (
                f"Portföy {prof_done}/{open_cnt} hazır · ~{sec_per_fund:.0f} sn/fon · oturumda +{enricher_st.get('processed_session', 0)}"
                if open_cnt > 0
                else f"~{sec_per_fund:.0f} sn/fon · oturumda +{enricher_st.get('processed_session', 0)}"
            ),
        },
        {
            "key": "kap_holdings",
            "group": "market" if h_scope == "all" else "portfolio",
            "title": (
                "Portföy İçerik Raporları"
                if h_scope == "all"
                else "Portföy İçerik Raporları (Portföy)"
            ),
            "source": "kap.org.tr",
            "target_desc": (
                f"Haftalık/aylık KAP portföy dağılım tabloları (tüm fonlar · son {h_months} dönem)"
                if h_scope == "all"
                else f"{open_cnt} açık portföy fonu + takip listesi (son {h_months} dönem)"
            ),
            "completed": hold_done_eff,
            "target": hold_target,
            "remaining": hold_rem,
            "unit": "fon",
            "progress_pct": hold_pct,
            "eta_seconds": round(hold_rem * hold_sec_per_fund, 0),
            "status": hold_status,
            "active_fund": enricher_st.get("holdings_fund") if hold_status == "running" else None,
            "detail": (
                " · ".join(
                    p
                    for p in (
                        f"Portföy {hold_done_open}/{open_cnt}" if open_cnt > 0 else "",
                        f"{holdings_count} rapor"
                        + (f" ({len(no_pdr_all)} muaf)" if no_pdr_all else ""),
                        f"~{hold_sec_per_fund:.0f} sn/fon",
                    )
                    if p
                )
                if h_scope == "all"
                else (
                    f"{holdings_count} rapor · {', '.join(no_pdr_open)} muaf"
                    if no_pdr_open
                    else f"{holdings_count} rapor · ~{hold_sec_per_fund:.0f} sn/fon"
                )
            ),
        },
    ]

    storage = {
        "market_db_bytes": market_bytes,
        "market_db_mb": round(market_bytes / (1024 * 1024), 2),
        "portfolio_db_bytes": pf_bytes,
        "portfolio_db_kb": round(pf_bytes / 1024, 1),
        "attachments_files": att_files,
        "attachments_mb": round(att_bytes / (1024 * 1024), 2),
        "total_db_mb": round((market_bytes + pf_bytes + att_bytes) / (1024 * 1024), 2),
        "market_price_rows": price_rows,
        "market_distinct_funds": distinct_funds,
        "market_distinct_days": distinct_days,
        "market_date_min": date_min,
        "market_date_max": date_max,
        "market_catalog_funds": catalog_funds,
        "market_allocation_rows": alloc_rows,
        "market_profile_count": profile_count,
        "market_holdings_count": holdings_count,
        "portfolio_tx_count": tx_count,
        "portfolio_benchmark_rows": bench_rows,
    }

    runtime = {
        "uptime_seconds": round(uptime_seconds, 1) if uptime_seconds is not None else None,
        "hydration_elapsed_seconds": hyd.get("elapsed_seconds"),
        "sync_running": bool(sync_st.get("running")),
        "sync_phase": sync_phase,
        "sync_scope": sync_st.get("current_scope"),
        "cycles_completed": int(sync_st.get("cycles_completed") or 0),
        "last_cycle_started_at": sync_st.get("last_cycle_started_at"),
        "last_cycle_finished_at": sync_st.get("last_cycle_finished_at"),
        "last_error": sync_st.get("last_error"),
        "tefas_limiter": service.market_engine.tefas_limiter.status(),
        "kap_limiter": service.market_engine.kap_limiter.status(),
        "enricher": enricher_st,
    }

    freshness = {
        "expected_market_date": r.get("expected_market_date"),
        "is_awaiting_today": bool(r.get("is_awaiting_today")),
        "market_latest_date": r.get("market_latest_date"),
        "market_active_total": mkt_active,
        "market_today_priced": mkt_today,
        "market_today_pct": mkt_today_pct,
        "open_today_priced": open_today,
        "open_funds_count": open_cnt,
        "market_profiles_ready": mkt_prof_done,
    }

    # Ongoing recurring monitors (permanent post-setup live tracking schedule)
    mon_snap = service.enricher.monitor_snapshot()
    m_last = mon_snap.get("last_run") or {}
    m_det = mon_snap.get("last_detail") or {}
    sched = mon_snap.get("schedule") or service.get_schedule_config()
    exp_dt = r.get("expected_market_date")
    awaiting_today = bool(r.get("is_awaiting_today"))
    enr_phase = str(enricher_st.get("phase") or "idle")
    enr_running = bool(enricher_st.get("running") and not enricher_st.get("paused"))

    def _fmt_hours(h: int) -> str:
        if h <= 0:
            return "Kapalı"
        if h == 24:
            return "Günlük"
        if h % 24 == 0:
            return f"{h // 24} günde bir"
        return f"{h} saatte bir"

    p_mkt = int(sched.get("daily_prices_market_min") or 0)
    p_off = int(sched.get("daily_prices_offhours_min") or 0)
    p_cur = p_mkt if mon_snap.get("in_market_hours") else p_off
    p_cadence = (
        "Kapalı"
        if p_mkt <= 0 and p_off <= 0
        else (
            f"{p_mkt} dk (07-19)"
            if mon_snap.get("in_market_hours") and p_mkt > 0
            else (f"{p_off} dk (mesai dışı)" if p_off > 0 else f"Mesai dışı kapalı · 07-19: {p_mkt} dk")
        )
    )
    b_h = int(sched.get("benchmarks_hours") or 0)
    d_h = int(sched.get("kap_disclosures_hours") or 0)
    pdr_h = int(sched.get("monthly_pdr_hours") or 0)
    auto_inst = bool(sched.get("auto_resolve_instruments", True))

    monitors = [
        {
            "key": "daily_prices",
            "title": "Günlük TEFAS Fiyatları",
            "source": "tefas.gov.tr",
            "cadence": p_cadence,
            "status": (
                "paused"
                if p_cur <= 0 and p_mkt <= 0
                else (
                    "running"
                    if (enr_running and enr_phase == "daily_prices")
                    or sync_phase == "tail_prices"
                    else ("waiting" if awaiting_today else ("ok" if mkt_today_pct >= 90 else "partial"))
                )
            ),
            "last_run_at": m_last.get("daily_prices") or sync_st.get("last_cycle_finished_at"),
            "next_run_in_s": mon_snap.get("next_price_check_s"),
            "summary": (
                "Otomatik fiyat kontrolü kapalı"
                if p_mkt <= 0 and p_off <= 0
                else (
                    f"{exp_dt} fiyatları bekleniyor (son: {r.get('market_latest_date') or '—'})"
                    if awaiting_today
                    else f"{r.get('market_latest_date') or '—'}: {mkt_today:,} / {mkt_active:,} fon (%{mkt_today_pct:.0f})".replace(
                        ",", "."
                    )
                )
            ),
            "detail": m_det.get("daily_prices")
            or "İş günleri 07:00–19:00 arası kademeli yayınlanan fon fiyatları otomatik çekilir",
        },
        {
            "key": "daily_market_meta",
            "title": "Varlık Dağılımı & Piyasa Göstergeleri",
            "source": "TEFAS + TCMB + Yahoo",
            "cadence": _fmt_hours(b_h),
            "status": (
                "paused"
                if b_h <= 0
                else (
                    "running"
                    if sync_phase == "tail_allocations" or hyd["stage"] == "benchmarks"
                    else ("ok" if b_rem == 0 else "waiting")
                )
            ),
            "last_run_at": m_last.get("daily_benchmarks") or sync_st.get("last_cycle_finished_at"),
            "next_run_in_s": mon_snap.get("next_bench_check_s"),
            "summary": f"Göstergeler {b_done}/{b_tot} · Son dağılım: {alloc_max or '—'}",
            "detail": m_det.get("daily_benchmarks")
            or "TÜFE, USD/EUR, Gram Altın, BIST 100 ve günlük fon varlık dağılımları",
        },
        {
            "key": "kap_disclosures",
            "title": "KAP Bildirim & Profil Değişiklik Takibi",
            "source": "kap.org.tr",
            "cadence": _fmt_hours(d_h),
            "status": (
                "paused"
                if d_h <= 0
                else ("running" if (enr_running and enr_phase == "disclosures") else "ok")
            ),
            "last_run_at": m_last.get("kap_disclosures"),
            "next_run_in_s": None,
            "summary": (
                "KAP bildirim takibi kapalı"
                if d_h <= 0
                else f"{open_cnt} fon izleniyor · ücret/valör/yönetici bildirimi gelince profil otomatik yenilenir"
            ),
            "detail": m_det.get("kap_disclosures")
            or "İzahname, ücret, yönetici, özel durum veya yeni PDF bildirimi geldiğinde otomatik işlenir",
        },
        {
            "key": "monthly_pdr",
            "title": "Yeni Portföy Dağılım Raporları (PDR)",
            "source": "kap.org.tr",
            "cadence": _fmt_hours(pdr_h),
            "status": (
                "paused"
                if pdr_h <= 0
                else ("running" if (enr_running and enr_phase == "holdings") else "ok")
            ),
            "last_run_at": m_last.get("monthly_pdr"),
            "next_run_in_s": None,
            "summary": (
                f"{holdings_distinct_funds} fon / {holdings_count} PDF · Kapsam: "
                + ("Tüm fonlar (önce portföy)" if h_scope == "all" else "Yalnızca portföy & takip")
            ),
            "detail": m_det.get("monthly_pdr")
            or (
                "Önce portföy & takip, ardından tüm aktif fonlar için haftalık/aylık yeni PDF'ler kontrol edilir (6g+)"
                if h_scope == "all"
                else "Yalnızca açık portföy & takip fonları için haftalık/aylık en güncel PDF kontrol edilir"
            ),
        },
        {
            "key": "instrument_master",
            "title": "Enstrüman Kataloğu (ISIN & Sektör)",
            "source": "OpenFIGI + Yahoo",
            "cadence": "Yeni PDF gelince" if auto_inst else "Kapalı",
            "status": "ok" if auto_inst else "paused",
            "last_run_at": m_last.get("instrument_master"),
            "next_run_in_s": None,
            "summary": f"{inst_resolved:,} benzersiz enstrüman eşlendi".replace(",", "."),
            "detail": m_det.get("instrument_master")
            or "Hisse, ETF, Eurobond ve DİBS kodları tekilleştirilip kalıcı saklanır",
        },
    ]

    archive_done_count = sum(1 for t in targets if t["status"] == "done")
    archive_all_done = len(targets) > 0 and archive_done_count == len(targets)

    return {
        "storage": storage,
        "targets": targets,
        "monitors": monitors,
        "archive_done_count": archive_done_count,
        "archive_all_done": archive_all_done,
        "runtime": runtime,
        "freshness": freshness,
    }
