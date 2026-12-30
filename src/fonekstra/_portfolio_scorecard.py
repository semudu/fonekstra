"""Portfolio-as-a-Fund ("Kendi Fonun") scorecard, look-through exposure, attribution & market pulse engine."""

from __future__ import annotations

import logging
import math
import statistics
import threading
import time
from bisect import bisect_right
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

from fonekstra._exposure import (
    _TEFAS_MACRO_TO_CLASS,
    ASSET_CLASS_TR,
    compute_fund_exposure_breakdown,
)
from fonekstra._fund_classifier import macro_asset_bucket
from fonekstra._instruments import country_to_tr
from fonekstra._screener import _parse_alloc_assets, load_universe

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_CACHE_LOCK = threading.RLock()
_SCORECARD_CACHE: dict[tuple[Any, ...], tuple[float, dict[str, Any]]] = {}
_SCORECARD_TTL_S = 120.0


def _vol_to_spk_risk(ann_vol_pct: float | None) -> int | None:
    if ann_vol_pct is None or ann_vol_pct < 0:
        return None
    if ann_vol_pct < 0.5:
        return 1
    if ann_vol_pct < 2.0:
        return 2
    if ann_vol_pct < 5.0:
        return 3
    if ann_vol_pct < 10.0:
        return 4
    if ann_vol_pct < 15.0:
        return 5
    if ann_vol_pct < 25.0:
        return 6
    return 7


def _risk_label_tr(risk_val: float | int | None) -> str:
    if risk_val is None:
        return "Bilinmiyor"
    r = float(risk_val)
    if r <= 1.5:
        return "Çok Düşük Risk"
    if r <= 2.5:
        return "Düşük Risk"
    if r <= 3.5:
        return "Orta-Düşük Risk"
    if r <= 4.5:
        return "Dengeli"
    if r <= 5.5:
        return "Dengeli-Yüksek"
    if r <= 6.4:
        return "Yüksek Risk"
    return "Agresif"


def _compute_twr_stability(
    twr_series: list[dict[str, Any]],
    rf_annual_pct: float = 35.0,
) -> dict[str, Any]:
    """Compute fund-style stability metrics from the portfolio's daily TWR index series."""
    empty = {
        "volatility_1y": None,
        "sharpe_1y": None,
        "sortino_1y": None,
        "max_drawdown_pct": None,
        "current_drawdown_pct": None,
        "positive_days_pct": None,
        "best_month": None,
        "worst_month": None,
        "twr_return_pct": None,
        "points": 0,
    }
    if len(twr_series) < 5:
        return empty

    pts = [
        (
            str(p.get("date") or "")[:10],
            float(p.get("index") if p.get("index") is not None else (p.get("twr_index") or 0.0)),
        )
        for p in twr_series
        if p.get("date") and float(p.get("index") if p.get("index") is not None else (p.get("twr_index") or 0.0)) > 0
    ]
    if len(pts) < 5:
        return empty

    # Focus on last ~365 calendar days for 1Y volatility/Sharpe/Sortino, full span for DD
    last_dt = date.fromisoformat(pts[-1][0])
    cut_1y = (last_dt - timedelta(days=366)).isoformat()
    pts_1y = [p for p in pts if p[0] >= cut_1y]
    if len(pts_1y) < 5:
        pts_1y = pts

    rets_1y: list[float] = []
    for i in range(1, len(pts_1y)):
        prev_v = pts_1y[i - 1][1]
        cur_v = pts_1y[i][1]
        if prev_v > 0:
            rets_1y.append((cur_v / prev_v) - 1.0)

    ann_vol: float | None = None
    sharpe: float | None = None
    sortino: float | None = None
    pos_days_pct: float | None = None

    if len(rets_1y) >= 5:
        mean_d = statistics.mean(rets_1y)
        std_d = statistics.stdev(rets_1y)
        ann_vol = round(std_d * math.sqrt(252.0) * 100.0, 2)
        pos_days_pct = round(sum(1 for r in rets_1y if r > 0) / len(rets_1y) * 100.0, 1)

        ann_ret = ((pts_1y[-1][1] / pts_1y[0][1]) ** (252.0 / max(len(rets_1y), 1)) - 1.0) * 100.0
        if ann_vol > 0.05:
            sharpe = round((ann_ret - rf_annual_pct) / ann_vol, 2)
        down_sq = [min(0.0, r) ** 2 for r in rets_1y]
        down_dev = math.sqrt(sum(down_sq) / len(down_sq)) * math.sqrt(252.0) * 100.0
        if down_dev > 0.05:
            sortino = round((ann_ret - rf_annual_pct) / down_dev, 2)
        _ = mean_d

    # Drawdown across the active span (pts_1y)
    peak = pts_1y[0][1]
    max_dd = 0.0
    for _d, val in pts_1y:
        if val > peak:
            peak = val
        if peak > 0:
            dd = (val / peak - 1.0) * 100.0
            if dd < max_dd:
                max_dd = dd
    cur_dd = round((pts_1y[-1][1] / peak - 1.0) * 100.0, 2) if peak > 0 else 0.0

    # Monthly returns across pts_1y
    by_month: dict[str, tuple[float, float]] = {}
    prev_end_val: float | None = None
    month_order: list[str] = []
    for d_str, val in pts_1y:
        ym = d_str[:7]
        if ym not in by_month:
            start_v = prev_end_val if prev_end_val is not None else val
            by_month[ym] = (start_v, val)
            month_order.append(ym)
        else:
            by_month[ym] = (by_month[ym][0], val)
        prev_end_val = val

    monthly_rets: list[dict[str, Any]] = []
    for ym in month_order:
        sv, ev = by_month[ym]
        if sv > 0:
            monthly_rets.append({"month": ym, "return_pct": round((ev / sv - 1.0) * 100.0, 2)})

    best_m = max(monthly_rets, key=lambda x: x["return_pct"]) if monthly_rets else None
    worst_m = min(monthly_rets, key=lambda x: x["return_pct"]) if monthly_rets else None
    twr_ret = round((pts_1y[-1][1] / pts_1y[0][1] - 1.0) * 100.0, 2) if pts_1y[0][1] > 0 else None

    return {
        "volatility_1y": ann_vol,
        "sharpe_1y": sharpe,
        "sortino_1y": sortino,
        "max_drawdown_pct": round(max_dd, 2),
        "current_drawdown_pct": cur_dd,
        "positive_days_pct": pos_days_pct,
        "best_month": best_m,
        "worst_month": worst_m,
        "twr_return_pct": twr_ret,
        "points": len(pts_1y),
    }


