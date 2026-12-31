# Teknik borç

## TEFAS sınır onarımı (eklendi: 2026-12-31)

`src/fonekstra/_history_edge.py`, 5 yıl sınırında boşluk oluşmuş veritabanlarını bir kez onarır.
Yeni boşluk oluşmasını `_tefas_window.windowed` (kalıcı) önler.

**Kaldırma koşulu:** boşluk oluşmuş veritabanlarında onarım çalışmış olmalı
(`sync_state` içinde `history_edge` kayıtları). Bilinen tek örnekte 2026-12-31'de çalıştı.

**Kaldırılacaklar:**

- `_history_edge.py`
- `_service.py` içindeki `_history_edge.install(...)` ve import'u
- `_local_market.data_status` içindeki `edge_pending` bloğu ve `_history_edge` import'u
- `tests/test_mcp_offline.py` içindeki `repair_history_edge` kullanan testler

## Bölünme düzeltmesinin fon-mcp analizlerine yamayla bağlanması

`src/fonekstra/_splits.py`, `fon_mcp.tools.analytics.db` nesnesini sarmalayıp sorgulardaki
`price_cache` adını `price_adj` ile değiştiriyor. Kalıcı çözüm bölünme tespitini `fon-mcp`
içine taşımaktır; taşınınca `_AdjustedCursor`, `_AdjustedDb`, `_hook_schema`, `_hook_writes`
ve `install` silinir (ikisi de `fon_mcp._db` fonksiyonlarını yamalıyor).

