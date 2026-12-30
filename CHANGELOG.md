# Değişiklik Günlüğü (Changelog)

Bu proje [Anlamsal Sürümleme (SemVer)](https://semver.org/lang/tr/) standardını izler.

## [0.1.0] — 2026-12-30

İlk kamuya açık yerel masaüstü ve birleşik MCP sürümü.

### Eklenenler
- **Çoklu Portföy & FIFO Stopaj Motoru:** Lot bazlı Brüt/Net K/Z, otomatik stopaj kuralları, fon/portföy özel oranları, satış anında anlık FIFO stopaj ve net ele geçecek tutar önizlemesi.
- **6'lı Kıyaslama Motoru:** Resmi TCMB TÜFE, yerel TL Para Piyasası medyan bileşik endeksi (TL Mevduat), USD/TRY, EUR/TRY, Gram Altın ve BIST 100 ile TWR/XIRR kıyaslaması.
- **Portföy Karnesi ("Kendi Fonun") & Modern X-Ray:** Sağlık skoru, SPK eşdeğer risk, çeşitlendirme kazancı, fon-sepeti özyinelemeli (look-through) sektör/ülke/varlık dağılımı ve modern çakışma gezgini.
- **Security Master v3:** KAP Portföy Dağılım Raporları (PDF) içindeki yerli/yabancı hisse, ETF, devlet/özel sektör tahvili, eurobond, kira sertifikası ve VİOP enstrümanlarının tekilleştirilmesi, kupon/vade/sektör zenginleştirmesi.
- **Fon Piyasası Tarayıcısı & Detay Ekranı:** 2.400+ aktif fon taraması, şeffaf 1–99 skor analizi, yönetici geçmişi, nakit/yatırımcı akışı, önemli KAP bildirimleri ve `Ctrl+K` niyet-öncelikli hızlı arama.
- **70 Araçlı Birleşik MCP Sunucusu:** 34 `fon-mcp` + 36 `fonekstra` aracı (tutar/küsürat bazlı akıllı alış/satış, belirli tarih fiyatı, tek tıkla pozisyon kapatma, simülasyon ve karne araçları dahil).
- **Sıfır Terminal Masaüstü Deneyimi:** Windows (`.exe`), macOS (`.dmg`) ve Linux (`.deb`) paketleyicileri, saat yanında sessiz sistem tepsisi, `--app` uygulama penceresi, kapalı kalınan günleri otomatik tamamlama, işletim sistemi açılışında otomatik başlama ve kurulu YZ araçlarına (Claude Desktop, Claude Code, Antigravity, OpenAI Codex, Cursor, Windsurf, VS Code) otomatik MCP kaydı.
- **Yerel Güvenlik:** İsteğe bağlı `scrypt` + `AES-256-GCM` kasa şifrelemesi ve iptal edilebilir MCP Bearer token yönetimi.
