"""Fon birim pay bölünmelerini (ve birleştirmelerini) bulur, hesapları buna göre düzeltir.

Resmi dayanak: SPK Yatırım Fonlarına İlişkin Rehber 6.3. Pay adedi belirli bir oranla
artırılır, birim pay değeri aynı oranda düşürülür; en az 10 iş günü önce KAP'ta duyurulur.
Katsayı bu yüzden o günkü fiyat oranı değil, resmi orandır: fiyat oranı o günün gerçek
getirisini de içerir.

Aday: fiyat sıçramış, tedavüldeki pay adedi ters yönde değişmiş. Sırayla:
1. KAP duyurusunda fiyat verisiyle uyuşan oran bulunduysa o uygulanır (``_split_verify``).
2. Yoksa yalnızca şüpheye yer bırakmayan kalıp uygulanır: fiyat ve pay adedi 10'un aynı
   kuvveti kadar değişmiş ve kalan günlük fark %5'in altında.
3. Diğerleri düzeltilmez, ``verified = FALSE`` kalır ve uyarı olarak gösterilir.

Ham ``price_cache`` ve kullanıcının işlem kayıtları değişmez. Getiri/risk hesapları
``price_adj`` görünümünü, portföy hesapları ``to_current_units`` çıktısını kullanır.
"""

from __future__ import annotations

import logging
import math
from datetime import datetime, timedelta
from typing import Any

from fon_mcp import _db as market_db

logger = logging.getLogger(__name__)

# Pay adedi kalmamış (fon boşalmış) günlerdeki fiyat yer tutucudur (1,0 / 0,01 gibi).
_REAL_ROW = (
    "price > 0 AND NOT (coalesce(portfolio_size, 2) <= 1 AND coalesce(share_count, 2) <= 1)"
)

_DETECT = """
WITH steps AS (
    SELECT fund_code, date, price, portfolio_size AS z, share_count AS s,
           lag(price) OVER w AS p0, lag(portfolio_size) OVER w AS z0,
           lag(share_count) OVER w AS s0
    FROM price_cache
    WHERE {real} {codes}
    WINDOW w AS (PARTITION BY fund_code ORDER BY date)
), jumps AS (
    SELECT fund_code, date, price / p0 AS r, s / s0 AS u, z0,
           round(log10(p0 / price)) AS k
    FROM steps
    WHERE p0 > 0 AND s0 > 0 AND s > 0 AND z0 > 1 AND z > 1
      AND (price / p0 > 1.4 OR price / p0 < 0.7)
      AND abs(ln(nullif(price / p0, 0) * nullif(s / s0, 0))) < 0.35
), classified AS (
    SELECT *, k <> 0
              AND abs(ln(r * pow(10, k))) < 0.05
              AND abs(ln(u / pow(10, k))) < 0.25 AS obvious
    FROM jumps
)
SELECT c.fund_code, c.date,
       coalesce(n.factor, CASE WHEN c.obvious THEN pow(10, -c.k) ELSE c.r END) AS factor,
       n.factor IS NOT NULL OR c.obvious AS verified,
       c.r AS observed,
       n.disclosure_index
FROM classified c
LEFT JOIN split_notices n ON n.fund_code = c.fund_code AND n.date = c.date
WHERE n.factor IS NOT NULL OR c.obvious OR c.z0 > 10000
"""

_VIEW = f"""
CREATE OR REPLACE VIEW price_adj AS
SELECT fund_code, date, price, portfolio_size, share_count, person_count, fund_type, cached_at
FROM price_cache
WHERE {_REAL_ROW}
  AND fund_code NOT IN (SELECT fund_code FROM price_splits WHERE verified)
UNION ALL
SELECT p.fund_code, p.date,
       p.price * coalesce((SELECT product(s.factor) FROM price_splits s
                           WHERE s.verified AND s.fund_code = p.fund_code AND s.date > p.date), 1)
           AS price,
       p.portfolio_size,
       p.share_count / coalesce((SELECT product(s.factor) FROM price_splits s
                                 WHERE s.verified AND s.fund_code = p.fund_code AND s.date > p.date), 1)
           AS share_count,
       p.person_count, p.fund_type, p.cached_at
FROM (SELECT * FROM price_cache WHERE {_REAL_ROW}) p
WHERE p.fund_code IN (SELECT fund_code FROM price_splits WHERE verified)
"""


