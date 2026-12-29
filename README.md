# fonekstra

**🇬🇧 English** | [🇹🇷 Türkçe](README.tr.md)

**fonekstra** is a local-first Turkish investment fund multi-portfolio tracker, FIFO withholding tax (stopaj) & Brüt/Net P&L engine, 5-way benchmark comparator (Real CPI, USD, EUR, Gram Gold, BIST 100), X-Ray overlap analyzer, IPS strategy checker, and unified MCP server built on top of [`fon-mcp`](https://github.com/semudu/fon-mcp).

## Architecture (Faz 1)

- **`portfolio.sqlite`** (personal, private): multi-portfolio ledger, `BUY`/`SELL` transactions, FIFO lots, editable `tax_rules` + per-fund/portfolio/lot stopaj overrides, IPS strategy rules, decision journal, and cached benchmark series.
- **`market.duckdb`** (public, reusable): embedded `fon-mcp` market warehouse — TEFAS/BEFAS prices, allocations, KAP profiles, parsed portfolio PDFs, and realized TER. Freely exportable/importable as ZSTD Parquet ZIP independently of your portfolio (`fonekstra market export|import`).
- **Unified MCP Server (`50` tools):** 34 `fon-mcp` market intelligence tools + 16 `fonekstra` personal portfolio/strategy/tax/X-Ray/journal/CSV/alert tools on one `FastMCP` instance.

## Quick Start

```bash
uv sync --extra dev

# CLI usage
uv run fonekstra portfolio create "Ana Portföy"
uv run fonekstra tx import-csv transactions.csv --portfolio "Ana Portföy"
uv run fonekstra portfolio summary --portfolio "Ana Portföy"
uv run fonekstra portfolio compare --portfolio "Ana Portföy" --refresh
uv run fonekstra portfolio xray --portfolio "Ana Portföy" --live

# Unified Streamable HTTP MCP daemon (127.0.0.1:8780/mcp)
uv run fonekstra serve

# stdio MCP (auto-bridges to running daemon)
uv run fonekstra stdio

# Export/import public market database (zero personal data)
uv run fonekstra market export --output market-backup.zip
uv run fonekstra market import market-backup.zip --mode merge
```

## License

MIT
