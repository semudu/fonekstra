"""Unified FonekstraService facade composing PortfolioDB (SQLite) and FonEngine (fon-mcp DuckDB)."""

from __future__ import annotations

import logging
import math
from datetime import date
from pathlib import Path
from typing import Any

from fon_mcp import FonEngine, set_engine
from fon_mcp import _db as market_db
from fon_mcp import _settings as fon_mcp_settings
from fon_mcp._portable import export_warehouse, import_warehouse
from fon_mcp._rate_limit import Priority
from fon_mcp._settings import Settings as FonMcpSettings

from fonekstra import _history_edge, _kap_queue, _split_verify, _splits
from fonekstra._benchmarks import import_cpi_csv
from fonekstra._csv_io import export_transactions_csv, import_transactions_csv
from fonekstra._db import PortfolioDB
from fonekstra._enrichment import BackgroundEnricher
from fonekstra._hydration import PortfolioHydrator, compute_open_and_closed_funds
from fonekstra._screener import load_universe
from fonekstra._security import SecurityManager
from fonekstra._settings import FonekstraSettings, get_settings
from fonekstra._tefas_window import windowed
from fonekstra.services import market_queries, valuation

logger = logging.getLogger(__name__)


def _disclosure_no(alert_id: str) -> int:
    kind, _, number = alert_id.partition(":")
    return int(number) if kind == "disc" and number.isdigit() else 0


def _with_older_as_seen(seen: list[str], items: list[dict[str, Any]]) -> list[str]:
    """Okunan en yeni bildirimden eskiler, yerele sonradan inseler de yeni sayılmaz.

    KAP bildirim numaraları yayın sırasıyla artar.
    """
    newest = max(map(_disclosure_no, seen), default=0)
    older = [i["id"] for i in items if 0 < _disclosure_no(str(i["id"])) < newest]
    return list(dict.fromkeys([*seen, *older]))


