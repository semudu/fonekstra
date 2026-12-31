"""5-way benchmark engine: Reel TÜFE (keyless official TCMB web table + optional EVDS/CSV), USD, EUR, Gram Altın, BIST 100."""

from __future__ import annotations

import calendar
import csv
import io
import logging
import re
import statistics
import xml.etree.ElementTree as ET
from datetime import date, datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import httpx

from fonekstra._db import PortfolioDB

logger = logging.getLogger(__name__)

_TROY_OUNCE_GRAMS = 31.1034768
_YAHOO_CHART_URL = "https://query1.finance.yahoo.com/v8/finance/chart/{symbol}"
_TCMB_TODAY_XML_URL = "https://www.tcmb.gov.tr/kurlar/today.xml"
_TCMB_CPI_HTML_URL = (
    "https://www.tcmb.gov.tr/wps/wcm/connect/TR/TCMB+TR/Main+Menu/"
    "Istatistikler/Enflasyon+Verileri/Tuketici+Fiyatlari"
)
_EVDS_SERIES_URL = "https://evds2.tcmb.gov.tr/service/evds/series=TP.FG.J0"
_MM_YYYY_RE = re.compile(r"^(\d{2})-(\d{4})$")

_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36",
    "Accept": "application/json, text/xml, */*",
}


class _TcmbCpiTableParser(HTMLParser):
    """Extract table rows of plain text cells from TCMB's official CPI HTML page."""

    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._in_row = False
        self._in_cell = False
        self._current_row: list[str] = []
        self._current_cell: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._in_row = True
            self._current_row = []
        elif self._in_row and tag in ("td", "th"):
            self._in_cell = True
            self._current_cell = []

    def handle_data(self, data: str) -> None:
        if self._in_cell:
            self._current_cell.append(data)

    def handle_endtag(self, tag: str) -> None:
        if tag in ("td", "th") and self._in_cell:
            text = " ".join("".join(self._current_cell).split())
            self._current_row.append(text)
            self._in_cell = False
            self._current_cell = []
        elif tag == "tr" and self._in_row:
            if self._current_row:
                self.rows.append(self._current_row)
            self._in_row = False
            self._current_row = []


def parse_tcmb_cpi_html(html: str) -> list[tuple[str, float]]:
    """Parse TCMB's official TÜFE table into a cumulative month-end index series (base=100.0).

    The page lists columns ``Ay-Yıl`` (``MM-YYYY``), ``TÜFE (Yıllık % Değişim)``,
    and ``TÜFE (Aylık % Değişim)``.
    """
    parser = _TcmbCpiTableParser()
    parser.feed(html)
    parser.close()

    monthly_by_ym: dict[tuple[int, int], float] = {}
    for row in parser.rows:
        if len(row) < 3:
            continue
        m = _MM_YYYY_RE.match(row[0].strip())
        if not m:
            continue
        month = int(m.group(1))
        year = int(m.group(2))
        if not (1 <= month <= 12):
            continue
        raw_monthly = row[2].strip().replace("%", "").replace(",", ".")
        try:
            monthly_pct = float(raw_monthly)
        except ValueError:
            continue
        monthly_by_ym.setdefault((year, month), monthly_pct)

    if not monthly_by_ym:
        return []

    ordered = sorted(monthly_by_ym.items())
    first_year, first_month = ordered[0][0]
    if first_month == 1:
        anchor_year, anchor_month = first_year - 1, 12
    else:
        anchor_year, anchor_month = first_year, first_month - 1
    anchor_day = calendar.monthrange(anchor_year, anchor_month)[1]

    idx = 100.0
    points: list[tuple[str, float]] = [
        (f"{anchor_year:04d}-{anchor_month:02d}-{anchor_day:02d}", idx)
    ]
    for (year, month), monthly_pct in ordered:
        idx *= 1.0 + monthly_pct / 100.0
        last_day = calendar.monthrange(year, month)[1]
        points.append((f"{year:04d}-{month:02d}-{last_day:02d}", round(idx, 6)))
    return points


def _fetch_tcmb_web_cpi(client: httpx.Client) -> list[tuple[str, float]]:
    resp = client.get(
        _TCMB_CPI_HTML_URL,
        headers={"Accept": "text/html,application/xhtml+xml;q=0.9,*/*;q=0.8"},
    )
    resp.raise_for_status()
    return parse_tcmb_cpi_html(resp.text)


