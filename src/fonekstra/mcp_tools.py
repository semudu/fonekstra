"""Unified FastMCP server exposing all 34 fon-mcp market tools + 16 fonekstra portfolio tools."""

from __future__ import annotations

from typing import Any

from fon_mcp import create_mcp_server
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from fonekstra._service import FonekstraService

_READ_ONLY = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=False)
_READ_WORLD = ToolAnnotations(readOnlyHint=True, idempotentHint=True, openWorldHint=True)
_WRITE_LOCAL = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False
)
_WRITE_IDEMPOTENT = ToolAnnotations(
    readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False
)


def register_portfolio_tools(mcp: FastMCP, service: FonekstraService) -> None:
    """Register all 16 personal portfolio, FIFO tax, benchmark, X-Ray, IPS & journal tools."""

    @mcp.tool(annotations=_READ_ONLY)
    def list_portfolios(include_archived: bool = False) -> dict[str, Any]:
        """Kayıtlı kişisel portföyleri listeler."""
        items = service.list_portfolios(include_archived=include_archived)
        return {"portfolios": items, "count": len(items)}

    @mcp.tool(annotations=_WRITE_LOCAL)
    def create_portfolio(name: str, currency: str = "TRY", description: str = "") -> dict[str, Any]:
        """Yeni bir kişisel fon portföyü oluşturur."""
        return service.create_portfolio(name, currency=currency, description=description)

    @mcp.tool(annotations=_WRITE_LOCAL)
    def record_transaction(
        portfolio: str,
        fund_code: str,
        tx_type: str,
        tx_date: str,
        units: float,
        unit_price: float,
        fee_tl: float = 0.0,
        tax_rate_override: float | None = None,
        notes: str = "",
        external_ref: str | None = None,
    ) -> dict[str, Any]:
        """Bir fon alım (BUY) veya satım (SELL) işlemi kaydeder ve fonu watchlist'e ekler."""
        return service.record_transaction(
            portfolio,
            fund_code,
            tx_type,
            tx_date,
            units,
            unit_price,
            fee_tl=fee_tl,
            tax_rate_override=tax_rate_override,
            notes=notes,
            external_ref=external_ref,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def list_transactions(
        portfolio: str | None = None,
        fund_code: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
    ) -> dict[str, Any]:
        """Portföy alım/satım işlemlerini listeler."""
        txs = service.list_transactions(
            portfolio=portfolio,
            fund_code=fund_code,
            start_date=start_date,
            end_date=end_date,
        )
        return {"transactions": txs, "count": len(txs)}

    @mcp.tool(annotations=_WRITE_LOCAL)
    def delete_transaction(tx_id: int) -> dict[str, Any]:
        """ID ile bir işlemi siler."""
        return service.delete_transaction(tx_id)

    @mcp.tool(annotations=_READ_WORLD)
    def get_portfolio_summary(
        portfolio: str | None = None,
        as_of_date: str | None = None,
        fetch_live: bool = True,
        include_lots: bool = False,
    ) -> dict[str, Any]:
        """FIFO lot bazlı Brüt/Net K/Z, tahmini stopaj, ağırlıklar ve XIRR özeti döndürür."""
        return service.get_portfolio_summary(
            portfolio,
            as_of_date=as_of_date,
            fetch_live=fetch_live,
            include_lots=include_lots,
        )

    @mcp.tool(annotations=_READ_WORLD)
    def compare_portfolio_benchmarks(
        portfolio: str | None = None,
        start_date: str | None = None,
        end_date: str | None = None,
        refresh: bool = False,
        fetch_live: bool = True,
    ) -> dict[str, Any]:
        """Portföyü Reel TÜFE, USD, EUR, Gram Altın ve BIST 100 ile brüt ve net karşılaştırır."""
        return service.compare_portfolio_benchmarks(
            portfolio,
            start_date=start_date,
            end_date=end_date,
            refresh=refresh,
            fetch_live=fetch_live,
        )

    @mcp.tool(annotations=_READ_WORLD)
    def get_portfolio_xray(
        portfolio: str | None = None,
        fetch_live: bool = False,
    ) -> dict[str, Any]:
        """Portföydeki fonların enstrüman çakışmasını, varlık maruziyetini, kurucu yoğunluğunu ve TER maliyetini hesaplar."""
        return service.get_portfolio_xray(portfolio, fetch_live=fetch_live)

    @mcp.tool(annotations=_WRITE_IDEMPOTENT)
    def set_tax_override(
        fund_code: str,
        tax_rate_pct: float | None = None,
        portfolio: str | None = None,
        reason: str = "",
    ) -> dict[str, Any]:
        """Fon veya portföy özelinde manuel stopaj oranı (%) tanımlar (None ise kaldırır)."""
        return service.set_tax_override(fund_code, tax_rate_pct, portfolio=portfolio, reason=reason)

    @mcp.tool(annotations=_READ_ONLY)
    def list_tax_rules(portfolio: str | None = None) -> dict[str, Any]:
        """Otomatik CBK stopaj kurallarını ve kullanıcı özel stopaj oranlarını listeler."""
        return service.list_tax_rules(portfolio=portfolio)

    @mcp.tool(annotations=_WRITE_IDEMPOTENT)
    def manage_ips_rules(
        portfolio: str,
        action: str = "list",
        rule_type: str | None = None,
        target_key: str = "",
        min_pct: float | None = None,
        target_pct: float | None = None,
        max_pct: float | None = None,
        notes: str = "",
        rule_id: int | None = None,
    ) -> dict[str, Any]:
        """Portföy yatırım politikası (IPS) strateji kurallarını listeler, ekler/günceller veya siler."""
        return service.manage_ips_rules(
            portfolio,
            action=action,
            rule_type=rule_type,
            target_key=target_key,
            min_pct=min_pct,
            target_pct=target_pct,
            max_pct=max_pct,
            notes=notes,
            rule_id=rule_id,
        )

    @mcp.tool(annotations=_READ_WORLD)
    def check_ips_compliance(
        portfolio: str,
        fetch_live: bool = False,
    ) -> dict[str, Any]:
        """Portföyü tanımlı IPS strateji kurallarıyla karşılaştırıp sapma ve dengeleme (rebalance) TL tutarını döndürür."""
        return service.check_ips_compliance(portfolio, fetch_live=fetch_live)

    @mcp.tool(annotations=_WRITE_LOCAL)
    def manage_journal(
        action: str = "list",
        portfolio: str | None = None,
        title: str | None = None,
        fund_code: str | None = None,
        decision_type: str = "NOTE",
        rationale: str = "",
        entry_date: str | None = None,
        expected_review_date: str | None = None,
        entry_id: int | None = None,
        outcome_notes: str = "",
        limit: int = 50,
    ) -> dict[str, Any]:
        """Yatırım karar günlüğünü (rationale, gözden geçirme tarihi, sonuç) yönetir."""
        return service.manage_journal(
            action=action,
            portfolio=portfolio,
            title=title,
            fund_code=fund_code,
            decision_type=decision_type,
            rationale=rationale,
            entry_date=entry_date,
            expected_review_date=expected_review_date,
            entry_id=entry_id,
            outcome_notes=outcome_notes,
            limit=limit,
        )

    @mcp.tool(annotations=_WRITE_LOCAL)
    def import_transactions_csv(
        csv_text_or_path: str,
        default_portfolio: str = "Ana Portföy",
        dry_run: bool = False,
        dedupe: bool = True,
    ) -> dict[str, Any]:
        """TR/EN başlıklı ve Türkçe ondalıklı CSV'den alım/satım işlemlerini içe aktarır."""
        return service.import_csv(
            csv_text_or_path,
            default_portfolio=default_portfolio,
            dry_run=dry_run,
            dedupe=dedupe,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def export_transactions_csv(
        portfolio: str | None = None,
        output_path: str | None = None,
    ) -> dict[str, Any]:
        """Portföy işlemlerini kanonik CSV olarak dışa aktarır."""
        csv_text = service.export_csv(portfolio=portfolio, output_path=output_path)
        return {"portfolio": portfolio or "ALL", "output_path": output_path, "csv": csv_text}

    @mcp.tool(annotations=_READ_WORLD)
    def get_portfolio_alerts(
        portfolio: str | None = None,
        days_back: int = 30,
    ) -> dict[str, Any]:
        """Portföydeki fonların yaklaşan KAP bildirim takvimini ve son önemli bildirimlerini getirir."""
        return service.get_portfolio_alerts(portfolio, days_back=days_back)


def create_fonekstra_mcp(
    service: FonekstraService,
    *,
    host: str | None = None,
    port: int | None = None,
) -> FastMCP:
    """Create unified FastMCP server with all 34 fon-mcp + 16 fonekstra tools (50 total)."""
    mcp = create_mcp_server(
        service.market_engine,
        host=host or service.cfg.host,
        port=port or service.cfg.port,
    )
    register_portfolio_tools(mcp, service)
    return mcp
