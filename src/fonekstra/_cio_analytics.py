"""CIO-grade portfolio analytics: Market Overview, Fund Dossier, What-If Rebalance & Stress Testing."""

from __future__ import annotations

import logging
import math
import statistics
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

from fonekstra._discovery import get_fund_flows, get_new_funds
from fonekstra._fund_classifier import CATEGORY_DEFINITIONS
from fonekstra._screener import get_fund_detail, load_universe
from fonekstra._tools_engine import backtest_portfolio
from fonekstra._xray import build_portfolio_xray, evaluate_ips_rules

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_MACRO_KEYS = ("CPI_TR", "GOLD_TRY", "USD_TRY", "EUR_TRY", "BIST100")


def get_market_overview(
    service: FonekstraService,
    *,
    scope: str = "YAT",
    top_n: int = 5,
) -> dict[str, Any]:
    """Return a single-call CIO market regime snapshot (macro, categories, flows, new & top funds)."""
    eff_scope = (scope or "YAT").strip().upper()
    eff_n = max(3, min(int(top_n), 20))

    uni = load_universe()
    ref_str = str(uni.get("as_of_date") or date.today().isoformat())
    ref_dt = date.fromisoformat(ref_str)
    start_1y = (ref_dt - timedelta(days=365)).isoformat()

    active_funds = [
        f
        for f in uni.get("funds", [])
        if not f.get("is_liquidated")
        and (eff_scope == "ALL" or str(f.get("fund_type")).upper() == eff_scope)
    ]
    total_aum = sum(float(f.get("portfolio_size") or 0.0) for f in active_funds)

    # 1Y macro benchmark returns
    macro_1y: dict[str, float | None] = {}
    if not service.security.is_locked():
        for key in _MACRO_KEYS:
            try:
                e_pt = service.portfolio_db.benchmark_get_on_or_before(key, ref_str)
                s_pt = service.portfolio_db.benchmark_get_on_or_before(key, start_1y)
                macro_1y[key] = (
                    round((e_pt[1] / s_pt[1] - 1.0) * 100.0, 2)
                    if e_pt and s_pt and s_pt[1] > 0
                    else None
                )
            except Exception:
                macro_1y[key] = None

    # Category summary
    by_cat: dict[str, list[dict[str, Any]]] = {}
    for f in active_funds:
        by_cat.setdefault(str(f.get("category") or "diger"), []).append(f)

    categories_out: list[dict[str, Any]] = []
    for key, label, _color in CATEGORY_DEFINITIONS:
        grp = by_cat.get(key)
        if not grp:
            continue
        r1y = [float(x["ret_1y"]) for x in grp if x.get("ret_1y") is not None]
        r1m = [float(x["ret_1m"]) for x in grp if x.get("ret_1m") is not None]
        cat_aum = sum(float(x.get("portfolio_size") or 0.0) for x in grp)
        scored = [x for x in grp if x.get("score") is not None]
        scored.sort(key=lambda x: (int(x["score"]), float(x.get("portfolio_size") or 0.0)), reverse=True)
        top_f = scored[0] if scored else None
        categories_out.append(
            {
                "category": key,
                "category_label": label,
                "fund_count": len(grp),
                "total_aum_tl": round(cat_aum, 2),
                "median_ret_1y": round(float(statistics.median(r1y)), 2) if r1y else None,
                "median_ret_1m": round(float(statistics.median(r1m)), 2) if r1m else None,
                "top_scored_fund": (
                    {
                        "fund_code": top_f["fund_code"],
                        "title": top_f["title"],
                        "score": top_f["score"],
                        "ret_1y": top_f["ret_1y"],
                        "risk_value": top_f["risk_value"],
                    }
                    if top_f
                    else None
                ),
            }
        )
    categories_out.sort(key=lambda x: x["total_aum_tl"], reverse=True)

    # Top scored overall (liquid funds with >= 100M TL AUM if available, else all scored)
    liquid_scored = [
        f
        for f in active_funds
        if f.get("score") is not None and float(f.get("portfolio_size") or 0.0) >= 100_000_000.0
    ]
    if len(liquid_scored) < eff_n:
        liquid_scored = [f for f in active_funds if f.get("score") is not None]
    liquid_scored.sort(
        key=lambda f: (int(f["score"]), float(f.get("ret_1y") or -999.0)), reverse=True
    )
    top_scored = [
        {
            "fund_code": f["fund_code"],
            "title": f["title"],
            "category_label": f["category_label"],
            "founder": f["founder"],
            "score": f["score"],
            "ret_1y": f["ret_1y"],
            "volatility_1y": f["volatility_1y"],
            "max_drawdown_1y": f["max_drawdown_1y"],
            "risk_value": f["risk_value"],
            "portfolio_size": f["portfolio_size"],
        }
        for f in liquid_scored[:eff_n]
    ]

    ft_arg = None if eff_scope == "ALL" else eff_scope
    flows = get_fund_flows(days=30, fund_type=ft_arg, direction="all", limit=eff_n)
    new_f = get_new_funds(days=90, fund_type=ft_arg, limit=eff_n)

    return {
        "as_of_date": ref_str,
        "scope": eff_scope,
        "active_funds_count": len(active_funds),
        "total_aum_tl": round(total_aum, 2),
        "macro_1y_returns_pct": macro_1y,
        "categories": categories_out,
        "top_scored_overall": top_scored,
        "flow_summary_30d": flows.get("summary"),
        "top_inflows_30d": flows.get("top_inflows", [])[:eff_n],
        "top_outflows_30d": flows.get("top_outflows", [])[:eff_n],
        "new_funds_90d": [
            {
                "fund_code": x["fund_code"],
                "title": x["title"],
                "category_label": x["category_label"],
                "first_date": x["first_date"],
                "ret_since_launch": x["ret_since_launch"],
                "portfolio_size": x["portfolio_size"],
            }
            for x in new_f.get("items", [])[:eff_n]
        ],
    }