def import_cpi_csv(db: PortfolioDB, csv_text_or_path: str | Path, *, replace: bool = False) -> int:
    """Import custom monthly CPI values from CSV (columns: ``date,value``)."""
    p = Path(str(csv_text_or_path))
    content = p.read_text(encoding="utf-8-sig") if p.is_file() else str(csv_text_or_path)
    delimiter = (
        ";" if content.splitlines()[0].count(";") > content.splitlines()[0].count(",") else ","
    )
    reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
    points: list[tuple[str, float]] = []
    for row in reader:
        norm = {(k or "").strip().lower(): (v or "").strip() for k, v in row.items()}
        d_raw = norm.get("date") or norm.get("tarih") or ""
        v_raw = (norm.get("value") or norm.get("deger") or norm.get("tufe") or "").replace(",", ".")
        if d_raw and v_raw:
            points.append((d_raw[:10], float(v_raw)))
    if replace:
        return db.benchmark_replace_series("CPI_TR", points, source="csv_import")
    return db.benchmark_upsert_bulk("CPI_TR", points, source="csv_import")


def _fetch_yahoo_daily(
    client: httpx.Client, symbol: str, start_date: str, end_date: str
) -> list[tuple[str, float]]:
    s_dt = date.fromisoformat(start_date[:10])
    e_dt = date.fromisoformat(end_date[:10])
    p1 = int(datetime(s_dt.year, s_dt.month, s_dt.day, tzinfo=timezone.utc).timestamp()) - 86400 * 7
    p2 = int(datetime(e_dt.year, e_dt.month, e_dt.day, tzinfo=timezone.utc).timestamp()) + 86400 * 2
    url = _YAHOO_CHART_URL.format(symbol=symbol)
    resp = client.get(url, params={"period1": p1, "period2": p2, "interval": "1d"})
    resp.raise_for_status()
    data = resp.json()
    result = (data.get("chart") or {}).get("result") or []
    if not result:
        return []
    timestamps = result[0].get("timestamp") or []
    closes = ((result[0].get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
    points: list[tuple[str, float]] = []
    for ts, close in zip(timestamps, closes):
        if close is None or close <= 0:
            continue
        ds = datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat()
        points.append((ds, float(close)))
    return points


def _fetch_tcmb_today_fx(client: httpx.Client) -> dict[str, tuple[str, float]]:
    resp = client.get(_TCMB_TODAY_XML_URL)
    resp.raise_for_status()
    root = ET.fromstring(resp.content)
    raw_date = root.attrib.get("Tarih") or root.attrib.get("Date") or ""
    try:
        iso_date = datetime.strptime(raw_date, "%d.%m.%Y").date().isoformat()
    except ValueError:
        iso_date = date.today().isoformat()
    out: dict[str, tuple[str, float]] = {}
    for curr in root.findall("Currency"):
        code = curr.attrib.get("CurrencyCode")
        if code not in ("USD", "EUR"):
            continue
        node = curr.find("ForexSelling")
        if node is None or not node.text:
            continue
        try:
            out[f"{code}_TRY"] = (iso_date, float(node.text.strip().replace(",", ".")))
        except ValueError:
            continue
    return out


def _fetch_evds_cpi(
    client: httpx.Client, api_key: str, start_date: str, end_date: str
) -> list[tuple[str, float]]:
    s_dt = date.fromisoformat(start_date[:10]).strftime("%d-%m-%Y")
    e_dt = date.fromisoformat(end_date[:10]).strftime("%d-%m-%Y")
    url = f"{_EVDS_SERIES_URL}&startDate={s_dt}&endDate={e_dt}&type=json"
    resp = client.get(url, headers={"key": api_key})
    resp.raise_for_status()
    items = resp.json().get("items") or []
    points: list[tuple[str, float]] = []
    for it in items:
        raw_t = str(it.get("Tarih") or "")
        raw_v = it.get("TP_FG_J0")
        if not raw_t or raw_v in (None, ""):
            continue
        try:
            yyyy_s, mm_s = raw_t.split("-")[:2]
            year, month = int(yyyy_s), int(mm_s)
            last_day = calendar.monthrange(year, month)[1]
            points.append(
                (f"{year:04d}-{month:02d}-{last_day:02d}", float(str(raw_v).replace(",", ".")))
            )
        except (ValueError, IndexError):
            continue
    return points


def _compute_deposit_try_index(start_date: str, end_date: str) -> list[tuple[str, float]]:
    """Build a daily compounded TL Mevduat benchmark index (base=100) from top TL Para Piyasası funds in DuckDB."""
    try:
        from fon_mcp import _db as market_db

        with market_db.cursor() as con:
            ppf_rows = con.execute(
                """
                SELECT fund_code
                FROM fund_catalog
                WHERE UPPER(title) LIKE '%PARA P%YASASI%'
                  AND UPPER(title) NOT LIKE '%DÖV%Z%'
                  AND UPPER(title) NOT LIKE '%DOV%Z%'
                  AND UPPER(title) NOT LIKE '%USD%'
                  AND UPPER(title) NOT LIKE '%EUR%'
                  AND UPPER(title) NOT LIKE '%SERBEST%'
                ORDER BY COALESCE(portfolio_size, 0) DESC
                LIMIT 15
                """
            ).fetchall()
            codes = [str(r[0]).upper() for r in ppf_rows]
            if not codes:
                return []
            ph = ",".join("?" for _ in codes)
            rows = con.execute(
                f"""
                SELECT fund_code, CAST(date AS VARCHAR) AS d, price
                FROM price_adj
                WHERE fund_code IN ({ph})
                  AND date >= CAST(? AS DATE)
                  AND date <= CAST(? AS DATE)
                  AND price IS NOT NULL AND price > 0
                ORDER BY fund_code, date ASC
                """,
                [*codes, start_date[:10], end_date[:10]],
            ).fetchall()
    except Exception as exc:
        logger.debug("DEPOSIT_TRY derivation skipped: %s", exc)
        return []

    by_date_rets: dict[str, list[float]] = {}
    prev_by_code: dict[str, float] = {}
    first_date: str | None = None
    for fc, ds, px in rows:
        d_str = str(ds)[:10]
        val = float(px)
        if first_date is None or d_str < first_date:
            first_date = d_str
        prev = prev_by_code.get(str(fc))
        prev_by_code[str(fc)] = val
        if prev and prev > 0:
            ret = (val / prev) - 1.0
            if -0.005 <= ret <= 0.015:
                by_date_rets.setdefault(d_str, []).append(ret)

    if not by_date_rets or not first_date:
        return []

    idx = 100.0
    points: list[tuple[str, float]] = [(first_date, idx)]
    for ds in sorted(by_date_rets):
        med_ret = statistics.median(by_date_rets[ds])
        idx *= 1.0 + med_ret
        points.append((ds, round(idx, 6)))
    return points


def _ensure_deposit_series(db: PortfolioDB, start_date: str, end_date: str) -> None:
    """Lazily populate DEPOSIT_TRY in SQLite if missing or stale (without redundant rebuilds)."""
    bounds = db.benchmark_get_bounds("DEPOSIT_TRY")
    # TEFAS PPF history naturally starts ~5 years back; once latest date covers end_date
    # (or today's latest business day), no need to recompute on every >5Y query.
    if bounds is not None and bounds[1] >= end_date[:10]:
        return
    pts = _compute_deposit_try_index("2020-01-01", end_date[:10])
    if pts:
        # Skip unnecessary SQLite replace if DuckDB produced the exact same date bounds
        if bounds is not None and bounds[0] == pts[0][0] and bounds[1] == pts[-1][0]:
            return
        db.benchmark_replace_series("DEPOSIT_TRY", pts, source="tefas_ppf_median")


def sync_benchmarks(
    db: PortfolioDB,
    start_date: str,
    end_date: str,
    *,
    evds_api_key: str = "",
    timeout: float = 15.0,
) -> dict[str, Any]:
    """Refresh benchmark series from keyless Yahoo/TCMB sources and optional EVDS."""
    updated: dict[str, int] = {}
    errors: dict[str, str] = {}

    with httpx.Client(headers=_HTTP_HEADERS, timeout=timeout, follow_redirects=True) as client:
        usd_map: dict[str, float] = {}
        xau_map: dict[str, float] = {}

        for key, sym in (
            ("USD_TRY", "TRY=X"),
            ("EUR_TRY", "EURTRY=X"),
            ("BIST100", "XU100.IS"),
            ("XAU_USD", "GC=F"),
        ):
            try:
                pts = _fetch_yahoo_daily(client, sym, start_date, end_date)
                if pts:
                    if key == "USD_TRY":
                        usd_map = dict(pts)
                    if key == "XAU_USD":
                        xau_map = dict(pts)
                    if key != "XAU_USD":
                        updated[key] = db.benchmark_upsert_bulk(key, pts, source="yahoo")
            except Exception as exc:
                errors[key] = str(exc)
                logger.warning("Benchmark %s fetch failed: %s", key, exc)

        # Compute Gram Altın (TL) from XAU_USD * USD_TRY / 31.1034768
        if usd_map and xau_map:
            gold_pts: list[tuple[str, float]] = []
            last_usd: float | None = None
            all_dates = sorted(set(usd_map) | set(xau_map))
            for d in all_dates:
                if d in usd_map:
                    last_usd = usd_map[d]
                if d in xau_map and last_usd:
                    gold_pts.append((d, round(xau_map[d] * last_usd / _TROY_OUNCE_GRAMS, 4)))
            if gold_pts:
                updated["GOLD_TRY"] = db.benchmark_upsert_bulk(
                    "GOLD_TRY", gold_pts, source="derived_yahoo"
                )

        # TCMB daily XML fallback/top-up for USD & EUR
        try:
            fx = _fetch_tcmb_today_fx(client)
            for k, (ds, val) in fx.items():
                db.benchmark_upsert_bulk(k, [(ds, val)], source="tcmb_xml")
                updated[k] = updated.get(k, 0) + 1
        except Exception as exc:
            errors["TCMB_XML"] = str(exc)

        # Live official TÜFE: optional EVDS first, falling back to keyless TCMB web table
        cpi_synced = False
        if evds_api_key.strip():
            try:
                cpi_pts = _fetch_evds_cpi(client, evds_api_key.strip(), "2005-01-01", end_date)
                if cpi_pts:
                    updated["CPI_TR"] = db.benchmark_replace_series(
                        "CPI_TR", cpi_pts, source="tcmb_evds"
                    )
                    cpi_synced = True
            except Exception as exc:
                errors["CPI_TR_EVDS"] = str(exc)
                logger.warning("EVDS CPI fetch failed, falling back to TCMB web table: %s", exc)

        if not cpi_synced:
            try:
                cpi_pts = _fetch_tcmb_web_cpi(client)
                if cpi_pts:
                    updated["CPI_TR"] = db.benchmark_replace_series(
                        "CPI_TR", cpi_pts, source="tcmb_web"
                    )
                else:
                    errors["CPI_TR"] = "TCMB CPI HTML table returned no rows"
            except Exception as exc:
                errors["CPI_TR"] = str(exc)
                logger.warning("TCMB web CPI fetch failed: %s", exc)

    # Derive live TL Mevduat benchmark from local TL Para Piyasası median index (0 network!)
    try:
        dep_pts = _compute_deposit_try_index("2020-01-01", end_date[:10])
        if dep_pts:
            updated["DEPOSIT_TRY"] = db.benchmark_replace_series(
                "DEPOSIT_TRY", dep_pts, source="tefas_ppf_median"
            )
    except Exception as exc:
        errors["DEPOSIT_TRY"] = str(exc)

    return {"updated": updated, "errors": errors}


def _relative_return_pct(portfolio_pct: float, benchmark_pct: float) -> float:
    denom = 1.0 + benchmark_pct / 100.0
    if denom <= 0:
        return 0.0
    return round(((1.0 + portfolio_pct / 100.0) / denom - 1.0) * 100.0, 2)


def compare_vs_benchmarks(
    db: PortfolioDB,
    *,
    portfolio_gross_return_pct: float,
    start_date: str,
    end_date: str,
    portfolio_net_return_pct: float | None = None,
    refresh: bool = False,
    evds_api_key: str = "",
) -> dict[str, Any]:
    """Compare portfolio gross & net return against CPI, USD, EUR, Gram Altın, and BIST 100."""
    if refresh:
        sync_benchmarks(db, start_date, end_date, evds_api_key=evds_api_key)

    net_pct = (
        portfolio_net_return_pct
        if portfolio_net_return_pct is not None
        else portfolio_gross_return_pct
    )

    _ensure_deposit_series(db, start_date, end_date)
    benchmarks: dict[str, dict[str, Any]] = {}
    for key in ("CPI_TR", "DEPOSIT_TRY", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100"):
        s_pt = db.benchmark_get_on_or_before(key, start_date)
        e_pt = db.benchmark_get_on_or_before(key, end_date)
        partial = False
        if s_pt is None and e_pt is not None:
            # Benchmark starts after start_date (e.g. DEPOSIT_TRY 5Y TEFAS cap on a 6Y "ALL" range)
            rng = db.benchmark_get_range(key, start_date, end_date)
            if len(rng) >= 2:
                s_pt = rng[0]
                partial = True
        if s_pt is None or e_pt is None or s_pt[1] <= 0:
            benchmarks[key] = {"available": False, "return_pct": None}
            continue
        b_ret = (e_pt[1] / s_pt[1] - 1.0) * 100.0
        benchmarks[key] = {
            "available": True,
            "partial": partial,
            "start_date": s_pt[0],
            "start_value": round(s_pt[1], 4),
            "end_date": e_pt[0],
            "end_value": round(e_pt[1], 4),
            "return_pct": round(b_ret, 2),
            "excess_gross_pct": round(portfolio_gross_return_pct - b_ret, 2),
            "excess_net_pct": round(net_pct - b_ret, 2),
            "relative_gross_pct": _relative_return_pct(portfolio_gross_return_pct, b_ret),
            "relative_net_pct": _relative_return_pct(net_pct, b_ret),
        }

    out: dict[str, Any] = {
        "start_date": start_date[:10],
        "end_date": end_date[:10],
        "portfolio_gross_return_pct": round(portfolio_gross_return_pct, 2),
        "portfolio_net_return_pct": round(net_pct, 2),
        "benchmarks": benchmarks,
    }
    if benchmarks["CPI_TR"]["available"]:
        out["real_gross_return_pct"] = benchmarks["CPI_TR"]["relative_gross_pct"]
        out["real_net_return_pct"] = benchmarks["CPI_TR"]["relative_net_pct"]
    if benchmarks["USD_TRY"]["available"]:
        out["usd_based_return_pct"] = benchmarks["USD_TRY"]["relative_net_pct"]
    if benchmarks["EUR_TRY"]["available"]:
        out["eur_based_return_pct"] = benchmarks["EUR_TRY"]["relative_net_pct"]
    if benchmarks["GOLD_TRY"]["available"]:
        out["gold_based_return_pct"] = benchmarks["GOLD_TRY"]["relative_net_pct"]
    return out


def get_normalized_benchmark_series(
    db: PortfolioDB,
    start_date: str,
    end_date: str,
) -> dict[str, list[dict[str, Any]]]:
    """Return base-100 normalized curves for each benchmark over ``[start_date, end_date]``."""
    s_date = start_date[:10]
    e_date = end_date[:10]
    _ensure_deposit_series(db, s_date, e_date)
    out: dict[str, list[dict[str, Any]]] = {}
    for key in ("CPI_TR", "DEPOSIT_TRY", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100"):
        range_pts = db.benchmark_get_range(key, s_date, e_date)
        anchor = db.benchmark_get_on_or_before(key, s_date)
        if anchor is None:
            # Benchmark starts later than s_date (e.g. DEPOSIT_TRY 5Y window on 6Y "ALL" range):
            # anchor cleanly at its earliest available point inside [s_date, e_date].
            if len(range_pts) < 2 or range_pts[0][1] <= 0:
                out[key] = []
                continue
            base_val = range_pts[0][1]
            out[key] = [
                {"date": ds, "index": round(val / base_val * 100.0, 4), "raw": round(val, 4)}
                for ds, val in range_pts
            ]
            continue
        if anchor[1] <= 0:
            out[key] = []
            continue
        base_val = anchor[1]
        curve: list[dict[str, Any]] = [{"date": s_date, "index": 100.0, "raw": round(base_val, 4)}]
        for ds, val in range_pts:
            if ds == s_date:
                curve[0] = {
                    "date": ds,
                    "index": round(val / base_val * 100.0, 4),
                    "raw": round(val, 4),
                }
            else:
                curve.append(
                    {"date": ds, "index": round(val / base_val * 100.0, 4), "raw": round(val, 4)}
                )
        out[key] = curve
    return out
