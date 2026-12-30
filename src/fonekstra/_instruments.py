"""Canonical Security Master (`instrument_master` + `instrument_alias`) and multi-source resolver.

Unifies holdings parsed from KAP Portföy Dağılım Raporları across equities (US/EU/BIST/ADR),
ETFs (US & UCITS), foreign mutual funds (SICAV), Turkish funds, Eurobonds, DİBS, corporate
bonds, sukuks, and VİOP derivatives using a 4-stage zero-LLM, keyless resolution pipeline:

1. Local deterministic rules (TR fund catalog, TRT/TRD/TRK ISIN maturity decoding, VİOP codes)
2. Cross-report local mining (links ISIN ↔ ticker seen across different funds)
3. OpenFIGI free keyless batch API (Eurobonds, DİBS, UCITS ETFs, SICAVs, ADRs, global equities)
4. Yahoo Finance search & chart API (official name, sector/industry, live chart symbol)
"""

from __future__ import annotations

import logging
import re
import threading
import time
from datetime import date, datetime, timezone
from typing import Any

import httpx
from fon_mcp import _db as market_db

logger = logging.getLogger(__name__)

_ISIN_RE = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_TRT_ISIN_RE = re.compile(r"^TR([TDKQSFP])(\d{2})(\d{2})(\d{2})[A-Z0-9]{3}$")
_TR_CORP_BOND_ISIN_RE = re.compile(r"^TR([FSKP])[A-Z0-9]{8}$")
_TRY_FUND_ISIN_RE = re.compile(r"^TRY[A-Z0-9]{9}$")
_XS_BOND_ISIN_RE = re.compile(r"^XS[A-Z0-9]{10}$")
_DEPOSIT_TEXT_RE = re.compile(
    r"(?:VADEL[İI]\s*MEVDUAT|3AYAKADARVD|KATILIM\s+HESAB|\bMEVDUAT\b|\bVADEL[İI]\b)",
    re.I,
)
_SPK_ISSUER_BEFORE_DATE_RE = re.compile(
    r"(?:\bUSD\b|\bEUR\b|\bTL\b|\bTRY\b)\s*(?:\|\s*)?([A-ZÇĞİÖŞÜa-zçğıöşü0-9.&/\s-]{2,36}?)\s*(?:\|\s*)?\d{2}/\d{2}/\d{2,4}"
)
RESOLVER_VERSION = 3
_DATE_SLASH_RE = re.compile(r"\b(\d{2})[./](\d{2})[./](\d{2,4})\b")
_VIOP_RE = re.compile(r"^([FO])_([A-Z0-9]+?)(\d{2})(\d{2})(?:[CP]\d+)?$", re.I)
_FIGI_BOND_RE = re.compile(
    r"(?P<rate>\d+(?:\.\d+)?|FLOAT|F|VAR|V)\s+(?P<mm>\d{2})/(?P<dd>\d{2})/(?P<yy>\d{2})\b(?P<tail>.*)$",
    re.I,
)
_FIGI_DATE_ONLY_RE = re.compile(r"\b(?P<mm>\d{2})/(?P<dd>\d{2})/(?P<yy>\d{2})\b")
# SPK Bölüm III fixed-income row: <DD/MM/YY> | <days_to_mat> | [optional ISIN] | <nominal_coupon> | <pay_freq>
_SPK_BOND_TAIL_RE = re.compile(
    r"(?P<dd>\d{2})/(?P<mm>\d{2})/(?P<yy>\d{2,4})\s*(?:\|\s*)?"
    r"(?P<days>\d{1,5})\s*(?:\|\s*)?"
    r"(?:[A-Z]{2}[A-Z0-9]{9}[0-9]\s*(?:\|\s*)?)?"
    r"(?P<coupon>\d{1,3}(?:[.,]\d{1,4})?)\s*(?:\|\s*)?"
    r"(?P<freq>\d{1,2})\b"
)
# Purchase date followed by Internal Discount Rate (İç İskonto / YTM %) on the same row
_SPK_YTM_RE = re.compile(
    r"\b\d{2}/\d{2}/\d{2,4}\s+(?P<ytm>\d{1,3},\d{2,6})\b"
)

_SKIP_EXTERNAL_CLASSES = frozenset({"repo", "deposit", "cash_collateral", "fx_cash"})

_VIOP_UNDERLYINGS: dict[str, str] = {
    "XU030": "BIST 30 Endeksi",
    "XLBNK": "BIST Banka Endeksi",
    "USDTRY": "USD/TRY Kuru",
    "EURTRY": "EUR/TRY Kuru",
    "EURUSD": "EUR/USD Paritesi",
    "XAUUSD": "Ons Altın (USD)",
    "XAUTRY": "Gram Altın (TL)",
    "XAGUSD": "Ons Gümüş (USD)",
}

_RIC_STRIP_RE = re.compile(r"^([A-Z0-9-]+)\.(?:O|OQ|N|K|A)$", re.I)
_BBG_EXCH_MAP: dict[str, str] = {
    "SW": ".SW",
    "LN": ".L",
    "GR": ".DE",
    "FP": ".PA",
    "NA": ".AS",
    "IM": ".MI",
    "SM": ".MC",
    "JP": ".T",
    "HK": ".HK",
    "CN": ".TO",
    "AU": ".AX",
    "TI": ".IS",
}
_BBG_EXCH_RE = re.compile(r"\b([A-Z0-9]{1,6})\s+(SW|LN|GR|FP|NA|IM|SM|JP|HK|CN|AU|TI)\s+(?:EQUITY|EQ)\b", re.I)
_LEAD_FUND_CODE_RE = re.compile(r"^([A-Z0-9]{3})(?:[-\s]|$)")

COUNTRY_LABELS_TR: dict[str, str] = {
    "US": "ABD",
    "TR": "Türkiye",
    "DE": "Almanya",
    "GB": "Birleşik Krallık",
    "CH": "İsviçre",
    "FR": "Fransa",
    "NL": "Hollanda",
    "IE": "İrlanda (UCITS)",
    "LU": "Lüksemburg (UCITS)",
    "JP": "Japonya",
    "KR": "Güney Kore",
    "TW": "Tayvan",
    "CN": "Çin",
    "HK": "Hong Kong",
    "CA": "Kanada",
    "AU": "Avustralya",
    "SE": "İsveç",
    "DK": "Danimarka",
    "IT": "İtalya",
    "ES": "İspanya",
    "BE": "Belçika",
    "AT": "Avusturya",
    "FI": "Finlandiya",
    "NO": "Norveç",
    "BR": "Brezilya",
    "IN": "Hindistan",
    "IL": "İsrail",
    "XS": "Uluslararası (Eurobond)",
    "KY": "Cayman / Global ADR",
}

SECTOR_LABELS_TR: dict[str, str] = {
    "Technology": "Teknoloji",
    "Financial Services": "Finans",
    "Healthcare": "Sağlık",
    "Industrials": "Sanayi",
    "Consumer Cyclical": "Tüketim (Döngüsel)",
    "Consumer Defensive": "Temel Tüketim",
    "Communication Services": "İletişim",
    "Energy": "Enerji",
    "Basic Materials": "Hammadde & Maden",
    "Utilities": "Altyapı & Enerji Dağıtım",
    "Real Estate": "Gayrimenkul",
    "Govt": "Devlet Borçlanması",
    "Corp": "Özel Sektör Borçlanması",
    "Fund": "Yatırım Fonu / ETF",
    "Derivative": "Türev / VİOP",
}

_SCHEMA_READY_PATH: str | None = None
_CHART_CACHE_LOCK = threading.RLock()
_CHART_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CHART_CACHE_TTL_S = 1800.0

_HTTP_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36",
    "Accept": "application/json",
}


def sector_to_tr(sector: str | None) -> str | None:
    if not sector:
        return None
    s = str(sector).strip()
    return SECTOR_LABELS_TR.get(s, s)


def country_to_tr(country: str | None) -> str | None:
    if not country:
        return None
    c = str(country).strip().upper()
    return COUNTRY_LABELS_TR.get(c, c)


def _clean_yahoo_ticker_candidates(
    ticker: str | None, raw_name: str | None, asset_class: str
) -> list[str]:
    """Produce clean Yahoo Finance lookup tickers, stripping RIC suffixes and mapping Bloomberg exchanges."""
    out: list[str] = []
    rname = str(raw_name or "").strip()
    # Bloomberg hint in raw_name like "UBSG SW EQUITY CHF" -> "UBSG.SW"
    bbg_m = _BBG_EXCH_RE.search(rname)
    if bbg_m:
        sym = bbg_m.group(1).upper()
        sfx = _BBG_EXCH_MAP.get(bbg_m.group(2).upper(), "")
        cand = f"{sym}{sfx}"
        if cand not in out:
            out.append(cand)
    if ticker:
        t = ticker.strip().upper()
        ric_m = _RIC_STRIP_RE.match(t)
        if ric_m:
            t = ric_m.group(1).upper()
        if asset_class == "equity_domestic" and not t.endswith(".IS"):
            cand = f"{t}.IS"
            if cand not in out:
                out.append(cand)
        if t and t not in out:
            out.append(t)
    return out