def get_fund_full_dossier(
    service: FonekstraService,
    fund_code: str,
    *,
    include_disclosures: bool = True,
    fetch_live: bool = False,
) -> dict[str, Any]:
    """Return a compact, high-signal investment committee dossier for one fund in a single call."""
    detail = get_fund_detail(service, fund_code, fetch_live=fetch_live)
    code = detail["fund_code"]
    hist = detail.get("history") or []

    hr = detail.get("holdings_report")
    compact_holdings = None
    if isinstance(hr, dict) and hr.get("holdings"):
        compact_holdings = {
            "report_date": hr.get("report_date"),
            "sum_weight_pct": hr.get("sum_weight_pct"),
            "confidence": hr.get("confidence"),
            "total_items": len(hr["holdings"]),
            "top_holdings": hr["holdings"][:25],
            "exited_holdings": (hr.get("exited_holdings") or [])[:10],
        }

    hh_summary = [
        {
            "report_date": rep.get("report_date"),
            "item_count": rep.get("item_count"),
            "sum_weight_pct": rep.get("sum_weight_pct"),
        }
        for rep in (detail.get("holdings_history") or [])
    ]

    disclosures: list[dict[str, Any]] = []
    if include_disclosures:
        try:
            with market_db.cursor() as con:
                d_rows = con.execute(
                    """
                    SELECT CAST(publish_date AS VARCHAR), subject, summary, url
                    FROM disclosure_fts
                    WHERE UPPER(fund_code) = ?
                    ORDER BY publish_date DESC
                    LIMIT 5
                    """,
                    [code],
                ).fetchall()
            disclosures = [
                {
                    "publish_date": str(r[0])[:10] if r[0] else None,
                    "subject": r[1],
                    "summary": str(r[2] or "")[:240],
                    "url": r[3],
                }
                for r in d_rows
            ]
        except Exception as exc:
            logger.debug("Disclosure lookup skipped for %s: %s", code, exc)

    cf = detail.get("cash_flow") or {}
    return {
        "fund_code": code,
        "title": detail.get("title"),
        "fund_type": detail.get("fund_type"),
        "category": detail.get("category"),
        "category_label": detail.get("category_label"),
        "founder": detail.get("founder"),
        "risk_value": detail.get("risk_value"),
        "risk_source": detail.get("risk_source"),
        "stopaj_bucket": detail.get("stopaj_bucket"),
        "is_watchlisted": detail.get("is_watchlisted"),
        "history_span": {
            "points": len(hist),
            "start_date": hist[0]["date"] if hist else None,
            "end_date": hist[-1]["date"] if hist else None,
        },
        "metrics": detail.get("metrics"),
        "scorecard": detail.get("scorecard"),
        "cash_flow": {
            "summary": cf.get("summary"),
            "recent_months": (cf.get("monthly") or [])[-12:],
        },
        "allocation_date": detail.get("allocation_date"),
        "allocation_named": detail.get("allocation_named"),
        "allocation_history_12m": detail.get("allocation_history"),
        "profile": detail.get("profile"),
        "holdings": compact_holdings,
        "holdings_history_summary": hh_summary,
        "recent_disclosures": disclosures,
        "user_transactions_count": len(detail.get("user_transactions") or []),
    }


