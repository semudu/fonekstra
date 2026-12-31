"""Polite, pausable, low-priority background enricher for KAP profiles, managers, and TEFAS details."""

from __future__ import annotations

import logging
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import TYPE_CHECKING, Any
from zoneinfo import ZoneInfo

from fon_mcp import _db as market_db
from fon_mcp._rate_limit import Priority
from fon_mcp._sync import _extract_price_rows
from fon_mcp._tefas_utils import to_business_day
from tefas_client import Tefas

from fonekstra._activity import record_activity
from fonekstra._hydration import compute_open_and_closed_funds
from fonekstra._screener import invalidate_screener_cache

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)
_TR_TZ = ZoneInfo("Europe/Istanbul")


class BackgroundEnricher:
    """Steadily enriches active funds in the background without preempting user requests."""

    def __init__(
        self,
        service: FonekstraService,
        *,
        idle_sleep_s: float = 120.0,
        item_delay_s: float = 2.0,
        retry_cooldown_s: float = 6 * 3600.0,
    ) -> None:
        self._service = service
        self._lock = threading.RLock()
        self._stop_event = threading.Event()
        self._pause_event = threading.Event()
        self._thread: threading.Thread | None = None
        self._holdings_thread: threading.Thread | None = None
        self._running = False
        self._phase = "idle"
        self._current_fund: str | None = None
        self._current_action: str = ""
        self._holdings_running = False
        self._holdings_fund: str | None = None
        self._holdings_action: str = ""
        self._holdings_processed_session = 0
        self._holdings_checked_session = 0
        self._holdings_work_seconds_session = 0.0
        self._holdings_cycle_tick = 0
        self._processed_session = 0
        self._errors_session = 0
        self._work_seconds_session = 0.0
        self._last_completed_fund: str | None = None
        self._last_error: str | None = None
        self._started_at: str | None = None
        self._idle_sleep_s = idle_sleep_s
        self._item_delay_s = item_delay_s
        self._retry_cooldown_s = retry_cooldown_s
        self._attempted_kap: dict[str, float] = {}
        self._attempted_tefas: dict[str, float] = {}
        self._attempted_holdings: dict[str, float] = {}
        self._attempted_disclosures: dict[str, float] = {}
        self._attempted_latest_pdr: dict[str, float] = {}
        self._processed_profile_discs: set[int] = set()
        self._processed_pdr_discs: set[int] = set()
        self._exhausted_holdings: set[str] = set()
        self._no_pdr_funds: set[str] = set()
        self._last_intraday_price_check: float = 0.0
        self._last_benchmark_refresh: float = 0.0
        self._last_user_activity: float = 0.0
        self._startup_catchup_done: bool = False
        self._monitor_last_run: dict[str, str] = {}
        self._monitor_last_detail: dict[str, str] = {}

    def notify_user_activity(self) -> None:
        """Record interactive UI activity so background workers yield briefly (~2.5s)."""
        self._last_user_activity = time.monotonic()

    def no_pdr_funds(self) -> set[str]:
        """Return confirmed PDR-exempt fund codes (in-memory + persisted DuckDB cache)."""
        self._load_persisted_no_pdr_once()
        with self._lock:
            return set(self._no_pdr_funds)

    def _ensure_holdings_skip_schema(self, con: Any) -> None:
        con.execute(
            """
            CREATE TABLE IF NOT EXISTS holdings_skip_cache (
                fund_code  VARCHAR NOT NULL PRIMARY KEY,
                reason     VARCHAR NOT NULL DEFAULT 'no_pdr',
                checked_at TIMESTAMPTZ NOT NULL
            )
            """
        )

    def _load_persisted_no_pdr_once(self) -> None:
        """Hydrate ``_no_pdr_funds`` from DuckDB once per DB file (30-day TTL for exempt funds)."""
        db_sig = getattr(market_db, "_db_path", None) or "__default__"
        with self._lock:
            if getattr(self, "_no_pdr_loaded_db", None) == db_sig:
                return
        try:
            with market_db.cursor() as con:
                self._ensure_holdings_skip_schema(con)
                rows = con.execute(
                    """
                    SELECT UPPER(fund_code)
                    FROM holdings_skip_cache
                    WHERE checked_at >= CURRENT_TIMESTAMP - INTERVAL '30 days'
                    """
                ).fetchall()
            codes = {str(r[0]).upper() for r in rows if r and r[0]}
            with self._lock:
                self._no_pdr_funds.update(codes)
                self._no_pdr_loaded_db = db_sig
        except Exception as exc:
            logger.debug("Persisted no-PDR load skipped: %s", exc)

    def _persist_no_pdr(self, code: str, reason: str = "no_pdr") -> None:
        c = code.strip().upper()
        with self._lock:
            self._no_pdr_funds.add(c)
        try:
            with market_db.cursor() as con:
                self._ensure_holdings_skip_schema(con)
                con.execute(
                    """
                    INSERT INTO holdings_skip_cache (fund_code, reason, checked_at)
                    VALUES (?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT (fund_code) DO UPDATE SET
                        reason = excluded.reason,
                        checked_at = excluded.checked_at
                    """,
                    [c, reason],
                )
        except Exception as exc:
            logger.debug("Persist no-PDR skipped for %s: %s", c, exc)

    def _set_state(self, **kwargs: Any) -> None:
        with self._lock:
            for k, v in kwargs.items():
                setattr(self, f"_{k}", v)

    def _in_cooldown(self, tracker: dict[str, float], code: str) -> bool:
        ts = tracker.get(code)
        if ts is None:
            return False
        return (time.monotonic() - ts) < self._retry_cooldown_s

    def start(self) -> dict[str, Any]:
        with self._lock:
            self._stop_event.clear()
            self._running = True
            self._phase = "paused" if self._pause_event.is_set() else "starting"
            if not self._started_at:
                self._started_at = datetime.now(timezone.utc).isoformat()
            if self._thread is None or not self._thread.is_alive():
                t = threading.Thread(
                    target=self._run,
                    daemon=True,
                    name="fonekstra-enricher",
                )
                self._thread = t
                t.start()
            if self._holdings_thread is None or not self._holdings_thread.is_alive():
                ht = threading.Thread(
                    target=self._run_holdings_worker,
                    daemon=True,
                    name="fonekstra-holdings-worker",
                )
                self._holdings_thread = ht
                ht.start()
        return self.status()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        with self._lock:
            t = self._thread
            ht = self._holdings_thread
        if t is not None and t.is_alive():
            t.join(timeout=timeout)
        if ht is not None and ht.is_alive():
            ht.join(timeout=timeout)
        self._set_state(
            running=False,
            phase="stopped",
            current_fund=None,
            current_action="",
            holdings_running=False,
            holdings_fund=None,
            holdings_action="",
        )

    def pause(self) -> dict[str, Any]:
        self._pause_event.set()
        self._set_state(phase="paused", current_fund=None, current_action="Duraklatıldı")
        record_activity(
            "Zenginleştirme", "Arka plan zenginleştirme kullanıcı tarafından duraklatıldı"
        )
        return self.status()

    def resume(self) -> dict[str, Any]:
        self._pause_event.clear()
        record_activity("Zenginleştirme", "Arka plan zenginleştirme devam ediyor")
        with self._lock:
            alive = self._thread is not None and self._thread.is_alive()
        if not alive:
            return self.start()
        self._set_state(phase="running", current_action="Sıra hazırlanıyor…")
        return self.status()

    def _mark_monitor_run(self, key: str, detail: str = "") -> None:
        now_iso = datetime.now(timezone.utc).isoformat()
        with self._lock:
            self._monitor_last_run[key] = now_iso
            if detail:
                self._monitor_last_detail[key] = detail

    def _schedule(self) -> dict[str, Any]:
        return self._service.get_schedule_config()

    def monitor_snapshot(self) -> dict[str, Any]:
        """Return timestamps, active schedule config, & countdowns for recurring ongoing monitors."""
        sched = self._schedule()
        now_tr = datetime.now(_TR_TZ)
        in_mkt = now_tr.weekday() < 5 and 7 <= now_tr.hour <= 19
        price_min = int(
            sched["daily_prices_market_min"] if in_mkt else sched["daily_prices_offhours_min"]
        )
        bench_h = int(sched["benchmarks_hours"])
        now_m = time.monotonic()
        with self._lock:
            next_price_s = (
                max(0.0, price_min * 60.0 - (now_m - self._last_intraday_price_check))
                if price_min > 0 and self._last_intraday_price_check > 0
                else (0.0 if price_min > 0 else None)
            )
            next_bench_s = (
                max(0.0, bench_h * 3600.0 - (now_m - self._last_benchmark_refresh))
                if bench_h > 0 and self._last_benchmark_refresh > 0
                else (0.0 if bench_h > 0 else None)
            )
            return {
                "last_run": dict(self._monitor_last_run),
                "last_detail": dict(self._monitor_last_detail),
                "next_price_check_s": round(next_price_s, 0) if next_price_s is not None else None,
                "next_bench_check_s": round(next_bench_s, 0) if next_bench_s is not None else None,
                "in_market_hours": in_mkt,
                "schedule": sched,
            }

    def status(self) -> dict[str, Any]:
        with self._lock:
            avg_spf = (
                round(self._work_seconds_session / self._processed_session, 1)
                if self._processed_session >= 2 and self._work_seconds_session > 0
                else None
            )
            hold_avg_spf = (
                round(self._holdings_work_seconds_session / self._holdings_checked_session, 1)
                if self._holdings_checked_session >= 2 and self._holdings_work_seconds_session > 0
                else None
            )
            return {
                "running": self._running,
                "paused": self._pause_event.is_set(),
                "phase": self._phase,
                "current_fund": self._current_fund,
                "current_action": self._current_action,
                "holdings_running": self._holdings_running,
                "holdings_fund": self._holdings_fund,
                "holdings_action": self._holdings_action,
                "holdings_processed_session": self._holdings_processed_session,
                "holdings_checked_session": self._holdings_checked_session,
                "holdings_avg_sec_per_fund": hold_avg_spf,
                "processed_session": self._processed_session,
                "errors_session": self._errors_session,
                "avg_sec_per_fund": avg_spf,
                "last_completed_fund": self._last_completed_fund,
                "last_error": self._last_error,
                "started_at": self._started_at,
            }

    def _should_yield(self) -> bool:
        if (time.monotonic() - self._last_user_activity) < 2.5:
            return True
        try:
            tefas_st = self._service.market_engine.tefas_limiter.status()
            kap_st = self._service.market_engine.kap_limiter.status()
            return int(tefas_st.get("waiting_high") or 0) > 0 or int(
                kap_st.get("waiting_high") or 0
            ) > 0
        except Exception:
            return False

    def _wait_if_paused_or_yielding(self) -> bool:
        """Return False if stop was requested while waiting."""
        while not self._stop_event.is_set():
            if self._pause_event.is_set():
                self._set_state(phase="paused", current_fund=None, current_action="Duraklatıldı")
                self._stop_event.wait(1.0)
                continue
            if self._should_yield():
                self._set_state(
                    phase="yielding",
                    current_action="Kullanıcı isteğine öncelik veriliyor…",
                )
                self._stop_event.wait(1.0)
                continue
            return True
        return False

    def _priority_funds(self) -> tuple[list[str], list[str]]:
        if self._service.security.is_locked():
            return [], []
        try:
            txs = self._service.portfolio_db.list_transactions()
            open_funds, _closed, _ = compute_open_and_closed_funds(txs)
            watch_funds = [
                str(w["fund_code"]).upper() for w in self._service.portfolio_db.list_watchlist()
            ]
            combined = list(dict.fromkeys([*open_funds, *watch_funds]))
            return open_funds, combined
        except Exception as exc:
            logger.debug("Enricher priority scan skipped: %s", exc)
            return [], []

    def _query_missing_kap(
        self, codes: list[str] | None = None, *, limit: int = 30
    ) -> list[str]:
        """Return active fund codes missing KAP profile (``founder`` empty), excluding cooldown."""
        # Never cap SQL at a small number (e.g. 50) before Python cooldown filtering,
        # otherwise 50+ failing/cooldown funds would starve all remaining funds.
        fetch_lim = max(int(limit) * 3, 5000)
        try:
            with market_db.cursor() as con:
                if codes is not None:
                    if not codes:
                        return []
                    ph = ",".join("?" for _ in codes)
                    rows = con.execute(
                        f"""
                        SELECT c.fund_code
                        FROM (SELECT DISTINCT fund_code FROM price_cache WHERE fund_code IN ({ph})) c
                        LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                        WHERE (m.fund_code IS NULL OR m.founder IS NULL OR m.founder = '')
                        LIMIT ?
                        """,
                        [*codes, fetch_lim],
                    ).fetchall()
                else:
                    cat_cnt = int(con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0)
                    if cat_cnt > 0:
                        rows = con.execute(
                            """
                            WITH max_d AS (SELECT MAX(latest_date) AS md FROM fund_catalog)
                            SELECT c.fund_code
                            FROM fund_catalog c, max_d
                            LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                            WHERE max_d.md IS NOT NULL
                              AND c.latest_date >= max_d.md - INTERVAL '10 days'
                              AND (m.fund_code IS NULL OR m.founder IS NULL OR m.founder = '')
                            ORDER BY COALESCE(c.portfolio_size, 0) DESC
                            LIMIT ?
                            """,
                            [fetch_lim],
                        ).fetchall()
                    else:
                        rows = con.execute(
                            """
                            WITH max_d AS (SELECT MAX(date) AS md FROM price_cache),
                            active AS (
                                SELECT fund_code, ARG_MAX(portfolio_size, date) AS aum
                                FROM price_cache, max_d
                                WHERE price IS NOT NULL AND price > 0
                                GROUP BY fund_code, max_d.md
                                HAVING MAX(date) >= max_d.md - INTERVAL '10 days'
                            )
                            SELECT a.fund_code
                            FROM active a
                            LEFT JOIN fund_metadata m ON m.fund_code = a.fund_code
                            WHERE (m.fund_code IS NULL OR m.founder IS NULL OR m.founder = '')
                            ORDER BY COALESCE(a.aum, 0) DESC
                            LIMIT ?
                            """,
                            [fetch_lim],
                        ).fetchall()
        except Exception as exc:
            logger.debug("Enricher KAP candidate query failed: %s", exc)
            return []

        out: list[str] = []
        for (raw_code,) in rows:
            code = str(raw_code).upper()
            if self._in_cooldown(self._attempted_kap, code):
                continue
            out.append(code)
            if len(out) >= int(limit):
                break
        return out

    def _query_missing_tefas(
        self, codes: list[str] | None = None, *, limit: int = 15
    ) -> list[str]:
        """Return active fund codes missing TEFAS official details (both ``risk_value`` & ``tefas_status`` empty)."""
        fetch_lim = max(int(limit) * 3, 5000)
        try:
            with market_db.cursor() as con:
                if codes is not None:
                    if not codes:
                        return []
                    ph = ",".join("?" for _ in codes)
                    rows = con.execute(
                        f"""
                        SELECT c.fund_code
                        FROM (SELECT DISTINCT fund_code FROM price_cache WHERE fund_code IN ({ph})) c
                        LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                        WHERE (m.fund_code IS NULL
                               OR (m.risk_value IS NULL AND (m.tefas_status IS NULL OR m.tefas_status = ''))
                               OR (LOWER(COALESCE(m.tefas_status, '')) LIKE '%görüyor%'
                                   AND LOWER(COALESCE(m.tefas_status, '')) NOT LIKE '%görmüyor%'
                                   AND COALESCE(m.raw_json, '') NOT LIKE '%tefas_details_enriched%'))
                        LIMIT ?
                        """,
                        [*codes, fetch_lim],
                    ).fetchall()
                else:
                    cat_cnt = int(con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0)
                    if cat_cnt > 0:
                        rows = con.execute(
                            """
                            WITH max_d AS (SELECT MAX(latest_date) AS md FROM fund_catalog)
                            SELECT c.fund_code
                            FROM fund_catalog c, max_d
                            LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                            WHERE max_d.md IS NOT NULL
                              AND c.latest_date >= max_d.md - INTERVAL '10 days'
                              AND (m.fund_code IS NULL
                                   OR (m.risk_value IS NULL AND (m.tefas_status IS NULL OR m.tefas_status = '')))
                            ORDER BY COALESCE(c.portfolio_size, 0) DESC
                            LIMIT ?
                            """,
                            [fetch_lim],
                        ).fetchall()
                    else:
                        rows = con.execute(
                            """
                            WITH max_d AS (SELECT MAX(date) AS md FROM price_cache),
                            active AS (
                                SELECT fund_code, ARG_MAX(portfolio_size, date) AS aum
                                FROM price_cache, max_d
                                WHERE price IS NOT NULL AND price > 0
                                GROUP BY fund_code, max_d.md
                                HAVING MAX(date) >= max_d.md - INTERVAL '10 days'
                            )
                            SELECT a.fund_code
                            FROM active a
                            LEFT JOIN fund_metadata m ON m.fund_code = a.fund_code
                            WHERE (m.fund_code IS NULL
                                   OR (m.risk_value IS NULL AND (m.tefas_status IS NULL OR m.tefas_status = '')))
                            ORDER BY COALESCE(a.aum, 0) DESC
                            LIMIT ?
                            """,
                            [fetch_lim],
                        ).fetchall()
        except Exception as exc:
            logger.debug("Enricher TEFAS candidate query failed: %s", exc)
            return []

        out: list[str] = []
        for (raw_code,) in rows:
            code = str(raw_code).upper()
            if self._in_cooldown(self._attempted_tefas, code):
                continue
            out.append(code)
            if len(out) >= int(limit):
                break
        return out

    def _query_market_holdings_candidates(
        self,
        *,
        target_months: int = 12,
        exclude: set[str] | None = None,
        limit: int = 20,
    ) -> list[tuple[str, int]]:
        """Return active market funds needing KAP PDFs, prioritizing 0-report funds first (largest AUM first)."""
        self._load_persisted_no_pdr_once()
        excl = exclude or set()
        # Scan across all active funds (typically ~2.5k rows, <2ms in DuckDB) so 60+ PDR-exempt
        # Serbest/BES funds at the top of the AUM ranking never starve remaining funds.
        fetch_lim = max(int(limit) * 3, 5000)
        try:
            with market_db.cursor() as con:
                cat_cnt = int(con.execute("SELECT COUNT(*) FROM fund_catalog").fetchone()[0] or 0)
                if cat_cnt > 0:
                    rows = con.execute(
                        """
                        WITH max_d AS (SELECT MAX(latest_date) AS md FROM fund_catalog),
                        h_cnt AS (
                            SELECT UPPER(fund_code) AS fc,
                                   COUNT(DISTINCT COALESCE(report_date, report_id)) AS cnt
                            FROM fund_holdings_report
                            GROUP BY 1
                        )
                        SELECT c.fund_code, COALESCE(h.cnt, 0) AS cnt
                        FROM fund_catalog c, max_d
                        LEFT JOIN h_cnt h ON h.fc = UPPER(c.fund_code)
                        WHERE max_d.md IS NOT NULL
                          AND c.latest_date >= max_d.md - INTERVAL '10 days'
                          AND COALESCE(h.cnt, 0) < ?
                        ORDER BY CASE WHEN COALESCE(h.cnt, 0) = 0 THEN 0 ELSE 1 END,
                                 COALESCE(c.portfolio_size, 0) DESC
                        LIMIT ?
                        """,
                        [int(target_months), fetch_lim],
                    ).fetchall()
                else:
                    rows = []
        except Exception as exc:
            logger.debug("Market holdings candidate scan failed: %s", exc)
            return []

        out: list[tuple[str, int]] = []
        for raw_code, cnt in rows:
            code = str(raw_code).upper()
            if (
                code in excl
                or code in self._no_pdr_funds
                or code in self._exhausted_holdings
                or self._in_cooldown(self._attempted_holdings, code)
            ):
                continue
            out.append((code, int(cnt or 0)))
            if len(out) >= int(limit):
                break
        return out

    def _cleanup_temp_pdfs(self) -> None:
        """Delete binary PDF files from attachments_dir after extraction (parsed text lives compressed in DuckDB)."""
        try:
            att_dir = Path(self._service.cfg.attachments_dir).expanduser()
            if not att_dir.is_dir():
                return
            for f in att_dir.glob("*.pdf"):
                try:
                    f.unlink()
                except OSError:
                    pass
        except Exception:
            pass

    def _enrich_one_holdings_step(
        self, priority_codes: list[str], *, target_months: int | None = None
    ) -> bool:
        """Gently fetch 1 KAP holdings PDF using breadth-first priority:

        1. Priority funds (portfolio + watchlist) that have 0 PDFs yet.
        2. When ``holdings_scope == 'all'``: interleave 3 unseen market funds (largest AUM, latest PDF)
           for every 1 historical-depth PDF (#2..#12) of priority funds so market X-Ray coverage grows steadily.
        3. Once all market funds have their latest PDF, deepen historical months across market funds too.
        """
        sched = self._schedule()
        months_goal = (
            int(target_months)
            if target_months is not None
            else max(1, min(int(sched.get("holdings_history_months") or 12), 12))
        )
        scope = str(sched.get("holdings_scope") or "all").lower()

        priority_zero: list[tuple[str, int, str]] = []
        priority_deepen: list[tuple[str, int, str]] = []
        if priority_codes:
            try:
                with market_db.cursor() as con:
                    ph = ",".join("?" for _ in priority_codes)
                    rows = con.execute(
                        f"""
                        SELECT fund_code, COUNT(DISTINCT COALESCE(report_date, report_id)) AS cnt
                        FROM fund_holdings_report
                        WHERE fund_code IN ({ph})
                        GROUP BY fund_code
                        """,
                        priority_codes,
                    ).fetchall()
                counts = {str(r[0]).upper(): int(r[1] or 0) for r in rows}
            except Exception as exc:
                logger.debug("Enricher priority holdings count scan failed: %s", exc)
                counts = {}

            for code in priority_codes:
                if code in self._exhausted_holdings or code in self._no_pdr_funds:
                    continue
                if self._in_cooldown(self._attempted_holdings, code):
                    continue
                cnt = counts.get(code, 0)
                if cnt == 0:
                    priority_zero.append((code, 0, "portföy"))
                elif cnt < months_goal:
                    priority_deepen.append((code, cnt, "portföy"))

        ordered_candidates: list[tuple[str, int, str]] = list(priority_zero)
        if not ordered_candidates:
            if scope == "all":
                market_cands = [
                    (c, cnt, "piyasa")
                    for c, cnt in self._query_market_holdings_candidates(
                        target_months=months_goal,
                        exclude=set(priority_codes),
                        limit=15,
                    )
                ]
                market_zero = [x for x in market_cands if x[1] == 0]
                market_deepen = [x for x in market_cands if x[1] > 0]
                with self._lock:
                    tick = self._holdings_cycle_tick
                    self._holdings_cycle_tick += 1
                # Interleave 3 unseen market funds per 1 portfolio history-deepening step
                if market_zero and (tick % 4 != 3 or not priority_deepen):
                    ordered_candidates.extend(market_zero)
                    ordered_candidates.extend(priority_deepen)
                else:
                    ordered_candidates.extend(priority_deepen)
                    ordered_candidates.extend(market_zero)
                ordered_candidates.extend(market_deepen)
            else:
                ordered_candidates.extend(priority_deepen)

        for code, cnt, tier in ordered_candidates:
            if not self._wait_if_paused_or_yielding():
                return False
            next_idx = min(cnt, months_goal - 1)
            t0 = time.monotonic()
            self._attempted_holdings[code] = t0
            self._set_state(
                holdings_running=True,
                holdings_fund=code,
                holdings_action=f"Portföy Dağılım PDF ({tier} · #{next_idx + 1}/{months_goal})",
            )
            try:
                res = self._service.market_tools()["get_fund_holdings"](
                    code, report_index=next_idx
                )
                elapsed = max(0.0, time.monotonic() - t0) + max(1.5, float(self._item_delay_s))
                if isinstance(res, dict) and res.get("holdings"):
                    self._cleanup_temp_pdfs()
                    record_activity(
                        "Zenginleştirme",
                        f"{code} portföy dağılım raporu indirildi ({res.get('report_date') or f'#{next_idx + 1}'})",
                    )
                    self._attempted_holdings.pop(code, None)
                    with self._lock:
                        self._holdings_processed_session += 1
                        self._holdings_checked_session += 1
                        self._holdings_work_seconds_session += elapsed
                    self._set_state(last_completed_fund=code)
                    return True
                err_msg = str(res.get("error") or "") if isinstance(res, dict) else ""
                with self._lock:
                    self._holdings_checked_session += 1
                    self._holdings_work_seconds_session += elapsed
                    if cnt > 0:
                        self._exhausted_holdings.add(code)
                if cnt == 0:
                    # Only mark permanently PDR-exempt on genuine "no PDR" responses, not transient network errors
                    low_err = err_msg.lower()
                    is_transient = any(
                        tok in low_err
                        for tok in ("timeout", "timed out", "disconnected", "502", "503", "504", "429", "connection")
                    )
                    if not is_transient:
                        self._persist_no_pdr(code, reason="no_pdr")
                if cnt == 0 and tier == "portföy" and err_msg:
                    record_activity(
                        "Zenginleştirme",
                        f"{code} için KAP'ta Portföy Dağılım Raporu bulunmuyor (muaf serbest fon olabilir)",
                    )
                return False
            except Exception as exc:
                elapsed = max(0.0, time.monotonic() - t0) + max(1.5, float(self._item_delay_s))
                self._set_state(last_error=f"{code}: {exc}")
                with self._lock:
                    self._errors_session += 1
                    self._holdings_checked_session += 1
                    self._holdings_work_seconds_session += elapsed
                return False
        self._set_state(holdings_running=False, holdings_fund=None, holdings_action="")
        return False

    def _sync_one_disclosure_step(self, priority_codes: list[str], *, days_back: int = 90) -> bool:
        """Gently sync recent KAP disclosures for 1 portfolio/watchlist fund per cycle."""
        if not priority_codes:
            return False
        disc_h = int(self._schedule()["kap_disclosures_hours"])
        if disc_h <= 0:
            return False
        cooldown_s = disc_h * 3600.0
        end_dt = date.today()
        start_dt = end_dt - timedelta(days=days_back)
        now_m = time.monotonic()
        for code in priority_codes:
            last_t = self._attempted_disclosures.get(code)
            if last_t is not None and (now_m - last_t) < cooldown_s:
                continue
            if not self._wait_if_paused_or_yielding():
                return False
            self._attempted_disclosures[code] = time.monotonic()
            self._set_state(
                phase="disclosures",
                current_fund=code,
                current_action="Son KAP bildirimleri kontrol ediliyor",
            )
            try:
                res = self._service.market_tools()["get_fund_disclosures"](
                    code,
                    start_dt.isoformat(),
                    end_dt.isoformat(),
                    important_only=False,
                )
                cnt = int(res.get("count") or 0) if isinstance(res, dict) else 0
                if cnt > 0 and res.get("source") == "api":
                    record_activity(
                        "KAP",
                        f"{code} için son {days_back} günde {cnt} KAP bildirimi güncellendi",
                    )
                self._react_to_new_disclosures(code)
                self._mark_monitor_run("kap_disclosures", f"Son kontrol: {code} ({cnt} bildirim)")
                self._set_state(last_completed_fund=code)
                return True
            except Exception as exc:
                logger.debug("Disclosure sync skipped for %s: %s", code, exc)
                return False
        return False

    def _react_to_new_disclosures(self, code: str) -> None:
        """Event-driven reaction: refresh profile/fees/managers or PDR PDF when matching KAP disclosures arrive."""
        from fonekstra._disclosures import classify_disclosure

        needs_profile_disc: tuple[int, str] | None = None
        needs_pdr_disc: tuple[int, str] | None = None
        try:
            with market_db.cursor() as con:
                m_row = con.execute(
                    "SELECT CAST(cached_at AS DATE) FROM fund_metadata WHERE fund_code = ?",
                    [code],
                ).fetchone()
                meta_dt = str(m_row[0])[:10] if m_row and m_row[0] else "2000-01-01"

                h_row = con.execute(
                    "SELECT CAST(MAX(parsed_at) AS DATE) FROM fund_holdings_report WHERE UPPER(fund_code) = ?",
                    [code],
                ).fetchone()
                hold_dt = str(h_row[0])[:10] if h_row and h_row[0] else "2000-01-01"

                rows = con.execute(
                    """
                    SELECT disclosure_index, subject, summary, CAST(publish_date AS VARCHAR)
                    FROM disclosure_fts
                    WHERE UPPER(fund_code) = ?
                      AND publish_date >= CAST(? AS DATE)
                    ORDER BY publish_date DESC, disclosure_index DESC
                    LIMIT 25
                    """,
                    [code, min(meta_dt, hold_dt)],
                ).fetchall()

            for idx_raw, subj, summ, pub_s in rows:
                d_idx = int(idx_raw)
                pub_dt = str(pub_s or "")[:10]
                cls = classify_disclosure(subj, summ)
                cat = cls["category"]
                if (
                    needs_profile_disc is None
                    and cat in ("prospectus_fee", "special_event")
                    and pub_dt >= meta_dt
                    and d_idx not in self._processed_profile_discs
                ):
                    needs_profile_disc = (d_idx, str(subj or ""))
                if (
                    needs_pdr_disc is None
                    and cat == "pdr"
                    and pub_dt > hold_dt
                    and d_idx not in self._processed_pdr_discs
                ):
                    needs_pdr_disc = (d_idx, str(subj or ""))
        except Exception as exc:
            logger.debug("Disclosure event scan skipped for %s: %s", code, exc)
            return

        if needs_profile_disc is not None:
            d_idx, subj = needs_profile_disc
            self._processed_profile_discs.add(d_idx)
            try:
                self._set_state(
                    phase="kap_profiles",
                    current_fund=code,
                    current_action=f"Bildirim algılandı ({subj[:28]}) — profil yenileniyor",
                )
                prof = self._service.market_tools()["get_fund_profile"](code, refresh=True)
                if isinstance(prof, dict) and "error" not in prof:
                    t_low = str(prof.get("tefas_status") or "").lower()
                    if "görüyor" in t_low and "görmüyor" not in t_low:
                        self._service.enrich_tefas_details(code, priority=Priority.LOW)
                    record_activity(
                        "KAP",
                        f"{code} için '{subj}' bildirimi algılandı — ücret, valör ve yönetici profili otomatik güncellendi",
                    )
            except Exception as exc:
                logger.debug("Event-driven profile refresh skipped for %s: %s", code, exc)

        if needs_pdr_disc is not None:
            d_idx, subj = needs_pdr_disc
            self._processed_pdr_discs.add(d_idx)
            try:
                res = self._service.market_tools()["get_fund_holdings"](code, report_index=0)
                if isinstance(res, dict) and res.get("holdings"):
                    self._cleanup_temp_pdfs()
                    self._mark_monitor_run(
                        "monthly_pdr",
                        f"{code} yeni PDF indirildi ({res.get('report_date') or ''})",
                    )
                    record_activity(
                        "KAP",
                        f"{code} için yeni '{subj}' bildirimi algılandı — PDF otomatik indirildi",
                    )
            except Exception as exc:
                logger.debug("Event-driven PDR refresh skipped for %s: %s", code, exc)

    def _refresh_today_prices_step(self, open_funds: list[str]) -> bool:
        """Periodically pull today's TEFAS prices across staggered publication waves (08:00–19:00 TRT).

        Covers both initial arrival (when today's prices first publish around 08:30–10:30 TRT)
        and subsequent waves after ``SyncEngine`` marks ``sync_state.latest_date = today`` on the
        first partial batch.
        """
        sched = self._schedule()
        now_tr = datetime.now(_TR_TZ)
        target_dt = to_business_day(now_tr.date())
        target_str = target_dt.isoformat()
        in_market_hours = now_tr.weekday() < 5 and 7 <= now_tr.hour <= 19
        check_min = int(
            sched["daily_prices_market_min"]
            if in_market_hours
            else sched["daily_prices_offhours_min"]
        )
        if check_min <= 0:
            return False
        check_interval_s = check_min * 60.0
        now_m = time.monotonic()
        if (now_m - self._last_intraday_price_check) < check_interval_s:
            return False

        # Check current coverage for target_dt in DuckDB (fast catalog query)
        try:
            with market_db.cursor() as con:
                row = con.execute(
                    """
                    WITH max_d AS (SELECT MAX(latest_date) AS md FROM fund_catalog)
                    SELECT
                        COUNT(*),
                        SUM(CASE WHEN latest_date >= CAST(? AS DATE) THEN 1 ELSE 0 END)
                    FROM fund_catalog, max_d
                    WHERE max_d.md IS NOT NULL AND latest_date >= max_d.md - INTERVAL '10 days'
                    """,
                    [target_str],
                ).fetchone()
                active_total = int(row[0] or 0) if row else 0
                today_priced = int(row[1] or 0) if row else 0

                open_missing = 0
                if open_funds:
                    ph = ",".join("?" for _ in open_funds)
                    om = con.execute(
                        f"""
                        SELECT COUNT(DISTINCT fund_code)
                        FROM price_cache
                        WHERE fund_code IN ({ph})
                          AND date = CAST(? AS DATE)
                          AND price IS NOT NULL AND price > 0
                        """,
                        [*open_funds, target_str],
                    ).fetchone()
                    open_missing = len(open_funds) - int(om[0] or 0 if om else 0)
        except Exception as exc:
            logger.debug("Intraday price coverage check skipped: %s", exc)
            return False

        # Already >=95% of market and 100% of open portfolio funds have today's price
        if active_total > 0 and (today_priced / active_total) >= 0.95 and open_missing == 0:
            self._last_intraday_price_check = now_m
            return False

        if not self._wait_if_paused_or_yielding():
            return False

        self._last_intraday_price_check = now_m
        self._set_state(
            phase="daily_prices",
            current_fund=None,
            current_action=f"{target_str} TEFAS fiyatları kontrol ediliyor",
        )
        added_funds = 0
        fund_types = [ft.strip().upper() for ft in self._service.market_engine.cfg.sync_fund_types]
        for ft in fund_types:
            if self._stop_event.is_set() or self._pause_event.is_set():
                break
            try:
                funds = self._service.market_engine.call_tefas(
                    lambda tefas, _ft=ft, _d=target_dt: tefas.fetch(
                        start=_d, end=_d, kind=_ft
                    ),
                    client_cls=Tefas,
                    priority=Priority.LOW,
                )
                tuples, catalog_entries, max_dt = _extract_price_rows(funds, ft)
                if tuples:
                    market_db.price_cache_set_bulk(
                        tuples,
                        start_date=target_str,
                        end_date=max_dt or target_str,
                        fund_type=ft,
                    )
                    if catalog_entries:
                        market_db.fund_catalog_upsert(ft, catalog_entries)
                        added_funds += len(catalog_entries)
            except Exception as exc:
                logger.debug("Intraday TEFAS refresh failed (%s %s): %s", ft, target_str, exc)

        if added_funds > 0:
            invalidate_screener_cache()
            # Invalidate readiness & valuation caches so UI sees new prices immediately
            self._service.hydrator._update()
            self._mark_monitor_run("daily_prices", f"{target_str} güncellendi (+{added_funds} fon)")
            record_activity(
                "TEFAS",
                f"{target_str} günlük fiyatları güncellendi ({added_funds} fon)",
            )
            return True
        self._mark_monitor_run("daily_prices", f"{target_str} kontrol edildi (henüz yeni veri yok)")
        return False

    def _refresh_daily_benchmarks_step(self) -> bool:
        """Periodically refresh recent 14 days of TCMB/Yahoo benchmarks according to schedule."""
        if self._service.security.is_locked():
            return False
        bench_h = int(self._schedule()["benchmarks_hours"])
        if bench_h <= 0:
            return False
        now_m = time.monotonic()
        if self._last_benchmark_refresh > 0 and (now_m - self._last_benchmark_refresh) < bench_h * 3600.0:
            return False
        if not self._wait_if_paused_or_yielding():
            return False
        self._last_benchmark_refresh = now_m
        try:
            from fonekstra._benchmarks import sync_benchmarks

            end_dt = date.today()
            start_dt = end_dt - timedelta(days=14)
            sync_benchmarks(
                self._service.portfolio_db,
                start_dt.isoformat(),
                end_dt.isoformat(),
                evds_api_key=self._service.cfg.evds_api_key,
            )
            self._service.security.seal_snapshot(self._service.portfolio_db)
            self._mark_monitor_run("daily_benchmarks", "USD, EUR, Altın, BIST 100 ve TÜFE tazelendi")
            return True
        except Exception as exc:
            logger.debug("Daily benchmark refresh skipped: %s", exc)
            return False

    def _check_latest_pdr_step(self, priority_codes: list[str]) -> bool:
        """Periodically check ``report_index=0`` to catch newly published monthly PDFs (priority first, then market if scope='all')."""
        sched = self._schedule()
        pdr_h = int(sched["monthly_pdr_hours"])
        if pdr_h <= 0:
            return False
        scope = str(sched.get("holdings_scope") or "all").lower()
        cooldown_s = pdr_h * 3600.0
        now_m = time.monotonic()

        candidates: list[str] = list(priority_codes)
        if scope == "all":
            try:
                with market_db.cursor() as con:
                    # Pick market funds whose latest parsed report is >6 days old (weekly & monthly PDR cadence)
                    rows = con.execute(
                        """
                        SELECT UPPER(fund_code) AS fc
                        FROM fund_holdings_report
                        GROUP BY 1
                        HAVING MAX(parsed_at) < CURRENT_TIMESTAMP - INTERVAL '6 days'
                        ORDER BY MAX(parsed_at) ASC
                        LIMIT 15
                        """
                    ).fetchall()
                    for (fc,) in rows:
                        fcu = str(fc).upper()
                        if fcu not in candidates:
                            candidates.append(fcu)
            except Exception as exc:
                logger.debug("Market stale PDR scan skipped: %s", exc)

        for code in candidates:
            if code in self._no_pdr_funds:
                continue
            last_t = self._attempted_latest_pdr.get(code)
            if last_t is not None and (now_m - last_t) < cooldown_s:
                continue
            if not self._wait_if_paused_or_yielding():
                return False
            self._attempted_latest_pdr[code] = now_m
            self._set_state(
                holdings_running=True,
                holdings_fund=code,
                holdings_action="Yeni Portföy Dağılım Raporu kontrol ediliyor",
            )
            try:
                res = self._service.market_tools()["get_fund_holdings"](code, report_index=0)
                if isinstance(res, dict) and res.get("holdings"):
                    self._cleanup_temp_pdfs()
                    self._mark_monitor_run(
                        "monthly_pdr",
                        f"{code} kontrol edildi (son: {res.get('report_date') or 'güncel'})",
                    )
                    if res.get("source") == "api":
                        record_activity(
                            "KAP",
                            f"{code} için yeni Portföy Dağılım Raporu indirildi ({res.get('report_date') or ''})",
                        )
                    return True
                if isinstance(res, dict) and res.get("error"):
                    low_err = str(res.get("error") or "").lower()
                    if not any(
                        tok in low_err
                        for tok in ("timeout", "timed out", "disconnected", "502", "503", "504", "429", "connection")
                    ):
                        self._persist_no_pdr(code, reason="no_pdr")
            except Exception as exc:
                logger.debug("Daily latest PDR check skipped for %s: %s", code, exc)
            return False
        return False

    def _resolve_instruments_step(self, *, limit: int = 8) -> bool:
        """Gently resolve a small batch of unresolved holdings into ``instrument_master``."""
        if not self._schedule().get("auto_resolve_instruments", True):
            return False
        if not self._wait_if_paused_or_yielding():
            return False
        try:
            from fonekstra._instruments import resolve_unresolved_instruments

            res = resolve_unresolved_instruments(limit=limit, allow_network=True)
            cnt = int(res.get("resolved") or 0)
            if cnt > 0:
                self._mark_monitor_run("instrument_master", f"+{cnt} enstrüman eşlendi")
                record_activity(
                    "Zenginleştirme",
                    f"{cnt} enstrüman kimliği (ISIN/hisse/tahvil) eşlendi",
                )
                return True
        except Exception as exc:
            logger.debug("Instrument master step skipped: %s", exc)
        return False

    def _record_done(self, code: str, elapsed_s: float) -> None:
        with self._lock:
            self._processed_session += 1
            self._work_seconds_session += max(0.0, elapsed_s)
            proc = self._processed_session
            self._last_completed_fund = code
        if proc % 50 == 0:
            invalidate_screener_cache()

    def _process_kap(self, code: str, *, enrich_hours: bool = False) -> bool:
        if not self._wait_if_paused_or_yielding():
            return False
        t0 = time.monotonic()
        self._attempted_kap[code] = t0
        self._set_state(
            phase="kap_profiles",
            current_fund=code,
            current_action="KAP profili ve yöneticiler çekiliyor",
        )
        try:
            meta = self._service.get_fund_meta(code, fetch_live=True)
            if meta is not None:
                if enrich_hours:
                    t_low = str(meta.get("tefas_status") or "").lower()
                    if (
                        "görüyor" in t_low
                        and "görmüyor" not in t_low
                        and not meta.get("start_time")
                        and not meta.get("tefas_details_enriched")
                    ):
                        self._service.enrich_tefas_details(code, priority=Priority.LOW)
                record_activity("Zenginleştirme", f"{code} KAP profili kaydedildi")
            self._record_done(code, time.monotonic() - t0 + self._item_delay_s)
        except Exception as exc:
            logger.debug("KAP enrichment failed for %s: %s", code, exc)
            with self._lock:
                self._errors_session += 1
                self._last_error = f"{code}: {exc}"
        return True

    def _process_tefas(self, code: str) -> bool:
        if not self._wait_if_paused_or_yielding():
            return False
        t0 = time.monotonic()
        self._attempted_tefas[code] = t0
        self._set_state(
            phase="tefas_details",
            current_fund=code,
            current_action="Resmi TEFAS risk & valör bilgisi çekiliyor",
        )
        try:
            self._service.enrich_tefas_details(code, priority=Priority.LOW)
            record_activity("Zenginleştirme", f"{code} TEFAS risk/valör detayı kaydedildi")
            self._record_done(code, time.monotonic() - t0 + self._item_delay_s)
        except Exception as exc:
            logger.debug("TEFAS enrichment failed for %s: %s", code, exc)
            with self._lock:
                self._errors_session += 1
                self._last_error = f"{code}: {exc}"
        return True

    def _run_holdings_worker(self) -> None:
        """Dedicated polite background worker for KAP holdings PDFs & instrument resolution.

        Runs independently of TEFAS 10.5s rate-limited profile scraping so KAP PDF collection
        proceeds smoothly (~1 PDF every few seconds) while yielding immediately to user requests.
        """
        if self._stop_event.wait(4.0):
            self._set_state(holdings_running=False, holdings_fund=None, holdings_action="")
            return

        pdf_delay_s = max(1.5, float(self._item_delay_s))
        while not self._stop_event.is_set():
            try:
                if self._pause_event.is_set() or self._should_yield():
                    self._set_state(holdings_running=False, holdings_fund=None, holdings_action="")
                    if self._stop_event.wait(1.5):
                        break
                    continue

                _open_funds, priority_codes = self._priority_funds()
                did_work = False

                if self._check_latest_pdr_step(priority_codes):
                    did_work = True
                    if self._stop_event.wait(pdf_delay_s):
                        break

                checked_before = self._holdings_checked_session
                if self._enrich_one_holdings_step(priority_codes) or (
                    self._holdings_checked_session > checked_before
                ):
                    did_work = True
                    if self._stop_event.wait(pdf_delay_s):
                        break

                if self._resolve_instruments_step(limit=8):
                    did_work = True
                    if self._stop_event.wait(pdf_delay_s):
                        break

                if not did_work:
                    self._set_state(holdings_running=False, holdings_fund=None, holdings_action="")
                    if self._stop_event.wait(min(30.0, self._idle_sleep_s)):
                        break
            except Exception as exc:
                logger.warning("Holdings worker cycle recovered from error: %s", exc)
                self._set_state(
                    holdings_running=False,
                    holdings_fund=None,
                    holdings_action="",
                    last_error=str(exc),
                )
                if self._stop_event.wait(5.0):
                    break

        self._set_state(holdings_running=False, holdings_fund=None, holdings_action="")

    def _catch_up_missed_days_step(self) -> bool:
        """Silently catch up any business days missed while Fonekstra was closed.

        Runs once right after startup: if the local market DB lags behind the latest
        business day by 1+ days, triggers an immediate ``SyncEngine`` tail catch-up
        (filling every missed day's TEFAS prices & allocations) and forces a fresh
        benchmark refresh so offline gaps close automatically without user action.
        """
        if self._startup_catchup_done:
            return False
        self._startup_catchup_done = True

        target_dt = to_business_day(datetime.now(_TR_TZ).date())
        latest_db_str: str | None = None
        try:
            with market_db.cursor() as con:
                row = con.execute(
                    "SELECT CAST(COALESCE((SELECT MAX(latest_date) FROM fund_catalog), "
                    "(SELECT MAX(date) FROM price_cache)) AS VARCHAR)"
                ).fetchone()
                if row and row[0]:
                    latest_db_str = str(row[0])[:10]
        except Exception as exc:
            logger.debug("Startup catch-up DB date check skipped: %s", exc)
            return False

        if not latest_db_str:
            return False
        try:
            latest_dt = date.fromisoformat(latest_db_str)
        except ValueError:
            return False

        # Only trigger multi-day gap catch-up when DB is behind target_dt by >=1 day
        if latest_dt >= target_dt:
            return False

        if not self._wait_if_paused_or_yielding():
            self._startup_catchup_done = False
            return False

        gap_days = (target_dt - latest_dt).days
        self._set_state(
            phase="daily_prices",
            current_fund=None,
            current_action=f"Kapalı kalınan günler tamamlanıyor ({latest_db_str} → {target_dt.isoformat()})",
        )
        try:
            self._service.market_engine.sync.run_once(mode="tail", today=target_dt)
            invalidate_screener_cache()
            # Reset benchmark timer so benchmarks also catch up immediately on next step
            self._last_benchmark_refresh = 0.0
            self._mark_monitor_run(
                "daily_prices",
                f"Kapalı kalınan {gap_days} gün tamamlandı ({latest_db_str} → {target_dt.isoformat()})",
            )
            record_activity(
                "Sync",
                f"Kapalı kalınan günler sessizce tamamlandı ({latest_db_str} → {target_dt.isoformat()})",
            )
            return True
        except Exception as exc:
            logger.debug("Startup missed-days catch-up skipped: %s", exc)
            return False

    def _run(self) -> None:
        # Short startup grace period so initial page load & interactive API calls run freely
        if self._stop_event.wait(3.0):
            self._set_state(running=False, phase="stopped")
            return

        while not self._stop_event.is_set():
            if not self._wait_if_paused_or_yielding():
                break

            open_funds, priority_codes = self._priority_funds()

            # Priority -1: If app was closed for 1+ business days, catch up missed days immediately
            if self._catch_up_missed_days_step():
                if self._stop_event.wait(self._item_delay_s):
                    break

            # Priority 0: Automatically pull today's TEFAS prices as they publish in waves
            if self._refresh_today_prices_step(open_funds):
                if self._stop_event.wait(self._item_delay_s):
                    break

            # Priority 0b: Daily benchmark refresh (new PDR checks run in dedicated holdings worker)
            if self._refresh_daily_benchmarks_step():
                if self._stop_event.wait(self._item_delay_s):
                    break

            # Priority 1: Open portfolio & watchlist missing KAP profiles
            p_kap = self._query_missing_kap(priority_codes, limit=20)
            if p_kap:
                for code in p_kap:
                    if not self._process_kap(code, enrich_hours=True):
                        break
                    if self._stop_event.wait(self._item_delay_s):
                        break
                continue

            # Priority 1: Open portfolio & watchlist missing TEFAS official details
            p_tefas = self._query_missing_tefas(priority_codes, limit=20)
            if p_tefas:
                for code in p_tefas:
                    if not self._process_tefas(code):
                        break
                    if self._stop_event.wait(self._item_delay_s):
                        break
                continue

            # Gently sync recent KAP disclosures for portfolio + watchlist funds (1 fund per cycle)
            worked = self._sync_one_disclosure_step(priority_codes, days_back=90)
            if worked and self._stop_event.wait(self._item_delay_s):
                break

            # Priority 2: Interleave 5 KAP profiles + 1 TEFAS detail (top AUM first)
            m_kap = self._query_missing_kap(None, limit=5)
            m_tefas = self._query_missing_tefas(None, limit=1)

            if m_kap or m_tefas:
                for code in m_kap:
                    if not self._process_kap(code):
                        break
                    worked = True
                    if self._stop_event.wait(self._item_delay_s):
                        break
                if self._stop_event.is_set():
                    break
                for code in m_tefas:
                    if not self._process_tefas(code):
                        break
                    worked = True
                    if self._stop_event.wait(self._item_delay_s):
                        break
                continue

            if not worked:
                self._set_state(
                    phase="complete",
                    current_fund=None,
                    current_action="Tüm aktif fonlar zenginleştirildi",
                )
                if self._stop_event.wait(self._idle_sleep_s):
                    break

        self._set_state(running=False, phase="stopped", current_fund=None, current_action="")
