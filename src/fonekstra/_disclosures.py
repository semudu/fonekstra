"""KAP disclosure classification, local FTS reader, and portfolio/watchlist notification feed."""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import TYPE_CHECKING, Any

from fon_mcp import _db as market_db

from fonekstra._hydration import compute_open_and_closed_funds

if TYPE_CHECKING:
    from fonekstra._service import FonekstraService

logger = logging.getLogger(__name__)

_NOISE_RE = re.compile(r"borsa\s+d[ıi][şs][ıi]\s+(?:repo|ters\s+repo|vaad)", re.IGNORECASE)
_PDR_RE = re.compile(
    r"portf[öo]y\s+da[ğg][ıi]l[ıi]m|kesinle[şs]en\s+portf[öo]y", re.IGNORECASE
)
_FEE_PROSPECTUS_RE = re.compile(
    r"izahname|yat[ıi]r[ıi]mc[ıi]\s+bilgi\s+formu|s[üu]rekli\s+bilgilendirme|"
    r"i[çc]t[üu]z[üu]k|gider\s+oran[ıi]|fon\s+gider|y[öo]netim\s+[üu]cret|"
    r"kar[şs][ıi]la[şs]t[ıi]rma\s+[öo]l[çc][üu]t|e[şs]ik\s+de[ğg]er|fon\s+bilgileri",
    re.IGNORECASE,
)
_SPECIAL_RE = re.compile(
    r"[öo]zel\s+durum|ola[ğg]an[üu]st[üu]|tasfiye|devir|birle[şs]me|"
    r"unvan|k[ıi]s[ıi]tlama|durdurma|kapat[ıi]l|pay\s+al[ıi]m.*sat[ıi]m.*esas|"
    r"portf[öo]y\s+y[öo]netici",
    re.IGNORECASE,
)
_PERF_FIN_RE = re.compile(
    r"performans\s+sunum|kar\s+pay[ıi]|temett[üu]|finansal\s+rapor|finansal\s+tablo|y[ıi]ll[ıi]k\s+rapor",
    re.IGNORECASE,
)

CATEGORY_LABELS: dict[str, str] = {
    "pdr": "Portföy Dağılımı",
    "prospectus_fee": "İzahname & Ücret",
    "special_event": "Özel Durum",
    "performance_dividend": "Finansal & Performans",
    "general": "Genel Bildirim",
    "noise": "Günlük İşlem",
}

_EXPECTED_CACHE_LOCK = threading.RLock()
_EXPECTED_CACHE: dict[str, tuple[float, list[dict[str, Any]]]] = {}
_EXPECTED_TTL_S = 6 * 3600.0


def classify_disclosure(subject: str | None, summary: str | None = None) -> dict[str, Any]:
    """Classify a KAP disclosure subject/summary into semantic importance categories."""
    subj = str(subject or "").strip()
    summ = str(summary or "").strip()
    combined = f"{subj} {summ}".strip()

    if _NOISE_RE.search(subj):
        cat = "noise"
        important = False
    elif _PDR_RE.search(subj):
        cat = "pdr"
        important = True
    elif _SPECIAL_RE.search(combined):
        cat = "special_event"
        important = True
    elif _FEE_PROSPECTUS_RE.search(subj):
        cat = "prospectus_fee"
        important = True
    elif _PERF_FIN_RE.search(subj):
        cat = "performance_dividend"
        important = True
    else:
        cat = "general"
        important = False

    return {
        "category": cat,
        "category_label": CATEGORY_LABELS[cat],
        "is_important": important,
    }


