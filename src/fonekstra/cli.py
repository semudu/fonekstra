"""Command-line interface for fonekstra (unified daemon, stdio bridge, portfolio, CSV, market)."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from typing import Any

from fon_mcp import daemon_base_url, probe_daemon, run_stdio_bridge

from fonekstra._service import FonekstraService
from fonekstra._settings import get_settings
from fonekstra.mcp_tools import create_fonekstra_mcp
from fonekstra.web_api import create_fonekstra_app

logger = logging.getLogger(__name__)


def _dump(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2, default=str))


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="fonekstra",
        description="Yerel Türk yatırım fonu portföy takipçisi, FIFO stopaj motoru ve birleşik MCP sunucusu.",
    )
    sub = parser.add_subparsers(dest="command")

    # Daemon & MCP
    p_serve = sub.add_parser("serve", help="Birleşik Streamable HTTP MCP daemon'unu başlat")
    p_serve.add_argument("--host", default=None)
    p_serve.add_argument("--port", type=int, default=None)
    p_serve.add_argument("--no-sync", action="store_true")
    p_serve.add_argument("--no-warmup", action="store_true")

    p_stdio = sub.add_parser("stdio", help="stdio MCP (daemon açıksa HTTP köprüsü)")
    p_stdio.add_argument("--standalone", action="store_true")
    p_stdio.add_argument("--url", default=None)

    # Desktop app, OS autostart, update & MCP config helpers
    p_open = sub.add_parser("open", help="Fonekstra arayüzünü uygulama penceresinde aç (kapalıysa başlat)")
    p_open.add_argument("--browser", action="store_true", help="Normal tarayıcı sekmesinde aç")
    p_open.add_argument("--background", action="store_true", help="Yalnızca sistem tepsisinde başlat")

    p_svc = sub.add_parser("service", help="İşletim sistemi başlangıç servisi ve kısayol yönetimi")
    svc_sub = p_svc.add_subparsers(dest="svc_cmd", required=True)
    svc_sub.add_parser("install", help="Bilgisayar açılışında otomatik başlatmayı ve kısayolları kur")
    svc_sub.add_parser("uninstall", help="Otomatik başlatmayı kaldır")
    svc_sub.add_parser("status", help="Otomatik başlatma ve servis durumunu göster")
    svc_sub.add_parser("shortcuts", help="Masaüstü ve Başlat menüsü kısayollarını oluştur")

    p_upd = sub.add_parser("update", help="Fonekstra sürümünü kontrol et veya güncelle")
    p_upd.add_argument("--check", action="store_true", help="Sadece yeni sürüm var mı kontrol et")

    sub.add_parser("mcp-config", help="Claude Desktop / Cursor / Antigravity için hazır MCP JSON yazdır")

    p_mcp = sub.add_parser("mcp", help="Kurulu yapay zeka araçlarına (Claude, Codex, Antigravity, Cursor, VS Code) otomatik MCP kaydı")
    mcp_sub = p_mcp.add_subparsers(dest="mcp_cmd", required=True)
    mcp_sub.add_parser("status", help="Kurulu YZ araçlarını ve Fonekstra MCP kayıt durumunu listele")
    mcp_reg = mcp_sub.add_parser("register", help="Kurulu YZ araçlarına Fonekstra MCP'yi otomatik ekle")
    mcp_reg.add_argument("client", nargs="?", default="all", help="İstemci ID (boşsa kurulu tümü)")
    mcp_unreg = mcp_sub.add_parser("unregister", help="Bir YZ aracından Fonekstra MCP kaydını kaldır")
    mcp_unreg.add_argument("client", help="İstemci ID (örn. claude_desktop, codex, antigravity, cursor)")

    # Portfolio
    p_pf = sub.add_parser("portfolio", help="Portföy yönetimi ve analiz")
    pf_sub = p_pf.add_subparsers(dest="pf_cmd", required=True)
    pf_sub.add_parser("list", help="Portföyleri listele")
    pf_create = pf_sub.add_parser("create", help="Yeni portföy oluştur")
    pf_create.add_argument("name")
    pf_create.add_argument("--currency", default="TRY")
    pf_create.add_argument("--description", default="")
    pf_sum = pf_sub.add_parser("summary", help="FIFO Brüt/Net K/Z ve XIRR özeti")
    pf_sum.add_argument("--portfolio", default=None)
    pf_sum.add_argument("--lots", action="store_true")
    pf_sum.add_argument("--no-live", action="store_true")
    pf_cmp = pf_sub.add_parser("compare", help="5'li kıyas (TÜFE, USD, EUR, Altın, BIST 100)")
    pf_cmp.add_argument("--portfolio", default=None)
    pf_cmp.add_argument("--start", default=None)
    pf_cmp.add_argument("--end", default=None)
    pf_cmp.add_argument("--refresh", action="store_true")
    pf_xray = pf_sub.add_parser("xray", help="Çakışma, kurucu yoğunluğu ve TER analizi")
    pf_xray.add_argument("--portfolio", default=None)
    pf_xray.add_argument("--live", action="store_true")
    pf_ips = pf_sub.add_parser("ips", help="IPS strateji uyumluluğu kontrolü")
    pf_ips.add_argument("portfolio")
    pf_ips.add_argument("--live", action="store_true")

    # Transactions & CSV
    p_tx = sub.add_parser("tx", help="Alım/satım işlemleri ve CSV içe/dışa aktarım")
    tx_sub = p_tx.add_subparsers(dest="tx_cmd", required=True)
    tx_add = tx_sub.add_parser("add", help="İşlem ekle")
    tx_add.add_argument("--portfolio", required=True)
    tx_add.add_argument("--fund", required=True)
    tx_add.add_argument("--type", choices=("BUY", "SELL"), required=True)
    tx_add.add_argument("--date", required=True)
    tx_add.add_argument("--units", type=float, required=True)
    tx_add.add_argument("--price", type=float, required=True)
    tx_add.add_argument("--fee", type=float, default=0.0)
    tx_add.add_argument("--tax-override", type=float, default=None)
    tx_add.add_argument("--notes", default="")
    tx_list = tx_sub.add_parser("list", help="İşlemleri listele")
    tx_list.add_argument("--portfolio", default=None)
    tx_list.add_argument("--fund", default=None)
    tx_imp = tx_sub.add_parser("import-csv", help="CSV'den işlem içe aktar")
    tx_imp.add_argument("path")
    tx_imp.add_argument("--portfolio", default="Ana Portföy")
    tx_imp.add_argument("--dry-run", action="store_true")
    tx_exp = tx_sub.add_parser("export-csv", help="İşlemleri CSV olarak dışa aktar")
    tx_exp.add_argument("--portfolio", default=None)
    tx_exp.add_argument("--output", default=None)

    # Tax
    p_tax = sub.add_parser("tax", help="Stopaj kuralları ve özel oranlar")
    tax_sub = p_tax.add_subparsers(dest="tax_cmd", required=True)
    tax_rules = tax_sub.add_parser("rules", help="Stopaj kurallarını listele")
    tax_rules.add_argument("--portfolio", default=None)
    tax_ovr = tax_sub.add_parser("override", help="Fon/portföy özel stopaj oranı tanımla")
    tax_ovr.add_argument("fund_code")
    tax_ovr.add_argument("rate_pct", type=float)
    tax_ovr.add_argument("--portfolio", default=None)
    tax_ovr.add_argument("--reason", default="")

    # Journal
    p_jrn = sub.add_parser("journal", help="Yatırım karar günlüğü")
    jrn_sub = p_jrn.add_subparsers(dest="jrn_cmd", required=True)
    jrn_add = jrn_sub.add_parser("add", help="Karar notu ekle")
    jrn_add.add_argument("title")
    jrn_add.add_argument("--portfolio", default=None)
    jrn_add.add_argument("--fund", default=None)
    jrn_add.add_argument("--type", default="NOTE")
    jrn_add.add_argument("--rationale", default="")
    jrn_list = jrn_sub.add_parser("list", help="Karar günlüğünü listele")
    jrn_list.add_argument("--portfolio", default=None)
    jrn_list.add_argument("--fund", default=None)

    # Portable market warehouse
    p_mkt = sub.add_parser("market", help="Portföyden bağımsız piyasa veri ambarı export/import")
    mkt_sub = p_mkt.add_subparsers(dest="mkt_cmd", required=True)
    mkt_exp = mkt_sub.add_parser("export", help="Piyasa verilerini Parquet ZIP olarak dışa aktar")
    mkt_exp.add_argument("--output", required=True)
    mkt_exp.add_argument("--tables", default=None)
    mkt_exp.add_argument("--include-watchlist", action="store_true")
    mkt_imp = mkt_sub.add_parser("import", help="Parquet ZIP paketini piyasa ambarına aktar")
    mkt_imp.add_argument("input_zip")
    mkt_imp.add_argument("--mode", choices=("merge", "replace"), default="merge")
    mkt_imp.add_argument("--tables", default=None)

    return parser


def main(argv: list[str] | None = None) -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    raw_args = list(sys.argv[1:] if argv is None else argv)
    if not raw_args:
        raw_args = ["stdio"]
    parser = _build_parser()
    args = parser.parse_args(raw_args)
    cfg = get_settings()
    base_url = (getattr(args, "url", None) or daemon_base_url(cfg.host, cfg.port)).rstrip("/")

    if args.command == "open":
        from fonekstra.desktop.tray import main as desktop_main

        d_args: list[str] = []
        if args.browser:
            d_args.append("--browser")
        if args.background:
            d_args.append("--background")
        desktop_main(d_args)
        return

    if args.command == "service":
        from fonekstra.desktop.autostart import (
            autostart_status,
            create_shortcuts,
            disable_autostart,
            enable_autostart,
        )

        if args.svc_cmd == "install":
            as_res = enable_autostart()
            sc_res = create_shortcuts(desktop=True, app_menu=True)
            _dump({"autostart": as_res, "shortcuts": sc_res})
        elif args.svc_cmd == "uninstall":
            _dump(disable_autostart())
        elif args.svc_cmd == "status":
            from fonekstra.desktop.launcher import is_daemon_healthy

            _dump(
                {
                    "running": is_daemon_healthy(cfg.host, cfg.port),
                    "url": base_url,
                    "mcp_url": f"{base_url}/mcp",
                    "autostart": autostart_status(),
                }
            )
        elif args.svc_cmd == "shortcuts":
            _dump(create_shortcuts(desktop=True, app_menu=True))
        return

    if args.command == "update":
        from fonekstra.desktop.updater import check_for_updates, run_cli_update

        if args.check:
            _dump(check_for_updates(force=True))
        else:
            _dump(run_cli_update())
        return

    if args.command == "mcp":
        from fonekstra.desktop.mcp_clients import (
            list_mcp_clients,
            register_all_detected_clients,
            register_mcp_client,
            unregister_mcp_client,
        )

        mcp_url = f"{base_url}/mcp"
        if args.mcp_cmd == "status":
            _dump({"mcp_url": mcp_url, "clients": list_mcp_clients(mcp_url=mcp_url)})
        elif args.mcp_cmd == "register":
            if args.client == "all":
                _dump(register_all_detected_clients(mcp_url=mcp_url))
            else:
                _dump(register_mcp_client(args.client, mcp_url=mcp_url))
        elif args.mcp_cmd == "unregister":
            _dump(unregister_mcp_client(args.client))
        return

    if args.command == "mcp-config":
        _dump(
            {
                "mcpServers": {
                    "fonekstra": {
                        "url": f"{base_url}/mcp",
                    }
                },
                "stdio_fallback": {
                    "mcpServers": {
                        "fonekstra": {
                            "command": "fonekstra",
                            "args": ["stdio"],
                        }
                    }
                },
            }
        )
        return

    if args.command == "serve":
        import uvicorn

        service = FonekstraService(cfg)
        eff_host = args.host or cfg.host
        eff_port = args.port or cfg.port
        app = create_fonekstra_app(
            service,
            host=eff_host,
            port=eff_port,
            start_sync=not args.no_sync,
            run_warmup=not args.no_warmup,
        )
        logger.info(
            "fonekstra başlatılıyor — Web UI: http://%s:%d/ | MCP: http://%s:%d/mcp",
            eff_host,
            eff_port,
            eff_host,
            eff_port,
        )
        uvicorn.run(app, host=eff_host, port=eff_port, log_level="info")
        return

    if args.command == "stdio":
        if not args.standalone and probe_daemon(base_url) is not None:
            logger.info(
                "Çalışan fonekstra daemon tespit edildi; köprü kuruluyor → %s/mcp", base_url
            )
            run_stdio_bridge(f"{base_url}/mcp")
            return
        with FonekstraService(cfg) as service:
            mcp_server = create_fonekstra_mcp(service)
            # MCP araçları canlı çağrı yapmaz; veriyi arka plan senkronu getirir.
            if cfg.sync_enabled:
                service.market_engine.start_sync()
            mcp_server.run(transport="stdio")
        return

    with FonekstraService(cfg) as service:
        if args.command == "portfolio":
            if args.pf_cmd == "list":
                _dump(service.list_portfolios())
            elif args.pf_cmd == "create":
                _dump(
                    service.create_portfolio(
                        args.name, currency=args.currency, description=args.description
                    )
                )
            elif args.pf_cmd == "summary":
                _dump(
                    service.get_portfolio_summary(
                        args.portfolio,
                        fetch_live=not args.no_live,
                        include_lots=bool(args.lots),
                    )
                )
            elif args.pf_cmd == "compare":
                _dump(
                    service.compare_portfolio_benchmarks(
                        args.portfolio,
                        start_date=args.start,
                        end_date=args.end,
                        refresh=bool(args.refresh),
                    )
                )
            elif args.pf_cmd == "xray":
                _dump(service.get_portfolio_xray(args.portfolio, fetch_live=bool(args.live)))
            elif args.pf_cmd == "ips":
                _dump(service.check_ips_compliance(args.portfolio, fetch_live=bool(args.live)))
        elif args.command == "tx":
            if args.tx_cmd == "add":
                _dump(
                    service.record_transaction(
                        args.portfolio,
                        args.fund,
                        args.type,
                        args.date,
                        args.units,
                        args.price,
                        fee_tl=args.fee,
                        tax_rate_override=args.tax_override,
                        notes=args.notes,
                    )
                )
            elif args.tx_cmd == "list":
                _dump(service.list_transactions(portfolio=args.portfolio, fund_code=args.fund))
            elif args.tx_cmd == "import-csv":
                _dump(
                    service.import_csv(
                        args.path, default_portfolio=args.portfolio, dry_run=bool(args.dry_run)
                    )
                )
            elif args.tx_cmd == "export-csv":
                csv_str = service.export_csv(portfolio=args.portfolio, output_path=args.output)
                if args.output:
                    _dump({"output_path": args.output})
                else:
                    print(csv_str, end="")
        elif args.command == "tax":
            if args.tax_cmd == "rules":
                _dump(service.list_tax_rules(portfolio=args.portfolio))
            elif args.tax_cmd == "override":
                _dump(
                    service.set_tax_override(
                        args.fund_code,
                        args.rate_pct,
                        portfolio=args.portfolio,
                        reason=args.reason,
                    )
                )
        elif args.command == "journal":
            if args.jrn_cmd == "add":
                _dump(
                    service.manage_journal(
                        "add",
                        portfolio=args.portfolio,
                        title=args.title,
                        fund_code=args.fund,
                        decision_type=args.type,
                        rationale=args.rationale,
                    )
                )
            elif args.jrn_cmd == "list":
                _dump(service.manage_journal("list", portfolio=args.portfolio, fund_code=args.fund))
        elif args.command == "market":
            tbls = [t.strip() for t in args.tables.split(",") if t.strip()] if args.tables else None
            if args.mkt_cmd == "export":
                _dump(
                    service.export_market_warehouse(
                        args.output,
                        tables=tbls,
                        include_watchlist=bool(args.include_watchlist),
                    )
                )
            elif args.mkt_cmd == "import":
                _dump(service.import_market_warehouse(args.input_zip, mode=args.mode, tables=tbls))
