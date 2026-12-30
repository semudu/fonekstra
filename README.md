<p align="center">
  <img src="docs/logo.svg" alt="fonekstra logosu" width="96" height="96" />
</p>

<h1 align="center">fonekstra</h1>

<p align="center">
  <strong>%100 yerel, açık kaynaklı ve yapay zeka (MCP) entegreli Türk yatırım fonu portföy takip ve analiz uygulaması.</strong>
</p>

<p align="center">
  <strong>🇹🇷 Türkçe</strong> · <a href="README.en.md">🇬🇧 English</a> · <a href="DISCLAIMER.md">⚖️ Yasal Uyarı</a> · <a href="PRIVACY.md">🔒 Gizlilik</a> · <a href="CONTRIBUTING.md">🤝 Katkıda Bulun</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/Lisans-MIT-0d9488?style=flat-square" alt="MIT Lisansı" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-334155?style=flat-square" alt="Platformlar" />
  <img src="https://img.shields.io/badge/MCP-70%20Ara%C3%A7%20%7C%204%20Prompt-6366f1?style=flat-square" alt="MCP" />
  <img src="https://img.shields.io/badge/Gizlilik-%25100%20Yerel%20%7C%20S%C4%B1f%C4%B1r%20Telemetri-10b981?style=flat-square" alt="Gizlilik" />
  <img src="https://img.shields.io/badge/Python-3.10--3.13-0284c7?style=flat-square" alt="Python" />
</p>

---

**fonekstra**, TEFAS/BEFAS ve KAP verilerini doğrudan kendi bilgisayarında işleyen, bulut veya hesap gerektirmeyen modern bir fon portföy takip, X-Ray analiz ve **Model Context Protocol (MCP)** platformudur.

- **Verin sende kalır:** Kişisel portföy kayıtların (`portfolio.sqlite`) ve kamuya açık piyasa önbelleğin (`market.duckdb`) yalnızca kendi diskinde tutulur. İstersen kişisel veritabanını tek tıkla **AES-256-GCM** ile şifreleyebilirsin.
- **Arka planda sessizce çalışır:** Saat yanında küçük bir sistem tepsisi ikonuyla durur. Bilgisayarın günlerce kapalı kalsa bile tekrar açıldığında eksik günlerin TEFAS fiyatlarını, varlık dağılımlarını ve piyasa göstergelerini sessizce tamamlar.
- **Yapay zeka ile doğrudan konuşur:** Uygulama açık olduğu sürece yerel MCP sunucusu (`http://127.0.0.1:8780/mcp`) hazırdır. **Claude Desktop, Claude Code, Antigravity, OpenAI Codex, Cursor, Windsurf ve VS Code** kurulumda veya Ayarlar'dan tek tıkla bağlanır.

---

## Örnek Ekran Görüntüleri

> Aşağıdaki tüm ekran görüntüleri sentetik *"Örnek Portföy"* verisiyle oluşturulmuştur.

### Portföy Genel Bakış & 6'lı Kıyaslama (TWR, TÜFE, TL Mevduat, USD, EUR, Altın, BIST 100)
![Portföy Genel Bakış](docs/screenshots/dashboard.png)

### Portföy Karnesi ("Kendi Fonun") & Modern X-Ray
![Portföy Karnesi ve X-Ray](docs/screenshots/scorecard.png)

### Fon Piyasası Tarayıcısı (2.400+ Aktif TEFAS / BEFAS Fonu)
![Fon Piyasası Tarayıcısı](docs/screenshots/screener.png)

### Fon Detay Sayfası (Şeffaf Puan Analizi, Performans Karnesi, KAP İçerik & Nakit Akışı)
![Fon Detay Sayfası](docs/screenshots/fund-detail.png)

---

## Kurulum (Terminalsiz — Son Kullanıcılar İçin)