def _build(con: Any, codes: list[str] | None = None) -> int:
    """``codes`` verilirse yalnızca o fonlar yeniden taranır."""
    if not codes:
        con.execute("DROP VIEW IF EXISTS price_adj")
        con.execute("DROP TABLE IF EXISTS price_splits")
    con.execute(
        "CREATE TABLE IF NOT EXISTS price_splits (fund_code VARCHAR, date DATE, "
        "factor DOUBLE, verified BOOLEAN, observed DOUBLE, disclosure_index BIGINT)"
    )
    # KAP sonuçları kalıcıdır; tablo yeniden kurulurken silinmez.
    con.execute(
        "CREATE TABLE IF NOT EXISTS split_notices (fund_code VARCHAR, date DATE, "
        "factor DOUBLE, disclosure_index BIGINT, checked_at TIMESTAMP, "
        "PRIMARY KEY (fund_code, date))"
    )
    only = f"AND fund_code IN ({','.join('?' * len(codes))})" if codes else ""
    params = list(codes or [])
    con.execute("BEGIN")
    try:
        con.execute(f"DELETE FROM price_splits WHERE true {only}", params)
        con.execute(
            f"INSERT INTO price_splits {_DETECT.format(real=_REAL_ROW, codes=only)}", params
        )
        con.execute("COMMIT")
    except Exception:
        con.execute("ROLLBACK")
        raise
    con.execute(_VIEW)
    row = con.execute("SELECT count(*) FROM price_splits WHERE verified").fetchone()
    return int(row[0]) if row else 0


def refresh(codes: list[str] | None = None) -> int:
    """Bölünme tablosunu yeniler; doğrulanmış olay sayısını döndürür."""
    with market_db.cursor() as con:
        return _build(con, codes)


def _refresh_quietly(codes: list[str]) -> None:
    try:
        refresh(codes)
    except Exception as exc:
        logger.warning("Bölünme tablosu yenilenemedi: %s", exc)


def events(code: str, after: str, *, verified: bool) -> list[dict[str, Any]]:
    """``after`` tarihinden sonraki bölünmeler (veya doğrulanamayan kırılmalar)."""
    with market_db.cursor() as con:
        rows = con.execute(
            "SELECT date::VARCHAR, factor, disclosure_index FROM price_splits "
            "WHERE fund_code = ? AND date > CAST(? AS DATE) AND verified = ? ORDER BY date",
            [code.strip().upper(), after[:10], verified],
        ).fetchall()
    out = []
    for day, factor, disclosure in rows:
        item: dict[str, Any] = {"date": day, "price_factor": round(factor, 8)}
        if disclosure:
            item["kap_url"] = f"https://www.kap.org.tr/tr/Bildirim/{disclosure}"
        out.append(item)
    return out


def pending_checks(limit: int) -> list[tuple[str, str, float]]:
    """KAP'a henüz sorulmamış (veya bulunamayıp bir haftası dolmuş) adaylar."""
    with market_db.cursor() as con:
        rows = con.execute(
            "SELECT p.fund_code, p.date::VARCHAR, p.observed FROM price_splits p "
            "LEFT JOIN split_notices n ON n.fund_code = p.fund_code AND n.date = p.date "
            "WHERE n.fund_code IS NULL "
            "   OR (n.factor IS NULL AND n.checked_at < ?) "
            "ORDER BY p.date DESC LIMIT ?",
            [datetime.now() - timedelta(days=7), limit],
        ).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def record_check(code: str, day: str, factor: float | None, disclosure: int | None) -> None:
    with market_db.cursor() as con:
        con.execute(
            "INSERT OR REPLACE INTO split_notices VALUES (?, CAST(? AS DATE), ?, ?, ?)",
            [code, day, factor, disclosure, datetime.now()],
        )
    _refresh_quietly([code])


def _verified_splits(codes: set[str]) -> dict[str, list[tuple[str, float]]]:
    if not codes:
        return {}
    with market_db.cursor() as con:
        rows = con.execute(
            "SELECT fund_code, date::VARCHAR, factor FROM price_splits "
            f"WHERE verified AND fund_code IN ({','.join('?' * len(codes))})",
            sorted(codes),
        ).fetchall()
    out: dict[str, list[tuple[str, float]]] = {}
    for code, day, factor in rows:
        out.setdefault(code, []).append((day, factor))
    return out


