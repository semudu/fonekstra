"""Portfolio X-Ray (overlap, look-through exposure, founder concentration, TER) and IPS checks."""

from __future__ import annotations

from datetime import date
from typing import Any

from fon_mcp._holdings import compute_fund_overlap

_CASH_ASSET_CLASSES = frozenset({"repo", "deposit", "fx_cash", "cash_collateral"})
_FIXED_INCOME_CLASSES = frozenset({"eurobond", "bond_gov", "bond_corp", "sukuk"})


def build_portfolio_xray(
    positions: list[dict[str, Any]],
    holdings_by_fund: dict[str, list[dict[str, Any]]],
    metadata_by_fund: dict[str, dict[str, Any]],
    expenses_by_fund: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute look-through holdings overlap, sector exposure, fixed-income summary, founder concentration, and weighted cost drag."""
    open_pos = [p for p in positions if (p.get("market_value_tl") or 0) > 0]
    total_mv = sum(float(p["market_value_tl"]) for p in open_pos)
    if total_mv <= 0:
        return {
            "total_market_value_tl": 0.0,
            "fund_weights_pct": {},
            "overlap_matrix": {},
            "pairs": [],
            "top_instruments": [],
            "asset_class_exposure": {},
            "sector_exposure": {},
            "fixed_income_summary": None,
            "founder_concentration": {},
            "cost_analysis": {
                "weighted_management_fee_pct": 0.0,
                "weighted_realized_ter_pct": None,
                "estimated_annual_cost_tl": 0.0,
            },
        }

    weights_tl = {str(p["fund_code"]).upper(): float(p["market_value_tl"]) for p in open_pos}
    weights_pct = {c: round(v / total_mv * 100.0, 2) for c, v in weights_tl.items()}

    # Canonicalize holdings via Security Master canonical_key so MSFT and US5949181045 merge accurately
    meta_by_ck: dict[str, dict[str, Any]] = {}
    valid_holdings: dict[str, list[dict[str, Any]]] = {}
    for c, items in holdings_by_fund.items():
        if not items or c not in weights_tl:
            continue
        merged_for_fund: dict[str, dict[str, Any]] = {}
        for it in items:
            ck = str(it.get("canonical_key") or it["canonical_id"])
            w = float(it.get("weight_pct") or 0.0)
            if ck not in meta_by_ck or it.get("sector_tr") or it.get("display_name"):
                meta_by_ck[ck] = it
            if ck in merged_for_fund:
                merged_for_fund[ck]["weight_pct"] = round(
                    float(merged_for_fund[ck]["weight_pct"]) + w, 4
                )
            else:
                copy_it = dict(it)
                copy_it["canonical_id"] = ck
                copy_it["raw_name"] = it.get("display_name") or it.get("name") or it.get("raw_name") or ck
                copy_it["ticker"] = it.get("display_ticker") or it.get("ticker")
                merged_for_fund[ck] = copy_it
        valid_holdings[c] = list(merged_for_fund.values())

    overlap_matrix: dict[str, dict[str, float]] = {}
    pairs: list[dict[str, Any]] = []
    top_instruments: list[dict[str, Any]] = []
    asset_exposure: dict[str, float] = {}

    if len(valid_holdings) >= 2:
        ov = compute_fund_overlap(
            valid_holdings,
            weights={c: weights_tl[c] for c in valid_holdings},
        )
        overlap_matrix = ov["overlap_matrix"]
        pairs = ov["pairs"]
        top_instruments = ov["top_instruments"]
        asset_exposure = ov["asset_class_exposure"]
    elif len(valid_holdings) == 1:
        only_code, items = next(iter(valid_holdings.items()))
        for it in items:
            ac = str(it.get("asset_class") or "other")
            w = float(it.get("weight_pct") or 0.0)
            asset_exposure[ac] = round(asset_exposure.get(ac, 0.0) + w, 2)
        top_instruments = [
            {
                "canonical_id": it["canonical_id"],
                "isin": it.get("isin"),
                "ticker": it.get("ticker"),
                "name": it.get("raw_name") or it["canonical_id"],
                "asset_class": it.get("asset_class") or "other",
                "effective_weight_pct": round(float(it.get("weight_pct") or 0.0), 2),
                "held_by": {only_code: round(float(it.get("weight_pct") or 0.0), 2)},
            }
            for it in items[:25]
        ]
        overlap_matrix = {only_code: {only_code: 100.0}}

    # Enrich top_instruments with Security Master metadata
    for ti in top_instruments:
        ck = str(ti.get("canonical_id") or "")
        src = meta_by_ck.get(ck)
        if src:
            ti["canonical_key"] = src.get("canonical_key") or ck
            if src.get("display_name"):
                ti["name"] = src["display_name"]
            if src.get("display_ticker"):
                ti["ticker"] = src["display_ticker"]
            if src.get("sector_tr"):
                ti["sector_tr"] = src["sector_tr"]
            if src.get("sector"):
                ti["sector"] = src["sector"]
            if src.get("exchange"):
                ti["exchange"] = src["exchange"]
            if src.get("maturity_date"):
                ti["maturity_date"] = src["maturity_date"]
            if src.get("coupon_pct") is not None:
                ti["coupon_pct"] = src["coupon_pct"]
            if src.get("linked_fund_code"):
                ti["linked_fund_code"] = src["linked_fund_code"]

    # Sector exposure & Fixed-Income maturity/currency breakdown across covered portfolio
    covered_mv = sum(weights_tl[c] for c in valid_holdings)
    sector_exp: dict[str, float] = {}
    fi_weight_total = 0.0
    fi_mat_num = 0.0
    fi_mat_den = 0.0
    fi_curr: dict[str, float] = {}
    today_dt = date.today()

    if covered_mv > 0:
        for code, items in valid_holdings.items():
            fund_share = weights_tl[code] / covered_mv
            for it in items:
                eff_w = fund_share * float(it.get("weight_pct") or 0.0)
                if eff_w <= 0:
                    continue
                sec_lbl = it.get("sector_tr")
                if sec_lbl:
                    sector_exp[str(sec_lbl)] = round(sector_exp.get(str(sec_lbl), 0.0) + eff_w, 2)
                ac = str(it.get("asset_class") or "").lower()
                if ac in _FIXED_INCOME_CLASSES:
                    fi_weight_total += eff_w
                    curr = str(it.get("currency") or ("USD" if ac == "eurobond" else "TRY")).upper()
                    fi_curr[curr] = round(fi_curr.get(curr, 0.0) + eff_w, 2)
                    mat_s = it.get("maturity_date")
                    if mat_s:
                        try:
                            yrs = max(0.0, (date.fromisoformat(str(mat_s)[:10]) - today_dt).days / 365.25)
                            fi_mat_num += eff_w * yrs
                            fi_mat_den += eff_w
                        except ValueError:
                            pass

    fixed_income_summary = (
        {
            "total_weight_pct": round(fi_weight_total, 2),
            "weighted_avg_maturity_years": round(fi_mat_num / fi_mat_den, 2) if fi_mat_den > 0 else None,
            "currency_breakdown_pct": dict(sorted(fi_curr.items(), key=lambda kv: kv[1], reverse=True)),
        }
        if fi_weight_total > 0.5
        else None
    )

    # Founder concentration
    founder_pct: dict[str, float] = {}
    mgmt_fee_num = 0.0
    mgmt_fee_den = 0.0
    ter_num = 0.0
    ter_den = 0.0

    for code, mv in weights_tl.items():
        meta = metadata_by_fund.get(code) or {}
        founder = str(meta.get("founder") or "Bilinmeyen Kurucu").strip()
        founder_pct[founder] = round(founder_pct.get(founder, 0.0) + mv / total_mv * 100.0, 2)

        fee = meta.get("management_fee_annual")
        if fee is not None:
            mgmt_fee_num += mv * float(fee)
            mgmt_fee_den += mv

        exp = expenses_by_fund.get(code) or {}
        realized_ter = exp.get("realized_net_expense_ratio_pct") or exp.get(
            "realized_expense_ratio_pct"
        )
        if realized_ter is not None:
            ter_num += mv * float(realized_ter)
            ter_den += mv

    weighted_mgmt = round(mgmt_fee_num / mgmt_fee_den, 2) if mgmt_fee_den > 0 else 0.0
    weighted_ter = round(ter_num / ter_den, 2) if ter_den > 0 else None
    eff_cost_pct = weighted_ter if weighted_ter is not None else weighted_mgmt
    annual_cost_tl = round(total_mv * eff_cost_pct / 100.0, 2)

    return {
        "total_market_value_tl": round(total_mv, 2),
        "fund_weights_pct": dict(sorted(weights_pct.items(), key=lambda kv: kv[1], reverse=True)),
        "holdings_covered_pct": round(
            sum(weights_tl[c] for c in valid_holdings) / total_mv * 100.0, 2
        ),
        "overlap_matrix": overlap_matrix,
        "pairs": pairs,
        "top_instruments": top_instruments,
        "asset_class_exposure": dict(
            sorted(asset_exposure.items(), key=lambda kv: kv[1], reverse=True)
        ),
        "sector_exposure": dict(sorted(sector_exp.items(), key=lambda kv: kv[1], reverse=True)),
        "fixed_income_summary": fixed_income_summary,
        "founder_concentration": dict(
            sorted(founder_pct.items(), key=lambda kv: kv[1], reverse=True)
        ),
        "cost_analysis": {
            "weighted_management_fee_pct": weighted_mgmt,
            "weighted_realized_ter_pct": weighted_ter,
            "estimated_annual_cost_tl": annual_cost_tl,
        },
    }


def evaluate_ips_rules(
    rules: list[dict[str, Any]],
    summary: dict[str, Any],
    xray: dict[str, Any],
) -> dict[str, Any]:
    """Evaluate IPS strategy rules against live portfolio summary and X-Ray exposure."""
    total_mv = float(summary.get("total_market_value_tl") or 0.0)
    asset_exp = xray.get("asset_class_exposure") or {}
    fund_weights = xray.get("fund_weights_pct") or {}
    founder_conc = xray.get("founder_concentration") or {}
    top_inst = xray.get("top_instruments") or []
    cost = xray.get("cost_analysis") or {}

    results: list[dict[str, Any]] = []
    breach_count = 0

    for r in rules:
        rtype = str(r["rule_type"]).lower()
        tkey = str(r.get("target_key") or "").lower()
        min_p = r.get("min_pct")
        tgt_p = r.get("target_pct")
        max_p = r.get("max_pct")

        current_val: float | None = None
        if rtype == "target_asset_class":
            current_val = float(asset_exp.get(tkey, 0.0))
        elif rtype == "max_single_fund_pct":
            current_val = max(fund_weights.values(), default=0.0)
        elif rtype == "max_single_stock_pct":
            current_val = max(
                (float(i["effective_weight_pct"]) for i in top_inst),
                default=0.0,
            )
        elif rtype == "max_founder_pct":
            current_val = max(founder_conc.values(), default=0.0)
        elif rtype == "max_ter_pct":
            current_val = cost.get("weighted_realized_ter_pct")
            if current_val is None:
                current_val = cost.get("weighted_management_fee_pct")
        elif rtype == "min_cash_pct":
            current_val = round(
                sum(float(v) for k, v in asset_exp.items() if k in _CASH_ASSET_CLASSES), 2
            )

        status = "ok"
        if current_val is not None:
            if min_p is not None and current_val < float(min_p):
                status = "breach"
            elif max_p is not None and current_val > float(max_p):
                status = "breach"
            elif tgt_p is not None and abs(current_val - float(tgt_p)) > 5.0:
                status = "warning"
        if status == "breach":
            breach_count += 1

        rebalance_tl: float | None = None
        if (
            current_val is not None
            and tgt_p is not None
            and total_mv > 0
            and rtype != "max_ter_pct"
        ):
            rebalance_tl = round((float(tgt_p) - current_val) / 100.0 * total_mv, 2)

        results.append(
            {
                "rule_id": r["id"],
                "rule_type": rtype,
                "target_key": tkey,
                "current_pct": round(float(current_val), 2) if current_val is not None else None,
                "min_pct": min_p,
                "target_pct": tgt_p,
                "max_pct": max_p,
                "status": status,
                "rebalance_tl": rebalance_tl,
                "notes": r.get("notes", ""),
            }
        )

    return {
        "total_rules": len(results),
        "breaches": breach_count,
        "all_compliant": breach_count == 0,
        "checks": results,
    }
