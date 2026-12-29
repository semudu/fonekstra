"""Canonical CSV import/export for portfolio transactions (TR & EN headers, Turkish decimals)."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

from fonekstra._db import PortfolioDB

CANONICAL_COLUMNS: tuple[str, ...] = (
    "portfolio",
    "date",
    "fund_code",
    "type",
    "units",
    "price",
    "fee_tl",
    "tax_rate_override",
    "notes",
    "external_ref",
)

_HEADER_ALIASES: dict[str, str] = {
    "portfolio": "portfolio",
    "portfoy": "portfolio",
    "portföy": "portfolio",
    "date": "date",
    "tarih": "date",
    "tx_date": "date",
    "fund_code": "fund_code",
    "fund": "fund_code",
    "fon": "fund_code",
    "fon_kodu": "fund_code",
    "kod": "fund_code",
    "type": "type",
    "tx_type": "type",
    "islem": "type",
    "işlem": "type",
    "tip": "type",
    "yon": "type",
    "yön": "type",
    "units": "units",
    "adet": "units",
    "pay": "units",
    "miktar": "units",
    "price": "price",
    "unit_price": "price",
    "fiyat": "price",
    "birim_fiyat": "price",
    "fee_tl": "fee_tl",
    "fee": "fee_tl",
    "komisyon": "fee_tl",
    "tax_rate_override": "tax_rate_override",
    "stopaj": "tax_rate_override",
    "vergi": "tax_rate_override",
    "notes": "notes",
    "not": "notes",
    "aciklama": "notes",
    "açıklama": "notes",
    "external_ref": "external_ref",
    "ref": "external_ref",
    "referans": "external_ref",
}


def _parse_number(raw: str) -> float:
    s = raw.strip().replace("%", "").strip()
    if not s:
        raise ValueError("empty number")
    if "." in s and "," in s:
        s = (
            s.replace(".", "").replace(",", ".")
            if s.rfind(",") > s.rfind(".")
            else s.replace(",", "")
        )
    elif "," in s:
        s = s.replace(",", ".")
    return float(s)


def _parse_date_iso(raw: str) -> str:
    s = raw.strip()
    for fmt in ("%Y-%m-%d", "%d.%m.%Y", "%d/%m/%Y", "%Y/%m/%d"):
        try:
            return datetime.strptime(s[:10], fmt).date().isoformat()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized date format: {raw!r}")


def _parse_tx_type(raw: str) -> str:
    s = raw.strip().upper().replace("İ", "I")
    if s in ("BUY", "AL", "ALIS", "ALIM", "B"):
        return "BUY"
    if s in ("SELL", "SAT", "SATIS", "SATIM", "S"):
        return "SELL"
    raise ValueError(f"Unrecognized transaction type: {raw!r}")


def _normalize_header(name: str) -> str:
    key = re.sub(r"\s+", "_", name.strip().lower().lstrip("\ufeff"))
    return _HEADER_ALIASES.get(key, key)


_HEADERLESS_5COL: tuple[str, ...] = (
    "date",
    "fund_code",
    "type",
    "units",
    "price",
    "fee_tl",
    "tax_rate_override",
    "notes",
    "external_ref",
)
_HEADERLESS_WITH_PF: tuple[str, ...] = ("portfolio", *_HEADERLESS_5COL)


def _is_date_value(raw: str) -> bool:
    try:
        _parse_date_iso(raw)
        return True
    except ValueError:
        return False


def _detect_headerless_columns(first_cells: list[str]) -> tuple[str, ...] | None:
    """Return canonical column names when row 1 looks like data rather than a header row."""
    normalized = {_normalize_header(c) for c in first_cells if c.strip()}
    required = {"date", "fund_code", "type", "units", "price"}
    if required.issubset(normalized):
        return None
    if len(first_cells) >= 5 and _is_date_value(first_cells[0]):
        return _HEADERLESS_5COL[: len(first_cells)]
    if len(first_cells) >= 6 and _is_date_value(first_cells[1]):
        return _HEADERLESS_WITH_PF[: len(first_cells)]
    return None


def import_transactions_csv(
    db: PortfolioDB,
    csv_text_or_path: str | Path,
    *,
    default_portfolio: str = "Ana Portföy",
    dry_run: bool = False,
    dedupe: bool = True,
) -> dict[str, Any]:
    """Import BUY/SELL transactions from CSV text or file path."""
    p = Path(str(csv_text_or_path))
    if len(str(csv_text_or_path)) < 260 and "\n" not in str(csv_text_or_path) and p.is_file():
        content = p.read_text(encoding="utf-8-sig")
    else:
        content = str(csv_text_or_path).lstrip("\ufeff")

    lines = [ln for ln in content.splitlines() if ln.strip()]
    if not lines:
        return {
            "imported": 0,
            "skipped_duplicates": 0,
            "errors": ["CSV içeriği boş."],
            "dry_run": dry_run,
            "preview": [],
        }

    delimiter = ";" if lines[0].count(";") > lines[0].count(",") else ","
    first_cells = next(csv.reader([lines[0]], delimiter=delimiter))
    headerless_cols = _detect_headerless_columns(first_cells)
    if headerless_cols is not None:
        reader = csv.DictReader(
            io.StringIO(content), fieldnames=list(headerless_cols), delimiter=delimiter
        )
        start_row = 1
    else:
        reader = csv.DictReader(io.StringIO(content), delimiter=delimiter)
        start_row = 2
    if not reader.fieldnames:
        return {
            "imported": 0,
            "skipped_duplicates": 0,
            "total_rows": 0,
            "errors": ["CSV başlık satırı eksik."],
            "dry_run": dry_run,
            "preview": [],
        }

    imported = 0
    skipped_dupes = 0
    errors: list[str] = []
    preview: list[dict[str, Any]] = []
    touched_funds: set[str] = set()
    seen_in_file: Counter[str] = Counter()

    for row_idx, raw_row in enumerate(reader, start=start_row):
        row = {_normalize_header(k): (v or "").strip() for k, v in raw_row.items() if k is not None}
        if not any(row.values()):
            continue
        try:
            portfolio_name = row.get("portfolio") or default_portfolio
            tx_date = _parse_date_iso(row["date"])
            fund_code = row["fund_code"].upper()
            if not fund_code:
                raise ValueError("fund_code is empty")
            tx_type = _parse_tx_type(row["type"])
            units = _parse_number(row["units"])
            price = _parse_number(row["price"])
            fee_tl = _parse_number(row["fee_tl"]) if row.get("fee_tl") else 0.0
            tax_ovr = (
                _parse_number(row["tax_rate_override"]) if row.get("tax_rate_override") else None
            )
            notes = row.get("notes", "")
            ext_ref = row.get("external_ref") or None
            if dedupe and not ext_ref:
                base_sig = f"{portfolio_name}|{tx_date}|{fund_code}|{tx_type}|{units:.6f}|{price:.6f}|{fee_tl:.2f}|{notes}"
                seen_in_file[base_sig] += 1
                sig = f"{base_sig}|#{seen_in_file[base_sig]}"
                ext_ref = "auto_" + hashlib.sha1(sig.encode("utf-8")).hexdigest()[:16]

            parsed_item = {
                "portfolio": portfolio_name,
                "date": tx_date,
                "fund_code": fund_code,
                "type": tx_type,
                "units": units,
                "price": price,
                "fee_tl": fee_tl,
                "tax_rate_override": tax_ovr,
                "notes": notes,
                "external_ref": ext_ref,
            }
            if len(preview) < 10:
                preview.append(parsed_item)

            if dry_run:
                existing_pf = db.get_portfolio(portfolio_name)
                if (
                    dedupe
                    and ext_ref
                    and existing_pf
                    and db.has_external_ref(int(existing_pf["id"]), ext_ref)
                ):
                    skipped_dupes += 1
                else:
                    imported += 1
                touched_funds.add(fund_code)
                continue

            pf = db.get_or_create_portfolio(portfolio_name)
            if dedupe and ext_ref and db.has_external_ref(int(pf["id"]), ext_ref):
                skipped_dupes += 1
                continue

            db.add_transaction(
                int(pf["id"]),
                fund_code,
                tx_type,
                tx_date,
                units,
                price,
                fee_tl=fee_tl,
                tax_rate_override=tax_ovr,
                notes=notes,
                external_ref=ext_ref,
            )
            imported += 1
            touched_funds.add(fund_code)
        except Exception as exc:
            errors.append(f"Satır {row_idx}: {exc}")

    return {
        "imported": imported,
        "skipped_duplicates": skipped_dupes,
        "total_rows": imported + skipped_dupes + len(errors),
        "errors": errors,
        "dry_run": dry_run,
        "funds": sorted(touched_funds),
        "preview": preview,
    }


def export_transactions_csv(
    db: PortfolioDB,
    *,
    portfolio_name: str | None = None,
    output_path: str | Path | None = None,
) -> str:
    """Export transactions as canonical CSV string (optionally writing UTF-8-SIG file)."""
    pid: int | None = None
    if portfolio_name:
        pf = db.get_portfolio(portfolio_name)
        if pf is None:
            raise ValueError(f"Portfolio not found: {portfolio_name}")
        pid = int(pf["id"])

    txs = db.list_transactions(portfolio_id=pid)
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=CANONICAL_COLUMNS, lineterminator="\n")
    writer.writeheader()
    for tx in txs:
        writer.writerow(
            {
                "portfolio": tx["portfolio_name"],
                "date": tx["tx_date"],
                "fund_code": tx["fund_code"],
                "type": tx["tx_type"],
                "units": tx["units"],
                "price": tx["unit_price"],
                "fee_tl": tx["fee_tl"],
                "tax_rate_override": ""
                if tx["tax_rate_override"] is None
                else tx["tax_rate_override"],
                "notes": tx["notes"],
                "external_ref": tx["external_ref"] or "",
            }
        )
    text = buf.getvalue()
    if output_path is not None:
        out = Path(output_path).expanduser().resolve()
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8-sig")
    return text
