"""Portfolio X-Ray (overlap, look-through exposure, founder concentration, TER) and IPS checks."""

from __future__ import annotations

from typing import Any

from fon_mcp._holdings import compute_fund_overlap

_CASH_ASSET_CLASSES = frozenset({"repo", "deposit", "fx_cash", "cash_collateral"})


def build_portfolio_xray(
    positions: list[dict[str, Any]],
    holdings_by_fund: dict[str, list[dict[str, Any]]],
    metadata_by_fund: dict[str, dict[str, Any]],
    expenses_by_fund: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    """Compute look-through holdings overlap, founder concentration, and weighted cost drag."""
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
            "founder_concentration": {},
            "cost_analysis": {
                "weighted_management_fee_pct": 0.0,
                "weighted_realized_ter_pct": None,
                "estimated_annual_cost_tl": 0.0,
            },
        }

    weights_tl = {str(p["fund_code"]).upper(): float(p["market_value_tl"]) for p in open_pos}
    weights_pct = {c: round(v / total_mv * 100.0, 2) for c, v in weights_tl.items()}

    # Overlap & look-through via fon-mcp's canonical engine
    valid_holdings = {
        c: items for c, items in holdings_by_fund.items() if items and c in weights_tl
    }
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
