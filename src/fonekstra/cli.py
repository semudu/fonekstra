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
