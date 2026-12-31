# Değişiklik Günlüğü (Changelog)

Bu proje [Anlamsal Sürümleme (SemVer)](https://semver.org/lang/tr/) standardını izler.

## [Unreleased]

### Düzeltildi
- Fon detayında eski bir portföy raporu seçilince sektör, ülke ve tür yoğunlaşması da o rapora göre güncelleniyor.
- Okunan KAP bildirimleri yeniden "yeni" görünmüyor: sonradan inen eski bildirimler okunmuş sayılıyor.
- Fon detayında son KAP bildirimleri portföy içeriğinin altında.
- Hızlı arama, "içeren fonlar" indeksi kurulurken "Aranıyor…" durumunda takılmıyor.
- Birim pay bölünmesi yaşayan fonlarda getiri, risk ve grafikler düzeltilmiş fiyattan hesaplanıyor.
  Sıçramalar arka planda KAP duyurusuyla doğrulanıyor: bildirim metni, PDF eki veya taranmış
  sayfa (Windows OCR, macOS Vision, Linux'ta kuruluysa Tesseract) kurallarla okunuyor. Doğrulanamayanlardan yalnızca 10'un kuvvetiyle tam
  örtüşen kalıp uygulanıyor, diğerleri uyarı olarak gösteriliyor.
- Bölünme öncesi işlemler portföy hesaplarında güncel pay birimine çevriliyor; kayıtlar değişmiyor.
- Pay kalmamış günlerdeki yer tutucu fiyatlar getiri hesaplarına girmiyor.
- KAP'a giden tüm istekler tek kuyrukta: arka plan işleri 5 sn arayla ilerliyor, KAP bağlantıyı
  kesince birlikte geri çekiliyor (30 sn'den en fazla 5 dk'ya).
- `fon-mcp` 0.4.0'a geçildi: izleme listesinin KAP bildirimleri artık fon bazında çekiliyor.
- Sol panel daraltılabiliyor; portföy tablosunda günlük getiri sütunu ve Sade/Detaylı görünüm.
- Pozisyon panelinde ilk alıştan itibaren alım-satım işaretli, kıyaslı grafik.
- Okunan bildirimler uygulama veritabanında saklanıyor; bildirim penceresi kapanınca görülenler okunmuş sayılıyor.
- Veri akışı çekmecesi geçmiş çekimini fon türü bazında gösteriyor (bir tür dolu olunca hepsi %100 görünmüyor).
- Arka plan sorguları TEFAS 5 yıl sınırına kırpılıyor; sınırdaki parçada kaybolan günler tamamlanıyor; kaynaktan eski bir aralık istendiğinde `data_status.complete` artık `false`.

### Changed
- MCP araçları yalnızca yerel veritabanından yanıt verir; canlı TEFAS/KAP çağrısı yapılmaz, eksik veri `data_status` / uyarı ile bildirilir.
- `get_fund_price_history` uzun aralıkları seyreltir (varsayılan en fazla 120 nokta).
- Varsayılan `sync_backfill_days` 365 → 1825.

### Fixed
- Uzun dönemli fiyat geçmişi isteklerinde zaman aşımı ve aşırı büyük yanıt.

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
