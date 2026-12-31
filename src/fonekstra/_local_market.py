"""fon-mcp araçlarının yalnızca yerel DuckDB'den yanıt veren fonekstra sürümleri."""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta
from typing import Any

from fon_mcp import _db as market_db
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from fonekstra import _splits
from fonekstra._history_edge import EDGE_SPAN, is_repaired
from fonekstra._tefas_window import window_start

logger = logging.getLogger(__name__)

DEFAULT_MAX_POINTS = 120
MAX_POINTS_CAP = 500
_MAX_BACKFILL_DAYS = 1830  # TEFAS yaklaşık 5 yıllık geçmiş sunar
_EDGE_TOLERANCE = timedelta(days=10)
_GAP_TOLERANCE_DAYS = 20
_WATCH_NOTE = "fonekstra mcp"

_READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)
_QUEUE = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
)


def _rows(sql: str, params: list[Any]) -> list[tuple]:
    with market_db.cursor() as con:
        return con.execute(sql, params).fetchall()


def queue_fund(service: Any, fund_code: str) -> bool:
    """Bilinen bir fonu arka plan izleme listesine ekle ve senkronu uyandır."""
    code = fund_code.strip().upper()
    if not _rows("SELECT 1 FROM fund_catalog WHERE fund_code = ? LIMIT 1", [code]):
        return False
    if code not in {str(w["fund_code"]).upper() for w in market_db.watchlist_list()}:
        market_db.watchlist_add(code, priority=1, notes=_WATCH_NOTE)
    service.market_engine.sync.wake()
    return True


def data_status(service: Any, fund_code: str, start: date, end: date) -> dict[str, Any]:
    """İstenen aralığın yerel veride ne kadar karşılandığını açıkla."""
    code = fund_code.strip().upper()
    end = min(end, date.today())
    dates = [
        date.fromisoformat(r[0])
        for r in _rows(
            "SELECT date::VARCHAR FROM price_cache WHERE fund_code = ? AND price > 0 "
            "AND date BETWEEN ? AND ? ORDER BY date",
            [code, start.isoformat(), end.isoformat()],
        )
    ]
    fund_type = market_db.lookup_tefas_fund_type(code) or "YAT"
    state = market_db.sync_state_get("prices", fund_type) or {}
    frontier = date.fromisoformat(state["earliest_date"]) if state.get("earliest_date") else None
    newest = date.fromisoformat(state["latest_date"]) if state.get("latest_date") else None

    # TEFAS'tan alınabilecek en eski gün, istenen başlangıç ile 5 yıl sınırının yenisidir.
    window = window_start()
    reachable = max(start, window)
    starts_late = not dates or dates[0] > reachable + _EDGE_TOLERANCE
    history_missing = starts_late and (
        frontier is None or frontier > reachable + _EDGE_TOLERANCE
    )
    # TEKNİK BORÇ (TECH_DEBT.md): onarımla birlikte kaldırılacak.
    # Sınır günleri henüz tamamlanmadıysa backfill imleci tek başına yeterli kanıt değil.
    edge_pending = (
        starts_late
        and not is_repaired(fund_type)
        and start < window + EDGE_SPAN
        and (not dates or dates[0] <= window + EDGE_SPAN)
    )
    history_missing = history_missing or edge_pending
    # İstek, kaynağın sunduğundan daha eskiye uzanıyor.
    beyond_limit = bool(
        dates
        and dates[0] <= window + _EDGE_TOLERANCE
        and dates[0] > start + _EDGE_TOLERANCE
    )
    expected_last = min(end, newest) if newest else end
    tail_missing = bool(dates) and dates[-1] < expected_last - _EDGE_TOLERANCE
    gaps = any((b - a).days > _GAP_TOLERANCE_DAYS for a, b in zip(dates, dates[1:]))
    complete = bool(dates) and not (history_missing or tail_missing or gaps or beyond_limit)

    out: dict[str, Any] = {
        "complete": complete,
        "requested": f"{start.isoformat()}..{end.isoformat()}",
        "available": f"{dates[0].isoformat()}..{dates[-1].isoformat()}" if dates else None,
    }
    if complete:
        if dates[0] > start + _EDGE_TOLERANCE:
            out["note"] = (
                f"{code} verisi {dates[0].isoformat()} tarihinde başlıyor "
                "(fon bu tarihte kurulmuş olabilir)."
            )
        return out

    # Eksik geçmiş istendiyse arka plan backfill hedefini o tarihe kadar uzat.
    sync = service.market_engine.sync
    cfg = service.market_engine.cfg
    if history_missing:
        needed = min(_MAX_BACKFILL_DAYS, (date.today() - start).days + 15)
        cfg.sync_backfill_days = max(int(cfg.sync_backfill_days), needed)
    running = sync.is_running()
    fetchable = history_missing or tail_missing
    if running and fetchable:
        sync.wake()
    out["still_fetching"] = running and fetchable
    if not fetchable and beyond_limit and not gaps:
        out["warning"] = (
            f"İstenen aralığın tamamı yok: TEFAS yaklaşık 5 yıllık geçmiş sunuyor, "
            f"{dates[0].isoformat()} öncesi alınamıyor. Eldeki tüm veri kullanıldı."
        )
        return out
    if not fetchable:
        reason = "Yerel kayıtlarda boşluk var."
    elif running:
        reason = "Arka planda çekilmeye devam ediyor; daha sonra tekrar sorun."
    else:
        reason = "Arka plan senkronu çalışmıyor; fonekstra daemon'ını başlatın."
    out["warning"] = f"Veri eksik: yalnızca yereldeki kısım kullanıldı. {reason}"
    return out


