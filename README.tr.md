# fonekstra

[🇬🇧 English](README.md) | **🇹🇷 Türkçe**

**fonekstra**, [`fon-mcp`](https://github.com/semudu/fon-mcp) üzerine kurulu yerel öncelikli (local-first) bir Türk yatırım fonu **çoklu portföy takipçisi**, **FIFO lot stopaj / Brüt-Net K/Z motoru**, **5'li kıyaslayıcı** (Reel TÜFE, USD, EUR, Gram Altın, BIST 100), **X-Ray çakışma analizi**, **IPS strateji kontrolü** ve **birleşik MCP sunucusudur**.

## Mimari (Faz 1)

- **`portfolio.sqlite`** (kişisel, gizli): çoklu portföyler, `BUY`/`SELL` işlemleri, FIFO lotlar, düzenlenebilir `tax_rules` + fon/portföy/işlem özel stopaj override'ları, IPS strateji kuralları, karar günlüğü ve benchmark serileri.
- **`market.duckdb`** (herkese açık, taşınabilir): gömülü `fon-mcp` piyasa veri ambarı — TEFAS/BEFAS fiyatlar, dağılımlar, KAP profilleri, ayrıştırılmış portföy PDF'leri ve gerçekleşen TER. Portföyden tamamen bağımsız olarak ZSTD Parquet ZIP şeklinde dışa/içe aktarılabilir (`fonekstra market export|import`).
- **Birleşik MCP Sunucusu (`50` araç):** Aynı `FastMCP` üzerinde 34 `fon-mcp` piyasa aracı + 16 `fonekstra` kişisel portföy/strateji/stopaj/X-Ray/günlük/CSV/uyarı aracı.

## Hızlı Başlangıç

```bash
uv sync --extra dev

# CLI kullanımı
uv run fonekstra portfolio create "Ana Portföy"
uv run fonekstra tx import-csv islemler.csv --portfolio "Ana Portföy"
uv run fonekstra portfolio summary --portfolio "Ana Portföy"
uv run fonekstra portfolio compare --portfolio "Ana Portföy" --refresh
uv run fonekstra portfolio xray --portfolio "Ana Portföy" --live

# Birleşik Streamable HTTP MCP daemon (127.0.0.1:8780/mcp)
uv run fonekstra serve

# stdio MCP (daemon açıksa otomatik köprü kurar)
uv run fonekstra stdio

# Portföyden bağımsız piyasa veri ambarı dışa/içe aktarım
uv run fonekstra market export --output market-backup.zip
uv run fonekstra market import market-backup.zip --mode merge
```

## Lisans

MIT
