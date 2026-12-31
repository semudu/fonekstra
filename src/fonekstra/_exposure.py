"""Recursive Fund-of-Funds look-through exposure engine (sector, country, asset class, instrument) & exposure-based fund search."""

from __future__ import annotations

import json
import logging
import threading
import time
from typing import Any

from fon_mcp import _db as market_db

from fonekstra._fund_classifier import macro_asset_bucket
from fonekstra._instruments import (
    country_to_tr,
    enrich_holding_items,
    ensure_instrument_schema,
)

logger = logging.getLogger(__name__)

ASSET_CLASS_TR: dict[str, str] = {
    "equity_foreign": "Yabancı Hisse",
    "equity_domestic": "BIST Hisse",
    "etf": "Borsa Yatırım Fonu (ETF)",
    "fund": "Yatırım Fonu",
    "eurobond": "Eurobond",
    "bond_gov": "Devlet Tahvili (DİBS)",
    "bond_corp": "Özel Sektör Tahvili",
    "sukuk": "Kira Sertifikası (Sukuk)",
    "precious_metal": "Kıymetli Maden",
    "derivative": "Türev / VİOP",
    "repo": "Repo / Ters Repo",
    "deposit": "Mevduat / Katılım",
    "fx_cash": "Döviz / Nakit",
    "cash_collateral": "Teminat / Nakit",
    "other": "Diğer",
}

_FALLBACK_SECTOR_BY_CLASS: dict[str, str] = {
    "bond_gov": "Devlet Borçlanması",
    "eurobond": "Eurobond & Döviz Borçlanma",
    "bond_corp": "Özel Sektör Borçlanması",
    "sukuk": "Kira Sertifikası (Sukuk)",
    "precious_metal": "Kıymetli Maden",
    "derivative": "Türev / VİOP",
    "repo": "Nakit & Para Piyasası",
    "deposit": "Nakit & Para Piyasası",
    "fx_cash": "Nakit & Para Piyasası",
    "cash_collateral": "Nakit & Para Piyasası",
}

_TEFAS_MACRO_TO_CLASS: dict[str, tuple[str, str, str]] = {
    # macro_asset_bucket() output -> (asset_class_key, sector_tr, country_code)
    "Hisse (TR)": ("equity_domestic", "BIST Hisse (Dolaylı)", "TR"),
    "Yabancı Hisse": ("equity_foreign", "Yabancı Hisse (Dolaylı)", "US"),
    "Para Piyasası & Mevduat": ("repo", "Nakit & Para Piyasası", "TR"),
    "Borçlanma & Sukuk": ("bond_gov", "Devlet Borçlanması", "TR"),
    "Altın & Maden": ("precious_metal", "Kıymetli Maden", "TR"),
    "Fon & GSYF/GYF": ("fund", "Yatırım Fonu / ETF", "TR"),
    "Diğer": ("other", "Diğer", "TR"),
}

_CACHE_LOCK = threading.RLock()
_BUILD_LOCK = threading.Lock()
_INDEX_CACHE: tuple[float, int, dict[str, dict[str, Any]]] | None = None
_INDEX_TTL_S = 90.0


def _load_latest_holdings_raw(
    con: Any, fund_code: str, as_of: str | None = None
) -> list[dict[str, Any]]:
    """Holdings of the newest report, or of the newest one dated on/before *as_of*."""
    until = "AND CAST(report_date AS VARCHAR) <= ?" if as_of else ""
    rep = con.execute(
        f"""
        SELECT report_id
        FROM fund_holdings_report
        WHERE UPPER(fund_code) = ? {until}
        ORDER BY COALESCE(report_date, '') DESC, parsed_at DESC
        LIMIT 1
        """,
        [fund_code.upper(), *([as_of] if as_of else [])],
    ).fetchone()
    if not rep:
        return []
    rows = con.execute(
        """
        SELECT canonical_id, isin, ticker, raw_name, asset_class, weight_pct
        FROM fund_holding_item
        WHERE report_id = ?
        ORDER BY COALESCE(weight_pct, 0) DESC
        """,
        [str(rep[0])],
    ).fetchall()
    return [
        {
            "canonical_id": str(ir[0]),
            "isin": ir[1],
            "ticker": ir[2],
            "raw_name": ir[3],
            "name": ir[3] or ir[2] or ir[0],
            "asset_class": str(ir[4] or "other"),
            "weight_pct": float(ir[5]) if ir[5] is not None else 0.0,
        }
        for ir in rows
    ]


