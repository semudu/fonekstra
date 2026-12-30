"""Portfolio managers track record & aggregation engine over local DuckDB metadata."""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from fon_mcp import _db as market_db

from fonekstra._fund_classifier import fold_tr, normalize_founder_name, upper_tr
from fonekstra._screener import load_universe

logger = logging.getLogger(__name__)

_TR_LOWER_MAP = str.maketrans("İIÖÜŞÇĞ", "iıöüşçğ")
_MANAGER_SORT_KEYS = frozenset(
    {
        "total_aum_tl",
        "fund_count",
        "avg_score",
        "avg_ret_1y",
        "aum_weighted_ret_1y",
        "total_investors",
    }
)


def normalize_manager_key(raw: str | None) -> str:
    """Canonical ASCII-folded lookup key for deduplicating Turkish manager names."""
    if not raw:
        return ""
    cleaned = re.sub(r"\s+", " ", str(raw).strip())
    return fold_tr(cleaned)


def format_manager_display_name(raw: str) -> str:
    """Format an ALL-CAPS KAP manager name into readable Turkish Title Case."""
    cleaned = re.sub(r"\s+", " ", raw.strip())
    if not cleaned:
        return ""
    out_words: list[str] = []
    for w in cleaned.split(" "):
        up = upper_tr(w)
        if not up:
            continue
        low = up[1:].translate(_TR_LOWER_MAP).lower() if len(up) > 1 else ""
        out_words.append(up[0] + low)
    return " ".join(out_words)