def _load_market_pulse_for_funds(
    open_positions: list[dict[str, Any]],
) -> dict[str, Any]:
    """Compute 30D & 90D real market cash flows & investor deltas for the portfolio's held funds."""
    codes = [str(p["fund_code"]).upper() for p in open_positions if (p.get("market_value_tl") or 0) > 0]
    total_mv = sum(float(p.get("market_value_tl") or 0.0) for p in open_positions)
    if not codes or total_mv <= 0:
        return {
            "weighted_flow_30d_pct": None,
            "total_funds_net_flow_30d_tl": 0.0,
            "total_funds_investor_delta_30d": 0,
            "weighted_flow_90d_pct": None,
            "total_funds_net_flow_90d_tl": 0.0,
            "total_funds_investor_delta_90d": 0,
            "funds_with_inflow": 0,
            "funds_with_outflow": 0,
            "per_fund": [],
        }

    cutoff = (date.today() - timedelta(days=110)).isoformat()
    by_code: dict[str, list[tuple[str, float, float | None, int | None]]] = {}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT fund_code, CAST(date AS VARCHAR), price, portfolio_size, person_count
                FROM price_cache
                WHERE fund_code IN ({ph})
                  AND date >= CAST(? AS DATE)
                  AND price IS NOT NULL AND price > 0
                ORDER BY fund_code, date ASC
                """,
                [*codes, cutoff],
            ).fetchall()
            for fc, ds, px, aum, ppl in rows:
                by_code.setdefault(str(fc).upper(), []).append(
                    (
                        str(ds)[:10],
                        float(px),
                        float(aum) if aum is not None else None,
                        int(ppl) if ppl is not None else None,
                    )
                )
    except Exception as exc:
        logger.debug("Portfolio market pulse query failed: %s", exc)

    def _window_flow(
        series: list[tuple[str, float, float | None, int | None]],
        days: int,
    ) -> tuple[float | None, float | None, int | None]:
        if len(series) < 2:
            return None, None, None
        dates = [r[0] for r in series]
        end_dt = date.fromisoformat(dates[-1])
        cut = (end_dt - timedelta(days=days)).isoformat()
        idx = bisect_right(dates, cut) - 1
        if idx < 0:
            idx = 0
        if idx >= len(series) - 1:
            return None, None, None
        _d0, p0, aum0, ppl0 = series[idx]
        _d1, p1, aum1, ppl1 = series[-1]
        inv_delta = (ppl1 - ppl0) if (ppl1 is not None and ppl0 is not None) else None
        if aum0 and aum0 > 0 and aum1 is not None and p0 > 0:
            # Net flow removes pure price appreciation: AUM_end - AUM_start * (P_end / P_start)
            net_flow = aum1 - aum0 * (p1 / p0)
            flow_pct = (net_flow / aum0) * 100.0
            return round(net_flow, 2), round(flow_pct, 2), inv_delta
        return None, None, inv_delta

    per_fund: list[dict[str, Any]] = []
    w_flow30_num = 0.0
    w_flow30_den = 0.0
    w_flow90_num = 0.0
    w_flow90_den = 0.0
    tot_flow30 = 0.0
    tot_flow90 = 0.0
    tot_inv30 = 0
    tot_inv90 = 0
    inflow_cnt = 0
    outflow_cnt = 0

    for p in open_positions:
        mv = float(p.get("market_value_tl") or 0.0)
        if mv <= 0:
            continue
        fc = str(p["fund_code"]).upper()
        w_pct = mv / total_mv * 100.0
        series = by_code.get(fc) or []
        nf30, fp30, id30 = _window_flow(series, 30)
        nf90, fp90, id90 = _window_flow(series, 90)
        latest_aum = series[-1][2] if series else None
        latest_ppl = series[-1][3] if series else None

        if fp30 is not None:
            w_flow30_num += w_pct * fp30
            w_flow30_den += w_pct
            if fp30 > 0.25:
                inflow_cnt += 1
            elif fp30 < -0.25:
                outflow_cnt += 1
        if nf30 is not None:
            tot_flow30 += nf30
        if id30 is not None:
            tot_inv30 += id30
        if fp90 is not None:
            w_flow90_num += w_pct * fp90
            w_flow90_den += w_pct
        if nf90 is not None:
            tot_flow90 += nf90
        if id90 is not None:
            tot_inv90 += id90

        per_fund.append(
            {
                "fund_code": fc,
                "title": p.get("title") or fc,
                "category": p.get("category") or "diger",
                "weight_pct": round(w_pct, 2),
                "net_flow_30d_tl": nf30,
                "flow_30d_pct": fp30,
                "investor_delta_30d": id30,
                "net_flow_90d_tl": nf90,
                "flow_90d_pct": fp90,
                "investor_delta_90d": id90,
                "portfolio_size": latest_aum,
                "person_count": latest_ppl,
            }
        )

    per_fund.sort(key=lambda x: (x["flow_30d_pct"] is None, -(x["flow_30d_pct"] or 0.0)))

    return {
        "weighted_flow_30d_pct": round(w_flow30_num / w_flow30_den, 2) if w_flow30_den > 0 else None,
        "total_funds_net_flow_30d_tl": round(tot_flow30, 2),
        "total_funds_investor_delta_30d": int(tot_inv30),
        "weighted_flow_90d_pct": round(w_flow90_num / w_flow90_den, 2) if w_flow90_den > 0 else None,
        "total_funds_net_flow_90d_tl": round(tot_flow90, 2),
        "total_funds_investor_delta_90d": int(tot_inv90),
        "funds_with_inflow": inflow_cnt,
        "funds_with_outflow": outflow_cnt,
        "per_fund": per_fund,
    }


def _compute_lookthrough_portfolio_exposure(
    open_positions: list[dict[str, Any]],
    meta_map: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Aggregate recursive Fund-of-Funds look-through exposure across the entire portfolio."""
    total_mv = sum(float(p.get("market_value_tl") or 0.0) for p in open_positions)
    if total_mv <= 0:
        return {
            "sectors": [],
            "countries": [],
            "asset_classes": [],
            "founders": [],
            "covered_pdf_pct": 0.0,
            "lookthrough_funds_expanded": 0,
        }

    sectors: dict[str, float] = {}
    countries: dict[str, float] = {}
    asset_classes: dict[str, float] = {}
    founders: dict[str, tuple[float, int]] = {}
    covered_pdf_mv = 0.0
    expanded_subs: set[str] = set()

    # Prefetch latest TEFAS allocation_cache for fallback on funds without parsed KAP PDFs
    codes = [str(p["fund_code"]).upper() for p in open_positions if (p.get("market_value_tl") or 0) > 0]
    alloc_fallback: dict[str, dict[str, float]] = {}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"SELECT fund_code, ARG_MAX(asset_json, date) FROM allocation_cache WHERE fund_code IN ({ph}) GROUP BY fund_code",
                codes,
            ).fetchall()
            for fc, aj in rows:
                parsed = _parse_alloc_assets(aj)
                if parsed:
                    alloc_fallback[str(fc).upper()] = parsed
    except Exception:
        pass

    for p in open_positions:
        mv = float(p.get("market_value_tl") or 0.0)
        if mv <= 0:
            continue
        fc = str(p["fund_code"]).upper()
        w_pf = mv / total_mv

        # Founder aggregation
        m = meta_map.get(fc) or {}
        founder = str(m.get("founder") or p.get("founder") or "Diğer Kurucu").strip()
        if len(founder) > 42:
            founder = founder.split(" A.Ş.")[0].strip()
        f_mv, f_cnt = founders.get(founder, (0.0, 0))
        founders[founder] = (f_mv + mv, f_cnt + 1)

        bd = compute_fund_exposure_breakdown(fc, max_depth=2)
        if bd.get("asset_classes") and float(bd.get("coverage_pct") or 0.0) >= 10.0:
            covered_pdf_mv += mv
            for lf in bd.get("lookthrough_funds") or []:
                expanded_subs.add(str(lf.get("fund_code") or ""))
            s_sum = sum(x["pct"] for x in bd["sectors"]) or 100.0
            for s in bd["sectors"]:
                sectors[s["label"]] = sectors.get(s["label"], 0.0) + mv * (s["pct"] / max(s_sum, 100.0))
            c_sum = sum(x["pct"] for x in bd["countries"]) or 100.0
            for c in bd["countries"]:
                countries[c["code"]] = countries.get(c["code"], 0.0) + mv * (c["pct"] / max(c_sum, 100.0))
            ac_sum = sum(x["pct"] for x in bd["asset_classes"]) or 100.0
            for ac in bd["asset_classes"]:
                asset_classes[ac["key"]] = asset_classes.get(ac["key"], 0.0) + mv * (ac["pct"] / max(ac_sum, 100.0))
        else:
            # Graceful fallback to TEFAS allocation_cache so 100% of portfolio MV is represented
            fa = alloc_fallback.get(fc)
            if fa:
                a_sum = sum(fa.values()) or 100.0
                for ak, av in fa.items():
                    mb = macro_asset_bucket(ak)
                    m_ac, m_sec, m_cc = _TEFAS_MACRO_TO_CLASS.get(mb, ("other", "Diğer", "TR"))
                    part_mv = mv * (av / a_sum)
                    sectors[m_sec] = sectors.get(m_sec, 0.0) + part_mv
                    countries[m_cc] = countries.get(m_cc, 0.0) + part_mv
                    asset_classes[m_ac] = asset_classes.get(m_ac, 0.0) + part_mv
            else:
                cat_lbl = str(p.get("category_label") or "Diğer")
                sectors[cat_lbl] = sectors.get(cat_lbl, 0.0) + mv
                countries["TR"] = countries.get("TR", 0.0) + mv
                asset_classes["other"] = asset_classes.get("other", 0.0) + mv
        _ = w_pf

    return {
        "sectors": [
            {"label": k, "pct": round(v / total_mv * 100.0, 2), "value_tl": round(v, 2)}
            for k, v in sorted(sectors.items(), key=lambda kv: kv[1], reverse=True)
            if (v / total_mv * 100.0) >= 0.15
        ],
        "countries": [
            {
                "code": k,
                "label": country_to_tr(k) or k,
                "pct": round(v / total_mv * 100.0, 2),
                "value_tl": round(v, 2),
            }
            for k, v in sorted(countries.items(), key=lambda kv: kv[1], reverse=True)
            if (v / total_mv * 100.0) >= 0.15
        ],
        "asset_classes": [
            {
                "key": k,
                "label": ASSET_CLASS_TR.get(k, k),
                "pct": round(v / total_mv * 100.0, 2),
                "value_tl": round(v, 2),
            }
            for k, v in sorted(asset_classes.items(), key=lambda kv: kv[1], reverse=True)
            if (v / total_mv * 100.0) >= 0.15
        ],
        "founders": [
            {
                "label": k,
                "pct": round(mv / total_mv * 100.0, 2),
                "value_tl": round(mv, 2),
                "fund_count": cnt,
            }
            for k, (mv, cnt) in sorted(founders.items(), key=lambda kv: kv[1][0], reverse=True)
        ],
        "covered_pdf_pct": round(covered_pdf_mv / total_mv * 100.0, 1),
        "lookthrough_funds_expanded": len(expanded_subs),
    }


