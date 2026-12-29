"""Thread-safe SQLite database for personal portfolios, FIFO tax rules, IPS, and journal."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# Default Turkish CBK withholding tax (stopaj) schedule seeded on first open.
# Users can freely edit/add rules or override per fund / per transaction.
DEFAULT_TAX_RULES: tuple[tuple[str, str, str, str | None, float, str], ...] = (
    (
        "hsyf_zero",
        "equity_intensive",
        "2000-01-01",
        None,
        0.0,
        "Hisse Senedi Yoğun Fon (HSYF) — %0 stopaj (süresiz)",
    ),
    (
        "pre_2020_std",
        "standard",
        "2000-01-01",
        "2020-12-22",
        10.0,
        "23.12.2020 öncesi alınan standart TL fonları (%10)",
    ),
    (
        "std_2020_zero",
        "standard",
        "2020-12-23",
        "2024-04-30",
        0.0,
        "23.12.2020 – 30.04.2024 arası alınan TL fonları geçici istisna (%0)",
    ),
    (
        "std_2024_may",
        "standard",
        "2024-05-01",
        "2024-10-31",
        7.5,
        "01.05.2024 – 31.10.2024 arası alınan TL fonları (%7.5)",
    ),
    (
        "std_2024_nov",
        "standard",
        "2024-11-01",
        "2025-01-31",
        10.0,
        "01.11.2024 – 31.01.2025 arası alınan TL fonları (%10)",
    ),
    (
        "std_2025_feb",
        "standard",
        "2025-02-01",
        "2025-07-08",
        15.0,
        "01.02.2025 – 08.07.2025 arası alınan TL fonları (%15)",
    ),
    (
        "std_2025_jul",
        "standard",
        "2025-07-09",
        None,
        17.5,
        "09.07.2025 sonrası alınan fonlar (%17.5)",
    ),
    (
        "fx_2020",
        "fx_eurobond",
        "2000-01-01",
        "2024-10-31",
        10.0,
        "01.11.2024 öncesi döviz / eurobond / yabancı fonlar (%10)",
    ),
    (
        "fx_2024_nov",
        "fx_eurobond",
        "2024-11-01",
        "2025-01-31",
        10.0,
        "01.11.2024 – 31.01.2025 döviz / eurobond / yabancı fonlar (%10)",
    ),
    (
        "fx_2025_feb",
        "fx_eurobond",
        "2025-02-01",
        "2025-07-08",
        15.0,
        "01.02.2025 – 08.07.2025 döviz / eurobond / yabancı fonlar (%15)",
    ),
    (
        "fx_2025_jul",
        "fx_eurobond",
        "2025-07-09",
        None,
        17.5,
        "09.07.2025 sonrası döviz / eurobond / yabancı fonlar (%17.5)",
    ),
)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class PortfolioDB:
    """Personal SQLite store completely separated from public ``market.duckdb``."""

    def __init__(self, db_path: str | Path, *, default_tax_rate_pct: float = 17.5) -> None:
        self.db_path = Path(db_path).expanduser().resolve()
        self.default_tax_rate_pct = float(default_tax_rate_pct)
        self._conn: sqlite3.Connection | None = None
        self._lock = threading.RLock()

    def open(self) -> None:
        with self._lock:
            if self._conn is not None:
                return
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
            con = sqlite3.connect(str(self.db_path), check_same_thread=False)
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA journal_mode = WAL")
            con.execute("PRAGMA foreign_keys = ON")
            self._conn = con
            self._create_schema(con)
            self._seed_tax_rules(con)

    def close(self) -> None:
        with self._lock:
            if self._conn is not None:
                self._conn.close()
                self._conn = None

    def _require(self) -> sqlite3.Connection:
        if self._conn is None:
            raise RuntimeError("PortfolioDB is not open — call open() first")
        return self._conn

    @staticmethod
    def _create_schema(con: sqlite3.Connection) -> None:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS portfolios (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                name        TEXT NOT NULL UNIQUE,
                currency    TEXT NOT NULL DEFAULT 'TRY',
                description TEXT NOT NULL DEFAULT '',
                is_archived INTEGER NOT NULL DEFAULT 0,
                created_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS transactions (
                id                INTEGER PRIMARY KEY AUTOINCREMENT,
                portfolio_id      INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
                fund_code         TEXT NOT NULL,
                tx_type           TEXT NOT NULL CHECK (tx_type IN ('BUY', 'SELL')),
                tx_date           TEXT NOT NULL,
                units             REAL NOT NULL CHECK (units > 0),
                unit_price        REAL NOT NULL CHECK (unit_price > 0),
                amount_tl         REAL NOT NULL,
                fee_tl            REAL NOT NULL DEFAULT 0,
                tax_rate_override REAL,
                notes             TEXT NOT NULL DEFAULT '',
                external_ref      TEXT,
                created_at        TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_tx_portfolio_fund_date
                ON transactions(portfolio_id, fund_code, tx_date, id);

            CREATE UNIQUE INDEX IF NOT EXISTS idx_tx_portfolio_ext_ref
                ON transactions(portfolio_id, external_ref)
                WHERE external_ref IS NOT NULL;

            CREATE TABLE IF NOT EXISTS fund_tax_overrides (
                portfolio_id INTEGER NOT NULL DEFAULT 0,
                fund_code    TEXT NOT NULL,
                tax_rate_pct REAL NOT NULL,
                reason       TEXT NOT NULL DEFAULT '',
                updated_at   TEXT NOT NULL,
                PRIMARY KEY (portfolio_id, fund_code)
            );

            CREATE TABLE IF NOT EXISTS tax_rules (
                id             INTEGER PRIMARY KEY AUTOINCREMENT,
                rule_code      TEXT NOT NULL UNIQUE,
                fund_class     TEXT NOT NULL,
                effective_from TEXT NOT NULL,
                effective_to   TEXT,
                rate_pct       REAL NOT NULL,
                notes          TEXT NOT NULL DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS ips_rules (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                portfolio_id INTEGER NOT NULL REFERENCES portfolios(id) ON DELETE CASCADE,
                rule_type    TEXT NOT NULL,
                target_key   TEXT NOT NULL DEFAULT '',
                min_pct      REAL,
                target_pct   REAL,
                max_pct      REAL,
                notes        TEXT NOT NULL DEFAULT '',
                updated_at   TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS decision_journal (
                id                   INTEGER PRIMARY KEY AUTOINCREMENT,
                portfolio_id         INTEGER REFERENCES portfolios(id) ON DELETE SET NULL,
                entry_date           TEXT NOT NULL,
                fund_code            TEXT,
                decision_type        TEXT NOT NULL DEFAULT 'NOTE',
                title                TEXT NOT NULL,
                rationale            TEXT NOT NULL DEFAULT '',
                expected_review_date TEXT,
                outcome_notes        TEXT NOT NULL DEFAULT '',
                created_at           TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS benchmark_series (
                series_key TEXT NOT NULL,
                date       TEXT NOT NULL,
                value      REAL NOT NULL,
                source     TEXT NOT NULL DEFAULT '',
                updated_at TEXT NOT NULL,
                PRIMARY KEY (series_key, date)
            );
            """
        )
        con.commit()

    @staticmethod
    def _seed_tax_rules(con: sqlite3.Connection) -> None:
        con.executemany(
            """
            INSERT OR IGNORE INTO tax_rules
                (rule_code, fund_class, effective_from, effective_to, rate_pct, notes)
            VALUES (?, ?, ?, ?, ?, ?)
            """,
            DEFAULT_TAX_RULES,
        )
        con.commit()

    # ------------------------------------------------------------------
    # Portfolios
    # ------------------------------------------------------------------

    def list_portfolios(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        with self._lock:
            con = self._require()
            if include_archived:
                rows = con.execute("SELECT * FROM portfolios ORDER BY id").fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM portfolios WHERE is_archived = 0 ORDER BY id"
                ).fetchall()
            return [dict(r) for r in rows]

    def get_portfolio(self, identifier: int | str) -> dict[str, Any] | None:
        with self._lock:
            con = self._require()
            if isinstance(identifier, int) or str(identifier).isdigit():
                row = con.execute(
                    "SELECT * FROM portfolios WHERE id = ?", [int(identifier)]
                ).fetchone()
            else:
                row = con.execute(
                    "SELECT * FROM portfolios WHERE LOWER(name) = LOWER(?)",
                    [str(identifier).strip()],
                ).fetchone()
            return dict(row) if row is not None else None

    def create_portfolio(
        self,
        name: str,
        *,
        currency: str = "TRY",
        description: str = "",
    ) -> dict[str, Any]:
        clean = name.strip()
        if not clean:
            raise ValueError("Portfolio name must not be empty")
        with self._lock:
            con = self._require()
            cur = con.execute(
                """
                INSERT INTO portfolios (name, currency, description, created_at)
                VALUES (?, ?, ?, ?)
                """,
                [clean, currency.strip().upper() or "TRY", description.strip(), _now_iso()],
            )
            con.commit()
            row = con.execute("SELECT * FROM portfolios WHERE id = ?", [cur.lastrowid]).fetchone()
            return dict(row)

    def get_or_create_portfolio(self, name: str, *, currency: str = "TRY") -> dict[str, Any]:
        existing = self.get_portfolio(name)
        if existing is not None:
            return existing
        return self.create_portfolio(name, currency=currency)

    def update_portfolio(
        self,
        portfolio_id: int,
        *,
        name: str | None = None,
        description: str | None = None,
        currency: str | None = None,
    ) -> dict[str, Any]:
        pid = int(portfolio_id)
        with self._lock:
            con = self._require()
            existing = con.execute("SELECT * FROM portfolios WHERE id = ?", [pid]).fetchone()
            if existing is None:
                raise ValueError(f"Portföy bulunamadı: {pid}")
            new_name = name.strip() if name is not None else str(existing["name"])
            if not new_name:
                raise ValueError("Portföy adı boş olamaz")
            new_desc = (
                description.strip() if description is not None else str(existing["description"])
            )
            new_curr = (
                currency.strip().upper() or "TRY"
                if currency is not None
                else str(existing["currency"])
            )
            con.execute(
                "UPDATE portfolios SET name = ?, description = ?, currency = ? WHERE id = ?",
                [new_name, new_desc, new_curr, pid],
            )
            con.commit()
            row = con.execute("SELECT * FROM portfolios WHERE id = ?", [pid]).fetchone()
            return dict(row)

    # ------------------------------------------------------------------
    # Transactions
    # ------------------------------------------------------------------

    def add_transaction(
        self,
        portfolio_id: int,
        fund_code: str,
        tx_type: str,
        tx_date: str,
        units: float,
        unit_price: float,
        *,
        fee_tl: float = 0.0,
        tax_rate_override: float | None = None,
        notes: str = "",
        external_ref: str | None = None,
    ) -> dict[str, Any]:
        code = fund_code.strip().upper()
        kind = tx_type.strip().upper()
        if not code:
            raise ValueError("fund_code must not be empty")
        if kind not in ("BUY", "SELL"):
            raise ValueError("tx_type must be 'BUY' or 'SELL'")
        if units <= 0:
            raise ValueError("units must be > 0")
        if unit_price <= 0:
            raise ValueError("unit_price must be > 0")
        amount_tl = round(float(units) * float(unit_price), 2)
        ext = external_ref.strip() if external_ref and external_ref.strip() else None

        with self._lock:
            con = self._require()
            cur = con.execute(
                """
                INSERT INTO transactions (
                    portfolio_id, fund_code, tx_type, tx_date, units, unit_price,
                    amount_tl, fee_tl, tax_rate_override, notes, external_ref, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    int(portfolio_id),
                    code,
                    kind,
                    tx_date.strip()[:10],
                    float(units),
                    float(unit_price),
                    amount_tl,
                    float(fee_tl),
                    float(tax_rate_override) if tax_rate_override is not None else None,
                    notes.strip(),
                    ext,
                    _now_iso(),
                ],
            )
            con.commit()
            row = con.execute("SELECT * FROM transactions WHERE id = ?", [cur.lastrowid]).fetchone()
            return dict(row)

    def list_transactions(
        self,
        *,
        portfolio_id: int | None = None,
        fund_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if portfolio_id is not None:
            clauses.append("t.portfolio_id = ?")
            params.append(int(portfolio_id))
        if fund_code:
            clauses.append("t.fund_code = ?")
            params.append(fund_code.strip().upper())
        if start_date:
            clauses.append("t.tx_date >= ?")
            params.append(start_date.strip()[:10])
        if end_date:
            clauses.append("t.tx_date <= ?")
            params.append(end_date.strip()[:10])
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        sql = (
            "SELECT t.*, p.name AS portfolio_name "
            "FROM transactions t JOIN portfolios p ON p.id = t.portfolio_id "
            f"{where} ORDER BY t.tx_date ASC, t.id ASC"
        )
        with self._lock:
            con = self._require()
            rows = con.execute(sql, params).fetchall()
            return [dict(r) for r in rows]

    def delete_transaction(self, tx_id: int) -> bool:
        with self._lock:
            con = self._require()
            cur = con.execute("DELETE FROM transactions WHERE id = ?", [int(tx_id)])
            con.commit()
            return cur.rowcount > 0

    def clear_transactions(self, portfolio_id: int | None = None) -> int:
        with self._lock:
            con = self._require()
            if portfolio_id is not None:
                cur = con.execute(
                    "DELETE FROM transactions WHERE portfolio_id = ?", [int(portfolio_id)]
                )
            else:
                cur = con.execute("DELETE FROM transactions")
            con.commit()
            return int(cur.rowcount)

    def has_external_ref(self, portfolio_id: int, external_ref: str) -> bool:
        with self._lock:
            con = self._require()
            row = con.execute(
                "SELECT 1 FROM transactions WHERE portfolio_id = ? AND external_ref = ? LIMIT 1",
                [int(portfolio_id), external_ref],
            ).fetchone()
            return row is not None

    def active_fund_codes(self, portfolio_id: int | None = None) -> list[str]:
        with self._lock:
            con = self._require()
            if portfolio_id is not None:
                rows = con.execute(
                    "SELECT DISTINCT fund_code FROM transactions WHERE portfolio_id = ? ORDER BY fund_code",
                    [int(portfolio_id)],
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT DISTINCT fund_code FROM transactions ORDER BY fund_code"
                ).fetchall()
            return [str(r[0]) for r in rows]

    # ------------------------------------------------------------------
    # Tax rules & per-fund / per-portfolio overrides
    # ------------------------------------------------------------------

    def list_tax_rules(self) -> list[dict[str, Any]]:
        with self._lock:
            con = self._require()
            rows = con.execute(
                "SELECT * FROM tax_rules ORDER BY fund_class, effective_from"
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_tax_rule(
        self,
        rule_code: str,
        fund_class: str,
        effective_from: str,
        rate_pct: float,
        *,
        effective_to: str | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        code = rule_code.strip()
        if not code:
            raise ValueError("rule_code must not be empty")
        with self._lock:
            con = self._require()
            con.execute(
                """
                INSERT INTO tax_rules (rule_code, fund_class, effective_from, effective_to, rate_pct, notes)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT (rule_code) DO UPDATE SET
                    fund_class     = excluded.fund_class,
                    effective_from = excluded.effective_from,
                    effective_to   = excluded.effective_to,
                    rate_pct       = excluded.rate_pct,
                    notes          = excluded.notes
                """,
                [
                    code,
                    fund_class.strip().lower(),
                    effective_from.strip()[:10],
                    effective_to.strip()[:10] if effective_to else None,
                    float(rate_pct),
                    notes.strip(),
                ],
            )
            con.commit()
            row = con.execute("SELECT * FROM tax_rules WHERE rule_code = ?", [code]).fetchone()
            return dict(row)

    def set_tax_override(
        self,
        fund_code: str,
        tax_rate_pct: float | None,
        *,
        portfolio_id: int = 0,
        reason: str = "",
    ) -> dict[str, Any]:
        code = fund_code.strip().upper()
        pid = int(portfolio_id or 0)
        with self._lock:
            con = self._require()
            if tax_rate_pct is None:
                con.execute(
                    "DELETE FROM fund_tax_overrides WHERE portfolio_id = ? AND fund_code = ?",
                    [pid, code],
                )
                con.commit()
                return {
                    "portfolio_id": pid,
                    "fund_code": code,
                    "removed": True,
                    "tax_rate_pct": None,
                }
            if tax_rate_pct < 0 or tax_rate_pct > 100:
                raise ValueError("tax_rate_pct must be between 0 and 100")
            con.execute(
                """
                INSERT INTO fund_tax_overrides (portfolio_id, fund_code, tax_rate_pct, reason, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (portfolio_id, fund_code) DO UPDATE SET
                    tax_rate_pct = excluded.tax_rate_pct,
                    reason       = excluded.reason,
                    updated_at   = excluded.updated_at
                """,
                [pid, code, float(tax_rate_pct), reason.strip(), _now_iso()],
            )
            con.commit()
            row = con.execute(
                "SELECT * FROM fund_tax_overrides WHERE portfolio_id = ? AND fund_code = ?",
                [pid, code],
            ).fetchone()
            return dict(row)

    def list_tax_overrides(self, portfolio_id: int | None = None) -> list[dict[str, Any]]:
        with self._lock:
            con = self._require()
            if portfolio_id is None:
                rows = con.execute(
                    "SELECT * FROM fund_tax_overrides ORDER BY portfolio_id, fund_code"
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT * FROM fund_tax_overrides WHERE portfolio_id IN (0, ?) ORDER BY portfolio_id, fund_code",
                    [int(portfolio_id)],
                ).fetchall()
            return [dict(r) for r in rows]

    def resolve_tax_rate(
        self,
        portfolio_id: int,
        fund_code: str,
        buy_date: str,
        fund_class: str = "standard",
        *,
        tx_override: float | None = None,
    ) -> tuple[float, str]:
        """Resolve withholding tax rate (%) and its source label."""
        if tx_override is not None:
            return float(tx_override), "tx_override"

        code = fund_code.strip().upper()
        dt = buy_date.strip()[:10]
        with self._lock:
            con = self._require()
            if portfolio_id:
                row = con.execute(
                    "SELECT tax_rate_pct FROM fund_tax_overrides WHERE portfolio_id = ? AND fund_code = ?",
                    [int(portfolio_id), code],
                ).fetchone()
                if row is not None:
                    return float(row[0]), "portfolio_override"

            row = con.execute(
                "SELECT tax_rate_pct FROM fund_tax_overrides WHERE portfolio_id = 0 AND fund_code = ?",
                [code],
            ).fetchone()
            if row is not None:
                return float(row[0]), "fund_override"

            for cls_cand in (fund_class.strip().lower(), "standard"):
                rule = con.execute(
                    """
                    SELECT rate_pct FROM tax_rules
                    WHERE fund_class = ?
                      AND effective_from <= ?
                      AND (effective_to IS NULL OR effective_to >= ?)
                    ORDER BY effective_from DESC
                    LIMIT 1
                    """,
                    [cls_cand, dt, dt],
                ).fetchone()
                if rule is not None:
                    return float(rule[0]), "auto_rule"

        return self.default_tax_rate_pct, "default_fallback"

    # ------------------------------------------------------------------
    # IPS strategy rules
    # ------------------------------------------------------------------

    def list_ips_rules(self, portfolio_id: int) -> list[dict[str, Any]]:
        with self._lock:
            con = self._require()
            rows = con.execute(
                "SELECT * FROM ips_rules WHERE portfolio_id = ? ORDER BY rule_type, target_key, id",
                [int(portfolio_id)],
            ).fetchall()
            return [dict(r) for r in rows]

    def upsert_ips_rule(
        self,
        portfolio_id: int,
        rule_type: str,
        *,
        target_key: str = "",
        min_pct: float | None = None,
        target_pct: float | None = None,
        max_pct: float | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        rt = rule_type.strip().lower()
        tk = target_key.strip().lower()
        now = _now_iso()
        with self._lock:
            con = self._require()
            existing = con.execute(
                "SELECT id FROM ips_rules WHERE portfolio_id = ? AND rule_type = ? AND target_key = ?",
                [int(portfolio_id), rt, tk],
            ).fetchone()
            if existing is not None:
                con.execute(
                    """
                    UPDATE ips_rules
                    SET min_pct = ?, target_pct = ?, max_pct = ?, notes = ?, updated_at = ?
                    WHERE id = ?
                    """,
                    [min_pct, target_pct, max_pct, notes.strip(), now, int(existing[0])],
                )
                rule_id = int(existing[0])
            else:
                cur = con.execute(
                    """
                    INSERT INTO ips_rules (
                        portfolio_id, rule_type, target_key, min_pct, target_pct, max_pct, notes, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    [int(portfolio_id), rt, tk, min_pct, target_pct, max_pct, notes.strip(), now],
                )
                rule_id = int(cur.lastrowid)
            con.commit()
            row = con.execute("SELECT * FROM ips_rules WHERE id = ?", [rule_id]).fetchone()
            return dict(row)

    def delete_ips_rule(self, rule_id: int) -> bool:
        with self._lock:
            con = self._require()
            cur = con.execute("DELETE FROM ips_rules WHERE id = ?", [int(rule_id)])
            con.commit()
            return cur.rowcount > 0

    # ------------------------------------------------------------------
    # Decision journal
    # ------------------------------------------------------------------

    def add_journal_entry(
        self,
        title: str,
        *,
        portfolio_id: int | None = None,
        entry_date: str | None = None,
        fund_code: str | None = None,
        decision_type: str = "NOTE",
        rationale: str = "",
        expected_review_date: str | None = None,
        outcome_notes: str = "",
    ) -> dict[str, Any]:
        clean_title = title.strip()
        if not clean_title:
            raise ValueError("title must not be empty")
        dt = (entry_date or datetime.now(timezone.utc).date().isoformat()).strip()[:10]
        fc = fund_code.strip().upper() if fund_code and fund_code.strip() else None
        with self._lock:
            con = self._require()
            cur = con.execute(
                """
                INSERT INTO decision_journal (
                    portfolio_id, entry_date, fund_code, decision_type, title,
                    rationale, expected_review_date, outcome_notes, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    int(portfolio_id) if portfolio_id is not None else None,
                    dt,
                    fc,
                    decision_type.strip().upper() or "NOTE",
                    clean_title,
                    rationale.strip(),
                    expected_review_date.strip()[:10] if expected_review_date else None,
                    outcome_notes.strip(),
                    _now_iso(),
                ],
            )
            con.commit()
            row = con.execute(
                "SELECT * FROM decision_journal WHERE id = ?", [cur.lastrowid]
            ).fetchone()
            return dict(row)

    def list_journal_entries(
        self,
        *,
        portfolio_id: int | None = None,
        fund_code: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if portfolio_id is not None:
            clauses.append("portfolio_id = ?")
            params.append(int(portfolio_id))
        if fund_code:
            clauses.append("fund_code = ?")
            params.append(fund_code.strip().upper())
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(max(1, min(int(limit), 500)))
        with self._lock:
            con = self._require()
            rows = con.execute(
                f"SELECT * FROM decision_journal {where} ORDER BY entry_date DESC, id DESC LIMIT ?",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def update_journal_outcome(self, entry_id: int, outcome_notes: str) -> dict[str, Any] | None:
        with self._lock:
            con = self._require()
            cur = con.execute(
                "UPDATE decision_journal SET outcome_notes = ? WHERE id = ?",
                [outcome_notes.strip(), int(entry_id)],
            )
            con.commit()
            if cur.rowcount == 0:
                return None
            row = con.execute(
                "SELECT * FROM decision_journal WHERE id = ?", [int(entry_id)]
            ).fetchone()
            return dict(row)

    # ------------------------------------------------------------------
    # Benchmark series cache
    # ------------------------------------------------------------------

    def benchmark_upsert_bulk(
        self, series_key: str, points: list[tuple[str, float]], *, source: str = ""
    ) -> int:
        if not points:
            return 0
        key = series_key.strip().upper()
        now = _now_iso()
        rows = [(key, d[:10], float(v), source, now) for d, v in points]
        with self._lock:
            con = self._require()
            con.executemany(
                """
                INSERT INTO benchmark_series (series_key, date, value, source, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT (series_key, date) DO UPDATE SET
                    value      = excluded.value,
                    source     = excluded.source,
                    updated_at = excluded.updated_at
                """,
                rows,
            )
            con.commit()
        return len(rows)

    def benchmark_replace_series(
        self, series_key: str, points: list[tuple[str, float]], *, source: str = ""
    ) -> int:
        if not points:
            return 0
        key = series_key.strip().upper()
        now = _now_iso()
        rows = [(key, d[:10], float(v), source, now) for d, v in points]
        with self._lock:
            con = self._require()
            con.execute("DELETE FROM benchmark_series WHERE series_key = ?", [key])
            con.executemany(
                """
                INSERT INTO benchmark_series (series_key, date, value, source, updated_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                rows,
            )
            con.commit()
        return len(rows)

    def benchmark_get_on_or_before(
        self, series_key: str, date_str: str
    ) -> tuple[str, float] | None:
        key = series_key.strip().upper()
        dt = date_str.strip()[:10]
        with self._lock:
            con = self._require()
            row = con.execute(
                """
                SELECT date, value FROM benchmark_series
                WHERE series_key = ? AND date <= ?
                ORDER BY date DESC
                LIMIT 1
                """,
                [key, dt],
            ).fetchone()
            return (str(row[0]), float(row[1])) if row is not None else None

    def benchmark_get_range(
        self, series_key: str, start_date: str, end_date: str
    ) -> list[tuple[str, float]]:
        key = series_key.strip().upper()
        with self._lock:
            con = self._require()
            rows = con.execute(
                """
                SELECT date, value FROM benchmark_series
                WHERE series_key = ? AND date BETWEEN ? AND ?
                ORDER BY date ASC
                """,
                [key, start_date.strip()[:10], end_date.strip()[:10]],
            ).fetchall()
            return [(str(r[0]), float(r[1])) for r in rows]