def _enrich_item(
    raw: dict[str, Any],
    *,
    scope: str | None = None,
    fund_title: str | None = None,
) -> dict[str, Any]:
    code = str(raw.get("fund_code") or "").strip().upper()
    subj = str(raw.get("subject") or "").strip()
    summ = str(raw.get("summary") or "").strip()
    pub = str(raw.get("publish_datetime") or raw.get("publish_date") or "").strip()
    url = str(raw.get("url") or "").strip()
    idx = raw.get("index") or raw.get("disclosure_index")
    meta = classify_disclosure(subj, summ)
    item_id = (
        str(raw.get("id"))
        if raw.get("id")
        else (f"disc:{idx}" if idx is not None else f"disc:{code}:{pub[:10]}:{subj[:24]}")
    )
    out: dict[str, Any] = {
        "id": item_id,
        "index": int(idx) if idx is not None else None,
        "fund_code": code,
        "company_name": str(raw.get("company_name") or "").strip() or None,
        "subject": subj,
        "summary": summ,
        "publish_datetime": pub,
        "url": url,
        "source": str(raw.get("source") or "kap"),
        **meta,
    }
    if scope is not None:
        out["scope"] = scope
    if fund_title:
        out["fund_title"] = fund_title
    return out


def load_fund_disclosures_local(
    fund_code: str,
    *,
    days_back: int = 365,
    limit: int = 20,
    important_only: bool = False,
) -> list[dict[str, Any]]:
    """Instant local read of KAP disclosures for *fund_code* from DuckDB ``disclosure_fts`` + parsed PDRs."""
    code = fund_code.strip().upper()
    if not code:
        return []
    cutoff = (date.today() - timedelta(days=max(1, int(days_back)))).isoformat()
    items: list[dict[str, Any]] = []
    seen_pdr_dates: set[str] = set()

    try:
        with market_db.cursor() as con:
            rows = con.execute(
                """
                SELECT disclosure_index, fund_code, company_name, subject, summary,
                       CAST(publish_date AS VARCHAR) AS pub_dt, url
                FROM disclosure_fts
                WHERE UPPER(fund_code) = ?
                  AND publish_date >= CAST(? AS DATE)
                ORDER BY publish_date DESC, disclosure_index DESC
                LIMIT ?
                """,
                [code, cutoff, max(int(limit) * 3, 60)],
            ).fetchall()

            for r in rows:
                enriched = _enrich_item(
                    {
                        "index": r[0],
                        "fund_code": r[1],
                        "company_name": r[2],
                        "subject": r[3],
                        "summary": r[4],
                        "publish_datetime": str(r[5])[:10] if r[5] else "",
                        "url": r[6],
                    }
                )
                if enriched["category"] == "noise":
                    continue
                if enriched["category"] == "pdr" and enriched["publish_datetime"]:
                    seen_pdr_dates.add(enriched["publish_datetime"][:7])
                if important_only and not enriched["is_important"]:
                    continue
                items.append(enriched)

            # Supplement with parsed KAP holdings reports not yet represented in disclosure_fts
            h_rows = con.execute(
                """
                SELECT report_id, CAST(report_date AS VARCHAR), source_url, item_count, confidence
                FROM fund_holdings_report
                WHERE UPPER(fund_code) = ?
                  AND report_date IS NOT NULL
                  AND report_date >= ?
                ORDER BY report_date DESC
                LIMIT 6
                """,
                [code, cutoff],
            ).fetchall()
            for rid, rdt, surl, cnt, conf in h_rows:
                rdt_str = str(rdt or "")[:10]
                if not rdt_str or rdt_str[:7] in seen_pdr_dates:
                    continue
                seen_pdr_dates.add(rdt_str[:7])
                items.append(
                    _enrich_item(
                        {
                            "id": f"pdr:{code}:{rdt_str}",
                            "fund_code": code,
                            "subject": "Portföy Dağılım Raporu",
                            "summary": (
                                f"{rdt_str} tarihli portföy dağılım raporu indirildi "
                                f"({int(cnt or 0)} pozisyon ayrıştırıldı)."
                            ),
                            "publish_datetime": rdt_str,
                            "url": str(surl or ""),
                            "source": "holdings_pdf",
                        }
                    )
                )
    except Exception as exc:
        logger.debug("Local disclosures read failed for %s: %s", code, exc)

    items.sort(key=lambda d: (d.get("publish_datetime") or "", d.get("index") or 0), reverse=True)
    return items[: int(limit)]