def _factor_after(splits: list[tuple[str, float]], day: str) -> float:
    return math.prod(f for d, f in splits if d > day[:10])


def _entered_in_new_units(code: str, day: str, unit_price: float, factor: float) -> bool:
    """Eski tarihli işlem sonradan yeni pay birimiyle girilmişse tekrar çevrilmez."""
    with market_db.cursor() as con:
        row = con.execute(
            f"SELECT price FROM price_cache WHERE fund_code = ? AND date <= CAST(? AS DATE) "
            f"AND {_REAL_ROW} ORDER BY date DESC LIMIT 1",
            [code, day],
        ).fetchone()
    if not row or unit_price <= 0:
        return False
    raw = float(row[0])
    return abs(math.log(unit_price / (raw * factor))) < abs(math.log(unit_price / raw))


def to_current_units(transactions: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """İşlemleri güncel pay birimine çevirir; tutar değişmez, kayıtlar değişmez."""
    splits = _verified_splits({str(t["fund_code"]).strip().upper() for t in transactions})
    if not splits:
        return transactions
    out = []
    for tx in transactions:
        code = str(tx["fund_code"]).strip().upper()
        day = str(tx["tx_date"])[:10]
        factor = _factor_after(splits.get(code, []), day)
        price = float(tx.get("unit_price") or 0.0)
        if factor != 1 and not _entered_in_new_units(code, day, price, factor):
            tx = {**tx, "units": float(tx["units"]) / factor, "unit_price": price * factor}
        out.append(tx)
    return out


def units_on(code: str, current_units: float, day: str) -> float:
    """Güncel birimdeki pay adedini ``day`` tarihindeki birime çevirir."""
    code = code.strip().upper()
    return current_units * _factor_after(_verified_splits({code}).get(code, []), day)


def _hook_schema() -> None:
    """Veritabanı her açıldığında tablo ve görünüm hazır olsun."""
    create_schema = market_db._create_schema
    if getattr(create_schema, "_with_splits", False):
        return

    def _create_schema(con: Any) -> None:
        create_schema(con)
        _build(con)

    _create_schema._with_splits = True  # type: ignore[attr-defined]
    market_db._create_schema = _create_schema


def _hook_writes() -> None:
    """Fiyat hangi yoldan yazılırsa yazılsın, o fonlar yeniden taranır."""
    if getattr(market_db.price_cache_set, "_with_splits", False):
        return
    set_one = market_db.price_cache_set
    set_bulk = market_db.price_cache_set_bulk

    def price_cache_set(fund_code: str, rows: list[dict], *args: Any, **kwargs: Any) -> None:
        set_one(fund_code, rows, *args, **kwargs)
        if rows:
            _refresh_quietly([fund_code.strip().upper()])

    def price_cache_set_bulk(all_rows: list[tuple], *args: Any, **kwargs: Any) -> None:
        set_bulk(all_rows, *args, **kwargs)
        if all_rows:
            _refresh_quietly(sorted({str(r[0]).strip().upper() for r in all_rows}))

    price_cache_set._with_splits = True  # type: ignore[attr-defined]
    market_db.price_cache_set = price_cache_set
    market_db.price_cache_set_bulk = price_cache_set_bulk


class _AdjustedCursor:
    """``fon-mcp`` analiz sorgularının fiyatı ``price_adj``den okumasını sağlar."""

    def __init__(self, con: Any) -> None:
        self._con = con

    def execute(self, sql: str, *args: Any) -> Any:
        return self._con.execute(sql.replace("FROM price_cache", "FROM price_adj"), *args)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._con, name)


class _AdjustedDb:
    def __init__(self, db: Any) -> None:
        self._db = db

    def cursor(self) -> Any:
        from contextlib import contextmanager

        @contextmanager
        def _cm():
            with self._db.cursor() as con:
                yield _AdjustedCursor(con)

        return _cm()

    def __getattr__(self, name: str) -> Any:
        return getattr(self._db, name)


def install() -> None:
    """Tespiti veritabanı açılışına ve fiyat yazımlarına, ``fon-mcp`` analizlerini görünüme bağlar."""
    from fon_mcp.tools import analytics

    _hook_schema()
    _hook_writes()
    if not isinstance(analytics.db, _AdjustedDb):
        analytics.db = _AdjustedDb(analytics.db)  # teknik borç: TECH_DEBT.md
