# Katkıda Bulunma Rehberi

`fonekstra` açık kaynak topluluğuna hoş geldin! Hata bildirimi, özellik önerisi, dokümantasyon iyileştirmesi veya kod katkısı (Pull Request) göndermekten çekinme.

## Temel İlkelerimiz

1. **%100 Yerel & Sıfır Barındırılan Veri:** Depoya, testlere veya sürüm paketlerine hiçbir canlı/kişisel portföy verisi ya da barındırılan TEFAS/KAP veri seti eklenmez. Tüm veriler kullanıcının cihazında yerel olarak çekilir.
2. **Sıfır Telemetri:** Üçüncü taraf izleyici, analitik veya kullanıcı verisi gönderen çağrılar kabul edilmez.
3. **Resmi Kaynaklara Saygı:** TEFAS ve KAP istekleri her zaman merkezi hız sınırlayıcıdan (`tefas_limiter` / `kap_limiter`) geçmelidir.
4. **Temiz ve Okunabilir Kod:** Python tarafında `ruff` standartları, frontend tarafında sıkı TypeScript (`tsc --noEmit`) zorunludur.

## Yerel Geliştirme Ortamı

```bash
git clone https://github.com/semudu/fonekstra.git
cd fonekstra

# Python ortamı (uv)
uv sync --extra dev

# Frontend bağımlılıkları (pnpm)
cd web
pnpm install
pnpm run build
cd ..
```

### Geliştirme Sırasında Çalıştırma
- **Backend + MCP:** `uv run fonekstra serve --port 8780 --no-warmup`
- **Frontend (Hot Reload):** `cd web && pnpm run dev` (otomatik olarak `127.0.0.1:8780` proxy'ler)
- **Masaüstü Sistem Tepsisi:** `uv run fonekstra open`

## PR Açmadan Önce Kontrol Listesi

```bash
# 1. Python lint
uv run ruff check src tests scripts

# 2. Tüm Python testleri (yalıtılmış tmp_path veritabanlarıyla)
uv run pytest -q

# 3. TypeScript tip kontrolü & üretim derlemesi
cd web && pnpm run build
```

- Testlerde asla `~/.fonekstra/` içindeki gerçek kullanıcı veritabanına dokunma; her zaman `tmp_path` kullan.
- Yeni bir UI metni ekliyorsan Türkçe doğal ifadeler kullan (**Alış / Satış**).
- Pull Request açıklamasında neyi neden değiştirdiğini ve nasıl test ettiğini kısaca belirt.