def sync_fund_disclosures_live(
    service: FonekstraService,
    fund_code: str,
    *,
    days_back: int = 180,
    limit: int = 25,
    important_only: bool = False,
) -> dict[str, Any]:
    """Fetch live KAP disclosures for *fund_code* (populating DuckDB FTS) and return classified list."""
    code = fund_code.strip().upper()
    end_dt = date.today()
    start_dt = end_dt - timedelta(days=max(7, min(int(days_back), 365)))
    source = "cache"
    try:
        res = service.market_tools()["get_fund_disclosures"](
            code,
            start_dt.isoformat(),
            end_dt.isoformat(),
            important_only=False,
        )
        source = str(res.get("source") or "api")
    except Exception as exc:
        logger.debug("Live disclosure fetch failed for %s: %s", code, exc)
        source = "local_fallback"

    items = load_fund_disclosures_local(
        code,
        days_back=days_back,
        limit=limit,
        important_only=important_only,
    )
    return {
        "fund_code": code,
        "days_back": days_back,
        "source": source,
        "count": len(items),
        "disclosures": items,
    }


def _load_fund_titles(codes: list[str]) -> dict[str, str]:
    if not codes:
        return {}
    out: dict[str, str] = {}
    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT c.fund_code, COALESCE(m.title, c.title) AS title
                FROM fund_catalog c
                LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                WHERE UPPER(c.fund_code) IN ({ph})
                """,
                codes,
            ).fetchall()
            for c, t in rows:
                if t:
                    out[str(c).upper()] = str(t)
    except Exception as exc:
        logger.debug("Fund title batch read skipped: %s", exc)
    return out


def _get_expected_cached(
    service: FonekstraService, codes: list[str], *, fetch_live: bool = False
) -> list[dict[str, Any]]:
    if not codes:
        return []
    key = ",".join(sorted(codes))
    now = time.monotonic()
    with _EXPECTED_CACHE_LOCK:
        cached = _EXPECTED_CACHE.get(key)
        if cached and not fetch_live and (now - cached[0]) < _EXPECTED_TTL_S:
            return cached[1]

    if not fetch_live:
        return cached[1] if cached else []

    try:
        res = service.market_tools()["get_expected_disclosures"](codes)
        items = list(res.get("items") or [])[:25]
        with _EXPECTED_CACHE_LOCK:
            _EXPECTED_CACHE[key] = (now, items)
        return items
    except Exception as exc:
        logger.debug("Expected disclosures live fetch skipped: %s", exc)
        return cached[1] if cached else []


def get_portfolio_notifications(
    service: FonekstraService,
    portfolio: int | str | None = None,
    *,
    days_back: int = 45,
    fetch_live: bool = False,
    include_watchlist: bool = True,
) -> dict[str, Any]:
    """Return local-first KAP notifications for open portfolio + watchlist funds.

    When *fetch_live* is False (default for fast top-bar polling), reads instantly from
    DuckDB ``disclosure_fts`` and ``fund_holdings_report``. When *fetch_live* is True,
    refreshes disclosures and expected reporting dates from KAP first.
    """
    if service.security.is_locked():
        return {
            "funds": [],
            "portfolio_funds": [],
            "watchlist_funds": [],
            "expected": [],
            "recent_important": [],
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    pf_id = (
        int(service.resolve_portfolio(portfolio)["id"])
        if portfolio is not None
        else None
    )
    txs = service.portfolio_db.list_transactions(portfolio_id=pf_id)
    open_funds, _closed, _ = compute_open_and_closed_funds(txs)
    open_set = set(open_funds)

    watch_funds: list[str] = []
    if include_watchlist:
        watch_funds = [
            str(w["fund_code"]).upper()
            for w in service.portfolio_db.list_watchlist()
            if str(w.get("fund_code") or "").strip()
        ]
    all_funds = list(dict.fromkeys([*open_funds, *watch_funds]))

    if not all_funds:
        return {
            "funds": [],
            "portfolio_funds": [],
            "watchlist_funds": [],
            "expected": [],
            "recent_important": [],
            "checked_at": datetime.now(timezone.utc).isoformat(),
        }

    if fetch_live:
        end_dt = date.today()
        start_dt = end_dt - timedelta(days=max(7, min(int(days_back), 180)))
        mt = service.market_tools()
        for code in all_funds[:15]:
            try:
                mt["get_fund_disclosures"](
                    code,
                    start_dt.isoformat(),
                    end_dt.isoformat(),
                    important_only=False,
                )
            except Exception as exc:
                logger.debug("Live alert disclosure refresh skipped for %s: %s", code, exc)

    titles = _load_fund_titles(all_funds)
    cutoff = (date.today() - timedelta(days=max(1, int(days_back)))).isoformat()
    recent: list[dict[str, Any]] = []
    seen_pdr_keys: set[tuple[str, str]] = set()

    try:
        with market_db.cursor() as con:
            ph = ",".join("?" for _ in all_funds)
            rows = con.execute(
                f"""
                SELECT disclosure_index, fund_code, company_name, subject, summary,
                       CAST(publish_date AS VARCHAR) AS pub_dt, url
                FROM disclosure_fts
                WHERE UPPER(fund_code) IN ({ph})
                  AND publish_date >= CAST(? AS DATE)
                ORDER BY publish_date DESC, disclosure_index DESC
                LIMIT 150
                """,
                [*all_funds, cutoff],
            ).fetchall()

            for r in rows:
                code = str(r[1]).upper()
                scope = "portfolio" if code in open_set else "watchlist"
                item = _enrich_item(
                    {
                        "index": r[0],
                        "fund_code": code,
                        "company_name": r[2],
                        "subject": r[3],
                        "summary": r[4],
                        "publish_datetime": str(r[5])[:10] if r[5] else "",
                        "url": r[6],
                    },
                    scope=scope,
                    fund_title=titles.get(code),
                )
                if not item["is_important"]:
                    continue
                if item["category"] == "pdr" and item["publish_datetime"]:
                    seen_pdr_keys.add((code, item["publish_datetime"][:7]))
                recent.append(item)

            # Supplement with parsed monthly PDFs (especially helpful right after PDF download)
            h_rows = con.execute(
                f"""
                SELECT fund_code, CAST(report_date AS VARCHAR), source_url, item_count
                FROM fund_holdings_report
                WHERE UPPER(fund_code) IN ({ph})
                  AND report_date IS NOT NULL
                  AND report_date >= ?
                ORDER BY report_date DESC
                LIMIT 40
                """,
                [*all_funds, cutoff],
            ).fetchall()
            for fc, rdt, surl, cnt in h_rows:
                code = str(fc).upper()
                rdt_str = str(rdt or "")[:10]
                if not rdt_str or (code, rdt_str[:7]) in seen_pdr_keys:
                    continue
                seen_pdr_keys.add((code, rdt_str[:7]))
                scope = "portfolio" if code in open_set else "watchlist"
                recent.append(
                    _enrich_item(
                        {
                            "id": f"pdr:{code}:{rdt_str}",
                            "fund_code": code,
                            "subject": "Portföy Dağılım Raporu Açıklandı",
                            "summary": (
                                f"{code} fonunun {rdt_str} tarihli portföy dağılım raporu "
                                f"hazır ({int(cnt or 0)} enstrüman ayrıştırıldı)."
                            ),
                            "publish_datetime": rdt_str,
                            "url": str(surl or ""),
                            "source": "holdings_pdf",
                        },
                        scope=scope,
                        fund_title=titles.get(code),
                    )
                )
    except Exception as exc:
        logger.debug("Portfolio notifications DB query failed: %s", exc)

    recent.sort(
        key=lambda d: (
            d.get("publish_datetime") or "",
            1 if d.get("scope") == "portfolio" else 0,
            d.get("index") or 0,
        ),
        reverse=True,
    )

    expected = _get_expected_cached(service, all_funds[:20], fetch_live=fetch_live)

    return {
        "funds": all_funds,
        "portfolio_funds": open_funds,
        "watchlist_funds": [c for c in watch_funds if c not in open_set],
        "expected": expected[:20],
        "recent_important": recent[:40],
        "checked_at": datetime.now(timezone.utc).isoformat(),
    }