def _period(day: str, resolution: str) -> tuple[int, int]:
    d = date.fromisoformat(day)
    return tuple(d.isocalendar()[:2]) if resolution == "weekly" else (d.year, d.month)


def _resample(
    entries: list[dict[str, Any]], resolution: str, max_points: int
) -> tuple[list[dict[str, Any]], str]:
    limit = max(2, min(int(max_points), MAX_POINTS_CAP))

    def _period_end(res: str) -> list[dict[str, Any]]:
        if res == "daily":
            return entries
        last = {_period(e["date"], res): e for e in entries}
        return list(last.values())

    if resolution in ("daily", "weekly", "monthly"):
        used, out = resolution, _period_end(resolution)
    else:
        for used in ("daily", "weekly", "monthly"):
            out = _period_end(used)
            if len(out) <= limit:
                break
    if len(out) > limit:
        step = (len(out) - 1) / (limit - 1)
        out = [out[i] for i in sorted({round(i * step) for i in range(limit)})]
    return out, used


def _summary(entries: list[dict[str, Any]]) -> dict[str, Any]:
    first, last = entries[0], entries[-1]
    peak, drawdown = first["price"], 0.0
    for e in entries:
        peak = max(peak, e["price"])
        drawdown = min(drawdown, e["price"] / peak - 1.0)
    low = min(entries, key=lambda e: e["price"])
    high = max(entries, key=lambda e: e["price"])
    return {
        "first_date": first["date"],
        "first_price": first["price"],
        "last_date": last["date"],
        "last_price": last["price"],
        "total_return_pct": round((last["price"] / first["price"] - 1.0) * 100, 2),
        "min_price": low["price"],
        "min_date": low["date"],
        "max_price": high["price"],
        "max_date": high["date"],
        "max_drawdown_pct": round(drawdown * 100, 2),
        "trading_days": len(entries),
    }


def price_history(
    service: Any,
    fund_code: str,
    start_date: str,
    end_date: str | None = None,
    include_allocation: bool = False,
    resolution: str = "auto",
    max_points: int = DEFAULT_MAX_POINTS,
) -> dict[str, Any]:
    code = fund_code.strip().upper()
    start = date.fromisoformat(start_date[:10])
    end = date.fromisoformat(end_date[:10]) if end_date else date.today()
    entries = [
        {
            "date": r[0],
            "price": r[1],
            "portfolio_size": r[2],
            "share_count": r[3],
            "person_count": r[4],
        }
        for r in _rows(
            "SELECT date::VARCHAR, price, portfolio_size, share_count, person_count "
            "FROM price_adj WHERE fund_code = ? AND price > 0 AND date BETWEEN ? AND ? "
            "ORDER BY date",
            [code, start.isoformat(), end.isoformat()],
        )
    ]
    known = queue_fund(service, code) if not entries else True
    if not entries and not known:
        return {
            "fund_code": code,
            "entries": [],
            "error": "fund_not_found",
            "message": f"'{code}' yerel fon kataloğunda yok. search_funds ile kodu doğrulayın.",
        }

    status = data_status(service, code, start, end)
    shaped, used = _resample(entries, resolution, max_points)
    out: dict[str, Any] = {
        "fund_code": code,
        "source": "local",
        "data_status": status,
        "resolution": used,
        "total_available_points": len(entries),
    }
    if entries:
        out["summary"] = _summary(entries)
    splits = _splits.events(code, start.isoformat(), verified=True)
    if splits:
        out["unit_splits"] = splits
        out["unit_splits_note"] = (
            "Fon birim payını bölmüş/birleştirmiş; bu tarihlerden önceki fiyat ve pay adetleri "
            "güncel pay birimine çevrildi."
        )
    breaks = _splits.events(code, start.isoformat(), verified=False)
    if breaks:
        out["unverified_price_breaks"] = breaks
        out["unverified_price_breaks_note"] = (
            "Bu tarihlerde fiyat sıçramış, pay adedi ters yönde değişmiş ama KAP duyurusuyla "
            "doğrulanamadı; düzeltilmedi. Bu tarihleri kapsayan getiri/risk sonuçlarını KAP'tan doğrulayın."
        )
    if len(shaped) < len(entries):
        out["resampled_note"] = (
            f"{len(entries)} günlük kayıt {len(shaped)} noktaya indirildi ({used}). "
            "summary tüm günlük veriden hesaplandı. Ayrıntı için aralığı daraltın."
        )
    if include_allocation and shaped:
        allocations = {
            r[0]: json.loads(r[1])
            for r in _rows(
                "SELECT date::VARCHAR, asset_json FROM allocation_cache "
                "WHERE fund_code = ? AND date BETWEEN ? AND ?",
                [code, start.isoformat(), end.isoformat()],
            )
        }
        names: dict[str, str] = {}
        with_alloc = []
        for e in shaped:
            data = allocations.get(e["date"])
            names.update((data or {}).get("asset_names") or {})
            with_alloc.append({**e, "allocation": data.get("assets") if data else None})
        shaped = with_alloc
        out["asset_names"] = names
    out["entries"] = shaped
    return out