def _load_tefas_alloc_raw(con: Any, fund_code: str, as_of: str | None = None) -> dict[str, float]:
    until = "AND CAST(date AS VARCHAR) <= ?" if as_of else ""
    row = con.execute(
        f"""
        SELECT asset_json
        FROM allocation_cache
        WHERE UPPER(fund_code) = ? {until}
        ORDER BY date DESC
        LIMIT 1
        """,
        [fund_code.upper(), *([as_of] if as_of else [])],
    ).fetchone()
    if not row or not row[0]:
        return {}
    try:
        parsed = json.loads(str(row[0]))
        assets = parsed.get("assets") if isinstance(parsed, dict) and "assets" in parsed else parsed
        if isinstance(assets, dict):
            return {
                str(k): float(v)
                for k, v in assets.items()
                if v is not None and float(v) > 0
            }
    except Exception:
        pass
    return {}


def compute_fund_exposure_breakdown(
    fund_code: str,
    *,
    max_depth: int = 2,
    prefetched_items: list[dict[str, Any]] | None = None,
    as_of: str | None = None,
) -> dict[str, Any]:
    """Compute look-through sector, country, asset-class, and instrument breakdown for *fund_code*.

    When a holding is itself a domestic TEFAS fund (``linked_fund_code``), recursively expands
    its holdings via its parsed KAP PDF (depth up to *max_depth*, cycle-safe) or falls back to
    its latest TEFAS ``allocation_cache`` so Fund-of-Funds get realistic look-through charts.
    With *as_of*, sub-funds are expanded with what they held on that date, not today.
    """
    ensure_instrument_schema()
    root_code = fund_code.strip().upper()
    sectors: dict[str, float] = {}
    countries: dict[str, float] = {}
    asset_classes: dict[str, float] = {}
    instruments: dict[str, dict[str, Any]] = {}
    lookthrough_funds: list[dict[str, Any]] = []

    def _add_leaf(
        w: float,
        *,
        ac: str,
        sector_tr: str | None,
        country_code: str | None,
        inst_key: str | None = None,
        inst_ticker: str | None = None,
        inst_name: str | None = None,
        indirect: bool = False,
    ) -> None:
        if w <= 0.001:
            return
        ac_k = (ac or "other").lower()
        asset_classes[ac_k] = asset_classes.get(ac_k, 0.0) + w
        sec = sector_tr or _FALLBACK_SECTOR_BY_CLASS.get(ac_k)
        if sec:
            sectors[sec] = sectors.get(sec, 0.0) + w
        cc = (country_code or ("TR" if ac_k in ("equity_domestic", "bond_gov", "bond_corp", "sukuk", "repo", "deposit") else "")).upper()
        if cc:
            countries[cc] = countries.get(cc, 0.0) + w
        if inst_key:
            slot = instruments.get(inst_key)
            if slot is None:
                slot = {
                    "canonical_key": inst_key,
                    "ticker": inst_ticker or inst_key,
                    "name": inst_name or inst_ticker or inst_key,
                    "asset_class": ac_k,
                    "sector_tr": sec,
                    "direct_pct": 0.0,
                    "indirect_pct": 0.0,
                }
                instruments[inst_key] = slot
            if indirect:
                slot["indirect_pct"] += w
            else:
                slot["direct_pct"] += w

    def _walk(code: str, scale: float, depth: int, visited: set[str], raw_override: list[dict[str, Any]] | None = None) -> None:
        if raw_override is not None:
            enriched = raw_override
        else:
            with market_db.cursor() as con:
                raw = _load_latest_holdings_raw(con, code, as_of)
            enriched = enrich_holding_items(raw) if raw else []

        if not enriched:
            return
        total_w = sum(float(x.get("weight_pct") or 0.0) for x in enriched)
        norm = (100.0 / total_w) if total_w > 105.0 else 1.0

        for it in enriched:
            w_eff = scale * float(it.get("weight_pct") or 0.0) * norm
            if w_eff <= 0.001:
                continue
            linked = str(it.get("linked_fund_code") or "").strip().upper()
            if linked and depth < max_depth and linked not in visited:
                with market_db.cursor() as con:
                    child_raw = _load_latest_holdings_raw(con, linked, as_of)
                if child_raw:
                    lookthrough_funds.append(
                        {"fund_code": linked, "weight_pct": round(w_eff, 2), "source": "kap_pdf"}
                    )
                    _walk(
                        linked,
                        w_eff / 100.0,
                        depth + 1,
                        visited | {linked},
                        raw_override=enrich_holding_items(child_raw),
                    )
                    continue
                with market_db.cursor() as con:
                    child_alloc = _load_tefas_alloc_raw(con, linked, as_of)
                if child_alloc:
                    lookthrough_funds.append(
                        {"fund_code": linked, "weight_pct": round(w_eff, 2), "source": "tefas_alloc"}
                    )
                    a_sum = sum(child_alloc.values()) or 100.0
                    for ak, av in child_alloc.items():
                        mb = macro_asset_bucket(ak)
                        m_ac, m_sec, m_cc = _TEFAS_MACRO_TO_CLASS.get(
                            mb, ("other", "Diğer", "TR")
                        )
                        _add_leaf(
                            w_eff * (av / a_sum),
                            ac=m_ac,
                            sector_tr=m_sec,
                            country_code=m_cc,
                            indirect=True,
                        )
                    continue

            ac = str(it.get("asset_class") or "other").lower()
            sec_tr = it.get("sector_tr")
            cc = it.get("country")
            ck = str(it.get("canonical_key") or it.get("canonical_id") or "")
            _add_leaf(
                w_eff,
                ac=ac,
                sector_tr=str(sec_tr) if sec_tr else None,
                country_code=str(cc) if cc else None,
                inst_key=ck if ac not in ("repo", "deposit", "cash_collateral", "fx_cash") else None,
                inst_ticker=str(it.get("display_ticker") or it.get("ticker") or ck),
                inst_name=str(it.get("display_name") or it.get("name") or ck),
                indirect=depth > 0,
            )

    try:
        _walk(root_code, 1.0, 0, {root_code}, raw_override=prefetched_items)
    except Exception as exc:
        logger.debug("Exposure breakdown failed for %s: %s", root_code, exc)

    sec_list = [
        {"label": k, "pct": round(v, 2)}
        for k, v in sorted(sectors.items(), key=lambda kv: kv[1], reverse=True)
        if v >= 0.1
    ]
    ctry_list = [
        {"code": k, "label": country_to_tr(k) or k, "pct": round(v, 2)}
        for k, v in sorted(countries.items(), key=lambda kv: kv[1], reverse=True)
        if v >= 0.1
    ]
    ac_list = [
        {"key": k, "label": ASSET_CLASS_TR.get(k, k), "pct": round(v, 2)}
        for k, v in sorted(asset_classes.items(), key=lambda kv: kv[1], reverse=True)
        if v >= 0.1
    ]
    top_inst = sorted(
        (
            {
                **v,
                "direct_pct": round(v["direct_pct"], 2),
                "indirect_pct": round(v["indirect_pct"], 2),
                "total_pct": round(v["direct_pct"] + v["indirect_pct"], 2),
            }
            for v in instruments.values()
        ),
        key=lambda x: x["total_pct"],
        reverse=True,
    )

    return {
        "sectors": sec_list,
        "countries": ctry_list,
        "asset_classes": ac_list,
        "lookthrough_funds": lookthrough_funds,
        "lookthrough_instruments": top_inst[:30],
        "coverage_pct": round(sum(x["pct"] for x in ac_list), 1),
    }