def ensure_instrument_schema() -> None:
    """Create ``instrument_master`` and ``instrument_alias`` tables in DuckDB once per DB file.

    Uses ``market_db.cursor()`` directly (no secondary lock) to make AB-BA lock inversion
    impossible and short-circuits in O(1) without touching DuckDB after first init.
    """
    global _SCHEMA_READY_PATH
    cur_path = getattr(market_db, "_db_path", None) or "__default__"
    if _SCHEMA_READY_PATH == cur_path:
        return
    try:
        with market_db.cursor() as con:
            if _SCHEMA_READY_PATH == cur_path:
                return
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS instrument_master (
                    canonical_key   VARCHAR NOT NULL PRIMARY KEY,
                    isin            VARCHAR,
                    yahoo_symbol    VARCHAR,
                    display_ticker  VARCHAR,
                    name            VARCHAR NOT NULL,
                    asset_class     VARCHAR NOT NULL DEFAULT 'other',
                    security_type   VARCHAR,
                    sector          VARCHAR,
                    industry        VARCHAR,
                    exchange        VARCHAR,
                    country         VARCHAR,
                    currency        VARCHAR,
                    issuer          VARCHAR,
                    coupon_pct      DOUBLE,
                    rate_type       VARCHAR,
                    ytm_pct         DOUBLE,
                    maturity_date   DATE,
                    linked_fund_code VARCHAR,
                    resolved_source VARCHAR NOT NULL DEFAULT 'raw',
                    resolver_version INTEGER NOT NULL DEFAULT 1,
                    resolved_at     TIMESTAMPTZ NOT NULL
                )
                """
            )
            con.execute("ALTER TABLE instrument_master ADD COLUMN IF NOT EXISTS rate_type VARCHAR")
            con.execute("ALTER TABLE instrument_master ADD COLUMN IF NOT EXISTS ytm_pct DOUBLE")
            con.execute(
                "ALTER TABLE instrument_master ADD COLUMN IF NOT EXISTS resolver_version INTEGER DEFAULT 1"
            )
            con.execute(
                """
                CREATE TABLE IF NOT EXISTS instrument_alias (
                    alias_key     VARCHAR NOT NULL PRIMARY KEY,
                    canonical_key VARCHAR NOT NULL,
                    alias_type    VARCHAR NOT NULL DEFAULT 'canonical_id',
                    updated_at    TIMESTAMPTZ NOT NULL
                )
                """
            )
        _SCHEMA_READY_PATH = cur_path
    except Exception as exc:
        logger.debug("Instrument schema init skipped: %s", exc)


def _norm_key(raw: str | None) -> str:
    return str(raw or "").strip().upper()


def _parse_maturity_from_text(text: str | None) -> str | None:
    if not text:
        return None
    m = _DATE_SLASH_RE.search(str(text))
    if not m:
        return None
    dd, mm, yy = int(m.group(1)), int(m.group(2)), int(m.group(3))
    if yy < 100:
        yy += 2000
    if 1 <= mm <= 12 and 1 <= dd <= 31 and 2020 <= yy <= 2075:
        try:
            return date(yy, mm, dd).isoformat()
        except ValueError:
            return None
    return None


def _decode_tr_bond_isin(isin: str) -> dict[str, Any] | None:
    """Decode Turkish fixed-income ISINs:
    - Date-encoded Treasury / Sukuk ISINs like ``TRT160431T35`` / ``TRD080927T34`` -> exact maturity
    - Issuer-encoded corporate bills/bonds/sukuks like ``TRFCOLA42713`` / ``TRSYKFK22810`` / ``TRK...`` / ``TRP...``
    """
    m = _TRT_ISIN_RE.match(isin)
    if m:
        kind, dd_s, mm_s, yy_s = m.group(1), m.group(2), m.group(3), m.group(4)
        try:
            mat = date(2000 + int(yy_s), int(mm_s), int(dd_s)).isoformat()
        except ValueError:
            mat = None
        if kind == "T":
            return {
                "asset_class": "bond_gov",
                "security_type": "Devlet Tahvili (DİBS)",
                "issuer": "T.C. Hazine ve Maliye Bakanlığı",
                "sector": "Govt",
                "country": "TR",
                "currency": "TRY",
                "maturity_date": mat,
                "name": f"T.C. Hazine DİBS ({mat})" if mat else f"T.C. Hazine DİBS ({isin})",
            }
        if kind == "D":
            return {
                "asset_class": "sukuk",
                "security_type": "Devlet Kira Sertifikası (Sukuk)",
                "issuer": "T.C. Hazine Varlık Kiralama",
                "sector": "Govt",
                "country": "TR",
                "currency": "TRY",
                "maturity_date": mat,
                "name": f"T.C. Hazine Kira Sertifikası ({mat})" if mat else f"T.C. Hazine Kira Sertifikası ({isin})",
            }
        if kind == "K":
            return {
                "asset_class": "sukuk",
                "security_type": "Kira Sertifikası (Sukuk)",
                "sector": "Corp",
                "country": "TR",
                "currency": "TRY",
                "maturity_date": mat,
                "name": f"Kira Sertifikası ({mat})" if mat else f"Kira Sertifikası ({isin})",
            }
        return {
            "asset_class": "bond_corp",
            "security_type": "Özel Sektör Tahvili / Bono",
            "sector": "Corp",
            "country": "TR",
            "currency": "TRY",
            "maturity_date": mat,
            "name": f"ÖST / Bono ({mat})" if mat else f"ÖST / Bono ({isin})",
        }

    cm = _TR_CORP_BOND_ISIN_RE.match(isin)
    if cm:
        kind = cm.group(1)
        if kind == "K":
            return {
                "asset_class": "sukuk",
                "security_type": "Kira Sertifikası (Sukuk)",
                "sector": "Corp",
                "country": "TR",
                "currency": "TRY",
                "maturity_date": None,
                "name": f"Kira Sertifikası ({isin})",
            }
        sec_type = (
            "Finansman Bonosu"
            if kind == "F"
            else ("Varlığa Dayalı Menkul Kıymet (VDMK)" if kind == "P" else "Özel Sektör Tahvili")
        )
        return {
            "asset_class": "bond_corp",
            "security_type": sec_type,
            "sector": "Corp",
            "country": "TR",
            "currency": "TRY",
            "maturity_date": None,
            "name": f"{sec_type} ({isin})",
        }
    return None


def _decode_viop_code(raw: str) -> dict[str, Any] | None:
    m = _VIOP_RE.match(raw.strip().upper())
    if not m:
        return None
    kind = "Vadeli" if m.group(1).upper() == "F" else "Opsiyon"
    und = m.group(2).upper()
    mm, yy = int(m.group(3)), 2000 + int(m.group(4))
    und_label = _VIOP_UNDERLYINGS.get(und, und)
    mat = None
    if 1 <= mm <= 12:
        try:
            mat = date(yy, mm, 28).isoformat()
        except ValueError:
            mat = None
    return {
        "canonical_key": f"DERIV:{raw.strip().upper()}",
        "display_ticker": raw.strip().upper(),
        "name": f"VİOP {und_label} {kind} ({mm:02d}/{yy})",
        "asset_class": "derivative",
        "security_type": f"VİOP {kind}",
        "sector": "Derivative",
        "exchange": "BIST VİOP",
        "country": "TR",
        "currency": "TRY",
        "maturity_date": mat,
        "resolved_source": "viop_rule",
    }


def _parse_openfigi_bond_fields(
    ticker: str | None, desc: str | None
) -> tuple[float | None, str | None, str | None]:
    """Parse coupon (%), maturity date, and rate structure from OpenFIGI bond strings.

    Handles fixed (``TURKEY 9.375 01/19/33``), floating (``TURKGB F 01/09/30 4Y`` / ``Float``),
    CPI-indexed (``TURKGB 3 05/28/31 CPI``), and zero-coupon (``... 0 12/29/26``) bonds.
    """
    joined_up = f"{ticker or ''} {desc or ''}".upper()
    is_cpi = " CPI" in joined_up or joined_up.endswith("CPI")
    is_gold = " GOLD" in joined_up or joined_up.endswith("GOLD") or joined_up.startswith("TURKGD ")

    for src in (ticker, desc):
        if not src:
            continue
        m = _FIGI_BOND_RE.search(str(src))
        if m:
            raw_rate = m.group("rate").upper()
            mm, dd, yy = int(m.group("mm")), int(m.group("dd")), 2000 + int(m.group("yy"))
            mat = None
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                try:
                    mat = date(yy, mm, dd).isoformat()
                except ValueError:
                    mat = None
            if raw_rate in ("F", "FLOAT", "V", "VAR"):
                return None, mat, "Değişken (TLREF / Float)"
            coupon = float(raw_rate)
            if is_gold:
                return coupon, mat, "Altına Endeksli (Altın)"
            if is_cpi:
                return coupon, mat, "TÜFE Endeksli (CPI)"
            if coupon == 0.0:
                return 0.0, mat, "İskontolu (%0 Kupon)"
            return coupon, mat, "Sabit Kupon"

    # Fallback: extract standalone MM/DD/YY maturity date even when rate token is non-standard
    for src in (ticker, desc):
        if not src:
            continue
        dm = _FIGI_DATE_ONLY_RE.search(str(src))
        if dm:
            mm, dd, yy = int(dm.group("mm")), int(dm.group("dd")), 2000 + int(dm.group("yy"))
            if 1 <= mm <= 12 and 1 <= dd <= 31:
                try:
                    return None, date(yy, mm, dd).isoformat(), (
                        "TÜFE Endeksli (CPI)" if is_cpi else None
                    )
                except ValueError:
                    pass
    return None, None, None


def _mine_bond_fields_from_document_cache(isins: set[str]) -> dict[str, dict[str, Any]]:
    """Mine official maturity date, nominal coupon %, YTM (İç İskonto %), and currency from local KAP PDFs."""
    if not isins:
        return {}
    import json

    out: dict[str, dict[str, Any]] = {}
    targets = {i.strip().upper() for i in isins if i and _ISIN_RE.match(i.strip().upper())}
    if not targets:
        return out

    try:
        with market_db.cursor() as con:
            rows = con.execute(
                """
                SELECT pages_json
                FROM document_cache
                WHERE pages_json IS NOT NULL
                ORDER BY cached_at DESC
                """
            ).fetchall()
    except Exception as exc:
        logger.debug("document_cache bond mining skipped: %s", exc)
        return out

    for (pj,) in rows:
        if not pj:
            continue
        pj_s = str(pj)
        matched_in_doc = [i for i in targets if i in pj_s and i not in out]
        if not matched_in_doc:
            continue
        try:
            pages = json.loads(pj_s)
        except Exception:
            continue
        for pg in pages:
            if not isinstance(pg, str):
                continue
            lines = pg.splitlines()
            for idx, ln in enumerate(lines):
                ln_up = ln.upper()
                hit_isin = next((i for i in matched_in_doc if i in ln_up and i not in out), None)
                if not hit_isin:
                    continue
                # Support both single-line SPK rows and 2-line wrapped rows (e.g. IDO PDFs)
                combined = ln
                m = _SPK_BOND_TAIL_RE.search(combined)
                if not m and idx + 1 < len(lines):
                    combined = f"{ln} | {lines[idx + 1]}"
                    m = _SPK_BOND_TAIL_RE.search(combined)
                if not m:
                    continue
                # Skip overnight/0-day repo collateral lines so repo rates don't overwrite bond coupons
                if int(m.group("days")) <= 0:
                    continue
                dd, mm, yy = int(m.group("dd")), int(m.group("mm")), int(m.group("yy"))
                if yy < 100:
                    yy += 2000
                mat = None
                if 1 <= mm <= 12 and 1 <= dd <= 31 and 2020 <= yy <= 2075:
                    try:
                        mat = date(yy, mm, dd).isoformat()
                    except ValueError:
                        mat = None
                try:
                    coupon = float(m.group("coupon").replace(",", "."))
                    if coupon > 120.0:
                        coupon = None
                except ValueError:
                    coupon = None
                ytm: float | None = None
                tail_after_coupon = combined[m.end() :]
                ym = _SPK_YTM_RE.search(tail_after_coupon)
                if ym:
                    try:
                        yv = float(ym.group("ytm").replace(",", "."))
                        if 0.0 <= yv <= 120.0:
                            ytm = round(yv, 2)
                    except ValueError:
                        pass
                comb_up = combined.upper()
                curr = None
                if " USD" in comb_up or "|USD" in comb_up or "USD |" in comb_up:
                    curr = "USD"
                elif " EUR" in comb_up or "|EUR" in comb_up or "EUR |" in comb_up:
                    curr = "EUR"
                elif " TL" in comb_up or "|TL" in comb_up or "TRY" in comb_up:
                    curr = "TRY"

                pdf_issuer = None
                im = _SPK_ISSUER_BEFORE_DATE_RE.search(combined)
                if im:
                    raw_iss = re.sub(r"\s+", " ", im.group(1)).strip(" |-/")
                    if raw_iss and len(raw_iss) >= 2 and not _ISIN_RE.match(raw_iss.upper()):
                        pdf_issuer = raw_iss

                out[hit_isin] = {
                    "maturity_date": mat,
                    "coupon_pct": round(coupon, 3) if coupon is not None else None,
                    "ytm_pct": ytm,
                    "currency": curr,
                    "issuer": pdf_issuer,
                }
        if len(out) >= len(targets):
            break
    return out


def _upsert_instrument(con: Any, rec: dict[str, Any], aliases: list[tuple[str, str]]) -> None:
    now = datetime.now(timezone.utc)
    con.execute(
        """
        INSERT INTO instrument_master (
            canonical_key, isin, yahoo_symbol, display_ticker, name, asset_class,
            security_type, sector, industry, exchange, country, currency, issuer,
            coupon_pct, rate_type, ytm_pct, maturity_date, linked_fund_code,
            resolved_source, resolver_version, resolved_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT (canonical_key) DO UPDATE SET
            isin             = COALESCE(excluded.isin, instrument_master.isin),
            yahoo_symbol     = COALESCE(excluded.yahoo_symbol, instrument_master.yahoo_symbol),
            display_ticker   = COALESCE(excluded.display_ticker, instrument_master.display_ticker),
            name             = CASE WHEN excluded.resolved_source IN ('yahoo', 'openfigi', 'fund_catalog', 'kap_pdf', 'isin_rule')
                                    THEN excluded.name ELSE COALESCE(instrument_master.name, excluded.name) END,
            asset_class      = COALESCE(excluded.asset_class, instrument_master.asset_class),
            security_type    = COALESCE(excluded.security_type, instrument_master.security_type),
            sector           = COALESCE(excluded.sector, instrument_master.sector),
            industry         = COALESCE(excluded.industry, instrument_master.industry),
            exchange         = COALESCE(excluded.exchange, instrument_master.exchange),
            country          = COALESCE(excluded.country, instrument_master.country),
            currency         = COALESCE(excluded.currency, instrument_master.currency),
            issuer           = COALESCE(excluded.issuer, instrument_master.issuer),
            coupon_pct       = COALESCE(excluded.coupon_pct, instrument_master.coupon_pct),
            rate_type        = COALESCE(excluded.rate_type, instrument_master.rate_type),
            ytm_pct          = COALESCE(excluded.ytm_pct, instrument_master.ytm_pct),
            maturity_date    = COALESCE(excluded.maturity_date, instrument_master.maturity_date),
            linked_fund_code = COALESCE(excluded.linked_fund_code, instrument_master.linked_fund_code),
            resolved_source  = excluded.resolved_source,
            resolver_version = excluded.resolver_version,
            resolved_at      = excluded.resolved_at
        """,
        [
            rec["canonical_key"],
            rec.get("isin"),
            rec.get("yahoo_symbol"),
            rec.get("display_ticker"),
            rec["name"],
            rec.get("asset_class") or "other",
            rec.get("security_type"),
            rec.get("sector"),
            rec.get("industry"),
            rec.get("exchange"),
            rec.get("country"),
            rec.get("currency"),
            rec.get("issuer"),
            rec.get("coupon_pct"),
            rec.get("rate_type"),
            rec.get("ytm_pct"),
            rec.get("maturity_date"),
            rec.get("linked_fund_code"),
            rec.get("resolved_source") or "raw",
            int(rec.get("resolver_version") or RESOLVER_VERSION),
            now,
        ],
    )
    for alias_k, alias_type in aliases:
        ak = _norm_key(alias_k)
        if not ak:
            continue
        con.execute(
            """
            INSERT INTO instrument_alias (alias_key, canonical_key, alias_type, updated_at)
            VALUES (?, ?, ?, ?)
            ON CONFLICT (alias_key) DO UPDATE SET
                canonical_key = excluded.canonical_key,
                alias_type    = excluded.alias_type,
                updated_at    = excluded.updated_at
            """,
            [ak, rec["canonical_key"], alias_type, now],
        )


def _fetch_openfigi_batch(isins: list[str]) -> dict[str, dict[str, Any]]:
    """Query OpenFIGI keyless batch API (max 10 ISINs per request) with polite 429 retry."""
    clean = [i for i in isins if _ISIN_RE.match(i)][:10]
    if not clean:
        return {}
    out: dict[str, dict[str, Any]] = {}
    try:
        resp = None
        for attempt in range(2):
            resp = httpx.post(
                "https://api.openfigi.com/v3/mapping",
                json=[{"idType": "ID_ISIN", "idValue": i} for i in clean],
                headers={"Content-Type": "application/json"},
                timeout=12.0,
            )
            if resp.status_code == 429 and attempt == 0:
                wait_s = min(8.0, float(resp.headers.get("Retry-After") or 3.0))
                time.sleep(max(2.0, wait_s))
                continue
            break
        if resp is None or resp.status_code != 200:
            return out
        payload = resp.json()
        if not isinstance(payload, list):
            return out
        for isin, entry in zip(clean, payload):
            if not isinstance(entry, dict):
                continue
            data = entry.get("data")
            if isinstance(data, list) and data:
                # Prefer primary US/IST/European listing when multiple entries exist
                chosen = data[0]
                for cand in data:
                    ex = str(cand.get("exchCode") or "").upper()
                    if ex in ("US", "UW", "UN", "UQ", "TI", "BORSA ISTANBUL", "LN", "GR"):
                        chosen = cand
                        break
                out[isin] = chosen
    except Exception as exc:
        logger.debug("OpenFIGI batch lookup failed: %s", exc)
    return out


def _fetch_yahoo_search(query: str) -> dict[str, Any] | None:
    """Query Yahoo Finance public search endpoint for a single ISIN or ticker."""
    q = query.strip()
    if not q:
        return None
    try:
        resp = httpx.get(
            "https://query1.finance.yahoo.com/v1/finance/search",
            params={"q": q, "quotesCount": 4, "newsCount": 0},
            headers=_HTTP_HEADERS,
            timeout=8.0,
        )
        if resp.status_code != 200:
            return None
        quotes = resp.json().get("quotes") or []
        if not quotes:
            return None
        # Prefer EQUITY / ETF / MUTUALFUND over options or obscure derivatives
        for cand in quotes:
            qt = str(cand.get("quoteType") or "").upper()
            if qt in ("EQUITY", "ETF", "MUTUALFUND", "INDEX"):
                return cand
        return quotes[0]
    except Exception as exc:
        logger.debug("Yahoo search failed for %s: %s", q, exc)
        return None


def _build_record_from_sources(
    *,
    canonical_id: str,
    isin: str | None,
    ticker: str | None,
    raw_name: str | None,
    asset_class: str,
    figi: dict[str, Any] | None = None,
    yahoo: dict[str, Any] | None = None,
    pdf_bond: dict[str, Any] | None = None,
    fund_lookup_by_isin: dict[str, tuple[str, str]] | None = None,
    fund_lookup_by_code: dict[str, str] | None = None,
) -> tuple[dict[str, Any], list[tuple[str, str]]]:
    """Merge local rules + OpenFIGI + Yahoo into a single canonical Security Master record."""
    cid = _norm_key(canonical_id)
    isin_u = _norm_key(isin) if isin and _ISIN_RE.match(_norm_key(isin)) else (
        cid if _ISIN_RE.match(cid) else None
    )
    tick_u = _norm_key(ticker) or None
    rname = str(raw_name or "").strip()
    cls = str(asset_class or "other").strip().lower()
    country = isin_u[:2] if isin_u else None
    aliases: list[tuple[str, str]] = [(cid, "canonical_id")]
    if isin_u:
        aliases.append((isin_u, "isin"))
    if tick_u:
        aliases.append((tick_u, "ticker"))

    # 1. Domestic TEFAS/KAP fund match
    if isin_u and fund_lookup_by_isin and isin_u in fund_lookup_by_isin:
        fcode, ftitle = fund_lookup_by_isin[isin_u]
        aliases.append((fcode, "fund_code"))
        return (
            {
                "canonical_key": f"FUND:{fcode}",
                "isin": isin_u,
                "display_ticker": fcode,
                "name": ftitle,
                "asset_class": "fund",
                "security_type": "Yatırım Fonu",
                "sector": "Fund",
                "exchange": "TEFAS",
                "country": "TR",
                "currency": "TRY",
                "linked_fund_code": fcode,
                "resolved_source": "fund_catalog",
            },
            aliases,
        )
    if cls == "fund" and fund_lookup_by_code:
        cand_code = tick_u if (tick_u and tick_u in fund_lookup_by_code) else None
        if not cand_code:
            m_lead = _LEAD_FUND_CODE_RE.match(cid)
            if m_lead and m_lead.group(1) in fund_lookup_by_code:
                cand_code = m_lead.group(1)
        if not cand_code and rname:
            first_tok = rname.split()[0].strip().upper()
            m_tok = _LEAD_FUND_CODE_RE.match(first_tok)
            if m_tok and m_tok.group(1) in fund_lookup_by_code:
                cand_code = m_tok.group(1)
        if cand_code and cand_code in fund_lookup_by_code:
            aliases.append((cand_code, "fund_code"))
            return (
                {
                    "canonical_key": f"FUND:{cand_code}",
                    "isin": isin_u,
                    "display_ticker": cand_code,
                    "name": fund_lookup_by_code[cand_code],
                    "asset_class": "fund",
                    "security_type": "Yatırım Fonu",
                    "sector": "Fund",
                    "exchange": "TEFAS",
                    "country": "TR",
                    "currency": "TRY",
                    "linked_fund_code": cand_code,
                    "resolved_source": "fund_catalog",
                },
                aliases,
            )

    # 1b. Domestic Turkish fund ISIN (TRY...) not yet in fund_metadata -> keep as TR Yatırım Fonu (never EQ:)
    if isin_u and _TRY_FUND_ISIN_RE.match(isin_u):
        f_name = (
            (figi.get("name") if figi and figi.get("name") else None)
            or (rname if rname and rname != isin_u else None)
            or isin_u
        )
        # Attempt safe prefix/token match in fund_catalog if OpenFIGI gave a descriptive name
        matched_fc = None
        if fund_lookup_by_code and f_name:
            fn_up = f_name.upper().replace("İ", "I").replace("Ş", "S").replace("Ğ", "G").replace("Ü", "U").replace("Ö", "O").replace("Ç", "C")
            toks = [t for t in re.split(r"[^A-Z0-9]+", fn_up) if len(t) >= 4]
            if len(toks) >= 3:
                best_fc = None
                best_hits = 0
                for fcode, ftitle in fund_lookup_by_code.items():
                    ft_up = ftitle.upper().replace("İ", "I").replace("Ş", "S").replace("Ğ", "G").replace("Ü", "U").replace("Ö", "O").replace("Ç", "C")
                    hits = sum(1 for t in toks[:5] if t in ft_up)
                    if hits > best_hits:
                        best_hits = hits
                        best_fc = fcode
                if best_fc and best_hits >= min(4, len(toks)):
                    matched_fc = best_fc
        if matched_fc and fund_lookup_by_code:
            aliases.append((matched_fc, "fund_code"))
            return (
                {
                    "canonical_key": f"FUND:{matched_fc}",
                    "isin": isin_u,
                    "display_ticker": matched_fc,
                    "name": fund_lookup_by_code[matched_fc],
                    "asset_class": "fund",
                    "security_type": "Yatırım Fonu",
                    "sector": "Fund",
                    "exchange": "TEFAS",
                    "country": "TR",
                    "currency": "TRY",
                    "linked_fund_code": matched_fc,
                    "resolved_source": "fund_catalog",
                },
                aliases,
            )
        return (
            {
                "canonical_key": f"FUND:{isin_u}",
                "isin": isin_u,
                "display_ticker": (figi.get("ticker") if figi else None) or tick_u or isin_u,
                "name": f_name.title() if f_name.isupper() and len(f_name) > 5 else f_name,
                "asset_class": "fund",
                "security_type": "Yatırım Fonu",
                "sector": "Fund",
                "exchange": "TEFAS",
                "country": "TR",
                "currency": "TRY",
                "resolved_source": "openfigi" if figi else "isin_rule",
            },
            aliases,
        )

    # 2. VİOP futures/options
    viop = _decode_viop_code(tick_u or cid)
    if viop:
        return viop, aliases

    # 2b. Deposits / Money-market cash rows misclassified under 'other' or 'sukuk'
    up_cid_rname = f"{cid} {rname}".upper()
    if not isin_u and (
        _DEPOSIT_TEXT_RE.search(up_cid_rname) or cid in ("BPP", "TPP", "REPO", "VADELI")
    ):
        is_dep = bool(_DEPOSIT_TEXT_RE.search(up_cid_rname))
        return (
            {
                "canonical_key": f"CASH:{cid}",
                "display_ticker": cid,
                "name": rname or cid,
                "asset_class": "deposit" if is_dep else "repo",
                "security_type": "Vadeli Mevduat / Katılım" if is_dep else "Para Piyasası / Repo",
                "sector": None,
                "country": "TR",
                "currency": "TRY",
                "resolved_source": "isin_rule",
            },
            aliases,
        )

    # 3. Darphane Gold Certificate (ALTINS1)
    if cid in ("ALTINS1", "ALTIN.S1") or tick_u in ("ALTINS1", "ALTIN.S1") or "ALTINS1" in rname.upper():
        aliases.append(("ALTINS1", "ticker"))
        aliases.append(("ALTIN.S1", "ticker"))
        return (
            {
                "canonical_key": "EQ:ALTINS1.IS",
                "isin": isin_u,
                "yahoo_symbol": "ALTINS1.IS",
                "display_ticker": "ALTINS1",
                "name": "Darphane Altın Sertifikası",
                "asset_class": "precious_metal",
                "security_type": "Altın Sertifikası",
                "sector": "Basic Materials",
                "exchange": "BIST",
                "country": "TR",
                "currency": "TRY",
                "resolved_source": "isin_rule",
            },
            aliases,
        )

    # 4. Fixed income (Eurobond / EMTN / Turkish DİBS / Corporate Bond / Sukuk)
    tr_bond = _decode_tr_bond_isin(isin_u) if isin_u else None
    figi_mkt = str(figi.get("marketSector") or "") if figi else ""
    figi_tick_up = str(figi.get("ticker") or "").upper() if figi else ""
    is_xs_or_figi_bond = bool(
        (isin_u and _XS_BOND_ISIN_RE.match(isin_u))
        or figi_mkt in ("Corp", "Govt")
        or "EMTN" in figi_tick_up
        or "ETMN" in figi_tick_up
    )
    if tr_bond or is_xs_or_figi_bond or cls in ("eurobond", "bond_gov", "bond_corp", "sukuk"):
        figi_coupon, figi_mat, figi_rate_type = _parse_openfigi_bond_fields(
            figi.get("ticker") if figi else None,
            figi.get("securityDescription") if figi else None,
        )
        pdf_mat = (pdf_bond or {}).get("maturity_date")
        pdf_coupon = (pdf_bond or {}).get("coupon_pct")
        pdf_ytm = (pdf_bond or {}).get("ytm_pct")
        pdf_curr = (pdf_bond or {}).get("currency")
        pdf_issuer = (pdf_bond or {}).get("issuer")

        # For TRT/TRD Turkish Treasury ISINs, the ISIN itself encodes the exact maturity date
        mat = (
            (tr_bond or {}).get("maturity_date")
            or figi_mat
            or pdf_mat
            or _parse_maturity_from_text(rname)
        )
        coupon = figi_coupon if figi_coupon is not None else pdf_coupon
        rate_type = figi_rate_type
        if not rate_type:
            if coupon == 0.0:
                rate_type = "İskontolu (%0 Kupon)"
            elif coupon is not None:
                rate_type = "Sabit Kupon"

        issuer = (
            (figi.get("name") if figi and figi.get("name") else None)
            or (tr_bond or {}).get("issuer")
            or pdf_issuer
            or (rname if rname and rname != isin_u else None)
        )
        # Normalize bond asset class cleanly (prevent XS* EMTNs from staying 'fund' and TRF*/TRS* from staying 'other'/'eurobond')
        bond_cls = (tr_bond or {}).get("asset_class")
        if not bond_cls:
            if isin_u and _XS_BOND_ISIN_RE.match(isin_u):
                bond_cls = "eurobond"
            elif cls in ("eurobond", "bond_gov", "bond_corp", "sukuk"):
                bond_cls = cls
            elif figi_mkt == "Govt":
                bond_cls = "bond_gov" if country == "TR" else "eurobond"
            else:
                bond_cls = "eurobond" if country != "TR" else "bond_corp"

        # Detect currency for Eurobonds & bonds
        curr = "XAU" if rate_type == "Altına Endeksli (Altın)" else ((tr_bond or {}).get("currency") or pdf_curr)
        if not curr:
            up_r = rname.upper()
            if "EUR" in up_r:
                curr = "EUR"
            elif "USD" in up_r or (isin_u and isin_u.startswith(("US", "XS"))):
                curr = "USD"
            elif country == "TR":
                curr = "TRY"

        sec_type = (
            "Altın Tahvili (DİBS)"
            if rate_type == "Altına Endeksli (Altın)"
            else (
                (tr_bond or {}).get("security_type")
                or ("Eurobond / EMTN" if "EMTN" in figi_tick_up or "ETMN" in figi_tick_up else None)
                or ("Eurobond" if bond_cls == "eurobond" else "Tahvil / Bono")
            )
        )
        if figi and figi.get("marketSector") == "Govt" and bond_cls == "eurobond":
            sec_type = "Devlet Eurobond"
            sector = "Govt"
        else:
            sector = (figi.get("marketSector") if figi else None) or (tr_bond or {}).get("sector") or (
                "Govt" if bond_cls == "bond_gov" else "Corp"
            )

        # Clean human-readable bond name
        parts: list[str] = []
        if issuer:
            clean_iss = re.sub(r"\b(?:XS|US|TR)[A-Z0-9]{10}\b", "", str(issuer)).strip()
            clean_iss = re.sub(r"\b(?:USD|EUR|TRY|TL)\b", "", clean_iss).strip()
            clean_iss = _DATE_SLASH_RE.sub("", clean_iss).strip(" -·")
            if clean_iss:
                parts.append(clean_iss.title() if clean_iss.isupper() and len(clean_iss) > 4 else clean_iss)
        if not parts:
            parts.append(sec_type)
        if rate_type == "Altına Endeksli (Altın)":
            parts.append(f"Altın + %{coupon:g}" if coupon is not None else "Altına Endeksli")
        elif rate_type == "TÜFE Endeksli (CPI)":
            parts.append(f"TÜFE + %{coupon:g}" if coupon is not None else "TÜFE Endeksli")
        elif rate_type == "Değişken (TLREF / Float)":
            parts.append("Değişken")
        elif coupon is not None and coupon > 0:
            parts.append(f"%{coupon:g}")
        elif pdf_ytm is not None and pdf_ytm > 0:
            parts.append(f"İskontolu (%{pdf_ytm:g} YTM)")
        elif coupon == 0.0:
            parts.append("İskontolu (%0)")
        if mat:
            parts.append(f"Vade {mat}")
        pretty_name = " · ".join(parts)

        ck = f"BOND:{isin_u or cid}"
        return (
            {
                "canonical_key": ck,
                "isin": isin_u,
                "display_ticker": isin_u or tick_u or cid,
                "name": pretty_name,
                "asset_class": bond_cls,
                "security_type": sec_type,
                "sector": sector,
                "exchange": (figi.get("exchCode") if figi else None) or ("BIST" if country == "TR" else "OTC"),
                "country": country,
                "currency": curr,
                "issuer": issuer,
                "coupon_pct": coupon,
                "rate_type": rate_type,
                "ytm_pct": pdf_ytm,
                "maturity_date": mat,
                "resolved_source": (
                    "openfigi"
                    if figi
                    else ("kap_pdf" if pdf_bond else ("isin_rule" if tr_bond else "raw"))
                ),
            },
            aliases,
        )

    # 5. Equities, ETFs, ADRs, Foreign Mutual Funds (Yahoo + OpenFIGI)
    y_sym = str(yahoo.get("symbol") or "").strip().upper() if yahoo else None
    y_name = str(yahoo.get("longname") or yahoo.get("shortname") or "").strip() if yahoo else None
    y_sector = str(yahoo.get("sectorDisp") or yahoo.get("sector") or "").strip() if yahoo else None
    y_ind = str(yahoo.get("industryDisp") or yahoo.get("industry") or "").strip() if yahoo else None
    y_exch = str(yahoo.get("exchDisp") or yahoo.get("exchange") or "").strip() if yahoo else None
    y_type = str(yahoo.get("quoteType") or "").strip().upper() if yahoo else None

    f_tick = str(figi.get("ticker") or "").strip().upper() if figi else None
    f_name = str(figi.get("name") or "").strip() if figi else None
    f_type = str(figi.get("securityType2") or figi.get("securityType") or "").strip() if figi else None
    f_exch = str(figi.get("exchCode") or "").strip() if figi else None

    disp_tick = None
    if y_sym:
        disp_tick = y_sym.replace(".IS", "") if y_sym.endswith(".IS") else y_sym.split(".")[0]
    elif f_tick:
        disp_tick = f_tick
    elif tick_u:
        disp_tick = tick_u
    else:
        disp_tick = isin_u or cid

    # Canonical key prefers Yahoo symbol (unifies MSFT without ISIN + US5949181045!)
    if y_sym:
        ck = f"EQ:{y_sym}"
        aliases.append((y_sym, "yahoo_symbol"))
        if disp_tick:
            aliases.append((disp_tick, "ticker"))
    elif f_tick and cls in ("equity_foreign", "equity_domestic", "etf", "fund"):
        ck = f"EQ:{f_tick}"
        aliases.append((f_tick, "ticker"))
    elif isin_u:
        ck = f"ISIN:{isin_u}"
    else:
        ck = f"RAW:{cid}"

    # Derive clean asset_class / security_type
    final_cls = cls
    sec_type = f_type or None
    if y_type == "ETF" or (f_type and "ETF" in f_type.upper()):
        final_cls = "etf"
        sec_type = "ETF"
        y_sector = y_sector or "Fund"
    elif y_type == "MUTUALFUND" or (f_type and "MUTUAL FUND" in f_type.upper()):
        final_cls = "fund"
        sec_type = "Yabancı Fon"
        y_sector = y_sector or "Fund"
    elif y_type == "EQUITY":
        if y_sym and y_sym.endswith(".IS"):
            final_cls = "equity_domestic"
            sec_type = "BIST Hisse"
            country = country or "TR"
        else:
            final_cls = "equity_foreign"
            sec_type = f_type or "Yabancı Hisse"

    final_name = y_name or (f_name.title() if f_name and f_name.isupper() else f_name) or rname or disp_tick
    curr = "TRY" if country == "TR" or (y_sym and y_sym.endswith(".IS")) else (
        "USD" if country == "US" or y_exch in ("NASDAQ", "NYSE", "NYSEArca") else None
    )
    source = "yahoo" if yahoo else ("openfigi" if figi else "raw")

    return (
        {
            "canonical_key": ck,
            "isin": isin_u,
            "yahoo_symbol": y_sym,
            "display_ticker": disp_tick,
            "name": final_name,
            "asset_class": final_cls,
            "security_type": sec_type,
            "sector": y_sector or None,
            "industry": y_ind or None,
            "exchange": y_exch or f_exch or None,
            "country": country,
            "currency": curr,
            "resolved_source": source,
        },
        aliases,
    )


def resolve_unresolved_instruments(
    *,
    limit: int = 20,
    fund_code: str | None = None,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Resolve distinct unresolved holding items in DuckDB into ``instrument_master``."""
    ensure_instrument_schema()
    candidates: list[tuple[str, str | None, str | None, str | None, str]] = []
    fund_by_isin: dict[str, tuple[str, str]] = {}
    fund_by_code: dict[str, str] = {}

    try:
        with market_db.cursor() as con:
            # Load domestic fund lookups (tiny tables, <2ms)
            for fc, ft in con.execute("SELECT fund_code, title FROM fund_catalog").fetchall():
                fund_by_code[str(fc).upper()] = str(ft or fc)
            for fc, fis, ft in con.execute(
                "SELECT fund_code, isin, title FROM fund_metadata WHERE isin IS NOT NULL AND isin != ''"
            ).fetchall():
                fund_by_isin[str(fis).strip().upper()] = (str(fc).upper(), str(ft or fc))

            if fund_code:
                fc_u = fund_code.strip().upper()
                rows = con.execute(
                    """
                    SELECT i.canonical_id,
                           MAX(i.isin) AS isin,
                           MAX(i.ticker) AS ticker,
                           MAX(i.raw_name) AS raw_name,
                           MAX(i.asset_class) AS asset_class
                    FROM fund_holding_item i
                    JOIN fund_holdings_report r ON r.report_id = i.report_id
                    LEFT JOIN instrument_alias a ON a.alias_key = UPPER(i.canonical_id)
                    LEFT JOIN instrument_master m ON m.canonical_key = a.canonical_key
                    WHERE UPPER(r.fund_code) = ?
                      AND (
                        a.alias_key IS NULL
                        OR COALESCE(m.resolver_version, 1) < ?
                        OR (
                          m.resolved_source = 'raw'
                          AND LOWER(COALESCE(i.asset_class, 'other')) NOT IN (
                            'repo', 'deposit', 'cash_collateral', 'fx_cash'
                          )
                        )
                      )
                    GROUP BY i.canonical_id
                    ORDER BY MAX(COALESCE(i.weight_pct, 0)) DESC
                    LIMIT ?
                    """,
                    [fc_u, RESOLVER_VERSION, int(limit)],
                ).fetchall()
            else:
                rows = con.execute(
                    """
                    SELECT i.canonical_id,
                           MAX(i.isin) AS isin,
                           MAX(i.ticker) AS ticker,
                           MAX(i.raw_name) AS raw_name,
                           MAX(i.asset_class) AS asset_class
                    FROM fund_holding_item i
                    LEFT JOIN instrument_alias a ON a.alias_key = UPPER(i.canonical_id)
                    LEFT JOIN instrument_master m ON m.canonical_key = a.canonical_key
                    WHERE a.alias_key IS NULL
                       OR COALESCE(m.resolver_version, 1) < ?
                    GROUP BY i.canonical_id
                    ORDER BY CASE WHEN MAX(a.alias_key) IS NULL THEN 0 ELSE 1 END,
                             COUNT(*) DESC,
                             MAX(COALESCE(i.weight_pct, 0)) DESC
                    LIMIT ?
                    """,
                    [RESOLVER_VERSION, int(limit)],
                ).fetchall()
            candidates = [(str(r[0]), r[1], r[2], r[3], str(r[4] or "other")) for r in rows]
    except Exception as exc:
        logger.debug("Unresolved instrument query failed: %s", exc)
        return {"resolved": 0, "network_calls": 0, "remaining_hint": 0}

    if not candidates:
        return {"resolved": 0, "network_calls": 0, "remaining_hint": 0}

    # Separate external-eligible ISINs for batch OpenFIGI lookup
    figi_isins: list[str] = []
    for cid, isin, _tick, _rn, cls in candidates:
        cand_isin = _norm_key(isin) if isin and _ISIN_RE.match(_norm_key(isin)) else (
            _norm_key(cid) if _ISIN_RE.match(_norm_key(cid)) else None
        )
        if cls in _SKIP_EXTERNAL_CLASSES and not cand_isin:
            continue
        if cand_isin and cand_isin not in fund_by_isin:
            figi_isins.append(cand_isin)

    figi_map: dict[str, dict[str, Any]] = {}
    network_calls = 0
    if allow_network and figi_isins:
        uniq_isins = list(dict.fromkeys(figi_isins))
        for start in range(0, len(uniq_isins), 10):
            if start > 0:
                time.sleep(0.4)
            figi_map.update(_fetch_openfigi_batch(uniq_isins[start : start + 10]))
            network_calls += 1

    # Mine official SPK PDF maturity/coupon/YTM from local DuckDB document_cache for fixed-income ISINs (0 network!)
    bond_isins_for_pdf = {
        (_norm_key(isin) if isin and _ISIN_RE.match(_norm_key(isin)) else _norm_key(cid))
        for cid, isin, _tick, _rn, cls in candidates
        if cls in ("eurobond", "bond_gov", "bond_corp", "sukuk")
        or _TRT_ISIN_RE.match(_norm_key(isin or cid))
        or _TR_CORP_BOND_ISIN_RE.match(_norm_key(isin or cid))
        or _XS_BOND_ISIN_RE.match(_norm_key(isin or cid))
    }
    pdf_bond_map = _mine_bond_fields_from_document_cache(bond_isins_for_pdf)

    resolved_count = 0
    records_to_save: list[tuple[dict[str, Any], list[tuple[str, str]]]] = []

    for cid, isin, tick, rname, cls in candidates:
        cid_u = _norm_key(cid)
        isin_u = _norm_key(isin) if isin and _ISIN_RE.match(_norm_key(isin)) else (
            cid_u if _ISIN_RE.match(cid_u) else None
        )
        tick_u = _norm_key(tick) or None

        # Skip external network for noisy repo/deposit/cash rows (unless they carry a real bond ISIN!)
        if cls in _SKIP_EXTERNAL_CLASSES and not isin_u:
            rec, aliases = _build_record_from_sources(
                canonical_id=cid_u,
                isin=isin_u,
                ticker=tick_u,
                raw_name=rname,
                asset_class=cls,
                fund_lookup_by_isin=fund_by_isin,
                fund_lookup_by_code=fund_by_code,
            )
            records_to_save.append((rec, aliases))
            resolved_count += 1
            continue

        figi_hit = figi_map.get(isin_u) if isin_u else None
        yahoo_hit: dict[str, Any] | None = None

        # Only query Yahoo for non-bond/non-domestic-fund/non-viop equities, ETFs, ADRs, foreign funds
        is_local_tr_bond = bool(
            isin_u and (_TRT_ISIN_RE.match(isin_u) or _TR_CORP_BOND_ISIN_RE.match(isin_u))
        )
        is_xs_bond = bool(isin_u and _XS_BOND_ISIN_RE.match(isin_u))
        figi_is_bond = bool(
            figi_hit
            and (
                str(figi_hit.get("marketSector") or "") in ("Corp", "Govt")
                or "EMTN" in str(figi_hit.get("ticker") or "").upper()
                or "ETMN" in str(figi_hit.get("ticker") or "").upper()
            )
        )
        m_lead_fc = _LEAD_FUND_CODE_RE.match(cid_u)
        is_domestic_fund = (
            bool(isin_u and (isin_u in fund_by_isin or _TRY_FUND_ISIN_RE.match(isin_u)))
            or (
                cls == "fund"
                and (
                    bool(tick_u and tick_u in fund_by_code)
                    or bool(m_lead_fc and m_lead_fc.group(1) in fund_by_code)
                )
            )
        )
        is_deposit_text = bool(not isin_u and _DEPOSIT_TEXT_RE.search(f"{cid_u} {rname or ''}"))
        is_viop = bool(_VIOP_RE.match(tick_u or cid_u))
        is_fixed_income = (
            cls in ("eurobond", "bond_gov", "bond_corp", "sukuk")
            or is_local_tr_bond
            or is_xs_bond
            or figi_is_bond
        )

        if allow_network and not is_fixed_income and not is_domestic_fund and not is_viop and not is_deposit_text:
            # Prefer ISIN first, then OpenFIGI ticker (e.g. TSM for TSMC ADR!), then cleaned RIC/Bloomberg ticker
            y_queries: list[str] = []
            if isin_u:
                y_queries.append(isin_u)
            if figi_hit and figi_hit.get("ticker"):
                ft = str(figi_hit["ticker"]).strip().upper()
                if ft not in y_queries:
                    y_queries.append(ft)
            for cand_q in _clean_yahoo_ticker_candidates(tick_u, rname, cls):
                if cand_q not in y_queries:
                    y_queries.append(cand_q)

            for yq in y_queries[:3]:
                yahoo_hit = _fetch_yahoo_search(yq)
                network_calls += 1
                if yahoo_hit is not None:
                    break
                time.sleep(0.12)

        rec, aliases = _build_record_from_sources(
            canonical_id=cid_u,
            isin=isin_u,
            ticker=tick_u,
            raw_name=rname,
            asset_class=cls,
            figi=figi_hit,
            yahoo=yahoo_hit,
            pdf_bond=pdf_bond_map.get(isin_u) if isin_u else None,
            fund_lookup_by_isin=fund_by_isin,
            fund_lookup_by_code=fund_by_code,
        )
        records_to_save.append((rec, aliases))
        resolved_count += 1

    if records_to_save:
        try:
            with market_db.cursor() as con:
                for rec, aliases in records_to_save:
                    _upsert_instrument(con, rec, aliases)
                # Remove superseded orphan rows (e.g. old ISIN:TRF... or EQ:BACR... after moving to BOND:...)
                con.execute(
                    """
                    DELETE FROM instrument_master
                    WHERE canonical_key NOT IN (SELECT DISTINCT canonical_key FROM instrument_alias)
                    """
                )
        except Exception as exc:
            logger.debug("Instrument master save failed: %s", exc)

    return {
        "resolved": resolved_count,
        "network_calls": network_calls,
    }


def reconcile_instruments(*, limit: int = 400, allow_network: bool = True) -> dict[str, Any]:
    """One-shot bulk repair: fast-stamp already-complete rows, upgrade outdated bonds/misclassified items, prune orphans."""
    ensure_instrument_schema()
    fast_stamped = 0
    try:
        with market_db.cursor() as con:
            # 1. Already-complete equities/ETFs (have yahoo_symbol + sector) need no re-fetch
            con.execute(
                """
                UPDATE instrument_master
                SET resolver_version = ?
                WHERE COALESCE(resolver_version, 1) < ?
                  AND asset_class IN ('equity_foreign', 'equity_domestic', 'etf')
                  AND yahoo_symbol IS NOT NULL
                  AND sector IS NOT NULL
                  AND COALESCE(isin, '') NOT LIKE 'XS%'
                  AND SUBSTR(COALESCE(isin, ''), 1, 3) NOT IN ('TRT', 'TRD', 'TRF', 'TRS', 'TRK', 'TRP', 'TRY')
                """,
                [RESOLVER_VERSION, RESOLVER_VERSION],
            )
            # 2. Already-linked domestic TEFAS funds & VİOP derivatives need no re-fetch
            con.execute(
                """
                UPDATE instrument_master
                SET resolver_version = ?
                WHERE COALESCE(resolver_version, 1) < ?
                  AND (
                    (asset_class = 'fund' AND linked_fund_code IS NOT NULL)
                    OR asset_class = 'derivative'
                    OR (asset_class IN ('repo', 'deposit', 'cash_collateral', 'fx_cash') AND isin IS NULL)
                  )
                """,
                [RESOLVER_VERSION, RESOLVER_VERSION],
            )
            fast_stamped = int(
                con.execute(
                    "SELECT COUNT(*) FROM instrument_master WHERE resolver_version = ?",
                    [RESOLVER_VERSION],
                ).fetchone()[0]
                or 0
            )
    except Exception as exc:
        logger.debug("Reconcile fast-stamp skipped: %s", exc)

    total_resolved = 0
    total_net = 0
    remaining_budget = max(1, int(limit))
    batch_sz = 40

    while remaining_budget > 0:
        step_lim = min(batch_sz, remaining_budget)
        res = resolve_unresolved_instruments(limit=step_lim, allow_network=allow_network)
        cnt = int(res.get("resolved") or 0)
        total_resolved += cnt
        total_net += int(res.get("network_calls") or 0)
        if cnt < step_lim:
            break
        remaining_budget -= cnt

    orphans_removed = 0
    outdated_left = 0
    try:
        with market_db.cursor() as con:
            before_cnt = int(con.execute("SELECT COUNT(*) FROM instrument_master").fetchone()[0] or 0)
            con.execute(
                """
                DELETE FROM instrument_master
                WHERE canonical_key NOT IN (SELECT DISTINCT canonical_key FROM instrument_alias)
                """
            )
            after_cnt = int(con.execute("SELECT COUNT(*) FROM instrument_master").fetchone()[0] or 0)
            orphans_removed = max(0, before_cnt - after_cnt)
            outdated_left = int(
                con.execute(
                    "SELECT COUNT(*) FROM instrument_master WHERE COALESCE(resolver_version, 1) < ?",
                    [RESOLVER_VERSION],
                ).fetchone()[0]
                or 0
            )
    except Exception as exc:
        logger.debug("Reconcile cleanup skipped: %s", exc)

    return {
        "resolver_version": RESOLVER_VERSION,
        "fast_stamped": fast_stamped,
        "resolved": total_resolved,
        "network_calls": total_net,
        "orphans_removed": orphans_removed,
        "outdated_remaining": outdated_left,
    }


def enrich_holding_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Attach canonical Security Master metadata to holding items in ONE DuckDB lookup."""
    if not items:
        return items
    ensure_instrument_schema()
    lookup_keys: set[str] = set()
    for it in items:
        for f in ("canonical_id", "isin", "ticker"):
            v = _norm_key(it.get(f))
            if v:
                lookup_keys.add(v)
    if not lookup_keys:
        return items

    master_by_alias: dict[str, dict[str, Any]] = {}
    try:
        with market_db.cursor() as con:
            keys_list = list(lookup_keys)
            ph = ",".join("?" for _ in keys_list)
            rows = con.execute(
                f"""
                SELECT a.alias_key, m.canonical_key, m.isin, m.yahoo_symbol, m.display_ticker,
                       m.name, m.asset_class, m.security_type, m.sector, m.industry,
                       m.exchange, m.country, m.currency, m.issuer, m.coupon_pct,
                       CAST(m.maturity_date AS VARCHAR), m.linked_fund_code, m.resolved_source,
                       m.rate_type, m.ytm_pct
                FROM instrument_alias a
                JOIN instrument_master m ON m.canonical_key = a.canonical_key
                WHERE a.alias_key IN ({ph})
                """,
                keys_list,
            ).fetchall()
            for r in rows:
                master_by_alias[str(r[0]).upper()] = {
                    "canonical_key": str(r[1]),
                    "isin": r[2],
                    "yahoo_symbol": r[3],
                    "display_ticker": r[4],
                    "display_name": r[5],
                    "master_asset_class": r[6],
                    "security_type": r[7],
                    "sector": r[8],
                    "sector_tr": sector_to_tr(r[8]),
                    "industry": r[9],
                    "exchange": r[10],
                    "country": r[11],
                    "currency": r[12],
                    "issuer": r[13],
                    "coupon_pct": float(r[14]) if r[14] is not None else None,
                    "maturity_date": str(r[15])[:10] if r[15] else None,
                    "linked_fund_code": r[16],
                    "resolved_source": r[17],
                    "rate_type": r[18],
                    "ytm_pct": float(r[19]) if r[19] is not None else None,
                }
    except Exception as exc:
        logger.debug("enrich_holding_items lookup skipped: %s", exc)
        return items

    out: list[dict[str, Any]] = []
    for it in items:
        hit = None
        for f in ("canonical_id", "isin", "ticker"):
            k = _norm_key(it.get(f))
            if k and k in master_by_alias:
                hit = master_by_alias[k]
                break
        if hit is not None:
            merged = dict(it)
            merged["canonical_key"] = hit["canonical_key"]
            merged["display_ticker"] = hit["display_ticker"] or it.get("ticker")
            merged["display_name"] = hit["display_name"] or it.get("name")
            if hit["resolved_source"] in ("yahoo", "openfigi", "fund_catalog", "isin_rule", "viop_rule", "kap_pdf"):
                merged["name"] = hit["display_name"]
                if hit["display_ticker"]:
                    merged["ticker"] = hit["display_ticker"]
            if hit["isin"] and not merged.get("isin"):
                merged["isin"] = hit["isin"]
            if hit["master_asset_class"] and hit["master_asset_class"] != "other":
                merged["asset_class"] = hit["master_asset_class"]
            merged["sector"] = hit["sector"]
            merged["sector_tr"] = hit["sector_tr"]
            merged["industry"] = hit["industry"]
            merged["exchange"] = hit["exchange"]
            merged["country"] = hit["country"]
            merged["currency"] = hit["currency"]
            merged["coupon_pct"] = hit["coupon_pct"]
            merged["rate_type"] = hit["rate_type"]
            merged["ytm_pct"] = hit["ytm_pct"]
            merged["maturity_date"] = hit["maturity_date"]
            merged["security_type"] = hit["security_type"]
            merged["yahoo_symbol"] = hit["yahoo_symbol"]
            merged["linked_fund_code"] = hit["linked_fund_code"]
            merged["resolved_source"] = hit["resolved_source"]
            out.append(merged)
        else:
            out.append(it)
    return out


def fetch_yahoo_instrument_chart(yahoo_symbol: str, *, range_str: str = "1y") -> dict[str, Any] | None:
    """Fetch 1Y daily price history & period returns from Yahoo Finance (cached 30 min)."""
    sym = yahoo_symbol.strip().upper()
    if not sym:
        return None
    cache_k = f"{sym}:{range_str}"
    now = time.monotonic()
    with _CHART_CACHE_LOCK:
        hit = _CHART_CACHE.get(cache_k)
        if hit is not None and (now - hit[0]) < _CHART_CACHE_TTL_S:
            return hit[1]

    try:
        resp = httpx.get(
            f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}",
            params={"range": range_str, "interval": "1d"},
            headers=_HTTP_HEADERS,
            timeout=10.0,
        )
        if resp.status_code != 200:
            return None
        res_list = (resp.json().get("chart") or {}).get("result") or []
        if not res_list:
            return None
        r0 = res_list[0]
        meta = r0.get("meta") or {}
        ts_list = r0.get("timestamp") or []
        closes = ((r0.get("indicators") or {}).get("quote") or [{}])[0].get("close") or []
        points: list[dict[str, Any]] = []
        for ts, px in zip(ts_list, closes):
            if px is None or px <= 0:
                continue
            dt_str = datetime.fromtimestamp(int(ts), tz=timezone.utc).strftime("%Y-%m-%d")
            points.append({"date": dt_str, "price": round(float(px), 4)})
        if not points:
            return None

        last_px = points[-1]["price"]
        last_dt = date.fromisoformat(points[-1]["date"])

        def _ret_days(days: int) -> float | None:
            cut = (last_dt - __import__("datetime").timedelta(days=days)).isoformat()
            anchor = None
            for pt in points:
                if pt["date"] <= cut:
                    anchor = pt["price"]
                else:
                    break
            if anchor and anchor > 0:
                return round((last_px / anchor - 1.0) * 100.0, 2)
            return None

        out = {
            "yahoo_symbol": sym,
            "currency": meta.get("currency"),
            "latest_price": last_px,
            "latest_date": points[-1]["date"],
            "ret_1m": _ret_days(30),
            "ret_3m": _ret_days(90),
            "ret_1y": round((last_px / points[0]["price"] - 1.0) * 100.0, 2)
            if len(points) >= 180 and points[0]["price"] > 0
            else _ret_days(365),
            "points": points,
        }
        with _CHART_CACHE_LOCK:
            if len(_CHART_CACHE) > 80:
                _CHART_CACHE.clear()
            _CHART_CACHE[cache_k] = (now, out)
        return out
    except Exception as exc:
        logger.debug("Yahoo chart fetch failed for %s: %s", sym, exc)
        return None


def search_instruments(
    query: str = "",
    *,
    asset_class: str | None = None,
    sector: str | None = None,
    limit: int = 30,
) -> dict[str, Any]:
    """Search resolved & held instruments in DuckDB with fund holder counts."""
    ensure_instrument_schema()
    q = query.strip().upper()
    lim = max(1, min(int(limit), 100))

    try:
        with market_db.cursor() as con:
            rows = con.execute(
                """
                WITH latest_rep AS (
                    SELECT fund_code, report_id, report_date,
                           ROW_NUMBER() OVER (PARTITION BY fund_code ORDER BY COALESCE(report_date, '') DESC, parsed_at DESC) AS rn
                    FROM fund_holdings_report
                ),
                cur_items AS (
                    SELECT lr.fund_code,
                           COALESCE(a.canonical_key, i.canonical_id) AS ckey,
                           i.canonical_id,
                           i.isin,
                           i.ticker,
                           i.raw_name,
                           i.asset_class,
                           i.weight_pct
                    FROM latest_rep lr
                    JOIN fund_holding_item i ON i.report_id = lr.report_id
                    LEFT JOIN instrument_alias a ON a.alias_key = UPPER(i.canonical_id)
                    WHERE lr.rn = 1
                ),
                agg AS (
                    SELECT ckey,
                           COUNT(DISTINCT fund_code) AS fund_count,
                           AVG(weight_pct) AS avg_weight,
                           MAX(weight_pct) AS max_weight,
                           MAX(isin) AS any_isin,
                           MAX(ticker) AS any_ticker,
                           MAX(raw_name) AS any_name,
                           MAX(asset_class) AS any_cls
                    FROM cur_items
                    GROUP BY ckey
                )
                SELECT a.ckey,
                       COALESCE(m.isin, a.any_isin) AS isin,
                       COALESCE(m.display_ticker, a.any_ticker, a.ckey) AS disp_tick,
                       COALESCE(m.name, a.any_name, a.ckey) AS name,
                       COALESCE(m.asset_class, a.any_cls, 'other') AS asset_class,
                       m.security_type,
                       m.sector,
                       m.exchange,
                       m.country,
                       m.currency,
                       m.coupon_pct,
                       CAST(m.maturity_date AS VARCHAR),
                       m.yahoo_symbol,
                       m.linked_fund_code,
                       a.fund_count,
                       a.avg_weight,
                       a.max_weight
                FROM agg a
                LEFT JOIN instrument_master m ON m.canonical_key = a.ckey
                WHERE COALESCE(m.asset_class, a.any_cls, 'other') NOT IN ('repo', 'deposit', 'cash_collateral', 'fx_cash')
                ORDER BY a.fund_count DESC, a.max_weight DESC
                """
            ).fetchall()
    except Exception as exc:
        logger.debug("search_instruments query failed: %s", exc)
        return {"items": [], "count": 0}

    items: list[dict[str, Any]] = []
    for r in rows:
        ckey = str(r[0])
        isin = r[1]
        disp_tick = str(r[2] or ckey)
        name = str(r[3] or disp_tick)
        ac = str(r[4] or "other")
        sec = r[6]
        sec_tr = sector_to_tr(sec)

        if asset_class and ac.lower() != asset_class.strip().lower():
            continue
        if sector:
            sq = sector.strip().lower()
            if sq not in str(sec or "").lower() and sq not in str(sec_tr or "").lower():
                continue
        if q:
            hay = f"{ckey} {isin or ''} {disp_tick} {name} {sec or ''} {sec_tr or ''}".upper()
            if q not in hay:
                continue

        items.append(
            {
                "canonical_key": ckey,
                "isin": isin,
                "display_ticker": disp_tick,
                "name": name,
                "asset_class": ac,
                "security_type": r[5],
                "sector": sec,
                "sector_tr": sec_tr,
                "exchange": r[7],
                "country": r[8],
                "currency": r[9],
                "coupon_pct": float(r[10]) if r[10] is not None else None,
                "maturity_date": str(r[11])[:10] if r[11] else None,
                "yahoo_symbol": r[12],
                "linked_fund_code": r[13],
                "fund_count": int(r[14] or 0),
                "avg_weight_pct": round(float(r[15]), 2) if r[15] is not None else 0.0,
                "max_weight_pct": round(float(r[16]), 2) if r[16] is not None else 0.0,
            }
        )
        if len(items) >= lim:
            break

    return {"items": items, "count": len(items)}


def get_instrument_detail(
    key_or_query: str,
    *,
    include_chart: bool = True,
    portfolio_funds: set[str] | None = None,
) -> dict[str, Any] | None:
    """Return full instrument profile, 1Y Yahoo chart (when available), funds holding it, and monthly trend."""
    ensure_instrument_schema()
    raw_q = key_or_query.strip()
    if not raw_q:
        return None
    q_up = raw_q.upper()

    master: dict[str, Any] | None = None
    canonical_key: str | None = None
    alias_keys: set[str] = {q_up}

    try:
        with market_db.cursor() as con:
            # 1. Exact canonical_key or alias_key match
            m_row = con.execute(
                """
                SELECT canonical_key, isin, yahoo_symbol, display_ticker, name, asset_class,
                       security_type, sector, industry, exchange, country, currency, issuer,
                       coupon_pct, CAST(maturity_date AS VARCHAR), linked_fund_code, resolved_source,
                       rate_type, ytm_pct
                FROM instrument_master
                WHERE UPPER(canonical_key) = ?
                   OR UPPER(isin) = ?
                   OR UPPER(display_ticker) = ?
                   OR UPPER(yahoo_symbol) = ?
                LIMIT 1
                """,
                [q_up, q_up, q_up, q_up],
            ).fetchone()
            if m_row is None:
                a_row = con.execute(
                    "SELECT canonical_key FROM instrument_alias WHERE alias_key = ? LIMIT 1",
                    [q_up],
                ).fetchone()
                if a_row:
                    m_row = con.execute(
                        """
                        SELECT canonical_key, isin, yahoo_symbol, display_ticker, name, asset_class,
                               security_type, sector, industry, exchange, country, currency, issuer,
                               coupon_pct, CAST(maturity_date AS VARCHAR), linked_fund_code, resolved_source,
                               rate_type, ytm_pct
                        FROM instrument_master
                        WHERE canonical_key = ?
                        LIMIT 1
                        """,
                        [a_row[0]],
                    ).fetchone()

            if m_row:
                canonical_key = str(m_row[0])
                master = {
                    "canonical_key": canonical_key,
                    "isin": m_row[1],
                    "yahoo_symbol": m_row[2],
                    "display_ticker": m_row[3],
                    "name": m_row[4],
                    "asset_class": m_row[5],
                    "security_type": m_row[6],
                    "sector": m_row[7],
                    "sector_tr": sector_to_tr(m_row[7]),
                    "industry": m_row[8],
                    "exchange": m_row[9],
                    "country": m_row[10],
                    "currency": m_row[11],
                    "issuer": m_row[12],
                    "coupon_pct": float(m_row[13]) if m_row[13] is not None else None,
                    "maturity_date": str(m_row[14])[:10] if m_row[14] else None,
                    "linked_fund_code": m_row[15],
                    "resolved_source": m_row[16],
                    "rate_type": m_row[17],
                    "ytm_pct": float(m_row[18]) if m_row[18] is not None else None,
                }
                for (ak,) in con.execute(
                    "SELECT alias_key FROM instrument_alias WHERE canonical_key = ?",
                    [canonical_key],
                ).fetchall():
                    alias_keys.add(str(ak).upper())
                if master.get("isin"):
                    alias_keys.add(str(master["isin"]).upper())
                if master.get("display_ticker"):
                    alias_keys.add(str(master["display_ticker"]).upper())

            # Find all reports containing any alias_key of this instrument
            ak_list = list(alias_keys)
            ph = ",".join("?" for _ in ak_list)
            h_rows = con.execute(
                f"""
                WITH ranked_rep AS (
                    SELECT fund_code, report_id, report_date,
                           ROW_NUMBER() OVER (PARTITION BY fund_code ORDER BY COALESCE(report_date, '') DESC, parsed_at DESC) AS rn
                    FROM fund_holdings_report
                )
                SELECT rr.fund_code,
                       rr.rn,
                       CAST(rr.report_date AS VARCHAR) AS rdt,
                       SUM(COALESCE(i.weight_pct, 0)) AS w_pct,
                       MAX(i.raw_name) AS raw_name,
                       MAX(i.isin) AS isin,
                       MAX(i.ticker) AS ticker,
                       MAX(i.asset_class) AS asset_class
                FROM ranked_rep rr
                JOIN fund_holding_item i ON i.report_id = rr.report_id
                WHERE UPPER(i.canonical_id) IN ({ph})
                   OR UPPER(COALESCE(i.isin, '')) IN ({ph})
                   OR UPPER(COALESCE(i.ticker, '')) IN ({ph})
                GROUP BY rr.fund_code, rr.rn, rr.report_date
                ORDER BY rr.fund_code, rr.rn ASC
                """,
                [*ak_list, *ak_list, *ak_list],
            ).fetchall()

            if not master and not h_rows:
                return None

            if not master and h_rows:
                first = h_rows[0]
                canonical_key = q_up
                master = {
                    "canonical_key": q_up,
                    "isin": first[5],
                    "yahoo_symbol": None,
                    "display_ticker": first[6] or first[5] or q_up,
                    "name": first[4] or first[6] or q_up,
                    "asset_class": first[7] or "other",
                    "security_type": None,
                    "sector": None,
                    "sector_tr": None,
                    "industry": None,
                    "exchange": None,
                    "country": str(first[5])[:2] if first[5] else None,
                    "currency": None,
                    "issuer": None,
                    "coupon_pct": None,
                    "maturity_date": _parse_maturity_from_text(first[4]),
                    "linked_fund_code": None,
                    "resolved_source": "raw",
                }

            # Load fund titles & sizes for holder funds
            holder_codes = sorted({str(r[0]).upper() for r in h_rows})
            fund_info: dict[str, dict[str, Any]] = {}
            if holder_codes:
                fph = ",".join("?" for _ in holder_codes)
                for fc, title, aum in con.execute(
                    f"""
                    SELECT c.fund_code, COALESCE(m.title, c.title), c.portfolio_size
                    FROM fund_catalog c
                    LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code
                    WHERE UPPER(c.fund_code) IN ({fph})
                    """,
                    holder_codes,
                ).fetchall():
                    fund_info[str(fc).upper()] = {
                        "title": str(title or fc),
                        "portfolio_size": float(aum) if aum is not None else None,
                    }
    except Exception as exc:
        logger.debug("get_instrument_detail failed for %s: %s", raw_q, exc)
        return None

    # Build current holders (rn=1) with MoM delta from rn=2 + monthly ownership trend
    by_fund_rn: dict[str, dict[int, tuple[str, float]]] = {}
    monthly_agg: dict[str, list[float]] = {}
    for fc, rn, rdt, w_pct, *_rest in h_rows:
        fcu = str(fc).upper()
        rdt_s = str(rdt or "")[:10]
        w_f = round(float(w_pct or 0.0), 2)
        by_fund_rn.setdefault(fcu, {})[int(rn)] = (rdt_s, w_f)
        if rdt_s and len(rdt_s) >= 7:
            monthly_agg.setdefault(rdt_s[:7], []).append(w_f)

    pf_set = portfolio_funds or set()
    held_by_funds: list[dict[str, Any]] = []
    for fcu, rn_map in by_fund_rn.items():
        if 1 not in rn_map:
            continue
        cur_dt, cur_w = rn_map[1]
        prev_pair = rn_map.get(2)
        prev_w = prev_pair[1] if prev_pair else None
        delta = round(cur_w - prev_w, 2) if prev_w is not None else None
        info = fund_info.get(fcu, {})
        held_by_funds.append(
            {
                "fund_code": fcu,
                "title": info.get("title") or fcu,
                "portfolio_size": info.get("portfolio_size"),
                "in_portfolio": fcu in pf_set,
                "report_date": cur_dt,
                "weight_pct": cur_w,
                "prev_weight_pct": prev_w,
                "delta_pct": delta,
                "is_new": prev_w is None and len(rn_map) == 1,
            }
        )
    held_by_funds.sort(key=lambda x: (x["weight_pct"], x["in_portfolio"]), reverse=True)

    ownership_trend = [
        {
            "month": ym,
            "fund_count": len(ws),
            "avg_weight_pct": round(sum(ws) / len(ws), 2),
            "max_weight_pct": round(max(ws), 2),
        }
        for ym, ws in sorted(monthly_agg.items())[-12:]
    ]

    # Compute days to maturity for fixed income
    days_to_maturity: int | None = None
    if master and master.get("maturity_date"):
        try:
            days_to_maturity = (date.fromisoformat(master["maturity_date"]) - date.today()).days
        except ValueError:
            days_to_maturity = None

    chart = None
    if include_chart and master and master.get("yahoo_symbol"):
        chart = fetch_yahoo_instrument_chart(str(master["yahoo_symbol"]))

    return {
        **(master or {}),
        "days_to_maturity": days_to_maturity,
        "fund_count": len(held_by_funds),
        "held_by_funds": held_by_funds,
        "ownership_trend": ownership_trend,
        "chart": chart,
    }