def snapshot(service: Any, fund_code: str) -> dict[str, Any]:
    code = fund_code.strip().upper()
    prices = _rows(
        "SELECT date::VARCHAR, price, portfolio_size, share_count, person_count "
        "FROM price_adj WHERE fund_code = ? AND price > 0 ORDER BY date DESC LIMIT 2",
        [code],
    )
    if not prices:
        queued = queue_fund(service, code)
        return {
            "fund_code": code,
            "error": "no_local_data" if queued else "fund_not_found",
            "message": "Yerel veritabanında bu fon için fiyat yok.",
        }
    info = _rows(
        "SELECT COALESCE(m.title, c.title), m.category, m.founder, m.risk_value "
        "FROM fund_catalog c LEFT JOIN fund_metadata m ON m.fund_code = c.fund_code "
        "WHERE c.fund_code = ?",
        [code],
    )
    title, category, founder, risk = info[0] if info else (None, None, None, None)
    day, price, size, shares, persons = prices[0]
    out: dict[str, Any] = {
        "fund_code": code,
        "title": title,
        "category": category,
        "founder": founder,
        "risk_value": risk,
        "price": price,
        "price_date": day,
        "daily_return_pct": round((price / prices[1][1] - 1) * 100, 4) if len(prices) > 1 else None,
        "portfolio_size": size,
        "share_count": shares,
        "person_count": persons,
        "source": "local",
    }
    if day < date.today().isoformat():
        out["stale_data"] = True
        out["note"] = f"Yereldeki en güncel fiyat {day} tarihlidir."
    return out


def allocation(service: Any, fund_code: str, target_date: str | None = None) -> dict[str, Any]:
    code = fund_code.strip().upper()
    wanted = target_date or date.today().isoformat()
    rows = _rows(
        "SELECT date::VARCHAR, asset_json FROM allocation_cache "
        "WHERE fund_code = ? AND date <= ? ORDER BY date DESC LIMIT 1",
        [code, wanted],
    )
    if not rows:
        queue_fund(service, code)
        return {
            "fund_code": code,
            "date": wanted,
            "assets": {},
            "asset_names": {},
            "note": "Bu tarih için yerelde portföy dağılımı yok.",
            "source": "local",
        }
    day, payload = rows[0]
    out = {"fund_code": code, "date": day, **json.loads(payload), "source": "local"}
    if day < wanted:
        out["note"] = f"Yereldeki en yakın dağılım {day} tarihlidir."
    return out


