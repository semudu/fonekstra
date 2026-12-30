<p align="center">
  <img src="docs/logo.svg" alt="fonekstra logo" width="88" height="88" />
</p>

<h1 align="center">fonekstra</h1>

<p align="center">
  <strong>100% local-first, open-source, AI-native (MCP) portfolio tracker & analytics suite for Turkish investment funds (TEFAS / BEFAS / KAP).</strong>
</p>

<p align="center">
  <a href="README.md">🇹🇷 Türkçe</a> · <strong>🇬🇧 English</strong> · <a href="DISCLAIMER.md">⚖️ Disclaimer</a> · <a href="PRIVACY.md">🔒 Privacy</a> · <a href="CONTRIBUTING.md">🤝 Contributing</a>
</p>

---

## Highlights

- **100% Local & Private:** Personal ledgers live strictly on your machine (`~/.fonekstra/portfolio.sqlite`, optionally encrypted at rest with `scrypt` + `AES-256-GCM`). Public market caches stay separated in `market.duckdb`. Zero cloud, zero accounts, zero telemetry.
- **Zero-Terminal Cross-Platform Desktop Experience:** Native installers for **Windows (`.exe`)**, **macOS (`.dmg`)**, and **Linux (`.deb`)** with a silent system-tray daemon, frameless `--app` desktop window, OS login autostart, and automatic silent catch-up of missed business days after offline periods.
- **70-Tool Unified MCP Server (`http://127.0.0.1:8780/mcp`):** Built on [`fon-mcp`](https://github.com/semudu/fon-mcp). Automatically discovers and registers with installed AI tools (**Claude Desktop, Claude Code, Antigravity, OpenAI Codex, Cursor, Windsurf, VS Code**) with 1-click management in Settings.
- **FIFO Tax (Stopaj) & 6-Way Benchmarks:** Lot-level Gross/Net P&L, XIRR, TWR, Real CPI, TRY Deposit index, USD/TRY, EUR/TRY, Gram Gold, and BIST 100.
- **Portfolio-as-a-Fund Scorecard & Look-Through X-Ray:** Recursive KAP PDF holdings breakdown (including fund-of-funds look-through), overlap radar, Security Master enrichment (stocks, ETFs, Eurobonds, government/corporate bonds with coupon & maturity), and 2,400+ fund screener.

![Dashboard](docs/screenshots/dashboard.png)

## Installation

Download the latest native installer from **[GitHub Releases](https://github.com/semudu/fonekstra/releases/latest)** (Windows `.exe`, macOS `.dmg`, Linux `.deb`), or install via `uv`:

```sh
# macOS / Linux
curl -fsSL https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.sh | sh

# Windows (PowerShell)
irm https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.ps1 | iex
```

## Open-Source Ecosystem

Built on top of three standalone open-source Python packages:

- **[`fon-mcp`](https://github.com/semudu/fon-mcp)** — Local DuckDB market warehouse, background catch-up sync, KAP PDF parser, and 34-tool core MCP server.
- **[`tefas-client`](https://github.com/semudu/tefas-client)** — Python client for public TEFAS / BEFAS prices, asset allocations, risk levels, and settlement details.
- **[`kap-client`](https://github.com/semudu/kap-client)** — Python client for public KAP fund profiles, disclosures, portfolio managers, and PDR attachments.

## Legal & License

Not investment advice. No market data is hosted or redistributed; all public data is fetched directly by the user's device from official sources. Licensed under the [MIT License](LICENSE).