class FonekstraService:
    """Core orchestrator owning personal SQLite storage and embedded ``fon-mcp`` engine."""

    def __init__(self, cfg: FonekstraSettings | None = None) -> None:
        self.cfg = cfg or get_settings()
        self.portfolio_db = PortfolioDB(
            self.cfg.portfolio_db,
            default_tax_rate_pct=self.cfg.default_tax_rate_pct,
        )
        self.security = SecurityManager(self.portfolio_db.db_path)
        market_cfg = FonMcpSettings(
            db_file=self.cfg.market_db,
            attachments_dir=self.cfg.attachments_dir,
            host=self.cfg.host,
            port=self.cfg.port,
            allowed_hosts=list(self.cfg.allowed_hosts),
            sync_enabled=self.cfg.sync_enabled,
            sync_backfill_days=self.cfg.sync_backfill_days,
            tefas_min_interval_seconds=self.cfg.tefas_min_interval_seconds,
            kap_min_interval_seconds=self.cfg.kap_min_interval_seconds,
        )
        fon_mcp_settings._settings = market_cfg
        self.market_engine = FonEngine(market_cfg)
        _kap_queue.install(
            self.market_engine, background_interval=self.cfg.kap_background_interval_seconds
        )
        self.market_engine.sync._tefas_cls = windowed(self.market_engine.sync._tefas_cls)
        _history_edge.install(self.market_engine)  # teknik borç: TECH_DEBT.md
        _splits.install()
        _split_verify.install(self.market_engine)
        self.hydrator = PortfolioHydrator(self)
        self.enricher = BackgroundEnricher(self)
        self._tools_cache: dict[str, Any] | None = None
        self._is_open = False

    def open(self) -> FonekstraService:
        if self._is_open:
            return self
        if not self.security.is_locked():
            self.portfolio_db.open()
        set_engine(self.market_engine)
        self.market_engine.open()
        self._is_open = True
        return self

    def close(self) -> None:
        if not self._is_open:
            return
        try:
            self.enricher.stop()
            self.market_engine.close()
        finally:
            self.security.seal_on_shutdown(self.portfolio_db)
            self._is_open = False

    def __enter__(self) -> FonekstraService:
        return self.open()

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _seal(self) -> None:
        self.security.seal_snapshot(self.portfolio_db)

    def market_tools(self) -> dict[str, Any]:
        if self._tools_cache is None:
            self._tools_cache = market_queries.create_market_tools()
        return self._tools_cache

    def _sync_fund_to_watchlist(self, fund_code: str, *, priority: int = 2, notes: str = "fonekstra portfolio") -> None:
        code = fund_code.strip().upper()
        if not code:
            return
        try:
            market_db.watchlist_add(code, priority=priority, notes=notes)
            if self.market_engine.sync.is_running():
                self.market_engine.sync.wake()
        except Exception as exc:
            logger.debug("Watchlist sync skipped for %s: %s", code, exc)

    # ------------------------------------------------------------------
    # Portfolios & Transactions
    # ------------------------------------------------------------------

    def get_schedule_config(self) -> dict[str, Any]:
        from fonekstra._db import DEFAULT_SCHEDULE_CONFIG

        if self.security.is_locked():
            return dict(DEFAULT_SCHEDULE_CONFIG)
        return self.portfolio_db.get_schedule_config()

    def update_schedule_config(self, patch: dict[str, Any]) -> dict[str, Any]:
        updated = self.portfolio_db.update_schedule_config(patch)
        self._seal()
        return updated

    def list_portfolios(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        return self.portfolio_db.list_portfolios(include_archived=include_archived)

    def create_portfolio(
        self, name: str, *, currency: str = "TRY", description: str = ""
    ) -> dict[str, Any]:
        pf = self.portfolio_db.create_portfolio(name, currency=currency, description=description)
        self._seal()
        return pf

    def resolve_portfolio(self, portfolio: int | str) -> dict[str, Any]:
        pf = self.portfolio_db.get_portfolio(portfolio)
        if pf is None:
            raise ValueError(f"Portföy bulunamadı: {portfolio!r}")
        return pf

    def record_transaction(
        self,
        portfolio: int | str | None,
        fund_code: str,
        tx_type: str,
        tx_date: str | None = None,
        units: float | None = None,
        unit_price: float | None = None,
        *,
        amount_tl: float | None = None,
        whole_units: bool = True,
        close_position: bool = False,
        fetch_live: bool = True,
        dry_run: bool = False,
        fee_tl: float = 0.0,
        tax_rate_override: float | None = None,
        notes: str = "",
        external_ref: str | None = None,
    ) -> dict[str, Any]:
        """Record (or dry-run preview) a BUY/SELL fund transaction with smart defaults.

        Supports specifying either ``units`` (pay adedi), ``amount_tl`` (TL tutarı — floored to
        whole TEFAS units by default with exact ``remainder_tl`` küsürat returned), or
        ``close_position=True`` (sells all open units). When ``unit_price`` is omitted, TEFAS
        price for ``tx_date`` (default today) is resolved automatically from cache or live.
        """
        code = fund_code.strip().upper()
        if not code:
            raise ValueError("fund_code boş olamaz.")

        if portfolio is None or (isinstance(portfolio, str) and not portfolio.strip()):
            existing_pfs = self.portfolio_db.list_portfolios(include_archived=False)
            pf = existing_pfs[0] if existing_pfs else self.portfolio_db.create_portfolio("Ana Portföy")
        elif isinstance(portfolio, str) and not str(portfolio).isdigit():
            pf = self.portfolio_db.get_portfolio(portfolio) or self.portfolio_db.create_portfolio(
                str(portfolio)
            )
        else:
            pf = self.resolve_portfolio(portfolio)

        raw_type = (tx_type or "").strip().upper()
        if close_position:
            kind = "SELL"
        elif raw_type in ("BUY", "ALIS", "ALIŞ", "ALIM", "B"):
            kind = "BUY"
        elif raw_type in ("SELL", "SATIS", "SATIŞ", "SATIM", "S"):
            kind = "SELL"
        else:
            raise ValueError(f"Geçersiz işlem türü: {tx_type!r} (BUY/ALIS veya SELL/SATIS olmalı)")

        resolved_date = (tx_date or "").strip()[:10] or date.today().isoformat()

        # Resolve unit price automatically from TEFAS if omitted
        if unit_price is None or float(unit_price) <= 0:
            pinfo = self.get_fund_price_for_date(code, resolved_date, fetch_live=fetch_live)
            p_val = pinfo.get("price")
            if p_val is None or float(p_val) <= 0:
                raise ValueError(
                    f"{code} için {resolved_date} tarihli TEFAS fiyatı bulunamadı. "
                    "Fiyatı unit_price parametresiyle elle verebilirsin."
                )
            resolved_price = float(p_val)
            price_date = str(pinfo.get("price_date") or resolved_date)
            price_source = str(pinfo.get("source") or "cache")
        else:
            resolved_price = float(unit_price)
            price_date = resolved_date
            price_source = "manual"

        # Current open position for this fund in this portfolio
        existing_txs = self.portfolio_db.list_transactions(
            portfolio_id=int(pf["id"]),
            fund_code=code,
        )
        # Bölünme öncesi/sonrası kayıtlar aynı birimde toplanır, işlem tarihinin birimine çevrilir.
        open_before = sum(
            float(t["units"]) if t["tx_type"] == "BUY" else -float(t["units"])
            for t in _splits.to_current_units(existing_txs)
        )
        open_before = _splits.units_on(code, open_before, resolved_date)
        if abs(open_before) < 1e-6:
            open_before = 0.0

        req_amount = float(amount_tl) if amount_tl is not None else None
        if close_position:
            if open_before <= 1e-6:
                raise ValueError(
                    f"{pf['name']} portföyünde {code} için kapatılacak açık pozisyon bulunmuyor."
                )
            resolved_units = round(open_before, 6)
        elif units is not None and float(units) > 0:
            resolved_units = float(units)
        elif req_amount is not None and req_amount > 0:
            raw_units = req_amount / resolved_price
            resolved_units = float(math.floor(raw_units)) if whole_units else round(raw_units, 6)
            if resolved_units <= 0:
                raise ValueError(
                    f"{req_amount:.2f} TL tutar, {code} birim fiyatı ({resolved_price:.6f} TL) "
                    "için en az 1 tam pay almaya yetmiyor."
                )
        else:
            raise ValueError(
                "units (pay adedi), amount_tl (TL tutarı) veya close_position=True verilmelidir."
            )

        actual_amount_tl = round(resolved_units * resolved_price, 2)
        remainder_tl = round(req_amount - actual_amount_tl, 2) if req_amount is not None else 0.0
        open_after = round(
            max(0.0, open_before + (resolved_units if kind == "BUY" else -resolved_units)),
            6,
        )
        closed_full = bool(close_position or (kind == "SELL" and open_before > 0 and open_after <= 1e-6))

        meta_out: dict[str, Any] = {
            "portfolio_name": pf["name"],
            "dry_run": bool(dry_run),
            "price_date": price_date,
            "price_source": price_source,
            "requested_amount_tl": req_amount,
            "actual_amount_tl": actual_amount_tl,
            "remainder_tl": remainder_tl,
            "whole_units": bool(whole_units),
            "closed_full_position": closed_full,
            "open_units_before": round(open_before, 6),
            "open_units_after": open_after,
        }

        if dry_run:
            return {
                "portfolio_id": int(pf["id"]),
                "fund_code": code,
                "tx_type": kind,
                "tx_date": resolved_date,
                "units": resolved_units,
                "unit_price": resolved_price,
                "amount_tl": actual_amount_tl,
                "fee_tl": float(fee_tl),
                "notes": notes.strip(),
                **meta_out,
            }

        tx = self.portfolio_db.add_transaction(
            int(pf["id"]),
            code,
            kind,
            resolved_date,
            resolved_units,
            resolved_price,
            fee_tl=fee_tl,
            tax_rate_override=tax_rate_override,
            notes=notes,
            external_ref=external_ref,
        )
        self._sync_fund_to_watchlist(code)
        self._seal()
        return {**tx, **meta_out}

    def list_transactions(
        self,
        *,
        portfolio: int | str | None = None,
        fund_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        pid = int(self.resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
        return self.portfolio_db.list_transactions(
            portfolio_id=pid,
            fund_code=fund_code,
            start_date=start_date,
            end_date=end_date,
        )

    def delete_transaction(self, tx_id: int) -> dict[str, Any]:
        removed = self.portfolio_db.delete_transaction(tx_id)
        if removed:
            self._seal()
        return {"tx_id": int(tx_id), "removed": removed}

    def clear_transactions(self, portfolio: int | str | None = None) -> dict[str, Any]:
        pid = int(self.resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
        deleted = self.portfolio_db.clear_transactions(portfolio_id=pid)
        if deleted > 0:
            self._seal()
        return {"portfolio": portfolio or "ALL", "deleted": deleted}

    # ------------------------------------------------------------------
    # Personal Watchlist (SQLite-backed + DuckDB enriched)
    # ------------------------------------------------------------------

    def list_watchlist(self) -> dict[str, Any]:
        rows = self.portfolio_db.list_watchlist()
        if not rows:
            return {
                "items": [],
                "count": 0,
                "summary": {"gainers": 0, "losers": 0, "flat": 0, "avg_ret_1d": 0.0},
            }
        universe = load_universe()
        uni_map = {str(f["fund_code"]): f for f in universe["funds"]}
        from fonekstra._screener import fetch_sparklines_1y

        codes = [str(r["fund_code"]).upper() for r in rows]
        sparks = fetch_sparklines_1y(codes, str(universe["as_of_date"]), max_points=24)
        items: list[dict[str, Any]] = []
        daily_vals: list[float] = []
        gainers = 0
        losers = 0
        flat = 0
        for r in rows:
            code = str(r["fund_code"]).upper()
            meta = uni_map.get(code)
            d1 = meta.get("ret_1d") if meta else None
            if d1 is not None:
                daily_vals.append(float(d1))
                if d1 > 0:
                    gainers += 1
                elif d1 < 0:
                    losers += 1
                else:
                    flat += 1
            items.append(
                {
                    "fund_code": code,
                    "notes": r.get("notes") or "",
                    "added_at": r.get("added_at"),
                    "title": meta["title"] if meta else code,
                    "fund_type": meta["fund_type"] if meta else "YAT",
                    "category": meta["category"] if meta else "diger",
                    "category_label": meta["category_label"] if meta else "Diğer",
                    "founder": meta["founder"] if meta else None,
                    "latest_price": meta["latest_price"] if meta else None,
                    "latest_date": meta["latest_date"] if meta else None,
                    "portfolio_size": meta["portfolio_size"] if meta else None,
                    "risk_value": meta["risk_value"] if meta else None,
                    "risk_source": meta["risk_source"] if meta else "missing",
                    "ret_1d": d1,
                    "ret_1m": meta["ret_1m"] if meta else None,
                    "ret_1y": meta["ret_1y"] if meta else None,
                    "sparkline_1y": sparks.get(code, []),
                }
            )
        avg_d1 = round(sum(daily_vals) / len(daily_vals), 2) if daily_vals else 0.0
        return {
            "items": items,
            "count": len(items),
            "as_of_date": universe["as_of_date"],
            "summary": {
                "gainers": gainers,
                "losers": losers,
                "flat": flat,
                "avg_ret_1d": avg_d1,
            },
        }

    def add_watchlist(self, fund_code: str, *, notes: str = "") -> dict[str, Any]:
        entry = self.portfolio_db.add_watchlist(fund_code, notes=notes)
        self._sync_fund_to_watchlist(entry["fund_code"], priority=1, notes="fonekstra watchlist")
        self._seal()
        return entry

    def remove_watchlist(self, fund_code: str) -> dict[str, Any]:
        code = fund_code.strip().upper()
        removed = self.portfolio_db.remove_watchlist(code)
        if removed:
            self._seal()
            try:
                # Remove from DuckDB watchlist only if it isn't held as an open portfolio fund
                all_txs = self.portfolio_db.list_transactions()
                open_funds, _closed, _ = compute_open_and_closed_funds(all_txs)
                if code not in set(open_funds):
                    market_db.watchlist_remove(code)
            except Exception as exc:
                logger.debug("DuckDB watchlist prune skipped for %s: %s", code, exc)
        return {"fund_code": code, "removed": removed}

    # ------------------------------------------------------------------
    # Market query wrappers
    # ------------------------------------------------------------------

    def get_fund_meta(self, fund_code: str, *, fetch_live: bool = False) -> dict[str, Any] | None:
        return market_queries.get_fund_meta(self, fund_code, fetch_live=fetch_live)

    def enrich_tefas_details(
        self, fund_code: str, *, priority: Priority = Priority.HIGH
    ) -> dict[str, Any] | None:
        return market_queries.enrich_tefas_details(self, fund_code, priority=priority)

    def search_catalog_funds(self, query: str = "", *, limit: int = 25) -> list[dict[str, Any]]:
        return market_queries.search_catalog_funds(query, limit=limit)

    def get_fund_price_for_date(
        self, fund_code: str, tx_date: str, *, fetch_live: bool = True
    ) -> dict[str, Any]:
        return market_queries.get_fund_price_for_date(fund_code, tx_date, fetch_live=fetch_live)

    # ------------------------------------------------------------------
    # Valuation, Benchmarks, X-Ray & Alerts wrappers
    # ------------------------------------------------------------------

    def get_portfolio_summary(
        self,
        portfolio: int | str | None = None,
        *,
        as_of_date: str | None = None,
        fetch_live: bool = True,
        include_lots: bool = False,
    ) -> dict[str, Any]:
        return valuation.get_portfolio_summary(
            self,
            portfolio,
            as_of_date=as_of_date,
            fetch_live=fetch_live,
            include_lots=include_lots,
        )

    def compare_portfolio_benchmarks(
        self,
        portfolio: int | str | None = None,
        *,
        start_date: str | None = None,
        end_date: str | None = None,
        refresh: bool = False,
        fetch_live: bool = True,
        include_series: bool = False,
    ) -> dict[str, Any]:
        return valuation.compare_portfolio_benchmarks(
            self,
            portfolio,
            start_date=start_date,
            end_date=end_date,
            refresh=refresh,
            fetch_live=fetch_live,
            include_series=include_series,
        )

    def import_cpi_csv(self, csv_text_or_path: str | Path) -> dict[str, Any]:
        count = import_cpi_csv(self.portfolio_db, csv_text_or_path)
        self._seal()
        return {"series_key": "CPI_TR", "rows_imported": count}

    def get_portfolio_xray(
        self, portfolio: int | str | None = None, *, fetch_live: bool = False
    ) -> dict[str, Any]:
        return valuation.get_portfolio_xray(self, portfolio, fetch_live=fetch_live)

    def get_portfolio_scorecard(
        self,
        portfolio: int | str | None = None,
        *,
        mode: str = "net",
        fetch_live: bool = False,
    ) -> dict[str, Any]:
        from fonekstra._portfolio_scorecard import compute_portfolio_scorecard

        return compute_portfolio_scorecard(
            self, portfolio, mode=mode, fetch_live=fetch_live
        )

    def manage_ips_rules(
        self,
        portfolio: int | str,
        action: str = "list",
        *,
        rule_type: str | None = None,
        target_key: str = "",
        min_pct: float | None = None,
        target_pct: float | None = None,
        max_pct: float | None = None,
        notes: str = "",
        rule_id: int | None = None,
    ) -> dict[str, Any]:
        pf = self.resolve_portfolio(portfolio)
        pid = int(pf["id"])
        act = action.strip().lower()
        if act == "list":
            rules = self.portfolio_db.list_ips_rules(pid)
            return {"portfolio": pf["name"], "rules": rules, "count": len(rules)}
        if act in ("set", "upsert", "add"):
            if not rule_type:
                raise ValueError("rule_type is required for action='set'")
            rule = self.portfolio_db.upsert_ips_rule(
                pid,
                rule_type,
                target_key=target_key,
                min_pct=min_pct,
                target_pct=target_pct,
                max_pct=max_pct,
                notes=notes,
            )
            self._seal()
            return {"portfolio": pf["name"], "rule": rule}
        if act in ("delete", "remove"):
            if rule_id is None:
                raise ValueError("rule_id is required for action='delete'")
            removed = self.portfolio_db.delete_ips_rule(rule_id)
            if removed:
                self._seal()
            return {"portfolio": pf["name"], "rule_id": rule_id, "removed": removed}
        raise ValueError("action must be 'list', 'set', or 'delete'")

    def check_ips_compliance(
        self, portfolio: int | str, *, fetch_live: bool = False
    ) -> dict[str, Any]:
        return valuation.check_ips_compliance(self, portfolio, fetch_live=fetch_live)

    def get_portfolio_alerts(
        self,
        portfolio: int | str | None = None,
        *,
        days_back: int = 45,
        fetch_live: bool = False,
    ) -> dict[str, Any]:
        res = valuation.get_portfolio_alerts(
            self, portfolio, days_back=days_back, fetch_live=fetch_live
        )
        res["seen_ids"] = _with_older_as_seen(
            self.portfolio_db.get_seen_alerts(), res.get("recent_important") or []
        )
        return res

    def mark_alerts_seen(self, ids: list[str]) -> list[str]:
        kept = self.portfolio_db.add_seen_alerts(ids)
        self._seal()
        return kept

    # ------------------------------------------------------------------
    # Tax rules & overrides
    # ------------------------------------------------------------------

    def set_tax_override(
        self,
        fund_code: str,
        tax_rate_pct: float | None,
        *,
        portfolio: int | str | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        pid = int(self.resolve_portfolio(portfolio)["id"]) if portfolio is not None else 0
        res = self.portfolio_db.set_tax_override(
            fund_code, tax_rate_pct, portfolio_id=pid, reason=reason
        )
        self._seal()
        return res

    def list_tax_rules(self, *, portfolio: int | str | None = None) -> dict[str, Any]:
        pid = int(self.resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
        return {
            "rules": self.portfolio_db.list_tax_rules(),
            "overrides": self.portfolio_db.list_tax_overrides(portfolio_id=pid),
        }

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
        res = self.portfolio_db.upsert_tax_rule(
            rule_code,
            fund_class,
            effective_from,
            rate_pct,
            effective_to=effective_to,
            notes=notes,
        )
        self._seal()
        return res

    # ------------------------------------------------------------------
    # Decision journal (MCP agent research notes)
    # ------------------------------------------------------------------

    def manage_journal(
        self,
        action: str = "list",
        *,
        portfolio: int | str | None = None,
        title: str | None = None,
        fund_code: str | None = None,
        decision_type: str = "NOTE",
        rationale: str = "",
        entry_date: str | None = None,
        expected_review_date: str | None = None,
        entry_id: int | None = None,
        outcome_notes: str = "",
        limit: int = 50,
    ) -> dict[str, Any]:
        act = action.strip().lower()
        pid = int(self.resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
        if act == "list":
            entries = self.portfolio_db.list_journal_entries(
                portfolio_id=pid, fund_code=fund_code, limit=limit
            )
            return {"entries": entries, "count": len(entries)}
        if act == "add":
            if not title:
                raise ValueError("title is required for action='add'")
            entry = self.portfolio_db.add_journal_entry(
                title,
                portfolio_id=pid,
                entry_date=entry_date,
                fund_code=fund_code,
                decision_type=decision_type,
                rationale=rationale,
                expected_review_date=expected_review_date,
                outcome_notes=outcome_notes,
            )
            self._seal()
            return {"entry": entry}
        if act in ("update_outcome", "outcome"):
            if entry_id is None:
                raise ValueError("entry_id is required for action='update_outcome'")
            entry = self.portfolio_db.update_journal_outcome(entry_id, outcome_notes)
            if entry is not None:
                self._seal()
            return {"entry": entry, "updated": entry is not None}
        raise ValueError("action must be 'list', 'add', or 'update_outcome'")

    # ------------------------------------------------------------------
    # CSV Import / Export
    # ------------------------------------------------------------------

    def import_csv(
        self,
        csv_text_or_path: str | Path,
        *,
        default_portfolio: str = "Ana Portföy",
        dry_run: bool = False,
        dedupe: bool = True,
    ) -> dict[str, Any]:
        result = import_transactions_csv(
            self.portfolio_db,
            csv_text_or_path,
            default_portfolio=default_portfolio,
            dry_run=dry_run,
            dedupe=dedupe,
        )
        if not dry_run:
            all_txs = self.portfolio_db.list_transactions()
            open_funds, closed_funds, _ = compute_open_and_closed_funds(all_txs)
            self.hydrator.sync_open_watchlist(open_funds, closed_funds)
            self._seal()
        return result

    def export_csv(
        self,
        *,
        portfolio: int | str | None = None,
        output_path: str | Path | None = None,
    ) -> str:
        pf_name = self.resolve_portfolio(portfolio)["name"] if portfolio is not None else None
        return export_transactions_csv(
            self.portfolio_db, portfolio_name=pf_name, output_path=output_path
        )

    # ------------------------------------------------------------------
    # Portable Market Warehouse & Compact System Status
    # ------------------------------------------------------------------

    def export_market_warehouse(
        self,
        output_zip: str | Path,
        *,
        tables: list[str] | None = None,
        include_watchlist: bool = False,
    ) -> dict[str, Any]:
        return export_warehouse(output_zip, tables=tables, include_watchlist=include_watchlist)

    def import_market_warehouse(
        self,
        input_zip: str | Path,
        *,
        mode: str = "merge",
        tables: list[str] | None = None,
    ) -> dict[str, Any]:
        return import_warehouse(input_zip, mode=mode, tables=tables)

    def get_system_status(self) -> dict[str, Any]:
        """Return compact combined status of SQLite store, DuckDB counts, and CPI."""
        from fonekstra import __version__

        portfolios = self.portfolio_db.list_portfolios(include_archived=True)
        txs = self.portfolio_db.list_transactions()
        latest_cpi = self.portfolio_db.benchmark_get_latest("CPI_TR")
        raw_mkt = self.market_engine.status()
        sync_st = self.market_engine.sync.status()

        compact_mkt = {
            "db": raw_mkt.get("db"),
            "watchlist_count": len(raw_mkt.get("watchlist") or []),
            "rate_limiters": raw_mkt.get("rate_limiters"),
        }
        compact_sync = {
            "running": sync_st.get("running"),
            "current_phase": sync_st.get("current_phase"),
            "current_scope": sync_st.get("current_scope"),
            "cycles_completed": sync_st.get("cycles_completed"),
            "last_cycle_started_at": sync_st.get("last_cycle_started_at"),
            "last_cycle_finished_at": sync_st.get("last_cycle_finished_at"),
            "last_error": sync_st.get("last_error"),
        }

        return {
            "service": "fonekstra",
            "version": __version__,
            "portfolio_db": str(self.cfg.portfolio_db),
            "market_db": str(self.cfg.market_db),
            "portfolio_count": len(portfolios),
            "transaction_count": len(txs),
            "latest_cpi": (
                {"date": latest_cpi[0], "value": round(latest_cpi[1], 4)}
                if latest_cpi is not None
                else None
            ),
            "market_status": compact_mkt,
            "sync_status": compact_sync,
        }