def _load_all_fund_exposures() -> dict[str, dict[str, Any]]:
    """Build cached exposure index across all parsed funds in DuckDB (90s TTL).

    A full rebuild takes minutes on a large warehouse, so an expired index is
    served as-is while a single background thread rebuilds it. Only the very
    first build makes callers wait.
    """
    ensure_instrument_schema()
    sig = 0
    try:
        with market_db.cursor() as con:
            r = con.execute(
                "SELECT (SELECT COUNT(*) FROM fund_holdings_report) + (SELECT COUNT(*) FROM instrument_master)"
            ).fetchone()
            sig = int(r[0] or 0) if r else 0
    except Exception:
        return {}

    now = time.monotonic()
    with _CACHE_LOCK:
        cached = _INDEX_CACHE
    if cached is None:
        with _BUILD_LOCK:
            with _CACHE_LOCK:
                cached = _INDEX_CACHE
            return cached[2] if cached is not None else _build_exposure_index(sig)

    if cached[1] != sig or (now - cached[0]) >= _INDEX_TTL_S:
        if _BUILD_LOCK.acquire(blocking=False):
            threading.Thread(
                target=_refresh_exposure_index,
                args=(sig,),
                daemon=True,
                name="fonekstra-exposure-index",
            ).start()
    return cached[2]


