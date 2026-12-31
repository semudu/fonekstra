<p align="center">
  <img src="docs/logo.svg" alt="fonekstra logosu" width="96" height="96" />
</p>

<h1 align="center">fonekstra</h1>

<p align="center">
  <strong>%100 yerel, açık kaynaklı ve yapay zeka (MCP) entegreli Türk yatırım fonu portföy takip ve X-Ray analiz platformu.</strong>
</p>

<p align="center">
  <a href="https://semudu.github.io/fonekstra/"><strong>🌐 Tanıtım Sayfası</strong></a> ·
  <a href="https://github.com/semudu/fonekstra/releases/latest"><strong>⬇️ İndir (Win/Mac/Linux)</strong></a> ·
  <a href="README.en.md">🇬🇧 English</a> ·
  <a href="DISCLAIMER.md">⚖️ Yasal Uyarı</a> ·
  <a href="PRIVACY.md">🔒 Gizlilik</a> ·
  <a href="CONTRIBUTING.md">🤝 Katkıda Bulun</a>
</p>

<p align="center">
  <a href="LICENSE"><img src="https://img.shields.io/badge/Lisans-MIT-0d9488?style=flat-square" alt="MIT Lisansı" /></a>
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-334155?style=flat-square" alt="Platformlar" />
  <img src="https://img.shields.io/badge/MCP-70%20Ara%C3%A7%20%7C%204%20CIO%20Promptu-6366f1?style=flat-square" alt="MCP" />
  <img src="https://img.shields.io/badge/Gizlilik-%25100%20Yerel%20%7C%20AES--256--GCM-10b981?style=flat-square" alt="Gizlilik" />
  <img src="https://img.shields.io/badge/Veri%20Motoru-SQLite%20%2B%20DuckDB-0284c7?style=flat-square" alt="Veri Motoru" />
</p>

---

**fonekstra**, TEFAS/BEFAS ve KAP verilerini doğrudan kendi bilgisayarında işleyen, bulut veya hesap gerektirmeyen modern bir yatırım fonu uygulaması ve **Model Context Protocol (MCP)** sunucusudur.

- **Verin tamamen sende kalır:** Kişisel portföy kayıtların (`portfolio.sqlite`) ve kamuya açık piyasa önbelleğin (`market.duckdb`) yalnızca kendi bilgisayarında tutulur; istersen kişisel veritabanını tek tıkla **AES-256-GCM** ile şifreleyebilirsin.
- **Arka planda sessizce çalışır:** Saat yanında küçük bir sistem tepsisi ikonuyla durur. Bilgisayar günlerce kapalı kalsa bile tekrar açıldığında eksik günlerin TEFAS fiyatlarını, dağılımlarını ve piyasa göstergelerini sessizce tamamlar.
- **Yapay zekâ araçlarınla doğrudan konuşur:** Uygulama açık olduğu sürece yerel MCP sunucusu (`http://127.0.0.1:8780/mcp`) aktiftir. **Claude Desktop, Claude Code, Antigravity, OpenAI Codex, Cursor, Windsurf ve VS Code** kurulumda veya Ayarlar'dan tek tıkla bağlanır.

> Aşağıdaki tüm ekran görüntüleri kişisel veriden tamamen arındırılmış sentetik *"Örnek Portföy"* verisiyle oluşturulmuştur.

---

## 1. Portföy Yönetimi, FIFO Stopaj & 6'lı Kıyaslama

- **Çoklu Portföy & Brüt / Net Görünüm:** Birden fazla portföyü ayrı ayrı veya *"Tüm Portföyler"* altında tek bakışta izle; portföy bazlı limitler (IPS kuralları) tanımla.
- **Lot Bazlı FIFO Stopaj Motoru:** Fon sınıfına, alış tarihine ve özel kurallara göre otomatik stopaj tahmini; satış modalında **Brüt Tutar, Tahmini Stopaj ve Net Ele Geçecek Tutar** anlık hesaplanır.
- **Akıllı Alış / Satış / Pozisyon Kapatma:** Seçilen tarihin TEFAS fiyatı otomatik dolar; tutar girildiğinde tam pay adedi ve kalan küsürat hesaplanır. Herhangi bir pozisyona tıklayarak **Alış Ekle**, **Satış Ekle** veya tek tıkla **Pozisyonu Kapat** yapabilirsin.
- **6'lı Makro Kıyaslama:** Zaman ağırlıklı getiri (TWR) ve yıllıklandırılmış getiri (XIRR) eğrini resmi **TÜFE (Enflasyon)**, **TL Mevduat** (yerel para piyasası medyan bileşik endeksi), **USD/TRY**, **EUR/TRY**, **Gram Altın** ve **BIST 100** ile karşılaştır.