def disclosures(
    service: Any,
    fund_code: str,
    start_date: str,
    end_date: str,
    subject: str | None = None,
    important_only: bool = False,
) -> dict[str, Any]:
    from fon_mcp.tools.kap import _is_noise_disclosure

    code = fund_code.strip().upper()
    items = [
        {
            "index": r[0],
            "publish_datetime": r[1],
            "company_name": r[2],
            "fund_code": code,
            "subject": r[3],
            "summary": r[4],
            "url": r[5],
        }
        for r in _rows(
            "SELECT disclosure_index, publish_date::VARCHAR, company_name, subject, summary, url "
            "FROM disclosure_fts WHERE fund_code = ? AND publish_date BETWEEN ? AND ? "
            "ORDER BY publish_date DESC, disclosure_index DESC",
            [code, start_date, end_date],
        )
    ]
    if subject:
        needle = subject.replace("_", " ").casefold()
        items = [d for d in items if needle in str(d["subject"]).casefold()]
    if important_only:
        items = [d for d in items if not _is_noise_disclosure(d["subject"])]

    queue_fund(service, code)
    state = market_db.sync_state_get("watchlist_kap", code)
    covered = bool(state and state.get("earliest_date") and state["earliest_date"] <= start_date)
    out: dict[str, Any] = {"disclosures": items, "count": len(items), "source": "local"}
    if not covered:
        running = service.market_engine.sync.is_running()
        out["warning"] = (
            "Bu aralığın KAP bildirimleri yerelde tam olmayabilir"
            + (
                f" (arka plan senkronu {state['earliest_date']} sonrasını kapsıyor)."
                if state and state.get("earliest_date")
                else "; fon izleme listesine eklendi, arka planda çekilecek."
                if running
                else "; arka plan senkronu çalışmıyor."
            )
        )
    return out


def register_local_market_tools(mcp: FastMCP, service: Any) -> None:
    """Canlı çağrı yapan fon-mcp araçlarını yerel sürümleriyle değiştir."""
    for name in (
        "get_fund_price_history",
        "get_fund_snapshot",
        "get_fund_allocation",
        "get_fund_disclosures",
        "refresh_fund",
        "trigger_sync",
    ):
        mcp._tool_manager._tools.pop(name, None)

    @mcp.tool(annotations=_READ_ONLY)
    def get_fund_price_history(
        fund_code: str,
        start_date: str,
        end_date: str | None = None,
        include_allocation: bool = False,
        resolution: str = "auto",
        max_points: int = DEFAULT_MAX_POINTS,
    ) -> dict[str, Any]:
        """Fonun NAV geçmişini YALNIZCA yerel veritabanından döndürür (canlı TEFAS çağrısı yok).

        Uzun aralıklar otomatik seyreltilir (günlük → haftalık → aylık, dönem sonu fiyatı);
        summary tüm günlük veriden hesaplanır. data_status.complete=false ise veri eksiktir:
        data_status.warning mesajını kullanıcıya iletin.

        Args:
            fund_code: TEFAS fon kodu.
            start_date: YYYY-MM-DD.
            end_date: YYYY-MM-DD; boşsa bugün.
            include_allocation: Dönen noktalara portföy dağılımı ekler.
            resolution: "auto", "daily", "weekly" veya "monthly".
            max_points: En fazla nokta (varsayılan 120, üst sınır 500).
        """
        return price_history(
            service, fund_code, start_date, end_date, include_allocation, resolution, max_points
        )

    @mcp.tool(annotations=_READ_ONLY)
    def get_fund_snapshot(fund_code: str) -> dict[str, Any]:
        """Fonun yereldeki en güncel fiyatı, günlük getirisi, büyüklüğü ve temel bilgileri."""
        return snapshot(service, fund_code)

    @mcp.tool(annotations=_READ_ONLY)
    def get_fund_allocation(fund_code: str, target_date: str | None = None) -> dict[str, Any]:
        """Fonun yerelde kayıtlı portföy dağılımı (istenen tarih veya öncesindeki en yakın gün)."""
        return allocation(service, fund_code, target_date)

    @mcp.tool(annotations=_READ_ONLY)
    def get_fund_disclosures(
        fund_code: str,
        start_date: str,
        end_date: str,
        subject: str | None = None,
        important_only: bool = False,
    ) -> dict[str, Any]:
        """Fonun yerelde arşivlenmiş KAP bildirimleri (canlı KAP çağrısı yok)."""
        return disclosures(service, fund_code, start_date, end_date, subject, important_only)

    @mcp.tool(annotations=_QUEUE)
    def refresh_fund(fund_code: str) -> dict[str, Any]:
        """Fonu arka plan güncelleme kuyruğuna ekler ve hemen döner (mevcut veri silinmez)."""
        queued = queue_fund(service, fund_code)
        return {
            "fund_code": fund_code.strip().upper(),
            "queued": queued,
            "sync_running": service.market_engine.sync.is_running(),
        }

    @mcp.tool(annotations=_QUEUE)
    def trigger_sync(fund_code: str | None = None) -> dict[str, Any]:
        """Arka plan senkronunu uyandırır ve hemen döner."""
        sync = service.market_engine.sync
        if fund_code:
            queue_fund(service, fund_code)
        elif not sync.start():
            sync.wake()
        return {"triggered": True, "running": sync.is_running()}
