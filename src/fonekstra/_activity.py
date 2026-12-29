"""In-memory ring buffer for transparent background activity logs and data source metadata."""

from __future__ import annotations

import logging
import math
import threading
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


def _classify_source(logger_name: str, msg: str) -> str:
    low = msg.lower()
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


def get_data_sources_summary(service: FonekstraService) -> list[dict[str, Any]]:
    """Return transparent provenance metadata for every external data source."""
    sources: list[dict[str, Any]] = []

    price_rows = 0
    price_min = None
    price_max = None
    catalog_rows = 0
    alloc_rows = 0
    meta_rows = 0
    holdings_rows = 0

    try:
        with market_db.cursor() as con:
            r = con.execute(
                "SELECT COUNT(*), CAST(MIN(date) AS VARCHAR), CAST(MAX(date) AS VARCHAR) FROM price_cache"
            ).fetchone()
            if r:
                price_rows = int(r[0] or 0)
                price_min = str(r[1])[:10] if r[1] else None
                price_max = str(r[2])[:10] if r[2] else None
            catalog_rows = int(con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0)
            alloc_rows = int(
                con.execute("SELECT COUNT(*) FROM allocation_cache").fetchone()[0] or 0
            )
            meta_rows = int(con.execute("SELECT COUNT(*) FROM fund_metadata").fetchone()[0] or 0)
            holdings_rows = int(
                con.execute("SELECT COUNT(*) FROM fund_holdings_report").fetchone()[0] or 0
            )
    except Exception:
        pass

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
        pts = service.portfolio_db.benchmark_get_range(key, "1900-01-01", "2099-12-31")
        sources.append(
            {
                "key": key.lower(),
                "name": name,
                "origin": origin,
                "rows": len(pts),
                "extra": f"Son değer: {pts[-1][1]:.2f}" if pts else "Bekleniyor",
                "range": f"{pts[0][0]} → {pts[-1][0]}" if pts else "Henüz yok",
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
        except OSError:
            pass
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
                    except OSError:
                        pass
    except OSError:
        pass
    return count, total


def get_telemetry_overview(
    service: FonekstraService, *, uptime_seconds: float | None = None
) -> dict[str, Any]:
    """Return transparent DB sizes, coverage metrics, target/completed/remaining/ETA, and runtime stats."""
    hyd = service.hydrator.status()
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
    open_holdings_ready = 0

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
                price_rows = int(pr[0] or 0)
                distinct_funds = int(pr[1] or 0)
                distinct_days = int(pr[2] or 0)
                date_min = str(pr[3])[:10] if pr[3] else None
                date_max = str(pr[4])[:10] if pr[4] else None

            catalog_funds = int(con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0)
            ar = con.execute(
                "SELECT COUNT(*), CAST(MIN(date) AS VARCHAR), CAST(MAX(date) AS VARCHAR) FROM allocation_cache"
            ).fetchone()
            if ar:
                alloc_rows = int(ar[0] or 0)
                alloc_min = str(ar[1])[:10] if ar[1] else None
                alloc_max = str(ar[2])[:10] if ar[2] else None
            profile_count = int(
                con.execute("SELECT COUNT(*) FROM fund_metadata").fetchone()[0] or 0
            )
            holdings_count = int(
                con.execute("SELECT COUNT(*) FROM fund_holdings_report").fetchone()[0] or 0
            )

        # Open funds holdings coverage
        from fonekstra._hydration import compute_open_and_closed_funds

        open_funds, _closed, _earliest = compute_open_and_closed_funds(
            service.portfolio_db.list_transactions()
        )
        for code in open_funds:
            if market_db.holdings_report_latest(code) is not None:
                open_holdings_ready += 1
    except Exception as exc:
        logger.debug("Telemetry DuckDB query failed: %s", exc)

    tx_count = len(service.portfolio_db.list_transactions())
    bench_rows = 0
    for key in ("CPI_TR", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100"):
        bench_rows += len(service.portfolio_db.benchmark_get_range(key, "1900-01-01", "2099-12-31"))

    # Compute targets / completed / remaining / ETA
    today = date.today()
    chunk_days = max(1, int(cfg.sync_bulk_chunk_days))
    tefas_interval = float(cfg.tefas_min_interval_seconds)
    kap_interval = max(1.5, float(cfg.kap_min_interval_seconds))
    earliest_tx = r.get("earliest_tx_date")
    target_days = (
        max(1, (today - date.fromisoformat(earliest_tx)).days)
        if earliest_tx
        else max(1, int(cfg.sync_backfill_days))
    )

    # 1. TEFAS prices
    price_done_days = 0
    if r.get("history_earliest_date") and r.get("history_latest_date"):
        h_s = date.fromisoformat(r["history_earliest_date"])
        h_e = date.fromisoformat(r["history_latest_date"])
        if earliest_tx:
            h_s = max(h_s, date.fromisoformat(earliest_tx))
        price_done_days = max(0, min(target_days, (h_e - h_s).days))
    price_rem_days = max(0, target_days - price_done_days)
    price_eta = (
        round(math.ceil(price_rem_days / chunk_days) * tefas_interval, 0)
        if price_rem_days > 0
        else 0.0
    )
    price_pct = round(min(100.0, price_done_days / target_days * 100.0), 1)
    sync_phase = str(sync_st.get("current_phase") or "idle")
    price_status = (
        "done"
        if price_rem_days <= 10 or r.get("is_history_complete")
        else (
            "running"
            if sync_phase in ("tail_prices", "backfill_prices") or hyd["stage"] == "tail_prices"
            else "pending"
        )
    )

    # 2. TEFAS allocations
    alloc_target_days = max(1, int(cfg.sync_backfill_days))
    alloc_done_days = 0
    if alloc_min and alloc_max:
        a_s = date.fromisoformat(alloc_min)
        a_e = date.fromisoformat(alloc_max)
        alloc_done_days = max(0, min(alloc_target_days, (a_e - a_s).days))
    alloc_rem_days = max(0, alloc_target_days - alloc_done_days)
    alloc_eta = (
        round(math.ceil(alloc_rem_days / chunk_days) * tefas_interval, 0)
        if alloc_rem_days > 0
        else 0.0
    )
    alloc_pct = round(min(100.0, alloc_done_days / alloc_target_days * 100.0), 1)
    alloc_status = (
        "done"
        if alloc_rem_days <= 10
        else (
            "running"
            if sync_phase in ("tail_allocations", "backfill_allocations", "watchlist_allocations")
            else "pending"
        )
    )

    # 3. KAP open profiles
    open_cnt = int(r.get("open_funds_count") or 0)
    prof_done = int(r.get("open_profiles_ready") or 0)
    prof_rem = max(0, open_cnt - prof_done)
    prof_pct = round(prof_done / open_cnt * 100.0, 1) if open_cnt > 0 else 100.0
    prof_status = (
        "done" if prof_rem == 0 else ("running" if hyd["stage"] == "open_profiles" else "pending")
    )

    # 4. KAP open holdings PDFs (X-Ray)
    hold_rem = max(0, open_cnt - open_holdings_ready)
    hold_pct = round(open_holdings_ready / open_cnt * 100.0, 1) if open_cnt > 0 else 100.0
    hold_status = (
        "done" if hold_rem == 0 else ("running" if hyd["stage"] == "open_holdings" else "pending")
    )

    # 5. Benchmarks
    b_done = int(r.get("benchmarks_ready") or 0)
    b_tot = int(r.get("benchmarks_total") or 5)
    b_rem = max(0, b_tot - b_done)
    b_pct = round(b_done / b_tot * 100.0, 1) if b_tot > 0 else 100.0
    b_status = "done" if b_rem == 0 else ("running" if hyd["stage"] == "benchmarks" else "pending")

    targets = [
        {
            "key": "tefas_prices",
            "title": "TEFAS Günlük Fiyatlar",
            "source": "tefas.gov.tr",
            "target_desc": f"{earliest_tx or (today.isoformat())} → bugün (tüm YAT fonları)",
            "completed": price_done_days,
            "target": target_days,
            "remaining": price_rem_days,
            "unit": "gün",
            "progress_pct": price_pct,
            "eta_seconds": price_eta,
            "status": price_status,
            "detail": f"{distinct_funds} fon · {distinct_days} işlem günü · {price_rows:,} satır".replace(
                ",", "."
            ),
        },
        {
            "key": "tefas_allocations",
            "title": "TEFAS Varlık Dağılımları",
            "source": "tefas.gov.tr",
            "target_desc": f"Son {alloc_target_days} günlük varlık dağılımı",
            "completed": alloc_done_days,
            "target": alloc_target_days,
            "remaining": alloc_rem_days,
            "unit": "gün",
            "progress_pct": alloc_pct,
            "eta_seconds": alloc_eta,
            "status": alloc_status,
            "detail": f"{alloc_rows:,} kayıt".replace(",", ".")
            + (f" ({alloc_min} → {alloc_max})" if alloc_min and alloc_max else ""),
        },
        {
            "key": "kap_profiles",
            "title": "KAP Fon Profilleri",
            "source": "kap.org.tr",
            "target_desc": f"{open_cnt} açık portföy fonu",
            "completed": prof_done,
            "target": open_cnt,
            "remaining": prof_rem,
            "unit": "fon",
            "progress_pct": prof_pct,
            "eta_seconds": round(prof_rem * kap_interval, 0),
            "status": prof_status,
            "detail": f"Katalog toplamı: {profile_count} / {catalog_funds} fon profillendi",
        },
        {
            "key": "kap_holdings",
            "title": "KAP Portföy PDF (X-Ray)",
            "source": "kap.org.tr",
            "target_desc": f"{open_cnt} açık portföy fonu",
            "completed": open_holdings_ready,
            "target": open_cnt,
            "remaining": hold_rem,
            "unit": "fon",
            "progress_pct": hold_pct,
            "eta_seconds": round(hold_rem * 3.0, 0),
            "status": hold_status,
            "detail": f"Veritabanında toplam {holdings_count} ayrıştırılmış PDF raporu",
        },
        {
            "key": "benchmarks",
            "title": "5'li Makro & Piyasa Kıyasları",
            "source": "TCMB + Yahoo",
            "target_desc": "TÜFE, USD, EUR, Gram Altın, BIST 100",
            "completed": b_done,
            "target": b_tot,
            "remaining": b_rem,
            "unit": "seri",
            "progress_pct": b_pct,
            "eta_seconds": round(b_rem * 1.5, 0),
            "status": b_status,
            "detail": f"{bench_rows:,} toplam kıyas noktası".replace(",", "."),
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
    }

    return {"storage": storage, "targets": targets, "runtime": runtime}
