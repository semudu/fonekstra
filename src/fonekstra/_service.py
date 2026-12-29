"""Unified FonekstraService composing PortfolioDB (SQLite) and FonEngine (fon-mcp DuckDB)."""

from __future__ import annotations

import logging
from bisect import bisect_right
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

from fon_mcp import FonEngine, set_engine
from fon_mcp import _db as market_db
from fon_mcp import _settings as fon_mcp_settings
from fon_mcp._portable import export_warehouse, import_warehouse
from fon_mcp._settings import Settings as FonMcpSettings
from fon_mcp._tefas_utils import fetch_with_fallback, to_business_day
from fon_mcp.tools import kap as kap_tools
from fon_mcp.tools import tefas as tefas_tools

from fonekstra._benchmarks import (
    compare_vs_benchmarks,
    get_normalized_benchmark_series,
    import_cpi_csv,
)
from fonekstra._csv_io import export_transactions_csv, import_transactions_csv
from fonekstra._db import PortfolioDB
from fonekstra._fifo import classify_fund_for_tax, compute_fund_fifo
from fonekstra._hydration import PortfolioHydrator, compute_open_and_closed_funds
from fonekstra._metrics import compute_twr_series, compute_xirr
from fonekstra._settings import FonekstraSettings, get_settings
from fonekstra._xray import build_portfolio_xray, evaluate_ips_rules

logger = logging.getLogger(__name__)


class _MiniMcp:
    """Internal helper to reuse fon-mcp's battle-tested tool functions in-process."""

    def __init__(self) -> None:
        self.tools: dict[str, Any] = {}

    def tool(self, **_kw: Any):
        def _deco(fn: Any) -> Any:
            self.tools[fn.__name__] = fn
            return fn

        return _deco