def _refresh_exposure_index(sig: int) -> None:
    """Rebuild in the background; the caller already holds ``_BUILD_LOCK``."""
    try:
        _build_exposure_index(sig)
    except Exception:
        logger.exception("Exposure index rebuild failed")
    finally:
        _BUILD_LOCK.release()


def _build_exposure_index(sig: int) -> dict[str, dict[str, Any]]:
    global _INDEX_CACHE

    fund_codes: list[str] = []
    try:
        with market_db.cursor() as con:
            rows = con.execute(
                "SELECT DISTINCT UPPER(fund_code) FROM fund_holdings_report"
            ).fetchall()
            fund_codes = [str(r[0]).upper() for r in rows]
    except Exception as exc:
        logger.debug("Exposure index scan failed: %s", exc)
        return {}

    idx: dict[str, dict[str, Any]] = {}
    for fc in fund_codes:
        idx[fc] = compute_fund_exposure_breakdown(fc, max_depth=2)

    with _CACHE_LOCK:
        # TTL derleme bittiğinde başlar; yoksa uzun derleme doğduğu anda eskimiş olur.
        _INDEX_CACHE = (time.monotonic(), sig, idx)
    return idx


def get_exposure_facets() -> dict[str, Any]:
    """Return available sectors, countries, and asset classes across all parsed funds."""
    idx = _load_all_fund_exposures()
    sec_stats: dict[str, tuple[int, float]] = {}
    ctry_stats: dict[str, tuple[str, int, float]] = {}
    ac_stats: dict[str, tuple[str, int, float]] = {}

    for bd in idx.values():
        for s in bd["sectors"]:
            if s["pct"] < 1.0:
                continue
            c, mx = sec_stats.get(s["label"], (0, 0.0))
            sec_stats[s["label"]] = (c + 1, max(mx, s["pct"]))
        for ct in bd["countries"]:
            if ct["pct"] < 1.0:
                continue
            lbl, c, mx = ctry_stats.get(ct["code"], (ct["label"], 0, 0.0))
            ctry_stats[ct["code"]] = (lbl, c + 1, max(mx, ct["pct"]))
        for ac in bd["asset_classes"]:
            if ac["pct"] < 1.0:
                continue
            lbl, c, mx = ac_stats.get(ac["key"], (ac["label"], 0, 0.0))
            ac_stats[ac["key"]] = (lbl, c + 1, max(mx, ac["pct"]))

    return {
        "parsed_funds_count": len(idx),
        "sectors": [
            {"label": k, "fund_count": c, "max_pct": round(mx, 1)}
            for k, (c, mx) in sorted(sec_stats.items(), key=lambda kv: (-kv[1][0], -kv[1][1]))
        ],
        "countries": [
            {"code": k, "label": lbl, "fund_count": c, "max_pct": round(mx, 1)}
            for k, (lbl, c, mx) in sorted(ctry_stats.items(), key=lambda kv: (-kv[1][1], -kv[1][2]))
        ],
        "asset_classes": [
            {"key": k, "label": lbl, "fund_count": c, "max_pct": round(mx, 1)}
            for k, (lbl, c, mx) in sorted(ac_stats.items(), key=lambda kv: (-kv[1][1], -kv[1][2]))
        ],
    }