En güncel kurulum paketlerini **[GitHub Releases](https://github.com/semudu/fonekstra/releases/latest)** sayfasından indir:

| İşletim Sistemi | Kurulum Dosyası | Kurulum Adımı |
|---|---|---|
| **Windows (64-bit)** | `Fonekstra-<sürüm>-Windows-Setup-x64.exe` | Çift tıkla → **İleri → Kur** (yönetici izni istemez; masaüstü kısayolu, açılışta arka plan ve kurulu YZ araçlarına otomatik MCP kaydı dahildir). |
| **macOS (Apple Silicon)** | `Fonekstra-<sürüm>-macOS-arm64.dmg` | `.dmg` dosyasını aç → **Fonekstra.app**'i `Applications` klasörüne sürükle ve aç. |
| **Linux (Ubuntu / Debian / Mint)** | `Fonekstra-<sürüm>-Linux-amd64.deb` | Çift tıkla (Yazılım Merkezi ile kur) ve uygulama menüsünden **Fonekstra**'yı aç. |

> [!NOTE]
> Açık kaynak ve ücretsiz bir proje olduğu için ilk kurulumda Windows SmartScreen veya macOS Gatekeeper *"Tanınmayan geliştirici"* uyarısı gösterebilir. Windows'ta **Ek bilgi → Yine de çalıştır**, macOS'ta **Sistem Ayarları → Gizlilik ve Güvenlik → Yine de Aç** adımıyla güvenle başlatabilirsin. Tüm derlemeler açık kaynak kodundan doğrudan [GitHub Actions](.github/workflows/release.yml) üzerinde üretilir ve `SHA256SUMS.txt` ile doğrulanabilir.

### Alternatif: Tek Satır Kurulum (`uv` ile — Power User / Geliştirici)

**Windows (PowerShell):**
```powershell
irm https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.ps1 | iex
```

**macOS & Linux:**
```sh
curl -fsSL https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.sh | sh
```

---

## Öne Çıkan Özellikler

### Portföy, Vergi (FIFO Stopaj) & Kıyaslama
- **Çoklu Portföy & Brüt / Net Görünüm:** Birden fazla portföyü ayrı ayrı veya *"Tüm Portföyler"* altında tek tıkla izle.
- **Lot Bazlı FIFO Stopaj Motoru:** Fon sınıfına, alış tarihine ve özel kurallara göre otomatik stopaj tahmini; satış anında **Brüt Tutar, Tahmini Stopaj ve Net Ele Geçecek Tutar** önizlemesi.
- **Hızlı İşlem Modalı & CSV İçe/Dışa Aktarım:** Seçilen tarihin TEFAS fiyatı otomatik dolar; tutar girildiğinde tam pay adedi ve kalan küsürat hesaplanır. Portföyde bir fona tıklayarak **Alış Ekle**, **Satış Ekle** veya tek tıkla **Pozisyonu Kapat** yapabilirsin.
- **6'lı Kıyaslama:** Zaman ağırlıklı getiri (TWR), yıllıklandırılmış getiri (XIRR) ve portföy eğrisini resmi **TÜFE (Enflasyon)**, **TL Mevduat** (yerel para piyasası medyan bileşik endeksi), **USD/TRY**, **EUR/TRY**, **Gram Altın** ve **BIST 100** ile karşılaştır.

### Portföy Karnesi ("Kendi Fonun") & X-Ray
- **Sağlık Skoru & SPK Eşdeğer Risk (1–7):** Portföyünü tek bir fonmuş gibi puanlar; çeşitlendirme kazancını, Sharpe/Sortino oranlarını, maksimum düşüşü (Max DD), ağırlıklı yönetim ücretini ve valör hızını hesaplar.
- **Derinlemesine İçerik & Çakışma (Look-Through X-Ray):** Fonların KAP Portföy Dağılım Raporları (PDF) ayrıştırılarak fon sepeti fonlarının içindeki alt fonlara kadar inilir; hisse, sektör, ülke, tahvil/eurobond kupon & vade bilgileri ve fonlar arası çakışma oranları ortaya çıkarılır.

### Fon Piyasası, Yöneticiler & Simülasyonlar
- **2.400+ Fon Tarayıcısı:** Kategori, risk (1–7), stopaj, büyüklük, yatırımcı sayısı, 1A–5Y getiri, volatilite ve şeffaf 1–99 kalite skoru ile milisaniyeler içinde filtreleme.
- **Hızlı Arama (`Ctrl+K`):** Bir fon, hisse (`THYAO`, `NVDA`), tahvil veya ISIN arattığında önce ilgili varlığı, hemen altında o varlığı portföyünde taşıyan fonları ağırlık `%` bilgisiyle listeler.
- **Portföy Yöneticileri & KAP Bildirimleri:** Yöneticilerin yönettiği tüm fonların performans geçmişi; portföy ve takip listesindeki fonların önemli KAP bildirimleri için anlık bildirim akışı.
- **Simülasyon Araçları:** Yatırım hesaplayıcı (O gün alsaydım?), düzenli yatırım (DCA), geçmiş test (Backtest), korelasyon/benzer fonlar ve enflasyon arındırılmış reel getiri.

---

## Yapay Zeka (MCP) Entegrasyonu — 70 Araç & 4 CIO Promptu

`fonekstra` açık olduğu sürece yerel **`http://127.0.0.1:8780/mcp`** adresinde 70 araçlı birleşik MCP sunucusu çalışır (34 `fon-mcp` piyasa aracı + 36 `fonekstra` kişisel portföy/analiz/işlem aracı).

### Otomatik Bağlantı
Kurulum sırasında veya **Ayarlar → Güvenlik & MCP → Kurulu Yapay Zeka Araçları** bölümünden tek tıkla aşağıdaki araçlara güvenle eklenir (mevcut ayarlarına dokunmaz, ilk düzenleme öncesi `.fonekstra.bak` yedeği alır):

- **Claude Desktop** · **Claude Code** · **Antigravity** · **OpenAI Codex** · **Cursor** · **Windsurf** · **VS Code**

### Yapay Zekaya Söyleyebileceğin Örnekler
- *"100 bin TL'lik AFT al, kaç tam pay edildiğini ve kalan küsüratı yaz."*
- *"28 Aralık fiyatından 50 bin TL'lik TKM alış işlemini kaydet."*
- *"AFT pozisyonumu bugünkü fiyattan komple kapat."*
- *"Portföyümün son 1 yılda TL Mevduat ve TÜFE karşısındaki net performansını ve çakışan fonlarımı analiz et."*
- *"İçinde NVDA ve ABD teknoloji hisseleri taşıyan, riski 6'yı geçmeyen en yüksek Sharpe'lı 5 fonu bul ve kıyasla."*

---

## Mimari & Gizlilik

```
~/.fonekstra/
├── portfolio.sqlite       # Kişisel portföy, işlemler, stopaj kuralları, limitler (isteğe bağlı AES-256-GCM .enc)
├── market.duckdb          # Kamuya açık TEFAS/KAP piyasa önbelleği (kişisel veri içermez)
└── logs/fonekstra.log     # Dönen sistem günlüğü (max 2 MB × 3)
```

- **Sıfır barındırılan piyasa verisi:** Bu depo ve sürüm paketleri hiçbir piyasa verisi barındırmaz; tüm veriler kullanıcının kendi cihazından doğrudan resmi kamuya açık kaynaklardan (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr`) çekilir.
- **Sıfır telemetri:** Hiçbir analitik, kullanım verisi veya portföy bilgisi dışarı gönderilmez.
- Detaylar için [PRIVACY.md](PRIVACY.md), [SECURITY.md](SECURITY.md) ve [DISCLAIMER.md](DISCLAIMER.md) belgelerine göz atabilirsin.

---

## Geliştirici Kurulumu

```bash
git clone https://github.com/semudu/fonekstra.git
cd fonekstra

# Python bağımlılıkları (uv)
uv sync --extra dev

# React arayüz derlemesi
cd web && pnpm install && pnpm run build && cd ..

# Testler ve lint
uv run ruff check src tests scripts
uv run pytest -q

# Masaüstü sistem tepsisi modu (veya CLI sunucu: uv run fonekstra serve)
uv run fonekstra open
```

---

## Yasal Uyarı

`fonekstra` **yatırım tavsiyesi vermez**. Gösterilen tüm getiri, skor, stopaj ve analizler yalnızca kullanıcının kendi kayıtları ve kamuya açık veriler üzerinden hesaplanan bilgilendirme amaçlı tahminlerdir. Ayrıntılar için [DISCLAIMER.md](DISCLAIMER.md) dosyasını okuyunuz.

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında açık kaynak olarak sunulmaktadır.