def _simulate_fifo_sell_tax(open_lots: list[dict[str, Any]], sell_tl: float) -> tuple[float, float]:
    """Simulate consuming FIFO open lots for *sell_tl* TL -> ``(realized_gain_tl, stopaj_tax_tl)``."""
    rem_tl = max(0.0, float(sell_tl))
    total_gain = 0.0
    total_tax = 0.0
    for lot in open_lots:
        if rem_tl <= 1e-6:
            break
        lot_mv = float(lot.get("market_value_tl") or 0.0)
        if lot_mv <= 1e-6:
            continue
        frac = min(1.0, rem_tl / lot_mv)
        lot_gain = float(lot.get("gross_pnl_tl") or 0.0) * frac
        lot_tax = float(lot.get("estimated_tax_tl") or 0.0) * frac
        total_gain += lot_gain
        total_tax += lot_tax
        rem_tl -= lot_mv * frac
    return round(total_gain, 2), round(total_tax, 2)


def simulate_what_if_rebalance(
    service: FonekstraService,
    *,
    portfolio: int | str | None = None,
    target_weights: dict[str, float] | None = None,
    trades: list[dict[str, Any]] | None = None,
    backtest_days: int = 365,
) -> dict[str, Any]:
    """Simulate rebalancing a portfolio: exact FIFO stopaj tax bill, before/after X-Ray, IPS & backtest."""
    summary = service.get_portfolio_summary(portfolio, fetch_live=False, include_lots=True)
    open_positions = [p for p in summary.get("positions", []) if float(p.get("market_value_tl") or 0) > 0]
    total_mv = float(summary.get("total_market_value_tl") or 0.0)
    if total_mv <= 0 or not open_positions:
        raise ValueError("Simülasyon için portföyde en az 1 açık pozisyon bulunmalıdır.")

    pos_by_code = {str(p["fund_code"]).upper(): p for p in open_positions}
    current_tl_map = {c: float(p["market_value_tl"]) for c, p in pos_by_code.items()}

    if not target_weights and not trades:
        raise ValueError("target_weights veya trades parametrelerinden en az biri verilmelidir.")

    target_tl_map: dict[str, float] = {}
    if target_weights:
        cleaned: dict[str, float] = {}
        for k, v in target_weights.items():
            cu = str(k).strip().upper()
            wv = float(v)
            if cu and wv > 0:
                cleaned[cu] = cleaned.get(cu, 0.0) + wv
        w_sum = sum(cleaned.values())
        if w_sum <= 0:
            raise ValueError("target_weights pozitif ağırlıklar içermelidir.")
        for cu, wv in cleaned.items():
            target_tl_map[cu] = round(total_mv * (wv / w_sum), 2)
    else:
        target_tl_map = dict(current_tl_map)
        for tr in trades or []:
            cu = str(tr.get("fund_code") or "").strip().upper()
            act = str(tr.get("action") or "").strip().upper()
            if not cu or act not in {"BUY", "SELL"}:
                continue
            cur_v = target_tl_map.get(cu, 0.0)
            if tr.get("pct_of_position") is not None and act == "SELL":
                delta = cur_v * max(0.0, min(100.0, float(tr["pct_of_position"]))) / 100.0
            else:
                delta = max(0.0, float(tr.get("amount_tl") or 0.0))
            if act == "SELL":
                target_tl_map[cu] = max(0.0, round(cur_v - delta, 2))
            else:
                target_tl_map[cu] = round(cur_v + delta, 2)
        target_tl_map = {c: v for c, v in target_tl_map.items() if v > 1.0}

    all_codes = sorted(set(current_tl_map.keys()) | set(target_tl_map.keys()))
    new_total_mv = sum(target_tl_map.values())

    trade_plan: list[dict[str, Any]] = []
    total_sell_tl = 0.0
    total_buy_tl = 0.0
    total_realized_gain = 0.0
    total_stopaj_tax = 0.0

    for code in all_codes:
        cur_tl = current_tl_map.get(code, 0.0)
        tgt_tl = target_tl_map.get(code, 0.0)
        delta_tl = round(tgt_tl - cur_tl, 2)
        cur_w = round(cur_tl / total_mv * 100.0, 2) if total_mv > 0 else 0.0
        tgt_w = round(tgt_tl / new_total_mv * 100.0, 2) if new_total_mv > 0 else 0.0
        action = "HOLD"
        est_gain = 0.0
        est_tax = 0.0
        if delta_tl < -1.0:
            action = "SELL"
            sell_amt = abs(delta_tl)
            total_sell_tl += sell_amt
            lots = pos_by_code.get(code, {}).get("open_lots") or []
            est_gain, est_tax = _simulate_fifo_sell_tax(lots, sell_amt)
            total_realized_gain += est_gain
            total_stopaj_tax += est_tax
        elif delta_tl > 1.0:
            action = "BUY"
            total_buy_tl += delta_tl

        trade_plan.append(
            {
                "fund_code": code,
                "action": action,
                "current_tl": round(cur_tl, 2),
                "target_tl": round(tgt_tl, 2),
                "delta_tl": delta_tl,
                "current_weight_pct": cur_w,
                "target_weight_pct": tgt_w,
                "estimated_realized_gain_tl": est_gain,
                "estimated_stopaj_tax_tl": est_tax,
            }
        )
    trade_plan.sort(key=lambda x: abs(x["delta_tl"]), reverse=True)

    # Before & After X-Ray comparison
    holdings_by_fund: dict[str, list[dict[str, Any]]] = {}
    metadata_by_fund: dict[str, dict[str, Any]] = {}
    expenses_by_fund: dict[str, dict[str, Any]] = {}
    for code in all_codes:
        hr = market_db.holdings_report_latest(code)
        if hr and hr.get("holdings"):
            holdings_by_fund[code] = hr["holdings"]
        meta = service.get_fund_meta(code, fetch_live=False)
        if meta:
            metadata_by_fund[code] = meta

    xray_before = build_portfolio_xray(open_positions, holdings_by_fund, metadata_by_fund, expenses_by_fund)
    proposed_positions = [
        {"fund_code": c, "market_value_tl": v}
        for c, v in target_tl_map.items()
        if v > 1.0
    ]
    xray_after = build_portfolio_xray(proposed_positions, holdings_by_fund, metadata_by_fund, expenses_by_fund)

    def _compact_xray(xr: dict[str, Any]) -> dict[str, Any]:
        pairs = xr.get("pairs") or []
        max_ov = max((float(p.get("overlap_pct") or 0.0) for p in pairs), default=0.0)
        return {
            "holdings_covered_pct": xr.get("holdings_covered_pct"),
            "weighted_management_fee_pct": (xr.get("cost_analysis") or {}).get("weighted_management_fee_pct"),
            "estimated_annual_cost_tl": (xr.get("cost_analysis") or {}).get("estimated_annual_cost_tl"),
            "max_pair_overlap_pct": round(max_ov, 2),
            "asset_class_exposure": xr.get("asset_class_exposure"),
            "founder_concentration": xr.get("founder_concentration"),
            "top_5_instruments": (xr.get("top_instruments") or [])[:5],
        }

    # Optional IPS before/after comparison
    ips_comparison: dict[str, Any] | None = None
    if portfolio is not None and not service.security.is_locked():
        try:
            pf = service.resolve_portfolio(portfolio)
            rules = service.portfolio_db.list_ips_rules(int(pf["id"]))
            if rules:
                ips_b = evaluate_ips_rules(rules, summary, xray_before)
                after_summary = {**summary, "total_market_value_tl": new_total_mv}
                ips_a = evaluate_ips_rules(rules, after_summary, xray_after)
                ips_comparison = {
                    "breaches_before": ips_b["breaches"],
                    "breaches_after": ips_a["breaches"],
                    "all_compliant_after": ips_a["all_compliant"],
                    "checks_after": ips_a["checks"],
                }
        except Exception as exc:
            logger.debug("What-if IPS comparison skipped: %s", exc)

    # Historical backtest comparison (before vs after weights)
    eff_days = max(60, min(int(backtest_days), 1825))
    end_dt = date.today().isoformat()
    start_dt = (date.today() - timedelta(days=eff_days)).isoformat()
    pdb = None if service.security.is_locked() else service.portfolio_db

    def _run_bt(w_map: dict[str, float]) -> dict[str, Any] | None:
        tot = sum(w_map.values())
        if tot <= 0:
            return None
        allocs = [
            {"fund_code": c, "weight_pct": v / tot * 100.0}
            for c, v in sorted(w_map.items(), key=lambda kv: kv[1], reverse=True)[:10]
            if v > 0
        ]
        try:
            bt = backtest_portfolio(pdb, allocs, start_dt, end_dt, initial_capital_tl=100_000.0)
            return {
                "start_date": bt["start_date"],
                "end_date": bt["end_date"],
                "total_return_pct": bt["total_return_pct"],
                "cagr_pct": bt["cagr_pct"],
                "real_return_pct": bt["real_return_pct"],
                "volatility_pct": bt["volatility_pct"],
                "max_drawdown_pct": bt["max_drawdown_pct"],
                "sharpe": bt["sharpe"],
            }
        except Exception as exc:
            return {"error": str(exc)}

    return {
        "portfolio": summary.get("portfolio"),
        "current_market_value_tl": round(total_mv, 2),
        "target_market_value_tl": round(new_total_mv, 2),
        "net_new_cash_required_tl": round(total_buy_tl - (total_sell_tl - total_stopaj_tax), 2),
        "tax_impact": {
            "total_sell_tl": round(total_sell_tl, 2),
            "total_buy_tl": round(total_buy_tl, 2),
            "total_realized_gain_tl": round(total_realized_gain, 2),
            "total_estimated_stopaj_tl": round(total_stopaj_tax, 2),
            "effective_tax_drag_pct": (
                round(total_stopaj_tax / total_mv * 100.0, 3) if total_mv > 0 else 0.0
            ),
        },
        "trades": trade_plan,
        "xray_comparison": {
            "before": _compact_xray(xray_before),
            "after": _compact_xray(xray_after),
        },
        "ips_comparison": ips_comparison,
        "backtest_comparison": {
            "window_days": eff_days,
            "before": _run_bt(current_tl_map),
            "after": _run_bt(target_tl_map),
        },
    }