class FonekstraService:
    """Core orchestrator owning personal SQLite storage and embedded ``fon-mcp`` engine."""

    def __init__(self, cfg: FonekstraSettings | None = None) -> None:
        self.cfg = cfg or get_settings()
        self.portfolio_db = PortfolioDB(
            self.cfg.portfolio_db,
            default_tax_rate_pct=self.cfg.default_tax_rate_pct,
        )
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
        self.hydrator = PortfolioHydrator(self)
        self._mini_mcp: _MiniMcp | None = None
        self._is_open = False

    def open(self) -> FonekstraService:
        if self._is_open:
            return self
        self.portfolio_db.open()
        set_engine(self.market_engine)
        self.market_engine.open()
        self._is_open = True
        return self

    def close(self) -> None:
        if not self._is_open:
            return
        try:
            self.market_engine.close()
        finally:
            self.portfolio_db.close()
            self._is_open = False

    def __enter__(self) -> FonekstraService:
        return self.open()

    def __exit__(self, *_args: object) -> None:
        self.close()

    def _market_tools(self) -> dict[str, Any]:
        if self._mini_mcp is None:
            mm = _MiniMcp()
            tefas_tools.register(mm)  # type: ignore[arg-type]
            kap_tools.register(mm)  # type: ignore[arg-type]
            self._mini_mcp = mm
        return self._mini_mcp.tools

    def _sync_fund_to_watchlist(self, fund_code: str, *, priority: int = 2) -> None:
        code = fund_code.strip().upper()
        if not code:
            return
        try:
            market_db.watchlist_add(code, priority=priority, notes="fonekstra portfolio")
            if self.market_engine.sync.is_running():
                self.market_engine.sync.wake()
        except Exception as exc:
            logger.debug("Watchlist sync skipped for %s: %s", code, exc)

    # ------------------------------------------------------------------
    # Portfolios & Transactions
    # ------------------------------------------------------------------

    def list_portfolios(self, *, include_archived: bool = False) -> list[dict[str, Any]]:
        return self.portfolio_db.list_portfolios(include_archived=include_archived)

    def create_portfolio(
        self, name: str, *, currency: str = "TRY", description: str = ""
    ) -> dict[str, Any]:
        return self.portfolio_db.create_portfolio(name, currency=currency, description=description)

    def _resolve_portfolio(self, portfolio: int | str) -> dict[str, Any]:
        pf = self.portfolio_db.get_portfolio(portfolio)
        if pf is None:
            raise ValueError(f"Portföy bulunamadı: {portfolio!r}")
        return pf

    def record_transaction(
        self,
        portfolio: int | str,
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
        pf = (
            self.portfolio_db.get_portfolio(portfolio)
            or self.portfolio_db.create_portfolio(str(portfolio))
            if isinstance(portfolio, str) and not str(portfolio).isdigit()
            else self._resolve_portfolio(portfolio)
        )
        tx = self.portfolio_db.add_transaction(
            int(pf["id"]),
            fund_code,
            tx_type,
            tx_date,
            units,
            unit_price,
            fee_tl=fee_tl,
            tax_rate_override=tax_rate_override,
            notes=notes,
            external_ref=external_ref,
        )
        self._sync_fund_to_watchlist(fund_code)
        return {**tx, "portfolio_name": pf["name"]}

    def list_transactions(
        self,
        *,
        portfolio: int | str | None = None,
        fund_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> list[dict[str, Any]]:
        pid = int(self._resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
        return self.portfolio_db.list_transactions(
            portfolio_id=pid,
            fund_code=fund_code,
            start_date=start_date,
            end_date=end_date,
        )

    def delete_transaction(self, tx_id: int) -> dict[str, Any]:
        removed = self.portfolio_db.delete_transaction(tx_id)
        return {"tx_id": int(tx_id), "removed": removed}

    # ------------------------------------------------------------------
    # Market price & metadata helpers (cache-first, optional live fetch)
    # ------------------------------------------------------------------

    def _bulk_latest_prices(self, fund_codes: list[str]) -> dict[str, float]:
        """Load latest cached prices for *fund_codes* in one DuckDB query."""
        codes = [c.strip().upper() for c in fund_codes if c.strip()]
        if not codes:
            return {}
        out: dict[str, float] = {}
        try:
            with market_db.cursor() as con:
                ph = ",".join("?" for _ in codes)
                rows = con.execute(
                    f"""
                    SELECT fund_code, price FROM (
                        SELECT fund_code, price,
                               ROW_NUMBER() OVER (PARTITION BY fund_code ORDER BY date DESC) AS rn
                        FROM price_cache
                        WHERE fund_code IN ({ph}) AND price IS NOT NULL AND price > 0
                    )
                    WHERE rn = 1
                    """,
                    codes,
                ).fetchall()
                for code, price in rows:
                    out[str(code).upper()] = float(price)
        except Exception as exc:
            logger.debug("Bulk latest price lookup failed: %s", exc)
        # Check fresh snapshot cache for any remaining codes
        for code in codes:
            if code in out:
                continue
            snap = market_db.snapshot_cache_get(code, 7 * 86400)
            if snap and snap.get("price"):
                out[code] = float(snap["price"])
        return out

    def _bulk_fund_meta(self, fund_codes: list[str]) -> dict[str, dict[str, Any]]:
        """Load fund metadata in one query, falling back to ``fund_catalog`` for titles/classes."""
        codes = [c.strip().upper() for c in fund_codes if c.strip()]
        if not codes:
            return {}
        out: dict[str, dict[str, Any]] = {}
        try:
            with market_db.cursor() as con:
                ph = ",".join("?" for _ in codes)
                rows = con.execute(
                    f"""
                    SELECT fund_code, title, category, is_equity_intensive,
                           founder, management_fee_annual, risk_value
                    FROM fund_metadata
                    WHERE fund_code IN ({ph})
                    """,
                    codes,
                ).fetchall()
                for code, title, category, is_eq, founder, mgmt_fee, risk in rows:
                    out[str(code).upper()] = {
                        "fund_code": str(code).upper(),
                        "title": title,
                        "category": category,
                        "is_equity_intensive": is_eq,
                        "founder": founder,
                        "management_fee_annual": mgmt_fee,
                        "risk_value": risk,
                    }

                missing = [c for c in codes if c not in out]
                if missing:
                    ph_m = ",".join("?" for _ in missing)
                    c_rows = con.execute(
                        f"SELECT fund_code, title, fund_type FROM fund_catalog WHERE fund_code IN ({ph_m})",
                        missing,
                    ).fetchall()
                    for code, title, ft in c_rows:
                        out[str(code).upper()] = {
                            "fund_code": str(code).upper(),
                            "title": title,
                            "fund_type": ft,
                        }
        except Exception as exc:
            logger.debug("Bulk fund meta lookup failed: %s", exc)
        return out

    def _build_bulk_price_lookup(
        self, fund_codes: list[str], end_date: str
    ) -> Callable[[str, str], float | None]:
        """Load entire price history for *fund_codes* once and return an O(log N) lookup."""
        codes = list({c.strip().upper() for c in fund_codes if c.strip()})
        series_map: dict[str, tuple[list[str], list[float]]] = {}
        if codes:
            try:
                with market_db.cursor() as con:
                    ph = ",".join("?" for _ in codes)
                    rows = con.execute(
                        f"""
                        SELECT fund_code, CAST(date AS VARCHAR) AS d, price
                        FROM price_cache
                        WHERE fund_code IN ({ph})
                          AND date <= CAST(? AS DATE)
                          AND price IS NOT NULL AND price > 0
                        ORDER BY fund_code, date ASC
                        """,
                        [*codes, end_date[:10]],
                    ).fetchall()
                tmp_dates: dict[str, list[str]] = {}
                tmp_prices: dict[str, list[float]] = {}
                for code, ds, price in rows:
                    cu = str(code).upper()
                    tmp_dates.setdefault(cu, []).append(str(ds)[:10])
                    tmp_prices.setdefault(cu, []).append(float(price))
                for cu, dlist in tmp_dates.items():
                    series_map[cu] = (dlist, tmp_prices[cu])
            except Exception as exc:
                logger.debug("Bulk price lookup build failed: %s", exc)

        def _lookup(code: str, date_str: str) -> float | None:
            pair = series_map.get(code.strip().upper())
            if not pair:
                return None
            dates, prices = pair
            idx = bisect_right(dates, date_str[:10]) - 1
            if idx >= 0:
                return prices[idx]
            return None

        return _lookup

    def _get_latest_price(self, fund_code: str, *, fetch_live: bool = True) -> float | None:
        code = fund_code.strip().upper()
        # 1. Check snapshot cache (7 days window ok as fallback price)
        snap = market_db.snapshot_cache_get(code, 7 * 86400)
        if snap and snap.get("price"):
            return float(snap["price"])

        # 2. Check DuckDB price_cache latest row
        try:
            with market_db.cursor() as con:
                row = con.execute(
                    "SELECT price FROM price_cache WHERE fund_code = ? AND price IS NOT NULL ORDER BY date DESC LIMIT 1",
                    [code],
                ).fetchone()
            if row and row[0] is not None:
                return float(row[0])
        except Exception:
            pass

        if not fetch_live:
            return None

        # 3. Live TEFAS fallback for brand-new uncached funds
        try:
            end_dt = to_business_day(date.today())
            start_dt = to_business_day(end_dt - timedelta(days=7))
            funds = fetch_with_fallback(code, start_dt, end_dt)
            if code in funds and funds[code].history:
                latest = funds[code].latest()
                if latest and latest.price:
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
                    market_db.price_cache_set(
                        code,
                        entries,
                        start_date=start_dt.isoformat(),
                        end_date=end_dt.isoformat(),
                    )
                    return float(latest.price)
        except Exception as exc:
            logger.debug("Live price fallback failed for %s: %s", code, exc)
        return None

    def _get_price_on_or_before(self, fund_code: str, date_str: str) -> float | None:
        code = fund_code.strip().upper()
        try:
            with market_db.cursor() as con:
                row = con.execute(
                    "SELECT price FROM price_cache WHERE fund_code = ? AND date <= ? AND price IS NOT NULL ORDER BY date DESC LIMIT 1",
                    [code, date_str[:10]],
                ).fetchone()
            if row and row[0] is not None:
                return float(row[0])
        except Exception:
            pass
        return None

    def _get_fund_meta(self, fund_code: str, *, fetch_live: bool = False) -> dict[str, Any] | None:
        code = fund_code.strip().upper()
        cached = market_db.fund_metadata_get(code, 30 * 86400)
        if cached is not None:
            return cached
        if not fetch_live:
            return None
        try:
            res = self._market_tools()["get_fund_profile"](code)
            return res if "error" not in res else None
        except Exception as exc:
            logger.debug("Metadata fetch failed for %s: %s", code, exc)
            return None

    # ------------------------------------------------------------------
    # Portfolio summary (FIFO Brüt/Net K/Z + XIRR)
    # ------------------------------------------------------------------

    def get_portfolio_summary(
        self,
        portfolio: int | str | None = None,
        *,
        as_of_date: str | None = None,
        fetch_live: bool = True,
        include_lots: bool = False,
    ) -> dict[str, Any]:
        """Compute portfolio valuation, FIFO gross/net P&L, estimated stopaj, and XIRR."""
        as_of_str = (as_of_date or date.today().isoformat())[:10]
        as_of_dt = date.fromisoformat(as_of_str)

        if portfolio is not None:
            pf = self._resolve_portfolio(portfolio)
            txs = self.portfolio_db.list_transactions(
                portfolio_id=int(pf["id"]), end_date=as_of_str
            )
            scope_name = pf["name"]
            scope_pid = int(pf["id"])
        else:
            txs = self.portfolio_db.list_transactions(end_date=as_of_str)
            scope_name = "Tüm Portföyler"
            scope_pid = 0

        if not txs:
            return {
                "portfolio": scope_name,
                "portfolio_id": scope_pid,
                "as_of_date": as_of_str,
                "total_cost_basis_tl": 0.0,
                "total_market_value_tl": 0.0,
                "net_cash_invested_tl": 0.0,
                "unrealized_gross_pnl_tl": 0.0,
                "unrealized_gross_return_pct": 0.0,
                "estimated_tax_tl": 0.0,
                "unrealized_net_pnl_tl": 0.0,
                "unrealized_net_return_pct": 0.0,
                "realized_gross_pnl_tl": 0.0,
                "realized_tax_tl": 0.0,
                "realized_net_pnl_tl": 0.0,
                "total_fees_tl": 0.0,
                "total_gross_pnl_tl": 0.0,
                "total_net_pnl_tl": 0.0,
                "xirr_gross_pct": None,
                "xirr_net_pct": None,
                "open_positions_count": 0,
                "closed_positions_count": 0,
                "missing_price_funds": [],
                "positions": [],
            }

        # Group by (portfolio_id, fund_code) so FIFO lots stay strictly isolated per portfolio
        groups: dict[tuple[int, str], list[dict[str, Any]]] = {}
        open_codes: set[str] = set()
        all_codes: set[str] = set()
        for tx in txs:
            code = str(tx["fund_code"]).upper()
            key = (int(tx["portfolio_id"]), code)
            groups.setdefault(key, []).append(tx)
            all_codes.add(code)

        for (_pid, code), grp_txs in groups.items():
            net_qty = sum(
                float(t["units"]) if str(t["tx_type"]).upper() == "BUY" else -float(t["units"])
                for t in grp_txs
            )
            if net_qty > 1e-6:
                open_codes.add(code)

        # Single bulk DuckDB reads (<10ms even for 100+ funds)
        price_cache_mem: dict[str, float | None] = dict(self._bulk_latest_prices(list(open_codes)))
        meta_cache_mem: dict[str, dict[str, Any] | None] = dict(
            self._bulk_fund_meta(list(all_codes))
        )

        # When fetch_live=True, ONLY hit external APIs for OPEN positions (never 90+ closed funds!)
        if fetch_live and open_codes:
            missing_open_prices = [c for c in open_codes if not price_cache_mem.get(c)]
            if len(missing_open_prices) > 1:
                try:
                    self.market_engine.sync.run_once(mode="tail")
                    price_cache_mem.update(self._bulk_latest_prices(missing_open_prices))
                except Exception as exc:
                    logger.debug("Bulk tail refresh skipped: %s", exc)
            for code in sorted(open_codes):
                if not price_cache_mem.get(code):
                    price_cache_mem[code] = self._get_latest_price(code, fetch_live=True)
                meta_existing = meta_cache_mem.get(code)
                if not meta_existing or "management_fee_annual" not in meta_existing:
                    fetched = self._get_fund_meta(code, fetch_live=True)
                    if fetched:
                        meta_cache_mem[code] = fetched

        fund_agg: dict[str, dict[str, Any]] = {}

        for (pid, code), grp_txs in groups.items():
            meta = meta_cache_mem.get(code)
            fund_class = classify_fund_for_tax(meta)

            def _resolver(
                buy_date: str,
                tx_override: float | None,
                _pid: int = pid,
                _code: str = code,
                _fc: str = fund_class,
            ) -> tuple[float, str]:
                return self.portfolio_db.resolve_tax_rate(
                    _pid, _code, buy_date, _fc, tx_override=tx_override
                )

            res = compute_fund_fifo(
                code,
                grp_txs,
                current_price=price_cache_mem.get(code) if code in open_codes else None,
                as_of_date=as_of_dt,
                tax_resolver=_resolver,
            )

            if code not in fund_agg:
                fund_agg[code] = {
                    **res,
                    "tax_class": fund_class,
                    "title": (meta or {}).get("title") or code,
                }
            else:
                agg = fund_agg[code]
                for field in (
                    "open_units",
                    "cost_basis_tl",
                    "market_value_tl",
                    "unrealized_gross_pnl_tl",
                    "estimated_tax_tl",
                    "unrealized_net_pnl_tl",
                    "realized_gross_pnl_tl",
                    "realized_tax_tl",
                    "realized_net_pnl_tl",
                    "total_fees_tl",
                    "total_net_pnl_tl",
                ):
                    agg[field] = round(float(agg[field]) + float(res[field]), 2)
                agg["avg_cost_price"] = (
                    round(agg["cost_basis_tl"] / agg["open_units"], 6)
                    if agg["open_units"] > 1e-10
                    else 0.0
                )
                agg["open_lots"].extend(res["open_lots"])
                agg["realized_events"].extend(res["realized_events"])

        positions = sorted(
            fund_agg.values(), key=lambda p: p.get("market_value_tl", 0.0), reverse=True
        )
        total_cost = round(sum(float(p["cost_basis_tl"]) for p in positions), 2)
        total_mv = round(sum(float(p["market_value_tl"]) for p in positions), 2)
        un_gross = round(sum(float(p["unrealized_gross_pnl_tl"]) for p in positions), 2)
        est_tax = round(sum(float(p["estimated_tax_tl"]) for p in positions), 2)
        un_net = round(sum(float(p["unrealized_net_pnl_tl"]) for p in positions), 2)
        re_gross = round(sum(float(p["realized_gross_pnl_tl"]) for p in positions), 2)
        re_tax = round(sum(float(p["realized_tax_tl"]) for p in positions), 2)
        re_net = round(sum(float(p["realized_net_pnl_tl"]) for p in positions), 2)
        total_fees = round(sum(float(p["total_fees_tl"]) for p in positions), 2)
        total_gross = round(un_gross + re_gross - total_fees, 2)
        total_net = round(un_net + re_net - total_fees, 2)

        open_count = sum(1 for p in positions if float(p.get("open_units") or 0) > 1e-6)
        closed_count = len(positions) - open_count
        missing_price_funds = sorted(
            str(p["fund_code"])
            for p in positions
            if float(p.get("open_units") or 0) > 1e-6 and not p.get("price_available")
        )

        for p in positions:
            p["weight_pct"] = (
                round(float(p["market_value_tl"]) / total_mv * 100.0, 2) if total_mv > 0 else 0.0
            )
            if not include_lots:
                p.pop("open_lots", None)
                p.pop("realized_events", None)

        # Compute XIRR & net cash invested
        cashflows_gross: list[tuple[date, float]] = []
        net_cash_invested = 0.0
        for tx in txs:
            dt = date.fromisoformat(str(tx["tx_date"])[:10])
            amt = float(tx["units"]) * float(tx["unit_price"])
            fee = float(tx.get("fee_tl") or 0.0)
            if str(tx["tx_type"]).upper() == "BUY":
                cashflows_gross.append((dt, -(amt + fee)))
                net_cash_invested += amt + fee
            else:
                cashflows_gross.append((dt, amt - fee))
                net_cash_invested -= amt - fee
        cashflows_net = list(cashflows_gross)
        if total_mv > 0:
            cashflows_gross.append((as_of_dt, total_mv))
            cashflows_net.append((as_of_dt, max(0.0, total_mv - est_tax)))

        return {
            "portfolio": scope_name,
            "portfolio_id": scope_pid,
            "as_of_date": as_of_str,
            "total_cost_basis_tl": total_cost,
            "total_market_value_tl": total_mv,
            "net_cash_invested_tl": round(net_cash_invested, 2),
            "unrealized_gross_pnl_tl": un_gross,
            "unrealized_gross_return_pct": round(un_gross / total_cost * 100.0, 2)
            if total_cost > 0
            else 0.0,
            "estimated_tax_tl": est_tax,
            "unrealized_net_pnl_tl": un_net,
            "unrealized_net_return_pct": round(un_net / total_cost * 100.0, 2)
            if total_cost > 0
            else 0.0,
            "realized_gross_pnl_tl": re_gross,
            "realized_tax_tl": re_tax,
            "realized_net_pnl_tl": re_net,
            "total_fees_tl": total_fees,
            "total_gross_pnl_tl": total_gross,
            "total_net_pnl_tl": total_net,
            "xirr_gross_pct": compute_xirr(cashflows_gross),
            "xirr_net_pct": compute_xirr(cashflows_net),
            "open_positions_count": open_count,
            "closed_positions_count": closed_count,
            "missing_price_funds": missing_price_funds,
            "positions": positions,
        }

    # ------------------------------------------------------------------
    # 5-Way Benchmarks
    # ------------------------------------------------------------------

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
        txs = self.list_transactions(portfolio=portfolio)
        if not txs:
            return {"error": "Kıyaslama için portföyde en az 1 işlem bulunmalıdır."}

        earliest_tx_date = str(txs[0]["tx_date"])[:10]
        s_date = (start_date or earliest_tx_date)[:10]
        e_date = (end_date or date.today().isoformat())[:10]

        held_codes = list({str(t["fund_code"]).upper() for t in txs})
        bulk_lookup = self._build_bulk_price_lookup(held_codes, e_date)
        twr = compute_twr_series(txs, bulk_lookup, s_date, e_date)
        summary = self.get_portfolio_summary(portfolio, as_of_date=e_date, fetch_live=fetch_live)

        gross_pct = (
            twr["twr_return_pct"]
            if twr["points"] and abs(twr["twr_return_pct"]) > 0
            else summary["unrealized_gross_return_pct"]
        )
        net_pct = (
            summary["unrealized_net_return_pct"]
            if not twr["points"]
            else gross_pct
            - max(
                0.0, summary["unrealized_gross_return_pct"] - summary["unrealized_net_return_pct"]
            )
        )

        # When refreshing benchmarks, always fetch back to portfolio's earliest tx date
        if refresh:
            from fonekstra._benchmarks import sync_benchmarks

            sync_benchmarks(
                self.portfolio_db,
                min(s_date, earliest_tx_date),
                e_date,
                evds_api_key=self.cfg.evds_api_key,
            )

        comp = compare_vs_benchmarks(
            self.portfolio_db,
            portfolio_gross_return_pct=gross_pct,
            portfolio_net_return_pct=net_pct,
            start_date=s_date,
            end_date=e_date,
            refresh=False,
            evds_api_key=self.cfg.evds_api_key,
        )
        comp["portfolio"] = summary["portfolio"]
        comp["twr_max_drawdown_pct"] = twr["max_drawdown_pct"]
        comp["twr_annualized_volatility_pct"] = twr["annualized_volatility_pct"]
        if include_series:
            peak = 0.0
            pf_series: list[dict[str, Any]] = []
            for pt in twr["points"]:
                idx_val = float(pt["twr_index"])
                if idx_val > peak:
                    peak = idx_val
                dd = round((idx_val - peak) / peak * 100.0, 2) if peak > 0 else 0.0
                pf_series.append(
                    {
                        "date": pt["date"],
                        "value_tl": pt["value_tl"],
                        "index": idx_val,
                        "drawdown_pct": dd,
                    }
                )
            comp["portfolio_series"] = pf_series
            comp["benchmark_series"] = get_normalized_benchmark_series(
                self.portfolio_db, s_date, e_date
            )
        return comp

    def import_cpi_csv(self, csv_text_or_path: str | Path) -> dict[str, Any]:
        count = import_cpi_csv(self.portfolio_db, csv_text_or_path)
        return {"series_key": "CPI_TR", "rows_imported": count}

    # ------------------------------------------------------------------
    # X-Ray & IPS Strategy
    # ------------------------------------------------------------------

    def get_portfolio_xray(
        self,
        portfolio: int | str | None = None,
        *,
        fetch_live: bool = False,
    ) -> dict[str, Any]:
        summary = self.get_portfolio_summary(portfolio, fetch_live=fetch_live)
        open_pos = [p for p in summary["positions"] if p.get("market_value_tl", 0) > 0]
        holdings_by_fund: dict[str, list[dict[str, Any]]] = {}
        metadata_by_fund: dict[str, dict[str, Any]] = {}
        expenses_by_fund: dict[str, dict[str, Any]] = {}

        mt = self._market_tools() if fetch_live else {}
        for p in open_pos:
            code = str(p["fund_code"]).upper()
            hr = market_db.holdings_report_latest(code)
            if hr is None and fetch_live:
                try:
                    hr = mt["get_fund_holdings"](code)
                except Exception:
                    hr = None
            if hr and hr.get("holdings"):
                holdings_by_fund[code] = hr["holdings"]

            meta = self._get_fund_meta(code, fetch_live=fetch_live)
            if meta:
                metadata_by_fund[code] = meta

            if fetch_live:
                try:
                    exp = mt["get_fund_expenses"](code)
                    if "error" not in exp:
                        expenses_by_fund[code] = exp
                except Exception:
                    pass

        xray = build_portfolio_xray(open_pos, holdings_by_fund, metadata_by_fund, expenses_by_fund)
        xray["portfolio"] = summary["portfolio"]
        return xray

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
        pf = self._resolve_portfolio(portfolio)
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
            return {"portfolio": pf["name"], "rule": rule}
        if act in ("delete", "remove"):
            if rule_id is None:
                raise ValueError("rule_id is required for action='delete'")
            removed = self.portfolio_db.delete_ips_rule(rule_id)
            return {"portfolio": pf["name"], "rule_id": rule_id, "removed": removed}
        raise ValueError("action must be 'list', 'set', or 'delete'")

    def check_ips_compliance(
        self, portfolio: int | str, *, fetch_live: bool = False
    ) -> dict[str, Any]:
        pf = self._resolve_portfolio(portfolio)
        rules = self.portfolio_db.list_ips_rules(int(pf["id"]))
        summary = self.get_portfolio_summary(int(pf["id"]), fetch_live=fetch_live)
        xray = self.get_portfolio_xray(int(pf["id"]), fetch_live=fetch_live)
        report = evaluate_ips_rules(rules, summary, xray)
        report["portfolio"] = pf["name"]
        return report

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
        pid = int(self._resolve_portfolio(portfolio)["id"]) if portfolio is not None else 0
        return self.portfolio_db.set_tax_override(
            fund_code, tax_rate_pct, portfolio_id=pid, reason=reason
        )

    def list_tax_rules(self, *, portfolio: int | str | None = None) -> dict[str, Any]:
        pid = int(self._resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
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
        return self.portfolio_db.upsert_tax_rule(
            rule_code,
            fund_class,
            effective_from,
            rate_pct,
            effective_to=effective_to,
            notes=notes,
        )

    # ------------------------------------------------------------------
    # Decision journal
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
        pid = int(self._resolve_portfolio(portfolio)["id"]) if portfolio is not None else None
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
            return {"entry": entry}
        if act in ("update_outcome", "outcome"):
            if entry_id is None:
                raise ValueError("entry_id is required for action='update_outcome'")
            entry = self.portfolio_db.update_journal_outcome(entry_id, outcome_notes)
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
            self.hydrator._sync_open_watchlist(open_funds, closed_funds)
        return result

    def export_csv(
        self,
        *,
        portfolio: int | str | None = None,
        output_path: str | Path | None = None,
    ) -> str:
        pf_name = self._resolve_portfolio(portfolio)["name"] if portfolio is not None else None
        return export_transactions_csv(
            self.portfolio_db, portfolio_name=pf_name, output_path=output_path
        )

    # ------------------------------------------------------------------
    # Alerts & Portable Market Warehouse
    # ------------------------------------------------------------------

    def get_portfolio_alerts(
        self, portfolio: int | str | None = None, *, days_back: int = 30
    ) -> dict[str, Any]:
        """Collect upcoming KAP filings and high-signal recent disclosures for held funds."""
        funds = self.portfolio_db.active_fund_codes(
            portfolio_id=int(self._resolve_portfolio(portfolio)["id"])
            if portfolio is not None
            else None
        )
        if not funds:
            return {"funds": [], "expected": [], "recent_important": []}

        mt = self._market_tools()
        end_dt = date.today()
        start_dt = end_dt - timedelta(days=days_back)

        expected: list[dict[str, Any]] = []
        recent_important: list[dict[str, Any]] = []

        try:
            exp_res = mt["get_expected_disclosures"](funds)
            expected = exp_res.get("items", [])
        except Exception as exc:
            logger.warning("Expected disclosures fetch failed: %s", exc)

        for code in funds[:10]:
            try:
                disc_res = mt["get_fund_disclosures"](
                    code,
                    start_dt.isoformat(),
                    end_dt.isoformat(),
                    important_only=True,
                )
                for d in disc_res.get("disclosures", [])[:5]:
                    recent_important.append(d)
            except Exception as exc:
                logger.debug("Alert disclosure fetch skipped for %s: %s", code, exc)

        recent_important.sort(key=lambda d: d.get("publish_datetime", ""), reverse=True)
        return {
            "funds": funds,
            "expected": expected[:20],
            "recent_important": recent_important[:25],
        }

    def export_market_warehouse(
        self,
        output_zip: str | Path,
        *,
        tables: list[str] | None = None,
        include_watchlist: bool = False,
    ) -> dict[str, Any]:
        """Export public DuckDB market warehouse (zero personal portfolio data)."""
        return export_warehouse(output_zip, tables=tables, include_watchlist=include_watchlist)

    def import_market_warehouse(
        self,
        input_zip: str | Path,
        *,
        mode: str = "merge",
        tables: list[str] | None = None,
    ) -> dict[str, Any]:
        """Import portable market warehouse Parquet ZIP into embedded DuckDB."""
        return import_warehouse(input_zip, mode=mode, tables=tables)

    def get_system_status(self) -> dict[str, Any]:
        """Return combined status of personal SQLite store, embedded fon-mcp warehouse, and CPI."""
        from fonekstra import __version__

        portfolios = self.portfolio_db.list_portfolios(include_archived=True)
        txs = self.portfolio_db.list_transactions()
        latest_cpi = self.portfolio_db.benchmark_get_on_or_before("CPI_TR", "2099-12-31")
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
            "market_status": self.market_engine.status(),
            "sync_status": self.market_engine.sync.status(),
        }

    def search_catalog_funds(self, query: str = "", *, limit: int = 25) -> list[dict[str, Any]]:
        """Instant local search over ``fund_catalog`` + ``fund_metadata`` in DuckDB."""
        q = query.strip().upper()
        lim = max(1, min(int(limit), 100))
        try:
            with market_db.cursor() as con:
                if q:
                    rows = con.execute(
                        """
                        SELECT c.fund_code,
                               COALESCE(m.title, c.title) AS title,
                               c.fund_type,
                               c.price,
                               CAST(c.latest_date AS VARCHAR) AS latest_date,
                               c.portfolio_size,
                               m.founder,
                               m.management_fee_annual,
                               m.risk_value
                        FROM fund_catalog c
                        LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                        WHERE UPPER(c.fund_code) LIKE ?
                           OR UPPER(COALESCE(m.title, c.title)) LIKE ?
                           OR UPPER(COALESCE(m.founder, '')) LIKE ?
                        ORDER BY
                            CASE WHEN UPPER(c.fund_code) = ? THEN 0
                                 WHEN UPPER(c.fund_code) LIKE ? THEN 1
                                 ELSE 2 END,
                            COALESCE(c.portfolio_size, 0) DESC
                        LIMIT ?
                        """,
                        [f"%{q}%", f"%{q}%", f"%{q}%", q, f"{q}%", lim],
                    ).fetchall()
                else:
                    rows = con.execute(
                        """
                        SELECT c.fund_code,
                               COALESCE(m.title, c.title) AS title,
                               c.fund_type,
                               c.price,
                               CAST(c.latest_date AS VARCHAR) AS latest_date,
                               c.portfolio_size,
                               m.founder,
                               m.management_fee_annual,
                               m.risk_value
                        FROM fund_catalog c
                        LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                        ORDER BY COALESCE(c.portfolio_size, 0) DESC
                        LIMIT ?
                        """,
                        [lim],
                    ).fetchall()
            return [
                {
                    "fund_code": str(r[0]).upper(),
                    "title": str(r[1] or r[0]),
                    "fund_type": str(r[2] or "YAT"),
                    "price": float(r[3]) if r[3] is not None else None,
                    "latest_date": str(r[4])[:10] if r[4] else None,
                    "portfolio_size": float(r[5]) if r[5] is not None else None,
                    "founder": str(r[6]) if r[6] else None,
                    "management_fee_annual": float(r[7]) if r[7] is not None else None,
                    "risk_value": int(r[8]) if r[8] is not None else None,
                }
                for r in rows
            ]
        except Exception as exc:
            logger.debug("Catalog search failed: %s", exc)
            return []

    def get_fund_price_for_date(
        self, fund_code: str, tx_date: str, *, fetch_live: bool = True
    ) -> dict[str, Any]:
        """Lookup TEFAS unit price for *fund_code* on or immediately before *tx_date*."""
        code = fund_code.strip().upper()
        req_str = tx_date.strip()[:10]
        req_dt = date.fromisoformat(req_str)
        min_dt = (req_dt - timedelta(days=10)).isoformat()

        def _query_db() -> tuple[str, float] | None:
            try:
                with market_db.cursor() as con:
                    row = con.execute(
                        """
                        SELECT CAST(date AS VARCHAR), price
                        FROM price_cache
                        WHERE fund_code = ?
                          AND date <= CAST(? AS DATE)
                          AND date >= CAST(? AS DATE)
                          AND price IS NOT NULL AND price > 0
                        ORDER BY date DESC
                        LIMIT 1
                        """,
                        [code, req_str, min_dt],
                    ).fetchone()
                if row and row[1] is not None:
                    return str(row[0])[:10], float(row[1])
            except Exception:
                pass
            return None

        hit = _query_db()
        if hit is not None:
            return {
                "fund_code": code,
                "requested_date": req_str,
                "price_date": hit[0],
                "price": hit[1],
                "source": "cache",
            }

        if fetch_live:
            try:
                end_dt = to_business_day(min(req_dt, date.today()))
                start_dt = to_business_day(end_dt - timedelta(days=10))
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
                    market_db.price_cache_set(
                        code,
                        entries,
                        start_date=start_dt.isoformat(),
                        end_date=end_dt.isoformat(),
                    )
                    hit = _query_db()
                    if hit is not None:
                        return {
                            "fund_code": code,
                            "requested_date": req_str,
                            "price_date": hit[0],
                            "price": hit[1],
                            "source": "tefas_live",
                        }
            except Exception as exc:
                logger.debug(
                    "Live price-for-date lookup failed for %s @ %s: %s", code, req_str, exc
                )

        return {
            "fund_code": code,
            "requested_date": req_str,
            "price_date": None,
            "price": None,
            "source": "not_found",
        }
