"""3-stage background portfolio hydrator with live readiness & progress tracking."""

from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from fon_mcp import _db as market_db
from fon_mcp._tefas_utils import fetch_with_fallback, to_business_day

from fonekstra._benchmarks import sync_benchmarks
from fonekstra._splits import to_current_units

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_BENCHMARK_KEYS = ("CPI_TR", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100")
_TR_TZ = ZoneInfo("Europe/Istanbul")


def expected_market_date_tr() -> str:
    """Return today's expected TEFAS business day (Mon–Fri) in Europe/Istanbul timezone."""
    now_tr = datetime.now(_TR_TZ).date()
    return to_business_day(now_tr).isoformat()


def compute_open_and_closed_funds(
    transactions: list[dict[str, Any]],
) -> tuple[list[str], list[str], str | None]:
    """Return ``(open_funds, closed_funds, earliest_tx_date)`` across transactions."""
    if not transactions:
        return [], [], None

    try:
        transactions = to_current_units(transactions)
    except Exception as exc:  # piyasa veritabanı henüz açılmamış olabilir
        logger.debug("Bölünme düzeltmesi atlandı: %s", exc)

    qty_by_pf_fund: dict[tuple[int, str], float] = {}
    all_codes: set[str] = set()
    earliest: str | None = None

    for tx in transactions:
        code = str(tx["fund_code"]).strip().upper()
        pid = int(tx["portfolio_id"])
        dt = str(tx["tx_date"])[:10]
        all_codes.add(code)
        if earliest is None or dt < earliest:
            earliest = dt
        key = (pid, code)
        sign = 1.0 if str(tx["tx_type"]).upper() == "BUY" else -1.0
        qty_by_pf_fund[key] = qty_by_pf_fund.get(key, 0.0) + sign * float(tx["units"])

    open_set: set[str] = set()
    for (_pid, code), qty in qty_by_pf_fund.items():
        if qty > 1e-6:
            open_set.add(code)

    open_funds = sorted(open_set)
    closed_funds = sorted(all_codes - open_set)
    return open_funds, closed_funds, earliest


class PortfolioHydrator:
    """Orchestrates fast open-fund valuation, 6y benchmarks, KAP profiles, and history backfill."""

    def __init__(self, service: FonekstraService) -> None:
        self._service = service
        self._lock = threading.RLock()
        self._thread: threading.Thread | None = None
        self._running = False
        self._stage = "idle"
        self._stage_label = ""
        self._current_item: str | None = None
        self._completed_steps = 0
        self._total_steps = 0
        self._started_at: str | None = None
        self._finished_at: str | None = None
        self._started_mono: float | None = None
        self._finished_mono: float | None = None
        self._last_error: str | None = None
        self._no_pdr_funds: set[str] = set()
        self._readiness_cache: tuple[float, tuple[int, int], dict[str, Any]] | None = None

    def no_pdr_funds(self) -> set[str]:
        with self._lock:
            return set(self._no_pdr_funds)

    def _update(self, **kwargs: Any) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(self, f"_{k}", v)
            self._readiness_cache = None

    def sync_open_watchlist(self, open_funds: list[str], closed_funds: list[str]) -> None:
        open_set = set(open_funds)
        for code in open_funds:
            try:
                market_db.watchlist_add(code, priority=2, notes="fonekstra portfolio")
            except Exception as exc:
                logger.debug("Watchlist add skipped for %s: %s", code, exc)
        # Keep personal SQLite watchlist synced in DuckDB as well
        user_watch_codes: set[str] = set()
        if not self._service.security.is_locked():
            try:
                for item in self._service.portfolio_db.list_watchlist():
                    wc = str(item.get("fund_code") or "").strip().upper()
                    if wc:
                        user_watch_codes.add(wc)
                        market_db.watchlist_add(wc, priority=1, notes="fonekstra watchlist")
            except Exception as exc:
                logger.debug("SQLite watchlist sync skipped: %s", exc)
        try:
            existing = market_db.watchlist_list()
            closed_set = (set(closed_funds) - open_set) - user_watch_codes
            for item in existing:
                code = str(item.get("fund_code") or "").upper()
                notes = str(item.get("notes") or "")
                if code in closed_set and notes == "fonekstra portfolio":
                    market_db.watchlist_remove(code)
        except Exception as exc:
            logger.debug("Watchlist prune skipped: %s", exc)

    def readiness(self) -> dict[str, Any]:
        """Compute lightweight readiness snapshot in <1ms on warm cache (invalidates on metadata/catalog change)."""
        with self._lock:
            running = self._running
            cached = self._readiness_cache
        sig = (0, 0)
        try:
            with market_db.cursor() as con:
                row = con.execute(
                    "SELECT (SELECT COUNT(*) FROM fund_metadata), (SELECT COUNT(*) FROM fund_catalog)"
                ).fetchone()
                if row:
                    sig = (int(row[0] or 0), int(row[1] or 0))
        except Exception:
            pass
        if (
            not running
            and cached is not None
            and cached[1] == sig
            and (time.monotonic() - cached[0]) < 10.0
        ):
            snap = dict(cached[2])
            snap["enricher"] = self._service.enricher.status()
            return snap

        txs = self._service.portfolio_db.list_transactions()
        open_funds, closed_funds, earliest_tx_date = compute_open_and_closed_funds(txs)

        # Open fund latest prices & metadata from DuckDB
        open_prices_found: set[str] = set()
        open_profiles_found: set[str] = set()
        history_earliest: str | None = None
        history_latest: str | None = None
        market_latest_date: str | None = None
        market_active_total = 0
        market_today_priced = 0
        open_today_priced = 0
        market_profiles_ready = 0
        market_tefas_details_ready = 0

        try:
            with market_db.cursor() as con:
                if open_funds:
                    ph = ",".join("?" for _ in open_funds)
                    rows = con.execute(
                        f"SELECT DISTINCT fund_code FROM price_cache WHERE fund_code IN ({ph}) AND price IS NOT NULL",
                        open_funds,
                    ).fetchall()
                    open_prices_found = {str(r[0]).upper() for r in rows}

                    m_rows = con.execute(
                        f"SELECT DISTINCT fund_code FROM fund_metadata WHERE fund_code IN ({ph})",
                        open_funds,
                    ).fetchall()
                    open_profiles_found = {str(r[0]).upper() for r in m_rows}

                # Market-wide freshness & enrichment coverage (fast path via fund_catalog ~3.5k rows)
                cat_cnt = int(con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0)
                if cat_cnt > 0:
                    fr = con.execute(
                        """
                        WITH max_d AS (SELECT MAX(latest_date) AS md FROM fund_catalog),
                        active AS (
                            SELECT c.fund_code, c.latest_date AS ldt,
                                   m.portfolio_managers_json, m.founder, m.risk_value, m.tefas_status
                            FROM fund_catalog c
                            CROSS JOIN max_d
                            LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                            WHERE max_d.md IS NOT NULL AND c.latest_date >= max_d.md - INTERVAL '10 days'
                        )
                        SELECT
                            CAST((SELECT md FROM max_d) AS VARCHAR),
                            COUNT(*),
                            SUM(CASE WHEN ldt = (SELECT md FROM max_d) THEN 1 ELSE 0 END),
                            SUM(CASE WHEN (portfolio_managers_json IS NOT NULL AND portfolio_managers_json != '' AND portfolio_managers_json != '[]')
                                       OR (founder IS NOT NULL AND founder != '') THEN 1 ELSE 0 END),
                            SUM(CASE WHEN risk_value IS NOT NULL OR (tefas_status IS NOT NULL AND tefas_status != '') THEN 1 ELSE 0 END)
                        FROM active
                        """
                    ).fetchone()
                else:
                    fr = con.execute(
                        """
                        WITH max_d AS (SELECT MAX(date) AS md FROM price_cache),
                        per_fund AS (
                            SELECT fund_code, MAX(date) AS ldt
                            FROM price_cache
                            WHERE price IS NOT NULL AND price > 0
                            GROUP BY fund_code
                        ),
                        active AS (
                            SELECT p.fund_code, p.ldt, m.portfolio_managers_json, m.founder, m.risk_value, m.tefas_status
                            FROM per_fund p
                            CROSS JOIN max_d
                            LEFT JOIN fund_metadata m ON m.fund_code = p.fund_code
                            WHERE max_d.md IS NOT NULL AND p.ldt >= max_d.md - INTERVAL '10 days'
                        )
                        SELECT
                            CAST((SELECT md FROM max_d) AS VARCHAR),
                            COUNT(*),
                            SUM(CASE WHEN ldt = (SELECT md FROM max_d) THEN 1 ELSE 0 END),
                            SUM(CASE WHEN (portfolio_managers_json IS NOT NULL AND portfolio_managers_json != '' AND portfolio_managers_json != '[]')
                                       OR (founder IS NOT NULL AND founder != '') THEN 1 ELSE 0 END),
                            SUM(CASE WHEN risk_value IS NOT NULL OR (tefas_status IS NOT NULL AND tefas_status != '') THEN 1 ELSE 0 END)
                        FROM active
                        """
                    ).fetchone()
                if fr:
                    market_latest_date = str(fr[0])[:10] if fr[0] else None
                    market_active_total = int(fr[1] or 0)
                    market_today_priced = int(fr[2] or 0)
                    market_profiles_ready = int(fr[3] or 0)
                    market_tefas_details_ready = int(fr[4] or 0)

                if open_funds and market_latest_date:
                    ph = ",".join("?" for _ in open_funds)
                    ot_row = con.execute(
                        f"""
                        SELECT COUNT(DISTINCT fund_code)
                        FROM price_cache
                        WHERE fund_code IN ({ph})
                          AND date = CAST(? AS DATE)
                          AND price IS NOT NULL AND price > 0
                        """,
                        [*open_funds, market_latest_date],
                    ).fetchone()
                    open_today_priced = int(ot_row[0] or 0) if ot_row else 0

                # Check overall YAT history span (or price_cache bounds as fallback)
                st = con.execute(
                    "SELECT CAST(earliest_date AS VARCHAR), CAST(latest_date AS VARCHAR) "
                    "FROM sync_state WHERE dataset = 'prices' AND scope = 'YAT'"
                ).fetchone()
                if st and st[0] and st[1]:
                    history_earliest, history_latest = str(st[0])[:10], str(st[1])[:10]
                else:
                    bounds = con.execute(
                        "SELECT CAST(MIN(date) AS VARCHAR), CAST(MAX(date) AS VARCHAR) FROM price_cache"
                    ).fetchone()
                    if bounds and bounds[0] and bounds[1]:
                        history_earliest, history_latest = str(bounds[0])[:10], str(bounds[1])[:10]
        except Exception as exc:
            logger.debug("Readiness DuckDB query failed: %s", exc)

        open_prices_missing = [c for c in open_funds if c not in open_prices_found]
        open_profiles_missing = [c for c in open_funds if c not in open_profiles_found]

        # Coverage % from earliest_tx_date -> today
        coverage_pct = 0.0
        is_history_complete = False
        if earliest_tx_date:
            t_start = date.fromisoformat(earliest_tx_date)
            t_end = date.today()
            total_span = max(1, (t_end - t_start).days)
            if history_earliest and history_latest:
                h_start = max(t_start, date.fromisoformat(history_earliest))
                h_end = min(t_end, date.fromisoformat(history_latest))
                covered_days = max(0, (h_end - h_start).days)
                coverage_pct = round(min(100.0, covered_days / total_span * 100.0), 1)
                is_history_complete = date.fromisoformat(history_earliest) <= (
                    t_start + timedelta(days=10)
                )

        # Benchmark readiness (checks full span from earliest_tx_date when available)
        bench_ready = 0
        bench_earliest: str | None = None
        for key in _BENCHMARK_KEYS:
            end_pt = self._service.portfolio_db.benchmark_get_latest(key)
            if end_pt is None:
                continue
            if earliest_tx_date:
                start_pt = self._service.portfolio_db.benchmark_get_on_or_before(
                    key, earliest_tx_date
                )
                if start_pt is not None:
                    bench_ready += 1
                    if bench_earliest is None or start_pt[0] > bench_earliest:
                        bench_earliest = start_pt[0]
            else:
                bench_ready += 1

        expected_dt = expected_market_date_tr()
        is_awaiting_today = bool(market_latest_date and market_latest_date < expected_dt)
        sync_st = self._service.market_engine.sync.status()
        snap = {
            "has_transactions": bool(txs),
            "earliest_tx_date": earliest_tx_date,
            "open_funds_count": len(open_funds),
            "closed_funds_count": len(closed_funds),
            "open_prices_ready": len(open_funds) - len(open_prices_missing),
            "open_prices_missing": open_prices_missing,
            "open_profiles_ready": len(open_funds) - len(open_profiles_missing),
            "open_profiles_missing": open_profiles_missing,
            "benchmarks_ready": bench_ready,
            "benchmarks_total": len(_BENCHMARK_KEYS),
            "benchmarks_earliest": bench_earliest,
            "history_earliest_date": history_earliest,
            "history_latest_date": history_latest,
            "history_coverage_pct": coverage_pct,
            "is_valuation_ready": bool(open_funds) and not open_prices_missing,
            "is_history_complete": is_history_complete,
            "sync_running": bool(sync_st.get("running")),
            "sync_phase": str(sync_st.get("current_phase") or "idle"),
            "sync_scope": sync_st.get("current_scope"),
            "expected_market_date": expected_dt,
            "is_awaiting_today": is_awaiting_today,
            "market_latest_date": market_latest_date,
            "market_active_total": market_active_total,
            "market_today_priced": market_today_priced,
            "open_today_priced": open_today_priced,
            "market_profiles_ready": market_profiles_ready,
            "market_tefas_details_ready": market_tefas_details_ready,
            "enricher": self._service.enricher.status(),
        }
        with self._lock:
            self._readiness_cache = (time.monotonic(), sig, snap)
        return snap

    def status(self) -> dict[str, Any]:
        with self._lock:
            elapsed: float | None = None
            if self._started_mono is not None:
                end_m = self._finished_mono if self._finished_mono is not None else time.monotonic()
                elapsed = round(max(0.0, end_m - self._started_mono), 1)
            state = {
                "running": self._running,
                "stage": self._stage,
                "stage_label": self._stage_label,
                "current_item": self._current_item,
                "completed_steps": self._completed_steps,
                "total_steps": self._total_steps,
                "started_at": self._started_at,
                "finished_at": self._finished_at,
                "elapsed_seconds": elapsed,
                "last_error": self._last_error,
            }
        state["readiness"] = self.readiness()
        return state

    def start(self, *, include_backfill: bool = True) -> dict[str, Any]:
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return self.status()
            self._running = True
            self._stage = "starting"
            self._stage_label = "Veri hazırlığı başlatılıyor…"
            self._current_item = None
            self._completed_steps = 0
            self._total_steps = 4 if include_backfill else 3
            self._started_at = datetime.now(timezone.utc).isoformat()
            self._finished_at = None
            self._started_mono = time.monotonic()
            self._finished_mono = None
            self._last_error = None
            t = threading.Thread(
                target=self._run,
                args=(include_backfill,),
                daemon=True,
                name="fonekstra-hydrator",
            )
            self._thread = t
            t.start()
        return self.status()

    def _run(self, include_backfill: bool) -> None:
        try:
            txs = self._service.portfolio_db.list_transactions()
            open_funds, closed_funds, earliest_tx_date = compute_open_and_closed_funds(txs)
            self.sync_open_watchlist(open_funds, closed_funds)

            # Sync YAT first, then EMK (BES) and BYF (ETFs) in deterministic priority order
            cfg = self._service.market_engine.cfg
            desired_types = ["YAT", "EMK", "BYF"]
            cfg.sync_fund_types = list(
                dict.fromkeys([t for t in desired_types] + list(cfg.sync_fund_types))
            )

            # Stage 1: Bulk TEFAS tail (all YAT latest prices in 1 call)
            self._update(
                stage="tail_prices",
                stage_label="Güncel TEFAS fiyatları toplu çekiliyor…",
                completed_steps=0,
                total_steps=max(1, len(open_funds)),
                current_item="YAT",
            )
            try:
                self._service.market_engine.sync.run_once(mode="tail")
            except Exception as exc:
                logger.warning("Hydrator tail sync error: %s", exc)
                self._update(last_error=str(exc))

            # Fallback per-fund fetch ONLY for open funds still missing (e.g. BYF/EMK)
            snap = self.readiness()
            missing_open: list[str] = snap.get("open_prices_missing", [])
            if missing_open:
                end_dt = to_business_day(date.today())
                start_dt = to_business_day(end_dt - timedelta(days=10))
                extra_types: set[str] = set()
                for i, code in enumerate(missing_open, start=1):
                    self._update(
                        stage_label=f"Eksik açık fon fiyatı çekiliyor ({i}/{len(missing_open)})…",
                        current_item=code,
                        completed_steps=i,
                        total_steps=len(missing_open),
                    )
                    try:
                        funds = fetch_with_fallback(code, start_dt, end_dt)
                        if code in funds and funds[code].history:
                            entries = [
                                {
                                    "date": h.date.isoformat(),
                                    "price": h.price,
                                    "portfolio_size": h.market_cap,
                                    "share_count": h.number_of_shares,
                                    "person_count": h.number_of_investors,
                                }
                                for h in funds[code].history
                            ]
                            ft = getattr(funds[code], "fund_type", None) or "YAT"
                            if ft in ("EMK", "BYF"):
                                extra_types.add(ft)
                            market_db.price_cache_set(
                                code,
                                entries,
                                start_date=start_dt.isoformat(),
                                end_date=end_dt.isoformat(),
                                fund_type=ft,
                            )
                    except Exception as exc:
                        logger.debug("Fallback price failed for %s: %s", code, exc)
                if extra_types:
                    cfg.sync_fund_types = list(dict.fromkeys([*cfg.sync_fund_types, *extra_types]))

            # Stage 2: Full-span 5-way benchmarks (earliest_tx_date -> today)
            self._update(
                stage="benchmarks",
                stage_label="TCMB TÜFE ve 5'li kıyas serileri güncelleniyor…",
                current_item="CPI/FX/GOLD/BIST",
                completed_steps=0,
                total_steps=1,
            )
            try:
                b_start = earliest_tx_date or (date.today() - timedelta(days=365)).isoformat()
                sync_benchmarks(
                    self._service.portfolio_db,
                    b_start,
                    date.today().isoformat(),
                    evds_api_key=self._service.cfg.evds_api_key,
                )
            except Exception as exc:
                logger.warning("Hydrator benchmark sync error: %s", exc)
                self._update(last_error=str(exc))

            # Stage 3: KAP fund profiles + official TEFAS risk/status details for open + watchlisted funds
            watch_codes: list[str] = []
            if not self._service.security.is_locked():
                try:
                    watch_codes = [
                        str(w["fund_code"]).upper()
                        for w in self._service.portfolio_db.list_watchlist()
                    ]
                except Exception as exc:
                    logger.debug("Watchlist read skipped in hydration: %s", exc)
            priority_codes = list(dict.fromkeys([*open_funds, *watch_codes]))

            snap2 = self.readiness()
            missing_profiles: list[str] = list(
                dict.fromkeys([*snap2.get("open_profiles_missing", []), *watch_codes])
            )
            if missing_profiles:
                for i, code in enumerate(missing_profiles, start=1):
                    self._update(
                        stage="open_profiles",
                        stage_label=f"Fon KAP profilleri çekiliyor ({i}/{len(missing_profiles)})…",
                        current_item=code,
                        completed_steps=i - 1,
                        total_steps=len(missing_profiles),
                    )
                    try:
                        meta = self._service.get_fund_meta(code, fetch_live=True)
                        if not meta or meta.get("risk_value") is None or not meta.get("tefas_status"):
                            self._service.enrich_tefas_details(code)
                    except Exception as exc:
                        logger.debug("Profile fetch failed for %s: %s", code, exc)
                    self._update(completed_steps=i)

            # Ensure official TEFAS risk/status details exist for all priority funds
            for code in priority_codes:
                try:
                    meta = self._service.get_fund_meta(code, fetch_live=False)
                    if not meta or meta.get("risk_value") is None or not meta.get("tefas_status"):
                        self._service.enrich_tefas_details(code)
                except Exception as exc:
                    logger.debug("TEFAS detail enrichment skipped for %s: %s", code, exc)

            # Stage 3.5: Ensure KAP holdings PDFs (X-Ray) are cached for open funds
            missing_holdings = [
                code for code in open_funds if market_db.holdings_report_latest(code) is None
            ]
            if missing_holdings:
                mt = self._service.market_tools()
                for i, code in enumerate(missing_holdings, start=1):
                    self._update(
                        stage="open_holdings",
                        stage_label=f"Açık fon X-Ray portföy raporları çekiliyor ({i}/{len(missing_holdings)})…",
                        current_item=code,
                        completed_steps=i - 1,
                        total_steps=len(missing_holdings),
                    )
                    try:
                        res = mt["get_fund_holdings"](code)
                        if isinstance(res, dict) and res.get("error"):
                            with self._lock:
                                self._no_pdr_funds.add(code)
                    except Exception as exc:
                        logger.debug("Holdings fetch failed for %s: %s", code, exc)
                    self._update(completed_steps=i)

            # Stage 4: Enable opportunistic historical backfill to earliest_tx_date
            if include_backfill and earliest_tx_date:
                needed_days = max(
                    int(self._service.cfg.sync_backfill_days),
                    (date.today() - date.fromisoformat(earliest_tx_date)).days + 15,
                )
                cfg.sync_backfill_days = needed_days
                cfg.sync_enabled = True
                self._update(
                    stage="backfill",
                    stage_label="Geçmiş TEFAS fiyatları arka planda dolduruluyor…",
                    current_item=earliest_tx_date,
                )
                started = self._service.market_engine.start_sync()
                if not started:
                    self._service.market_engine.sync.wake()

            self._update(
                stage="done",
                stage_label="Güncel veriler hazır",
                current_item=None,
                finished_at=datetime.now(timezone.utc).isoformat(),
                finished_mono=time.monotonic(),
            )
        except Exception as exc:
            logger.exception("Hydration pipeline failed")
            self._update(
                stage="error",
                stage_label="Veri hazırlığı hatası",
                last_error=str(exc),
                finished_at=datetime.now(timezone.utc).isoformat(),
                finished_mono=time.monotonic(),
            )
        finally:
            self._update(running=False)