_DEFAULT_SCENARIOS: dict[str, dict[str, Any]] = {
    "usd_up_20pct": {
        "label": "USD/TRY +%20 Kur Şoku",
        "weights": {
            "equity_foreign": 0.20,
            "eurobond": 0.20,
            "fx_cash": 0.20,
            "precious_metal": 0.20,
            "gold": 0.20,
            "equity_domestic": -0.05,
        },
    },
    "bist_down_20pct": {
        "label": "BIST 100 -%20 Düzeltme",
        "weights": {"equity_domestic": -0.20, "equity": -0.10},
    },
    "global_equity_down_20pct": {
        "label": "Küresel Hisse / Teknoloji -%20",
        "weights": {"equity_foreign": -0.20, "etf": -0.15},
    },
    "gold_up_15pct": {
        "label": "Altın +%15 Ralli",
        "weights": {"precious_metal": 0.15, "gold": 0.15},
    },
    "rates_shock_up": {
        "label": "Faiz +500bp Şoku",
        "weights": {
            "bond_gov": -0.08,
            "gov_bond": -0.08,
            "bond_corp": -0.06,
            "corp_bond": -0.06,
            "eurobond": -0.05,
            "equity_domestic": -0.07,
            "repo": 0.01,
            "deposit": 0.01,
        },
    },
}