def format_kap_date(raw: Any) -> str | None:
    """Normalize KAP date strings like ``20251110000000`` or ``2025-11-10`` to ISO ``YYYY-MM-DD``."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    if len(s) >= 8 and s[:8].isdigit():
        return f"{s[:4]}-{s[4:6]}-{s[6:8]}"
    if len(s) >= 10 and s[4] == "-" and s[7] == "-":
        return s[:10]
    return s


def _parse_exp_years(raw: Any) -> float | None:
    if raw is None:
        return None
    s = str(raw).strip().replace(",", ".")
    m = re.search(r"\d+(?:\.\d+)?", s)
    if not m:
        return None
    try:
        return float(m.group(0))
    except ValueError:
        return None


def _split_licenses(raw: Any) -> list[str]:
    if not raw:
        return []
    if isinstance(raw, list):
        return [str(x).strip() for x in raw if str(x).strip()]
    parts = [p.strip() for p in re.split(r"[,;\n]+", str(raw)) if p.strip()]
    return parts


def _aggregate_managers() -> tuple[dict[str, dict[str, Any]], int]:
    """Aggregate all portfolio managers from ``fund_metadata`` joined with live universe metrics."""
    universe = load_universe()
    uni_map = {str(f["fund_code"]).upper(): f for f in universe["funds"]}

    rows: list[tuple[Any, ...]] = []
    try:
        with market_db.cursor() as con:
            rows = con.execute(
                """
                SELECT fund_code, title, founder, portfolio_managers_json, raw_json
                FROM fund_metadata
                WHERE (portfolio_managers_json IS NOT NULL AND portfolio_managers_json != '' AND portfolio_managers_json != '[]')
                   OR raw_json IS NOT NULL
                """
            ).fetchall()
    except Exception as exc:
        logger.debug("Manager metadata scan failed: %s", exc)
        return {}, 0

    agg: dict[str, dict[str, Any]] = {}
    profiled_funds_with_managers = 0

    for fund_code_raw, meta_title, meta_founder, pm_json, raw_json in rows:
        code = str(fund_code_raw).upper()
        managers_list: list[dict[str, Any]] = []
        if pm_json:
            try:
                parsed = json.loads(pm_json)
                if isinstance(parsed, list):
                    managers_list = [x for x in parsed if isinstance(x, dict)]
            except (ValueError, TypeError):
                managers_list = []
        if not managers_list and raw_json:
            try:
                raw_obj = json.loads(raw_json)
                if isinstance(raw_obj, dict) and isinstance(raw_obj.get("portfolio_managers"), list):
                    managers_list = [x for x in raw_obj["portfolio_managers"] if isinstance(x, dict)]
            except (ValueError, TypeError):
                managers_list = []

        if not managers_list:
            continue
        profiled_funds_with_managers += 1

        uni = uni_map.get(code)
        founder_norm = (
            normalize_founder_name(meta_founder)
            or (uni.get("founder") if uni else None)
            or None
        )
        fund_entry_base = {
            "fund_code": code,
            "title": str((uni or {}).get("title") or meta_title or code),
            "fund_type": str((uni or {}).get("fund_type") or "YAT"),
            "category": (uni or {}).get("category") or "diger",
            "category_label": (uni or {}).get("category_label") or "Diğer",
            "founder": founder_norm,
            "is_liquidated": bool((uni or {}).get("is_liquidated", False)),
            "portfolio_size": (uni or {}).get("portfolio_size"),
            "person_count": (uni or {}).get("person_count"),
            "ret_1m": (uni or {}).get("ret_1m"),
            "ret_1y": (uni or {}).get("ret_1y"),
            "ret_3y": (uni or {}).get("ret_3y"),
            "sharpe_1y": (uni or {}).get("sharpe_1y"),
            "max_drawdown_1y": (uni or {}).get("max_drawdown_1y"),
            "risk_value": (uni or {}).get("risk_value"),
            "score": (uni or {}).get("score"),
        }

        seen_in_fund: set[str] = set()
        for mgr in managers_list:
            raw_name = str(mgr.get("name") or "").strip()
            key = normalize_manager_key(raw_name)
            if not key or key in seen_in_fund:
                continue
            seen_in_fund.add(key)

            rec = agg.get(key)
            if rec is None:
                rec = {
                    "key": key,
                    "name": format_manager_display_name(raw_name),
                    "experience_years_num": None,
                    "experience_years": None,
                    "licenses_set": set(),
                    "recent_roles": "",
                    "founders_set": set(),
                    "funds": [],
                }
                agg[key] = rec

            exp_raw = mgr.get("experience_years")
            exp_num = _parse_exp_years(exp_raw)
            if exp_num is not None and (
                rec["experience_years_num"] is None or exp_num > rec["experience_years_num"]
            ):
                rec["experience_years_num"] = exp_num
                rec["experience_years"] = (
                    int(exp_num) if exp_num.is_integer() else round(exp_num, 1)
                )

            for lic in _split_licenses(mgr.get("licenses")):
                rec["licenses_set"].add(lic)

            roles = str(mgr.get("recent_roles") or mgr.get("title") or mgr.get("role") or "").strip()
            if len(roles) > len(rec["recent_roles"]):
                rec["recent_roles"] = roles

            if founder_norm:
                rec["founders_set"].add(founder_norm)

            rec["funds"].append(
                {
                    **fund_entry_base,
                    "appointed_date": format_kap_date(mgr.get("appointed_date")),
                }
            )

    return agg, profiled_funds_with_managers


def _finalize_manager(rec: dict[str, Any], *, include_all_funds: bool = False) -> dict[str, Any]:
    funds: list[dict[str, Any]] = sorted(
        rec["funds"],
        key=lambda f: float(f.get("portfolio_size") or 0.0),
        reverse=True,
    )
    active_funds = [f for f in funds if not f.get("is_liquidated")]
    total_aum = sum(float(f.get("portfolio_size") or 0.0) for f in active_funds)
    total_investors = sum(int(f.get("person_count") or 0) for f in active_funds)

    r1y_vals = [float(f["ret_1y"]) for f in active_funds if f.get("ret_1y") is not None]
    r3y_vals = [float(f["ret_3y"]) for f in active_funds if f.get("ret_3y") is not None]
    sharpe_vals = [float(f["sharpe_1y"]) for f in active_funds if f.get("sharpe_1y") is not None]
    score_vals = [float(f["score"]) for f in active_funds if f.get("score") is not None]

    w_num = 0.0
    w_den = 0.0
    for f in active_funds:
        if f.get("ret_1y") is not None and f.get("portfolio_size"):
            aum = float(f["portfolio_size"])
            if aum > 0:
                w_num += aum * float(f["ret_1y"])
                w_den += aum

    avg_r1y = round(sum(r1y_vals) / len(r1y_vals), 2) if r1y_vals else None
    w_r1y = round(w_num / w_den, 2) if w_den > 0 else avg_r1y
    avg_r3y = round(sum(r3y_vals) / len(r3y_vals), 2) if r3y_vals else None
    avg_sharpe = round(sum(sharpe_vals) / len(sharpe_vals), 2) if sharpe_vals else None
    avg_score = round(sum(score_vals) / len(score_vals), 1) if score_vals else None

    out: dict[str, Any] = {
        "key": rec["key"],
        "name": rec["name"],
        "experience_years": rec["experience_years"],
        "licenses": sorted(rec["licenses_set"]),
        "recent_roles": rec["recent_roles"],
        "founders": sorted(rec["founders_set"]),
        "fund_count": len(funds),
        "active_fund_count": len(active_funds),
        "total_aum_tl": round(total_aum, 2),
        "total_investors": total_investors,
        "avg_ret_1y": avg_r1y,
        "aum_weighted_ret_1y": w_r1y,
        "avg_ret_3y": avg_r3y,
        "avg_sharpe_1y": avg_sharpe,
        "avg_score": avg_score,
        "top_funds": [
            {
                "fund_code": f["fund_code"],
                "title": f["title"],
                "category_label": f["category_label"],
                "ret_1y": f["ret_1y"],
                "score": f["score"],
                "portfolio_size": f["portfolio_size"],
            }
            for f in funds[:3]
        ],
    }

    if include_all_funds:
        cat_agg: dict[str, dict[str, Any]] = {}
        for f in active_funds:
            cl = str(f.get("category_label") or "Diğer")
            entry = cat_agg.setdefault(cl, {"category_label": cl, "fund_count": 0, "aum_tl": 0.0})
            entry["fund_count"] += 1
            entry["aum_tl"] += float(f.get("portfolio_size") or 0.0)
        cat_rows = sorted(cat_agg.values(), key=lambda x: x["aum_tl"], reverse=True)
        for row in cat_rows:
            row["aum_tl"] = round(row["aum_tl"], 2)
            row["share_pct"] = round(row["aum_tl"] / total_aum * 100.0, 2) if total_aum > 0 else 0.0
        out["funds"] = funds
        out["category_breakdown"] = cat_rows

    return out


def list_portfolio_managers(
    *,
    query: str = "",
    sort_by: str = "total_aum_tl",
    sort_desc: bool = True,
    limit: int = 100,
) -> dict[str, Any]:
    """List and rank portfolio managers across all profiled funds in DuckDB."""
    agg, profiled_funds = _aggregate_managers()
    items = [_finalize_manager(rec, include_all_funds=False) for rec in agg.values()]

    q_fold = normalize_manager_key(query)
    if q_fold:
        filtered: list[dict[str, Any]] = []
        for it in items:
            if q_fold in it["key"]:
                filtered.append(it)
                continue
            if any(q_fold in fold_tr(f) for f in it["founders"]):
                filtered.append(it)
                continue
            if any(q_fold in fold_tr(tf["fund_code"]) for tf in it["top_funds"]):
                filtered.append(it)
                continue
            # Check full fund list for code match
            rec = agg.get(it["key"])
            if rec and any(q_fold in fold_tr(f["fund_code"]) for f in rec["funds"]):
                filtered.append(it)
        items = filtered

    eff_sort = sort_by if sort_by in _MANAGER_SORT_KEYS else "total_aum_tl"

    def _sort_val(item: dict[str, Any]) -> tuple[int, float]:
        val = item.get(eff_sort)
        if val is None:
            return (1, 0.0) if sort_desc else (1, 0.0)
        return (0, float(val))

    if sort_desc:
        items.sort(key=lambda x: (_sort_val(x)[0] == 0, _sort_val(x)[1]), reverse=True)
    else:
        items.sort(key=lambda x: (_sort_val(x)[0], _sort_val(x)[1]))

    eff_limit = max(1, min(int(limit), 500))
    return {
        "total_managers": len(items),
        "profiled_funds_count": profiled_funds,
        "items": items[:eff_limit],
    }


def get_manager_detail(manager_name: str) -> dict[str, Any] | None:
    """Return full track record dossier for a single portfolio manager."""
    target_key = normalize_manager_key(manager_name)
    if not target_key:
        return None
    agg, _profiled_funds = _aggregate_managers()
    rec = agg.get(target_key)
    if rec is None:
        # Partial match fallback
        matches = [r for k, r in agg.items() if target_key in k]
        if len(matches) == 1:
            rec = matches[0]
        elif matches:
            matches.sort(key=lambda r: len(r["funds"]), reverse=True)
            rec = matches[0]
    if rec is None:
        return None
    return _finalize_manager(rec, include_all_funds=True)