def find_funds_by_exposure(
    *,
    sector: str | None = None,
    country: str | None = None,
    asset_class: str | None = None,
    instrument: str | None = None,
    min_weight_pct: float = 1.0,
    limit: int = 30,
) -> dict[str, Any]:
    """Find funds matching sector, country, asset-class, and/or instrument exposure (including indirect Fund-of-Funds look-through)."""
    from fonekstra._screener import load_universe

    idx = _load_all_fund_exposures()
    uni = load_universe()
    uni_map = {str(f["fund_code"]).upper(): f for f in uni.get("funds", [])}

    sec_q = (sector or "").strip().lower()
    ctry_q = (country or "").strip().lower()
    ac_q = (asset_class or "").strip().lower()
    inst_q = (instrument or "").strip().upper()
    min_w = max(0.0, float(min_weight_pct))

    matches: list[dict[str, Any]] = []
    for fc, bd in idx.items():
        matched_weights: list[float] = []
        matched_reasons: list[str] = []

        if sec_q:
            w = sum(
                s["pct"]
                for s in bd["sectors"]
                if sec_q in s["label"].lower()
            )
            if w < min_w:
                continue
            matched_weights.append(w)
            matched_reasons.append(f"Sektör %{w:.1f}")

        if ctry_q:
            w = sum(
                ct["pct"]
                for ct in bd["countries"]
                if ctry_q == ct["code"].lower() or ctry_q in ct["label"].lower()
            )
            if w < min_w:
                continue
            matched_weights.append(w)
            matched_reasons.append(f"Ülke %{w:.1f}")

        if ac_q:
            w = sum(
                ac["pct"]
                for ac in bd["asset_classes"]
                if ac_q == ac["key"].lower() or ac_q in ac["label"].lower()
            )
            if w < min_w:
                continue
            matched_weights.append(w)
            matched_reasons.append(f"Tür %{w:.1f}")

        if inst_q:
            w = 0.0
            direct_w = 0.0
            indirect_w = 0.0
            for ins in bd["lookthrough_instruments"]:
                hay = f"{ins['canonical_key']} {ins['ticker']} {ins['name']}".upper()
                if inst_q in hay:
                    w += float(ins["total_pct"])
                    direct_w += float(ins["direct_pct"])
                    indirect_w += float(ins["indirect_pct"])
            if w < min_w:
                continue
            matched_weights.append(w)
            lbl_extra = f" (dolaylı %{indirect_w:.1f})" if indirect_w >= 0.1 else ""
            matched_reasons.append(f"{inst_q} %{w:.1f}{lbl_extra}")

        if not (sec_q or ctry_q or ac_q or inst_q):
            top_sec = bd["sectors"][0] if bd["sectors"] else None
            primary_w = top_sec["pct"] if top_sec else bd["coverage_pct"]
            matched_reasons.append(f"{top_sec['label']} %{top_sec['pct']:.1f}" if top_sec else "X-Ray")
        else:
            primary_w = round(min(matched_weights), 2) if matched_weights else 0.0

        u = uni_map.get(fc, {})
        matches.append(
            {
                "fund_code": fc,
                "title": u.get("title") or fc,
                "fund_type": u.get("fund_type") or "YAT",
                "category": u.get("category") or "diger",
                "category_label": u.get("category_label") or "",
                "founder": u.get("founder"),
                "portfolio_size": u.get("portfolio_size"),
                "ret_1m": u.get("ret_1m"),
                "ret_1y": u.get("ret_1y"),
                "risk_value": u.get("risk_value"),
                "score": u.get("score"),
                "exposure_pct": round(primary_w, 2),
                "match_summary": " · ".join(matched_reasons),
                "top_sectors": bd["sectors"][:3],
                "has_lookthrough": len(bd["lookthrough_funds"]) > 0,
                "lookthrough_count": len(bd["lookthrough_funds"]),
            }
        )

    matches.sort(key=lambda x: (x["exposure_pct"], x.get("portfolio_size") or 0.0), reverse=True)
    return {
        "parsed_funds_count": len(idx),
        "total": len(matches),
        "items": matches[: max(1, min(int(limit), 100))],
    }