def _pearson(xs: list[float], ys: list[float]) -> float | None:
    n = len(xs)
    if n < 10:
        return None
    mx = sum(xs) / n
    my = sum(ys) / n
    num = sum((a - mx) * (b - my) for a, b in zip(xs, ys))
    dx = math.sqrt(sum((a - mx) ** 2 for a in xs))
    dy = math.sqrt(sum((b - my) ** 2 for b in ys))
    if dx <= 1e-12 or dy <= 1e-12:
        return None
    return round(num / (dx * dy), 3)


def stress_test_portfolio(
    service: FonekstraService,
    *,
    portfolio: int | str | None = None,
    days: int = 365,
    custom_shocks: dict[str, float] | None = None,
) -> dict[str, Any]:
    """Stress-test current portfolio via macro shock scenarios, worst rolling windows & benchmark sensitivity."""
    summary = service.get_portfolio_summary(portfolio, fetch_live=False, include_lots=False)
    open_positions = [p for p in summary.get("positions", []) if float(p.get("market_value_tl") or 0) > 0]
    total_mv = float(summary.get("total_market_value_tl") or 0.0)
    if total_mv <= 0 or not open_positions:
        raise ValueError("Stres testi için portföyde en az 1 açık pozisyon bulunmalıdır.")

    xray = service.get_portfolio_xray(portfolio, fetch_live=False)
    exposure: dict[str, float] = dict(xray.get("asset_class_exposure") or {})

    # Fallback to macro breakdown if X-Ray holdings coverage is sparse
    if not exposure:
        macro_map = {
            "Hisse (TR)": "equity_domestic",
            "Yabancı Hisse": "equity_foreign",
            "Altın & Maden": "precious_metal",
            "Para Piyasası & Mevduat": "repo",
            "Borçlanma & Sukuk": "bond_gov",
        }
        for row in (summary.get("breakdown") or {}).get("by_asset_class", []):
            k = macro_map.get(str(row.get("label")), "other")
            exposure[k] = round(exposure.get(k, 0.0) + float(row.get("pct") or 0.0), 2)

    scenarios_out: list[dict[str, Any]] = []
    for key, spec in _DEFAULT_SCENARIOS.items():
        w_spec: dict[str, float] = spec["weights"]
        impact_pct = sum(float(exposure.get(ac, 0.0)) * mult for ac, mult in w_spec.items())
        impact_tl = total_mv * impact_pct / 100.0
        scenarios_out.append(
            {
                "scenario": key,
                "label": spec["label"],
                "estimated_impact_pct": round(impact_pct, 2),
                "estimated_impact_tl": round(impact_tl, 2),
                "post_shock_value_tl": round(total_mv + impact_tl, 2),
            }
        )

    if custom_shocks:
        c_pct = sum(
            float(exposure.get(str(ac).lower(), 0.0)) * (float(shock_pct) / 100.0)
            for ac, shock_pct in custom_shocks.items()
        )
        c_tl = total_mv * c_pct / 100.0
        scenarios_out.append(
            {
                "scenario": "custom",
                "label": "Özel Şok Senaryosu",
                "estimated_impact_pct": round(c_pct, 2),
                "estimated_impact_tl": round(c_tl, 2),
                "post_shock_value_tl": round(total_mv + c_tl, 2),
            }
        )

    # Historical rolling drawdown windows & benchmark correlations using current weights
    eff_days = max(60, min(int(days), 1825))
    end_str = date.today().isoformat()
    start_str = (date.today() - timedelta(days=eff_days)).isoformat()
    allocs = [
        {"fund_code": p["fund_code"], "weight_pct": float(p["market_value_tl"]) / total_mv * 100.0}
        for p in sorted(open_positions, key=lambda x: float(x["market_value_tl"]), reverse=True)[:10]
    ]
    pdb = None if service.security.is_locked() else service.portfolio_db

    historical: dict[str, Any] = {}
    try:
        bt = backtest_portfolio(pdb, allocs, start_str, end_str, initial_capital_tl=100_000.0)
        pts = bt.get("series") or []

        def _worst_window(step: int) -> dict[str, Any] | None:
            if len(pts) <= step:
                return None
            worst_ret: float | None = None
            worst_pair: tuple[str, str] | None = None
            for i in range(step, len(pts)):
                v0 = float(pts[i - step]["value_tl"])
                v1 = float(pts[i]["value_tl"])
                if v0 <= 0:
                    continue
                r = (v1 / v0 - 1.0) * 100.0
                if worst_ret is None or r < worst_ret:
                    worst_ret = r
                    worst_pair = (pts[i - step]["date"], pts[i]["date"])
            if worst_ret is None or worst_pair is None:
                return None
            return {
                "start_date": worst_pair[0],
                "end_date": worst_pair[1],
                "return_pct": round(worst_ret, 2),
            }

        corrs: dict[str, float | None] = {}
        if pdb is not None and len(pts) >= 15:
            pf_rets: dict[str, float] = {}
            for i in range(1, len(pts)):
                v0, v1 = float(pts[i - 1]["value_tl"]), float(pts[i]["value_tl"])
                if v0 > 0:
                    pf_rets[pts[i]["date"]] = v1 / v0 - 1.0
            for bkey in ("USD_TRY", "GOLD_TRY", "BIST100"):
                b_pts = pdb.benchmark_get_range(bkey, bt["start_date"], bt["end_date"])
                b_rets: dict[str, float] = {}
                for i in range(1, len(b_pts)):
                    if b_pts[i - 1][1] > 0:
                        b_rets[b_pts[i][0]] = b_pts[i][1] / b_pts[i - 1][1] - 1.0
                common = sorted(set(pf_rets.keys()) & set(b_rets.keys()))
                corrs[bkey] = _pearson([pf_rets[d] for d in common], [b_rets[d] for d in common])

        historical = {
            "start_date": bt["start_date"],
            "end_date": bt["end_date"],
            "volatility_pct": bt["volatility_pct"],
            "max_drawdown_pct": bt["max_drawdown_pct"],
            "worst_1step": _worst_window(1),
            "worst_5step": _worst_window(5),
            "worst_20step": _worst_window(20),
            "benchmark_correlations": corrs,
        }
    except Exception as exc:
        historical = {"error": str(exc)}

    return {
        "portfolio": summary.get("portfolio"),
        "total_market_value_tl": round(total_mv, 2),
        "asset_class_exposure_pct": exposure,
        "scenarios": scenarios_out,
        "historical_stress": historical,
    }