def compute_portfolio_scorecard(
    service: FonekstraService,
    portfolio: int | str | None = None,
    *,
    mode: str = "net",
    fetch_live: bool = False,
) -> dict[str, Any]:
    """Compute comprehensive Portfolio-as-a-Fund scorecard, look-through exposure, attribution, market pulse & X-Ray."""
    summary = service.get_portfolio_summary(
        portfolio, fetch_live=fetch_live, include_lots=False
    )
    pf_key = str(summary.get("portfolio") or "ALL")
    positions = summary.get("positions") or []
    open_positions = [p for p in positions if float(p.get("open_units") or 0.0) > 1e-6 and float(p.get("market_value_tl") or 0.0) > 0]
    total_mv = float(summary.get("total_market_value_tl") or 0.0)
    total_cost = float(summary.get("total_cost_basis_tl") or 0.0)

    # Cache key tied to portfolio summary totals + holdings count
    hold_cnt = 0
    try:
        with market_db.cursor() as con:
            r = con.execute("SELECT COUNT(*) FROM fund_holdings_report").fetchone()
            hold_cnt = int(r[0] or 0) if r else 0
    except Exception:
        pass
    ck = (id(service.portfolio_db), pf_key, mode, round(total_mv, 2), len(open_positions), hold_cnt)
    now_m = time.monotonic()
    with _CACHE_LOCK:
        hit = _SCORECARD_CACHE.get(ck)
        if hit is not None and (now_m - hit[0]) < _SCORECARD_TTL_S:
            return hit[1]

    if not open_positions or total_mv <= 0:
        return {
            "portfolio": pf_key,
            "as_of_date": summary.get("as_of_date"),
            "has_open_positions": False,
            "score": None,
            "score_breakdown": None,
            "risk_profile": None,
            "stability_metrics": None,
            "cost_and_liquidity": None,
            "attribution": {"total": [], "day": [], "week": [], "month": []},
            "lookthrough_exposure": None,
            "market_pulse": None,
            "radar_insights": [],
            "xray": None,
        }

    # Fetch benchmarks (1Y TWR series + CPI comparison) & X-Ray (cached <30ms!)
    start_1y = (date.today() - timedelta(days=366)).isoformat()
    bench = service.compare_portfolio_benchmarks(
        portfolio, start_date=start_1y, fetch_live=False, include_series=True
    )
    xray = service.get_portfolio_xray(portfolio, fetch_live=False)

    # Universe metrics (score, official risk, 1Y vol) + metadata (founder, sell_valor, ter)
    uni = load_universe()
    uni_map = {str(f["fund_code"]).upper(): f for f in uni.get("funds", [])}
    open_codes = [str(p["fund_code"]).upper() for p in open_positions]
    meta_map: dict[str, dict[str, Any]] = {}
    for fc in open_codes:
        m = market_db.fund_metadata_get(fc, 365 * 86400)
        if m:
            meta_map[fc] = m

    # 1. Stability & Risk Profile
    twr_series = bench.get("portfolio_series") or bench.get("twr_series") or []
    stability = _compute_twr_stability(twr_series)

    weights = [float(p["market_value_tl"]) / total_mv for p in open_positions]
    hhi = sum(w * w for w in weights)
    eff_positions = round(1.0 / hhi, 1) if hhi > 0 else 0.0
    stability["effective_positions_count"] = eff_positions

    w_risk_num = 0.0
    w_risk_den = 0.0
    w_vol_num = 0.0
    w_vol_den = 0.0
    w_score_num = 0.0
    w_score_den = 0.0
    w_ter_num = 0.0
    w_ter_den = 0.0
    w_valor_num = 0.0
    w_valor_den = 0.0
    tax_exempt_mv = 0.0
    liq_buckets: dict[str, float] = {
        "Aynı Gün (T+0)": 0.0,
        "1 İş Günü (T+1)": 0.0,
        "2+ İş Günü (T+2/3)": 0.0,
    }

    for p in open_positions:
        fc = str(p["fund_code"]).upper()
        mv = float(p["market_value_tl"])
        w = mv / total_mv
        u = uni_map.get(fc) or {}
        m = meta_map.get(fc) or {}

        rv = m.get("risk_value") if m.get("risk_value") is not None else u.get("risk_value")
        if rv is not None:
            w_risk_num += w * float(rv)
            w_risk_den += w
        if u.get("volatility_1y") is not None:
            w_vol_num += w * float(u["volatility_1y"])
            w_vol_den += w
        if u.get("score") is not None:
            w_score_num += w * float(u["score"])
            w_score_den += w

        ter = m.get("management_fee_annual") if m.get("management_fee_annual") is not None else u.get("management_fee_annual")
        if ter is not None:
            w_ter_num += w * float(ter)
            w_ter_den += w

        sv = m.get("sell_valor")
        if sv is not None:
            sv_i = int(sv)
            w_valor_num += w * sv_i
            w_valor_den += w
            if sv_i <= 0:
                liq_buckets["Aynı Gün (T+0)"] += mv
            elif sv_i == 1:
                liq_buckets["1 İş Günü (T+1)"] += mv
            else:
                liq_buckets["2+ İş Günü (T+2/3)"] += mv
        else:
            # Estimate liquidity from category when sell_valor hasn't been fetched yet
            cat = str(p.get("category") or "")
            if cat == "para_piyasasi":
                liq_buckets["Aynı Gün (T+0)"] += mv
                w_valor_num += w * 0
                w_valor_den += w
            elif cat in ("yabanci_hisse", "fon_sepeti"):
                liq_buckets["2+ İş Günü (T+2/3)"] += mv
                w_valor_num += w * 3
                w_valor_den += w
            else:
                liq_buckets["1 İş Günü (T+1)"] += mv
                w_valor_num += w * 1
                w_valor_den += w

        if bool(p.get("is_tax_exempt")):
            tax_exempt_mv += mv

    weighted_spk = round(w_risk_num / w_risk_den, 1) if w_risk_den > 0 else None
    realized_spk = _vol_to_spk_risk(stability["volatility_1y"])
    weighted_ind_vol = round(w_vol_num / w_vol_den, 2) if w_vol_den > 0 else None
    div_benefit: float | None = None
    if weighted_ind_vol and weighted_ind_vol > 0 and stability["volatility_1y"] is not None:
        div_benefit = round((1.0 - stability["volatility_1y"] / weighted_ind_vol) * 100.0, 1)

    display_risk = realized_spk if realized_spk is not None else (int(round(weighted_spk)) if weighted_spk is not None else None)
    risk_profile = {
        "display_spk_risk": display_risk,
        "weighted_spk_risk": weighted_spk,
        "realized_spk_risk": realized_spk,
        "weighted_fund_volatility_pct": weighted_ind_vol,
        "portfolio_volatility_pct": stability["volatility_1y"],
        "diversification_benefit_pct": div_benefit,
        "risk_label": _risk_label_tr(weighted_spk or display_risk),
    }

    # 2. Cost & Liquidity
    weighted_ter = (
        round(w_ter_num / w_ter_den, 2)
        if w_ter_den > 0
        else (xray.get("cost_analysis") or {}).get("weighted_management_fee_pct")
    )
    est_annual_fee = round(total_mv * (weighted_ter / 100.0), 2) if weighted_ter is not None else None
    tax_exempt_pct = round(tax_exempt_mv / total_mv * 100.0, 1)
    cost_and_liquidity = {
        "weighted_ter_pct": weighted_ter,
        "estimated_annual_fee_tl": est_annual_fee,
        "tax_exempt_pct": tax_exempt_pct,
        "taxable_pct": round(100.0 - tax_exempt_pct, 1),
        "estimated_tax_tl": round(float(summary.get("estimated_tax_tl") or 0.0), 2),
        "weighted_sell_valor_days": round(w_valor_num / w_valor_den, 1) if w_valor_den > 0 else None,
        "liquidity_buckets": [
            {"label": lbl, "pct": round(val / total_mv * 100.0, 1), "value_tl": round(val, 2)}
            for lbl, val in liq_buckets.items()
            if val > 0
        ],
    }

    # 3. Look-through exposure (Sectors, Countries, Asset Classes, Founders)
    lookthrough = _compute_lookthrough_portfolio_exposure(open_positions, meta_map)

    # 4. Attribution (Movers & Contributors across Total, Day, Week, Month)
    def _build_attr_rows(period_key: str) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for p in open_positions:
            fc = str(p["fund_code"]).upper()
            mv = float(p.get("market_value_tl") or 0.0)
            w_pct = mv / total_mv * 100.0
            if period_key == "total":
                pnl_tl = float(
                    p.get("unrealized_net_pnl_tl")
                    if mode == "net"
                    else p.get("unrealized_gross_pnl_tl")
                or 0.0)
                ret_pct = float(
                    p.get("unrealized_net_return_pct")
                    if mode == "net"
                    else p.get("unrealized_gross_return_pct")
                or 0.0)
                denom = total_cost if total_cost > 0 else total_mv
                impact_pp = (pnl_tl / denom * 100.0) if denom > 0 else 0.0
            else:
                chg_field = {
                    "day": "daily_change_pct",
                    "week": "weekly_change_pct",
                    "month": "monthly_change_pct",
                }[period_key]
                raw_chg = p.get(chg_field)
                if raw_chg is None:
                    continue
                ret_pct = float(raw_chg)
                prev_mv = mv / (1.0 + ret_pct / 100.0) if (1.0 + ret_pct / 100.0) > 0.01 else mv
                pnl_tl = mv - prev_mv
                impact_pp = w_pct * (ret_pct / 100.0)
            rows.append(
                {
                    "fund_code": fc,
                    "title": p.get("title") or fc,
                    "category": p.get("category") or "diger",
                    "weight_pct": round(w_pct, 2),
                    "return_pct": round(ret_pct, 2),
                    "pnl_tl": round(pnl_tl, 2),
                    "impact_pp": round(impact_pp, 2),
                }
            )
        rows.sort(key=lambda x: x["pnl_tl"], reverse=True)
        return rows

    attribution = {
        "total": _build_attr_rows("total"),
        "day": _build_attr_rows("day"),
        "week": _build_attr_rows("week"),
        "month": _build_attr_rows("month"),
    }

    # 5. Market Pulse (Held Funds' Market Investor & Cash Flows)
    market_pulse = _load_market_pulse_for_funds(open_positions)

    # 6. Composite Portfolio Health Score (1–99)
    # 6a. Fund Quality (30%)
    fund_quality_score = round(w_score_num / w_score_den, 1) if w_score_den > 0 else 55.0

    # 6b. Risk-Adjusted Return (30%)
    real_ret = bench.get("real_net_return_pct") if mode == "net" else bench.get("real_gross_return_pct")
    rar_base = 55.0
    if stability["sharpe_1y"] is not None:
        rar_base = max(15.0, min(98.0, 55.0 + float(stability["sharpe_1y"]) * 22.0))
    if real_ret is not None:
        rar_base = max(10.0, min(99.0, rar_base * 0.65 + (55.0 + float(real_ret) * 1.1) * 0.35))
    rar_score = round(rar_base, 1)

    # 6c. Diversification Health (25%)
    top_inst_pct = float((xray.get("top_instruments") or [{}])[0].get("effective_weight_pct") or 0.0) if xray.get("top_instruments") else 0.0
    top_founder_pct = float((lookthrough.get("founders") or [{}])[0].get("pct") or 0.0) if lookthrough.get("founders") else 0.0
    max_overlap = max((float(pr.get("overlap_pct") or 0.0) for pr in (xray.get("pairs") or [])), default=0.0)
    div_s = 82.0
    if eff_positions < 2.5:
        div_s -= 22.0
    elif eff_positions < 4.0:
        div_s -= 10.0
    elif eff_positions >= 6.0:
        div_s += 8.0
    if top_inst_pct > 15.0:
        div_s -= min(20.0, (top_inst_pct - 15.0) * 1.2)
    if top_founder_pct > 50.0:
        div_s -= min(15.0, (top_founder_pct - 50.0) * 0.5)
    if max_overlap > 40.0:
        div_s -= min(15.0, (max_overlap - 40.0) * 0.35)
    div_score = round(max(15.0, min(98.0, div_s)), 1)

    # 6d. Cost & Tax Efficiency (15%)
    cost_s = 70.0
    if weighted_ter is not None:
        cost_s = max(20.0, min(95.0, 96.0 - float(weighted_ter) * 14.0))
    cost_s = min(98.0, cost_s + tax_exempt_pct * 0.12)
    cost_score = round(cost_s, 1)

    overall_score = int(
        round(
            max(
                1.0,
                min(
                    99.0,
                    fund_quality_score * 0.30
                    + rar_score * 0.30
                    + div_score * 0.25
                    + cost_score * 0.15,
                ),
            )
        )
    )

    strengths: list[str] = []
    weaknesses: list[str] = []
    if div_benefit is not None and div_benefit >= 15.0:
        strengths.append(f"Çeşitlendirme sayesinde portföy oynaklığı tekil fon ortalamasından %{div_benefit:.0f} daha düşük")
    if eff_positions >= 5.0:
        strengths.append(f"Efektif {eff_positions} pozisyon ile dengeli dağılım")
    if weighted_ter is not None and weighted_ter <= 1.8:
        strengths.append(f"Düşük ağırlıklı yönetim gideri (%{weighted_ter:.2f})")
    if real_ret is not None and real_ret > 0:
        strengths.append(f"Seçili dönemde TÜFE enflasyonunun +{real_ret:.1f} puan üzerinde reel getiri")
    if tax_exempt_pct >= 20.0:
        strengths.append(f"Portföyün %{tax_exempt_pct:.1f}'i %0 stopajlı hisse yoğun fonlarda")

    if max_overlap >= 35.0:
        top_p = max(xray.get("pairs") or [], key=lambda x: float(x.get("overlap_pct") or 0.0))
        weaknesses.append(f"{top_p['fund_a']} ile {top_p['fund_b']} arasında %{top_p['overlap_pct']:.1f} içerik örtüşmesi var")
    if top_founder_pct >= 45.0 and lookthrough.get("founders"):
        weaknesses.append(f"Tek kurucu yoğunluğu yüksek: {lookthrough['founders'][0]['label']} (%{top_founder_pct:.1f})")
    if weighted_ter is not None and weighted_ter >= 2.3:
        weaknesses.append(f"Ağırlıklı yıllık yönetim gideri yüksek (%{weighted_ter:.2f})")
    if real_ret is not None and real_ret < -2.0:
        weaknesses.append(f"Son 1 yılda TÜFE enflasyonunun {abs(real_ret):.1f} puan gerisinde")
    if stability["max_drawdown_pct"] is not None and stability["max_drawdown_pct"] <= -15.0:
        weaknesses.append(f"Son 1 yılda %{abs(stability['max_drawdown_pct']):.1f} zirveden düşüş yaşandı")

    # 7. Deterministic CIO Radar Insights (3–5 crisp cards)
    radar: list[dict[str, str]] = []
    if max_overlap >= 30.0 and xray.get("pairs"):
        top_p = max(xray["pairs"], key=lambda x: float(x.get("overlap_pct") or 0.0))
        radar.append(
            {
                "severity": "warn",
                "title": f"{top_p['fund_a']} ↔ {top_p['fund_b']} %{top_p['overlap_pct']:.0f} örtüşüyor",
                "detail": f"İki fonda {top_p.get('common_count', 0)} ortak enstrüman bulunuyor; benzer risk iki kez taşınıyor olabilir.",
            }
        )
    if lookthrough["countries"]:
        non_tr = sum(c["pct"] for c in lookthrough["countries"] if c["code"] != "TR")
        if non_tr >= 5.0:
            radar.append(
                {
                    "severity": "info",
                    "title": f"Dolaylı döviz & yabancı piyasa payı %{non_tr:.1f}",
                    "detail": "Yabancı hisse, UCITS ETF ve Eurobond içeriklerinin portföy geneline ağırlıklı toplamıdır.",
                }
            )
    if market_pulse["per_fund"]:
        steep_out = [f for f in market_pulse["per_fund"] if (f.get("flow_30d_pct") or 0.0) <= -8.0]
        if steep_out:
            worst_f = steep_out[-1]
            radar.append(
                {
                    "severity": "warn",
                    "title": f"{worst_f['fund_code']} fonundan son 30 günde %{abs(worst_f['flow_30d_pct']):.1f} para çıkışı",
                    "detail": "Tuttuğun fonun piyasa genelinde hacim daralması yaşadığına dair erken akış sinyali.",
                }
            )
        elif (market_pulse.get("weighted_flow_30d_pct") or 0.0) >= 2.0:
            radar.append(
                {
                    "severity": "positive",
                    "title": f"Tuttuğun fonlara son 30 günde +%{market_pulse['weighted_flow_30d_pct']:.1f} net para girişi",
                    "detail": f"Portföyündeki fonlarda piyasa genelinde {market_pulse['funds_with_inflow']} fonda net talep artışı var.",
                }
            )
    if cost_and_liquidity["liquidity_buckets"]:
        t0 = next((b for b in cost_and_liquidity["liquidity_buckets"] if "T+0" in b["label"]), None)
        if t0:
            radar.append(
                {
                    "severity": "positive",
                    "title": f"Portföyün %{t0['pct']:.0f}'i aynı gün (T+0) nakde dönebiliyor",
                    "detail": f"Ağırlıklı ortalama satış valörü T+{cost_and_liquidity['weighted_sell_valor_days'] or 0:.1f} iş günü.",
                }
            )

    result = {
        "portfolio": pf_key,
        "as_of_date": summary.get("as_of_date"),
        "has_open_positions": True,
        "score": overall_score,
        "score_breakdown": {
            "score": overall_score,
            "fund_quality": {"score": fund_quality_score, "weight": 30, "label": "Fon Kalitesi"},
            "risk_adjusted": {"score": rar_score, "weight": 30, "label": "Riske Göre Getiri"},
            "diversification": {"score": div_score, "weight": 25, "label": "Çeşitlendirme"},
            "cost_tax": {"score": cost_score, "weight": 15, "label": "Maliyet & Vergi"},
            "strengths": strengths[:4],
            "weaknesses": weaknesses[:4],
        },
        "risk_profile": risk_profile,
        "stability_metrics": stability,
        "cost_and_liquidity": cost_and_liquidity,
        "attribution": attribution,
        "lookthrough_exposure": lookthrough,
        "market_pulse": market_pulse,
        "radar_insights": radar[:5],
        "xray": {
            "pairs": sorted(
                xray.get("pairs") or [],
                key=lambda x: float(x.get("overlap_pct") or 0.0),
                reverse=True,
            ),
            "top_instruments": xray.get("top_instruments") or [],
            "fixed_income_summary": xray.get("fixed_income_summary"),
            "funds_with_holdings": xray.get("funds_with_holdings") or [],
            "funds_missing_holdings": xray.get("funds_missing_holdings") or [],
            "warnings": xray.get("warnings") or [],
        },
    }

    with _CACHE_LOCK:
        _SCORECARD_CACHE[ck] = (now_m, result)
    return result
