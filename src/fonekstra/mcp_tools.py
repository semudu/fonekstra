"""Unified FastMCP server exposing 34 fon-mcp + 31 fonekstra tools (65 total) and 4 CIO prompts."""

from __future__ import annotations

from datetime import date
from typing import Any

from fon_mcp import create_mcp_server
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

from fonekstra._local_market import data_status, queue_fund, register_local_market_tools
from fonekstra._offline import install, local_only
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
        fund_code: str,
        tx_type: str = "BUY",
        portfolio: str | None = None,
        tx_date: str | None = None,
        units: float | None = None,
        amount_tl: float | None = None,
        unit_price: float | None = None,
        whole_units: bool = True,
        close_position: bool = False,
        dry_run: bool = False,
        fee_tl: float = 0.0,
        tax_rate_override: float | None = None,
        notes: str = "",
        external_ref: str | None = None,
    ) -> dict[str, Any]:
        """Portföye fon alış (BUY/ALIS) veya satış (SELL/SATIS) işlemi ekler (veya dry_run=True ile önizler).

        - ``amount_tl`` verilirse (örn. 100000 TL), ``tx_date`` (boşsa bugün) TEFAS fiyatı otomatik çekilir,
          tam pay adedi (``whole_units=True``) hesaplanır ve kalan küsürat ``remainder_tl`` olarak döner.
        - ``units`` (pay adedi) verilirse ``unit_price`` boş bırakıldığında seçilen tarihin TEFAS fiyatı
          otomatik doldurulur.
        - ``close_position=True`` ile fonun portföydeki tüm açık payları tek seferde satılır.
        - ``portfolio`` boş bırakılırsa varsayılan aktif portföy kullanılır.
        """
        return service.record_transaction(
            portfolio,
            fund_code,
            tx_type,
            tx_date,
            units,
            unit_price,
            amount_tl=amount_tl,
            whole_units=whole_units,
            close_position=close_position,
            dry_run=dry_run,
            fee_tl=fee_tl,
            tax_rate_override=tax_rate_override,
            notes=notes,
            external_ref=external_ref,
        )

    @mcp.tool(annotations=_WRITE_LOCAL)
    def close_position(
        fund_code: str,
        portfolio: str | None = None,
        tx_date: str | None = None,
        unit_price: float | None = None,
        dry_run: bool = False,
        notes: str = "Pozisyon kapatma",
    ) -> dict[str, Any]:
        """Bir fonun portföydeki tüm açık paylarını belirtilen tarihin (boşsa bugün) TEFAS fiyatıyla satarak pozisyonu kapatır."""
        return service.record_transaction(
            portfolio,
            fund_code,
            "SELL",
            tx_date,
            None,
            unit_price,
            close_position=True,
            dry_run=dry_run,
            notes=notes,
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

    @mcp.tool(annotations=_READ_ONLY)
    def screen_market_funds(
        query: str = "",
        scope: str = "YAT",
        category: str | None = None,
        founder: str | None = None,
        min_aum: float | None = None,
        stopaj: str | None = None,
        beat: str | None = None,
        sort_by: str = "portfolio_size",
        limit: int = 25,
    ) -> dict[str, Any]:
        """Yerel DuckDB fon evrenini kategori, kurucu, büyüklük, stopaj ve kıyas geçme kriterleriyle tarar."""
        from fonekstra._screener import screen_funds

        beat_list = [b.strip() for b in beat.split(",") if b.strip()] if beat else None
        pdb = None if service.security.is_locked() else service.portfolio_db
        return screen_funds(
            query=query,
            scope=scope,
            category=category,
            founder=founder,
            min_aum=min_aum,
            stopaj=stopaj,
            beat=beat_list,
            portfolio_db=pdb,
            sort_by=sort_by,
            limit=max(1, min(int(limit), 100)),
            include_sparkline=False,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def simulate_fund_investment(
        fund_code: str,
        amount_tl: float,
        start_date: str,
        end_date: str | None = None,
        monthly_dca: bool = False,
        inflation_adjust: bool = False,
    ) -> dict[str, Any]:
        """Tek seferlik ('o gün alsaydım?') veya düzenli aylık DCA fon yatırımı simüle eder."""
        from fonekstra._tools_engine import simulate_dca, simulate_lump_sum

        pdb = None if service.security.is_locked() else service.portfolio_db
        if monthly_dca:
            return simulate_dca(
                pdb,
                fund_code,
                amount_tl,
                start_date,
                end_date,
                inflation_adjust=inflation_adjust,
            )
        return simulate_lump_sum(pdb, fund_code, amount_tl, start_date, end_date)

    @mcp.tool(annotations=_READ_ONLY)
    def backtest_fund_portfolio(
        allocations: list[dict[str, Any]],
        start_date: str,
        end_date: str | None = None,
        initial_capital_tl: float = 100_000.0,
        rebalance: str = "none",
    ) -> dict[str, Any]:
        """Özel 1-10 fonluk sepeti geçmiş veride (opsiyonel aylık/çeyreklik/yıllık dengelemeyle) geri test eder."""
        from fonekstra._tools_engine import backtest_portfolio

        pdb = None if service.security.is_locked() else service.portfolio_db
        return backtest_portfolio(
            pdb,
            allocations,
            start_date,
            end_date,
            initial_capital_tl=initial_capital_tl,
            rebalance=rebalance,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def find_similar_funds(
        fund_code: str,
        days: int = 365,
        limit: int = 10,
    ) -> dict[str, Any]:
        """Günlük getiri korelasyonu ve KAP X-Ray çakışmasına göre en benzer ve en iyi çeşitlendiren fonları bulur."""
        from fonekstra._tools_engine import find_similar_funds as _find_sim

        return _find_sim(fund_code, days=days, limit=limit)

    # ------------------------------------------------------------------
    # CIO-Grade AI Portfolio Manager Tools (11 tools)
    # ------------------------------------------------------------------

    @mcp.tool(annotations=_READ_ONLY)
    def get_market_overview(scope: str = "YAT", top_n: int = 5) -> dict[str, Any]:
        """Tek çağrıda piyasa rejimi özeti: 1Y makro kıyaslar (TÜFE/Altın/USD/BIST), kategori liderleri, 30G para giriş/çıkışları, yeni fonlar ve en yüksek puanlı fonlar."""
        from fonekstra._cio_analytics import get_market_overview as _overview

        return _overview(service, scope=scope, top_n=top_n)

    @mcp.tool(annotations=_READ_WORLD)
    def get_fund_full_dossier(
        fund_code: str,
        include_disclosures: bool = True,
        fetch_live: bool = False,
    ) -> dict[str, Any]:
        """Bir fonun eksiksiz yatırım komitesi dosyasını tek çağrıda döndürür: getiriler, puan kırılımı, kategori sırası, Sharpe/Sortino, okunabilir TEFAS dağılımı + 12A evrim, KAP profili/yöneticiler, X-Ray içerikleri, net nakit akışı ve son KAP bildirimleri."""
        from fonekstra._cio_analytics import get_fund_full_dossier as _dossier

        return _dossier(
            service,
            fund_code,
            include_disclosures=include_disclosures,
            fetch_live=fetch_live,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def list_portfolio_managers(
        query: str = "",
        sort_by: str = "total_aum_tl",
        limit: int = 30,
    ) -> dict[str, Any]:
        """Profillenmiş fonlardaki portföy yöneticilerini toplam büyüklük, ortalama skor, ağırlıklı 1Y getiri veya fon sayısına göre listeler ve sıralar."""
        from fonekstra._managers import list_portfolio_managers as _list_mgrs

        return _list_mgrs(query=query, sort_by=sort_by, sort_desc=True, limit=limit)

    @mcp.tool(annotations=_READ_ONLY)
    def get_manager_track_record(manager_name: str) -> dict[str, Any]:
        """Bir portföy yöneticisinin kariyer, deneyim, SPK lisansları, yönettiği tüm fonlar ve bu fonların 1Y/3Y/Sharpe/Skor karnesini döndürür."""
        from fonekstra._managers import get_manager_detail

        res = get_manager_detail(manager_name)
        if res is None:
            return {"error": f"Yönetici bulunamadı: {manager_name}"}
        return res

    @mcp.tool(annotations=_READ_ONLY)
    def get_new_funds(
        days: int = 90,
        fund_type: str | None = None,
        limit: int = 30,
    ) -> dict[str, Any]:
        """Son *days* gün içinde yeni açılmış aktif fonları lansman getirisi ve büyüklükleriyle listeler."""
        from fonekstra._discovery import get_new_funds as _new_funds

        return _new_funds(days=days, fund_type=fund_type, limit=limit)

    @mcp.tool(annotations=_READ_ONLY)
    def get_fund_flows(
        days: int = 30,
        fund_type: str | None = None,
        direction: str = "all",
        limit: int = 25,
    ) -> dict[str, Any]:
        """Fiyat etkisinden arındırılmış net para girişi / çıkışı ve yatırımcı sayısı değişimini (inflow / outflow / all) sıralar."""
        from fonekstra._discovery import get_fund_flows as _flows

        return _flows(days=days, fund_type=fund_type, direction=direction, limit=limit)

    @mcp.tool(annotations=_READ_ONLY)
    def get_founders_summary(fund_type: str | None = None) -> dict[str, Any]:
        """Portföy yönetim şirketlerini (PYŞ) toplam büyüklük, fon sayısı, yatırımcı sayısı ve ortalama 1Y getiriye göre özetler."""
        from fonekstra._discovery import get_founders_summary as _founders

        return _founders(fund_type=fund_type)

    @mcp.tool(annotations=_READ_ONLY)
    def compare_funds_detailed(fund_codes: list[str], days: int = 365) -> dict[str, Any]:
        """2–5 fonu getiriler, risk, skor, günlük getiri korelasyon matrisi ve KAP X-Ray çakışma matrisiyle yan yana karşılaştırır."""
        from fonekstra._discovery import compare_funds_local

        return compare_funds_local(fund_codes, days=days)

    @mcp.tool(annotations=_WRITE_IDEMPOTENT)
    def manage_personal_watchlist(
        action: str = "list",
        fund_code: str | None = None,
        notes: str = "",
    ) -> dict[str, Any]:
        """Kullanıcının kişisel izleme listesini görüntüler (list), yeni fon ekler (add) veya çıkarır (remove)."""
        act = action.strip().lower()
        if act == "list":
            return service.list_watchlist()
        if act == "add":
            if not fund_code:
                raise ValueError("add işlemi için fund_code zorunludur")
            return service.add_watchlist(fund_code, notes=notes)
        if act == "remove":
            if not fund_code:
                raise ValueError("remove işlemi için fund_code zorunludur")
            return service.remove_watchlist(fund_code)
        raise ValueError("action 'list', 'add' veya 'remove' olmalıdır")

    @mcp.tool(annotations=_READ_ONLY)
    def simulate_what_if_rebalance(
        portfolio: str | None = None,
        target_weights: dict[str, float] | None = None,
        trades: list[dict[str, Any]] | None = None,
        backtest_days: int = 365,
    ) -> dict[str, Any]:
        """Portföy yeniden dengeleme / değişiklik simülasyonu: FIFO lotlarına göre çıkacak kesin stopaj vergisini (₺), önce/sonra X-Ray çakışma & ücret farkını, IPS kural uyumunu ve geçmiş backtest kıyasını tek çağrıda hesaplar."""
        from fonekstra._cio_analytics import simulate_what_if_rebalance as _sim_reb

        return _sim_reb(
            service,
            portfolio=portfolio,
            target_weights=target_weights,
            trades=trades,
            backtest_days=backtest_days,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def stress_test_portfolio(
        portfolio: str | None = None,
        days: int = 365,
        custom_shocks: dict[str, float] | None = None,
    ) -> dict[str, Any]:
        """Mevcut portföyü 5 makro şok senaryosu (USD +%20, BIST -%20, Küresel Hisse -%20, Altın +%15, Faiz +500bp), opsiyonel özel şoklar, en sert geçmiş düşüş pencereleri ve USD/Altın/BIST korelasyonlarıyla stres testine sokar."""
        from fonekstra._cio_analytics import stress_test_portfolio as _stress

        return _stress(service, portfolio=portfolio, days=days, custom_shocks=custom_shocks)


    @mcp.tool(annotations=_READ_ONLY)
    def search_instruments(
        query: str = "",
        asset_class: str | None = None,
        sector: str | None = None,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Yerel fon içeriklerinde (hisse, ETF, yabancı fon, Eurobond, DİBS, sukuk) enstrüman arar.

        Args:
            query: Hisse kodu, ISIN, şirket adı veya sektör (örn. "NVDA", "GE", "US3696043013", "THYAO", "Teknoloji").
            asset_class: Opsiyonel sınıf filtresi (equity_foreign, equity_domestic, etf, eurobond, bond_gov, bond_corp, sukuk, fund).
            sector: Opsiyonel sektör filtresi (örn. "Technology", "Teknoloji", "Finans").
            limit: Maksimum sonuç sayısı (varsayılan 25).
        """
        from fonekstra._instruments import search_instruments as _search_inst

        return _search_inst(query=query, asset_class=asset_class, sector=sector, limit=limit)

    @mcp.tool(annotations=_READ_ONLY)
    def get_instrument_detail(
        instrument: str,
        include_chart: bool = False,
    ) -> dict[str, Any]:
        """Bir enstrümanın (hisse/ETF/Eurobond/DİBS) kimliğini, sektör/vade/kupon bilgisini ve onu taşıyan tüm fonları döndürür.

        Args:
            instrument: Kanonik anahtar, ISIN veya ticker (örn. "GE", "META", "US3696043013", "THYAO", "TRT160431T35").
            include_chart: True ise hisse/ETF için Yahoo Finance 1Y fiyat geçmişi ve getirilerini de ekler.
        """
        from fonekstra._hydration import compute_open_and_closed_funds
        from fonekstra._instruments import get_instrument_detail as _get_inst

        pf_funds: set[str] = set()
        if not service.security.is_locked():
            try:
                open_f, _, _ = compute_open_and_closed_funds(
                    service.portfolio_db.list_transactions()
                )
                pf_funds = set(open_f)
            except Exception:
                pass
        res = _get_inst(instrument, include_chart=include_chart, portfolio_funds=pf_funds)
        if res is None:
            return {"error": f"Enstrüman bulunamadı: {instrument}"}
        return res

    @mcp.tool(annotations=_READ_ONLY)
    def find_funds_by_exposure(
        sector: str | None = None,
        country: str | None = None,
        asset_class: str | None = None,
        instrument: str | None = None,
        min_weight_pct: float = 1.0,
        limit: int = 25,
    ) -> dict[str, Any]:
        """Fonları içerdikleri gerçek sektör, ülke, varlık türü veya enstrüman ağırlığına göre tarar (fon içi fon dolaylı X-Ray dahil).

        Args:
            sector: Sektör adı (örn. "Teknoloji", "Finans", "Sağlık", "Sanayi", "Devlet Borçlanması").
            country: Ülke kodu veya adı (örn. "US", "ABD", "TR", "Türkiye", "DE").
            asset_class: Varlık türü (equity_foreign, equity_domestic, eurobond, bond_gov, etf, sukuk).
            instrument: Hisse kodu, ISIN veya şirket adı (örn. "NVDA", "GE", "THYAO", "ANT").
            min_weight_pct: Minimum toplam ağırlık eşiği (%) — varsayılan 1.0.
            limit: Maksimum sonuç sayısı (varsayılan 25).
        """
        from fonekstra._exposure import find_funds_by_exposure as _find_exp

        return _find_exp(
            sector=sector,
            country=country,
            asset_class=asset_class,
            instrument=instrument,
            min_weight_pct=min_weight_pct,
            limit=limit,
        )

    @mcp.tool(annotations=_READ_ONLY)
    def get_portfolio_scorecard(
        portfolio: str | None = None,
        mode: str = "net",
    ) -> dict[str, Any]:
        """Portföyü tek bir fon gibi analiz eder: bileşik sağlık skoru (1–99), SPK risk seviyesi (1–7), TWR Sharpe/Sortino/Drawdown, yıllık TER ve satış valörü likiditesi, fon-içi-fon dolaylı sektör/ülke/kurucu dağılımı, taşıyan/düşüren katkı analizi, tutulan fonların piyasa yatırımcı & nakit akışı ve X-Ray çakışmaları.

        Args:
            portfolio: Opsiyonel portföy adı (boş bırakılırsa tüm portföyler birleştirilir).
            mode: "net" (stopaj sonrası) veya "gross" (brüt) — varsayılan "net".
        """
        m = mode.strip().lower() if mode else "net"
        return service.get_portfolio_scorecard(
            portfolio, mode=m if m in ("net", "gross") else "net", fetch_live=False
        )


def register_cio_prompts(mcp: FastMCP) -> None:
    """Register 4 built-in CIO investment committee prompt templates."""

    @mcp.prompt()
    def portfolio_health_check(portfolio: str = "") -> str:
        """Portföy için kapsamlı CIO sağlık kontrolü (performans, 5'li kıyas, X-Ray, maliyet, stopaj, stres testi, IPS)."""
        scope = f"'{portfolio}' portföyü" if portfolio.strip() else "tüm portföyler"
        return (
            f"Fonekstra CIO (Baş Yatırım Sorumlusu) olarak {scope} için kapsamlı bir sağlık raporu hazırla.\n"
            "Adımlar:\n"
            "1. `get_portfolio_summary` ile açık/kapanmış pozisyonları, brüt/net K/Z, tahmini stopaj yükünü ve XIRR'ı incele.\n"
            "2. `compare_portfolio_benchmarks` ile enflasyon (TÜFE), Altın, USD, EUR ve BIST 100 karşısındaki reel performansı değerlendir.\n"
            "3. `get_portfolio_xray` ile hisse/tahvil yoğunlaşmasını, fonlar arası çakışma matrisini, kurucu (PYŞ) yoğunluğunu ve yıllık ücret yükünü çıkar.\n"
            "4. `stress_test_portfolio` ile makro şoklara (kur, BIST, küresel teknoloji, faiz) hassasiyeti raporla.\n"
            "5. Varsa `check_ips_compliance` ve `get_portfolio_alerts` ile kural ihlallerini ve yaklaşan KAP bildirimlerini ekle.\n"
            "Çıktıyı yönetici özeti, güçlü yönler, 3 somut risk ve önceliklendirilmiş aksiyon listesi olarak Türkçe sun."
        )

    @mcp.prompt()
    def build_portfolio_strategy(
        risk_profile: str = "dengeli",
        horizon_years: int = 3,
        capital_tl: float = 500_000.0,
    ) -> str:
        """Hedef risk profili, vade ve sermayeye göre sıfırdan kanıta dayalı fon sepeti kurma akışı."""
        return (
            f"Risk profili '{risk_profile}', yatırım vadesi {horizon_years} yıl ve başlangıç sermayesi "
            f"{capital_tl:,.0f} TL olan bir yatırımcı için sıfırdan kanıta dayalı Türk yatırım fonu portföyü tasarla.\n"
            "Adımlar:\n"
            "1. `get_market_overview` ile mevcut piyasa rejimini, makro getirileri ve kategori liderlerini gör.\n"
            "2. `screen_market_funds` ve `list_portfolio_managers` ile her hedef varlık sınıfında yüksek puanlı, makul ücretli, güçlü yönetimli aday fonları seç.\n"
            "3. Seçilen adayları `compare_funds_detailed` ve `analyze_fund_overlap` ile korelasyon ve içerik çakışması açısından doğrula.\n"
            "4. Önerilen ağırlıkları `backtest_fund_portfolio` ile son 1–3 yılda test edip reel getiri, volatilite, Sharpe ve Max DD sonuçlarını raporla.\n"
            "Çıktıda önerilen fon listesi, ağırlıklar, TL dağılımı, stopaj avantajları ve risk uyarılarını net tablolarla Türkçe sun."
        )

    @mcp.prompt()
    def fund_due_diligence(fund_code: str) -> str:
        """Tek bir fon için kurumsal yatırım komitesi inceleme raporu (Due Diligence)."""
        code = fund_code.strip().upper()
        return (
            f"'{code}' fonu için kurumsal yatırım komitesi düzeyinde kapsamlı bir Due Diligence raporu hazırla.\n"
            "Adımlar:\n"
            f"1. `get_fund_full_dossier('{code}')` ile tüm dönem getirilerini, puan kırılımını, kategori sırasını, Sharpe/Sortino'yu, TEFAS dağılım evrimini, nakit akışını, KAP profilini, yöneticileri ve portföy içeriğini incele.\n"
            "2. Öne çıkan yöneticiler için `get_manager_track_record` ile diğer yönettikleri fonlardaki başarılarını kontrol et.\n"
            f"3. `find_similar_funds('{code}')` ile en yakın rakiplerini ve en iyi çeşitlendirici tamamlayıcı fonları belirle.\n"
            f"4. Gerekirse `get_fund_disclosures` ile son önemli KAP bildirimlerine bak.\n"
            "Çıktıda 'Neden Bu Puanı Aldı?', maliyet/stopaj değerlendirmesi, içerik ve yoğunlaşma riskleri, yönetici karnesi ve net 'Kimler İçin Uygun / Uygun Değil' kararı ver."
        )

    @mcp.prompt()
    def rebalance_advisor(
        portfolio: str = "",
        goal: str = "risk ve çakışma azaltma",
    ) -> str:
        """Mevcut portföy için vergi-optimize (FIFO stopaj hesaplı) yeniden dengeleme danışmanı."""
        scope = f"'{portfolio}' portföyü" if portfolio.strip() else "mevcut portföy"
        return (
            f"{scope} için hedefi '{goal}' olan vergi-duyarlı bir yeniden dengeleme planı oluştur.\n"
            "Adımlar:\n"
            "1. `get_portfolio_summary(..., include_lots=True)` ve `get_portfolio_xray` ile mevcut pozisyonları, lot bazlı stopaj maliyetlerini, çakışan fon çiftlerini ve kurucu yoğunluğunu incele.\n"
            "2. Alternatif fon önerisi gerekiyorsa `screen_market_funds` ve `find_similar_funds` ile düşük çakışmalı, yüksek puanlı adaylar bul.\n"
            "3. Önerdiğin yeni ağırlıkları veya al/sat işlemlerini mutlaka `simulate_what_if_rebalance` ile test et: çıkacak kesin FIFO stopaj vergisi faturasını (₺), önce/sonra X-Ray çakışma ve ücret farkını, IPS uyumunu ve 1Y backtest kıyasını çıkar.\n"
            "Çıktıda mevcut vs önerilen ağırlık tablosu, net stopaj vergi maliyeti ve bu verginin değişime değip değmediğine dair dürüst bir değerlendirme sun."
        )


def _fund_codes(args: dict[str, Any]) -> list[str]:
    if args.get("fund_code"):
        return [args["fund_code"]]
    return list(args.get("fund_codes") or args.get("holdings") or [])


def _call_local(
    service: FonekstraService, name: str, fn: Any, params: Any, kwargs: dict[str, Any]
) -> Any:
    """Run one tool against local data only and flag anything that was not available."""
    for flag in ("fetch_live", "refresh"):
        if flag in params:
            kwargs[flag] = False

    with local_only() as missed:
        try:
            result = fn(**kwargs)
        except Exception:
            if not missed:
                raise
            result = {
                "error": "no_local_data",
                "message": (
                    "Bu bilgi henüz yerel veritabanında yok. MCP istekleri canlı "
                    "TEFAS/KAP çağrısı yapmaz."
                ),
            }

    if not isinstance(result, dict):
        return result
    codes = _fund_codes(kwargs)
    if missed:
        for code in codes:
            queue_fund(service, code)
        result = {
            **result,
            "local_data_warning": (
                f"Yerelde olmayan {'/'.join(sorted(set(missed)))} verisi canlı çekilmedi; "
                "sonuç eksik olabilir."
            ),
        }
    if name != "get_fund_price_history" and codes and kwargs.get("start_date"):
        try:
            start = date.fromisoformat(kwargs["start_date"][:10])
            end = date.fromisoformat((kwargs.get("end_date") or date.today().isoformat())[:10])
        except ValueError:
            return result
        incomplete = {
            code.upper(): status
            for code in codes
            if not (status := data_status(service, code, start, end))["complete"]
        }
        if incomplete:
            result = {**result, "data_status": incomplete}
    return result


def _run_sync_tools_in_threads(mcp: FastMCP, service: FonekstraService | None = None) -> int:
    """Run every plain ``def`` MCP tool in a worker thread; with *service*, local data only.

    FastMCP calls synchronous tool functions *inline on the asyncio loop*, which froze the whole
    HTTP server while a tool was busy. ``anyio`` copies the context into the worker thread.
    """
    import functools
    import inspect

    import anyio

    if service is not None:
        install(service.market_engine)
    wrapped = 0
    for tool in mcp._tool_manager.list_tools():
        if tool.is_async:
            continue
        sync_fn = tool.fn
        params = inspect.signature(sync_fn).parameters

        @functools.wraps(sync_fn)
        async def _runner(
            __fn: Any = sync_fn,
            __name: str = tool.name,
            __params: Any = params,
            **kwargs: Any,
        ) -> Any:
            if service is None:
                return await anyio.to_thread.run_sync(functools.partial(__fn, **kwargs))
            return await anyio.to_thread.run_sync(
                functools.partial(_call_local, service, __name, __fn, __params, kwargs)
            )

        tool.fn = _runner
        tool.is_async = True
        wrapped += 1
    return wrapped


def create_fonekstra_mcp(
    service: FonekstraService,
    *,
    host: str | None = None,
    port: int | None = None,
) -> FastMCP:
    """Create unified FastMCP server with 34 fon-mcp + 31 fonekstra tools (65 total) and 4 CIO prompts."""
    mcp = create_mcp_server(
        service.market_engine,
        host=host or service.cfg.host,
        port=port or service.cfg.port,
    )
    register_portfolio_tools(mcp, service)
    register_local_market_tools(mcp, service)
    register_cio_prompts(mcp)
    _run_sync_tools_in_threads(mcp, service)
    return mcp