![Portföy Genel Bakış ve 6'lı Kıyaslama](docs/screenshots/dashboard.png)

---

## 2. Portföy Karnesi ("Kendi Fonun") & Dolaylı X-Ray

Portföyünü kendi başına bir yatırım fonuymuş gibi puanlar ve fonların içindeki gerçek varlıkları birleştirerek gizli yoğunlaşmaları ortaya çıkarır:

- **Sağlık Skoru & SPK Eşdeğer Risk (1–7):** Çeşitlendirme kazancı, Sharpe/Sortino oranları, maksimum düşüş (Max DD), ağırlıklı yönetim ücreti (TER), stopaj muafiyet oranı ve ortalama nakde dönüş hızı (valör).
- **Dolaylı Sektör, Ülke, Varlık & Enstrüman Dağılımı:** Fon sepeti fonlarının içindeki alt fonlara kadar özyinelemeli (look-through) inerek gerçek sektör ve hisse/tahvil ağırlıklarını birleştirir.
- **Modern Çakışma Gezgini (X-Ray):** Yalnızca gerçekten örtüşen fon çiftlerini ve ortak taşıdıkları enstrümanları sade, kolay okunur bir arayüzle gösterir.

![Portföy Karnesi ve Sağlık Skoru](docs/screenshots/scorecard.png)

![Portföy Sektör Dağılımı, En Büyük Gerçek Enstrümanlar ve X-Ray Çakışma](docs/screenshots/xray-sectors.png)

---

## 3. Fon Piyasası Tarayıcısı & Fon Detayları

- **2.400+ Aktif TEFAS / BEFAS Fonu:** Kategori, kurucu, risk (1–7), stopaj, büyüklük, yatırımcı sayısı, 1A–5Y getiri, volatilite ve şeffaf **1–99 kalite skoru** ile milisaniyeler içinde filtreleme ve CSV dışa aktarım.
- **Şeffaf Puan Analizi & Performans Karnesi:** Her fonun listede aldığı puanın bileşenleri (*Kategori Farkı, Risk-Ayarlı Verim, Düşüş Dayanımı*), Sharpe/Sortino oranları, *"1 Yılda Neyi Geçti?"* rozetleri, takvim yılı getirileri, nakit/yatırımcı akışı ve portföy yöneticisi geçmişi.
- **KAP Portföy İçeriği (Aylık Geçmiş & Enstrüman Eşleştirme):** Fonların KAP Portföy Dağılım Raporları (PDF) otomatik ayrıştırılır; ham PDF diskte şişkinlik yaratmadan silinir, yalnızca dijitalleştirilmiş veriler saklanır. Security Master motoru yerli/yabancı hisse, ETF, devlet tahvili (DİBS), özel sektör tahvili, eurobond ve kira sertifikalarını tekilleştirir; sektör, kupon oranı ve vade bilgilerini çıkarır.

![Fon Piyasası Tarayıcısı](docs/screenshots/screener.png)

![Fon Detayı, Puan Analizi ve Performans Karnesi](docs/screenshots/fund-detail.png)

![Fon KAP Portföy İçeriği ve Sektör Yoğunlaşması](docs/screenshots/fund-holdings.png)

---

## 4. Hızlı Arama (`Ctrl+K`) & Sektör / İçerik Bazlı Detaylı Keşif

- **Niyet Odaklı Hızlı Arama (`Ctrl+K`):** Bir fon kodu (`AFT`), hisse (`NVDA`, `THYAO`), tahvil veya ISIN arattığında önce doğrudan eşleşen varlığı, hemen altında ise o varlığı portföyünde taşıyan fonları ağırlık `%` bilgisiyle listeler.
- **Sektör, Ülke & Varlık Türü Keşfi:** *"İçinde en az %5 oranında ABD Teknoloji veya Eurobond taşıyan fonlar hangileri?"* sorusunu tek tıkla yanıtlayan detaylı içerik tarayıcısı.

![Ctrl+K Hızlı Arama — NVDA ve Taşıyan Fonlar](docs/screenshots/quick-search.png)

![Sektör, Ülke ve İçerik Bazlı Detaylı Fon Keşfi](docs/screenshots/exposure-search.png)

---

## 5. Şeffaf Arka Plan Veri Akışı & Kapalı Kalınan Günleri Tamamlama

Her kaynağın ne kadarının indirildiği, gerçek hızı ve düzenli takip sıklığı tek bir şeffaf çekmeceden izlenir; kullanıcı arayüzde gezinirken arka plan işleri otomatik olarak önceliği kullanıcıya bırakır:

- **Kapalı Kalınan Günleri Sessizce Tamamlama:** Uygulama günlerce kapalı kalıp tekrar açıldığında eksik kalan tüm iş günlerinin TEFAS fiyat, varlık dağılımı ve makro göstergelerini arka planda otomatik tamamlar.
- **Ayarlanabilir Sıklıklar:** Gün içi TEFAS fiyat tarama aralığı (07:00–19:00), KAP bildirim kontrolü, haftalık/aylık PDR PDF taraması ve enstrüman eşleştirme sıklıkları Ayarlar'dan özelleştirilebilir.
- **Sıfır PDF Şişkinliği:** KAP raporları ayrıştırıldıktan hemen sonra geçici PDF dosyaları silinir; yalnızca yapılandırılmış veriler kompakt DuckDB tablolarında tutulur.

![Canlı Veri Akışı, İlerleme Çubukları ve Düzenli Takip Monitörleri](docs/screenshots/activity-drawer.png)

---

## 6. Yapay Zekâ (MCP) Entegrasyonu — 70 Araç & Tek Tıkla Bağlantı

`fonekstra` açık olduğu sürece yerel **`http://127.0.0.1:8780/mcp`** adresinde **70 araçlı** (34 `fon-mcp` piyasa aracı + 36 `fonekstra` portföy/analiz/işlem aracı) ve **4 CIO promptlu** birleşik MCP sunucusu çalışır.

### Kurulu YZ Araçlarına Otomatik Bağlantı
Kurulum sırasında veya **Ayarlar → Güvenlik & MCP** ekranından tek tıkla cihazında kurulu araçlara güvenle eklenir (mevcut ayarlarına dokunmaz, ilk değişiklik öncesi `.fonekstra.bak` yedeği alır):

`Claude Desktop` · `Claude Code` · `Antigravity` · `OpenAI Codex` · `Cursor` · `Windsurf` · `VS Code`

### Yapay Zekâya Söyleyebileceğin Örnekler
- *"100 bin TL'lik AFT al, kaç tam pay edildiğini ve kalan küsüratı yaz."*
- *"28 Aralık fiyatından 50 bin TL'lik TKM alış işlemini kaydet."*
- *"AFT pozisyonumu bugünkü fiyattan komple kapat."*
- *"Portföyümün son 1 yılda TL Mevduat ve TÜFE karşısındaki net performansını ve çakışan fonlarımı analiz et."*
- *"İçinde NVDA ve ABD teknoloji hisseleri taşıyan, riski 6'yı geçmeyen en yüksek Sharpe'lı 5 fonu bul ve karşılaştır."*

---

## 7. Simülasyonlar, Güvenlik & Gizlilik

- **Simülasyon Araçları:** *"O gün alsaydım?"* (tek seferlik yatırım), **Düzenli Yatırım (DCA)**, **Portföy Geri Testi (Backtest)**, **Risk / Getiri Haritası** ve **Benzer Hareket Eden Fonlar (Korelasyon)**.
- **İsteğe Bağlı Kasa Şifrelemesi:** Ayarlar'dan parola belirlediğinde `portfolio.sqlite` diskte `scrypt` + **`AES-256-GCM`** ile şifrelenir (`portfolio.sqlite.enc`).
- **MCP Bearer Token Koruması:** YZ erişimi için iptal edilebilir, yalnızca SHA-256 özeti saklanan token'lar oluşturabilirsin.
- **Sıfır Telemetri & Sıfır Barındırılan Veri:** Depo ve sürüm paketleri hiçbir piyasa verisi barındırmaz; tüm veriler kullanıcının cihazından doğrudan resmi kamuya açık kaynaklara (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr`) bağlanarak çekilir. Ayrıntılar: [PRIVACY.md](PRIVACY.md) · [SECURITY.md](SECURITY.md) · [DISCLAIMER.md](DISCLAIMER.md).

---

## Kurulum (Terminalsiz — Windows, macOS, Linux)

En güncel kurulum paketlerini **[GitHub Releases](https://github.com/semudu/fonekstra/releases/latest)** sayfasından indir:

| İşletim Sistemi | Kurulum Dosyası | Kurulum |
|---|---|---|
| **Windows (64-bit)** | `Fonekstra-<sürüm>-Windows-Setup-x64.exe` | Çift tıkla → **İleri → Kur** (yönetici izni istemez; masaüstü kısayolu, açılışta arka plan ve otomatik MCP kaydı dahildir). |
| **macOS (Apple Silicon)** | `Fonekstra-<sürüm>-macOS-arm64.dmg` | `.dmg` dosyasını aç → **Fonekstra.app**'i `Applications` klasörüne sürükle. |
| **Linux (Ubuntu/Debian/Mint)** | `Fonekstra-<sürüm>-Linux-amd64.deb` | Çift tıkla (Yazılım Merkezi ile kur) ve uygulama menüsünden **Fonekstra**'yı aç. Taranmış KAP duyurularını okuyabilmesi için `tesseract-ocr` ve `tesseract-ocr-tur` önerilen paket olarak gelir. |

> [!NOTE]
> Açık kaynak ve ücretsiz dağıtım nedeniyle ilk açılışta Windows SmartScreen veya macOS Gatekeeper uyarısı görülebilir. Tüm paketler açık kaynak kodundan doğrudan [GitHub Actions](.github/workflows/release.yml) üzerinde derlenir ve `SHA256SUMS.txt` ile doğrulanabilir.

### Alternatif: Tek Satır Kurulum (`uv` ile — Power User / Geliştirici)

```powershell
# Windows (PowerShell)
irm https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.ps1 | iex
```

```sh
# macOS & Linux
curl -fsSL https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.sh | sh
```

### Geliştirici Kurulumu

```bash
git clone https://github.com/semudu/fonekstra.git
cd fonekstra
uv sync --extra dev
cd web && pnpm install && pnpm run build && cd ..
uv run ruff check src tests scripts && uv run pytest -q
uv run fonekstra open
```

---

## Açık Kaynak Ekosistemi & Altyapı

`fonekstra`, aynı açık kaynak ekosistemindeki üç bağımsız Python paketi üzerine inşa edilmiştir:

| Paket | Rolü |
|---|---|
| **[`fon-mcp`](https://github.com/semudu/fon-mcp)** | Yerel DuckDB piyasa veri ambarı, arka plan senkronizasyon motoru, KAP PDF ayrıştırıcı ve 34 araçlı çekirdek MCP sunucusu. |
| **[`tefas-client`](https://github.com/semudu/tefas-client)** | Kamuya açık TEFAS / BEFAS fon fiyatları, varlık dağılımları, risk değeri ve valör bilgileri için Python istemcisi. |
| **[`kap-client`](https://github.com/semudu/kap-client)** | Kamuya açık KAP fon profilleri, bildirimleri, portföy yöneticileri ve Portföy Dağılım Raporu (PDR) ekleri için Python istemcisi. |

---

## Hukuki Çerçeve, Veri Kaynakları & Sorumlu Kullanım

`fonekstra` tamamen şeffaf, bağımsız ve ticari olmayan bir açık kaynak yazılımıdır:

- **Gayriresmi veya Yetkisiz Erişim Yoktur:** Hiçbir kapalı/ücretli sisteme erişilmez ve hiçbir erişim kontrolü aşılmaz. Uygulama yalnızca herkesin tarayıcısından erişebildiği kamuya açık resmi kaynaklardan (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr`) kullanıcının kendi cihazı üzerinden bilgi okur.
- **Piyasa Verisi Barındırılmaz ve Dağıtılmaz (FSEK 5846):** Bu depo, web sitesi, kurulum paketleri ve geliştiriciler hiçbir piyasa verisi barındırmaz, paketlemez, satmaz veya dağıtmaz. Her kullanıcı veriyi yalnızca kendi kişisel kullanımı için kendi diskine çeker; yerel yedekleme özelliği yalnızca kişinin kendi cihazları arasında veri taşıması içindir.
- **Kaynaklara Saygılı ve Sınırlandırılmış Erişim:** Kaynak sunuculara yük oluşturmamak için tüm istekler merkezi hız sınırlayıcıdan (TEFAS en az `10,5 sn`, KAP en az `1,0 sn` aralık) geçer; agresif paralel tarama yapılmaz, yerel DuckDB önbelleği esas alınır ve yalnızca eksik veriler artımlı olarak çekilir.
- **%100 Kişisel & Sıfır Telemetri (KVKK 6698):** Hiçbir kişisel veri, işlem kaydı veya kullanım istatistiği dış sunuculara gönderilmez; isteğe bağlı olarak kişisel veritabanı cihazda `AES-256-GCM` ile şifrelenebilir.
- **Yatırım Tavsiyesi Değildir (SPKn 6362) & Kurumsal Bağ Yoktur:** Gösterilen tüm getiri, puan, X-Ray ve stopaj hesaplamaları bilgilendirme amaçlı kişisel tahminlerdir. Takasbank, TEFAS, MKK, KAP, Borsa İstanbul, TCMB veya SPK ile hiçbir resmi bağ, ortaklık veya onay yoktur.

Ayrıntılı metinler: [DISCLAIMER.md](DISCLAIMER.md) · [PRIVACY.md](PRIVACY.md) · [SECURITY.md](SECURITY.md)

## Lisans

Bu proje [MIT Lisansı](LICENSE) altında, "OLDUĞU GİBİ" (*AS IS*) hiçbir garanti verilmeksizin açık kaynak olarak sunulmaktadır.
