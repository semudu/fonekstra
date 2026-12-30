# Yasal Uyarı & Hukuki Çerçeve / Legal Disclaimer

**🇹🇷 Türkçe** | [🇬🇧 English](#english)

## Türkçe

Bu belge, açık kaynaklı **fonekstra** yazılımının hukuki sınırlarını, veri erişim ilkelerini ve sorumluluk çerçevesini şeffaf biçimde ortaya koyar.

1. **Yalnızca Kamuya Açık Kaynaklar — Gayriresmi veya Yetkisiz Erişim Yoktur:**  
   `fonekstra`, hiçbir kapalı/gizli sisteme, ücretli/yetkisiz API'ye veya lisanslı özel veri akışına erişmez; herhangi bir erişim kontrolünü, kimlik doğrulamayı veya bot korumasını atlatmaz. Yalnızca herkesin tarayıcısı üzerinden doğrudan görüntüleyebildiği kamuya açık resmi kaynaklardan (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr` ve kullanıcının kendi cihazından eriştiği açık piyasa kaynakları) kullanıcının kendi talebiyle bilgi okur.

2. **Piyasa Verisi Barındırılmaz, Paketlenmez ve Dağıtılmaz (5846 sayılı FSEK):**  
   `fonekstra` kaynak kod deposu, tanıtım sitesi, kurulum paketleri veya geliştiricilere ait herhangi bir sunucu **hiçbir piyasa verisi toplamaz, barındırmaz, satmaz veya dağıtmaz**. Tüm veriler kullanıcının yalnızca kendi cihazında ve kendi kişisel kullanımı için yerel önbelleğe (`~/.fonekstra/market.duckdb`) kaydedilir.  
   Uygulamadaki yerel Parquet ZIP dışa/içe aktarım özelliği **yalnızca kullanıcının kendi cihazları arasında kişisel yedekleme ve taşıma** amaçlıdır. Piyasa verilerinin üçüncü kişilerle yeniden dağıtımı, yayınlanması veya ticari kullanımı ilgili kurumların kullanım koşullarına tabidir.

3. **Kaynak Sunuculara Saygılı ve Sınırlandırılmış Erişim:**  
   Resmi ve kamuya açık kaynaklara aşırı yük oluşturmamak yazılımın temel tasarım ilkesidir. Bu amaçla tüm dış istekler merkezi hız sınırlayıcıdan (TEFAS en az `10,5 sn` aralık, KAP en az `1,0 sn` aralık) geçirilir; agresif paralel tarama yapılmaz, öncelikli olarak yerel önbellek kullanılır ve yeni kayıtlar yalnızca gerektiğinde artımlı (incremental) olarak çekilir.

4. **Yatırım Tavsiyesi Değildir (6362 sayılı SPKn):**  
   `fonekstra`, yalnızca kullanıcının kendi girdiği işlem kayıtlarını ve kamuya açık verileri matematiksel olarak özetleyen bağımsız bir kişisel takip yazılımıdır. Uygulamadaki hiçbir grafik, puan, karne, X-Ray çıktısı, simülasyon veya yapay zekâ (MCP) yanıtı yatırım danışmanlığı, portföy yöneticiliği ya da al/sat/tut tavsiyesi niteliği taşımaz.

5. **Kişisel Verilerin Korunması (6698 sayılı KVKK):**  
   Uygulama **%100 yerel (local-first)** çalışır; hiçbir kişisel veri, portföy bilgisi, IP adresi veya kullanım telemetrisi geliştiricilere ya da üçüncü taraflara iletilmez. Hesap oluşturma veya bulut senkronizasyonu yoktur. İsteğe bağlı parola kilidiyle kişisel veritabanı cihazda `AES-256-GCM` ile şifrelenebilir.

6. **Tahmini Vergi / Stopaj Bilgisi:**  
   Uygulamada hesaplanan tüm stopaj ve net kâr/zarar rakamları **yalnızca bilgilendirme amaçlı tahmindir**. Kesin vergi ve stopaj kesintileri yalnızca ilgili banka, aracı kurum ve Takasbank kayıtları üzerinden oluşur.

7. **Resmi Kurumlarla Bağlantı Yoktur:**  
   `fonekstra` tamamen bağımsız, ticari olmayan bir açık kaynak projesidir. Takasbank, TEFAS, MKK, KAP, Borsa İstanbul, TCMB veya SPK ile hiçbir resmi bağı, ortaklığı, lisansı ya da onayı yoktur. Bu kurumların marka ve logoları kullanılmaz.

8. **Garanti Reddi (MIT Lisansı):**  
   Yazılım "OLDUĞU GİBİ" (*AS IS*), hiçbir açık veya zımni garanti verilmeksizin sunulmaktadır. Kaynaklardaki gecikme, biçim değişikliği, ayrıştırma hatası veya hesaplama farklılıklarından doğabilecek doğrudan ya da dolaylı zararlardan geliştiriciler sorumlu tutulamaz.

---

<a id="english"></a>

## English

1. **Public Sources Only — No Unauthorized or Private Access:**  
   `fonekstra` accesses no private systems, paywalled feeds, or restricted APIs, and never bypasses access controls or anti-bot protections. All public figures are read directly by the user's own device from publicly accessible official sources (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr`).

2. **Zero Market Data Hosting or Redistribution:**  
   The `fonekstra` repository, website, installers, and maintainers host, bundle, sell, or redistribute **zero market data**. Local caching (`market.duckdb`) and Parquet ZIP backup/restore exist strictly for **personal use and device migration**. Redistributing third-party market data is subject to the respective institutions' terms of use.

3. **Respectful, Rate-Limited Access:**  
   All outbound requests are strictly throttled by built-in rate limiters (TEFAS ≥ 10.5s interval, KAP ≥ 1.0s interval) with local-first caching and incremental updates so public servers are never overloaded.

4. **Not Investment Advice:**  
   `fonekstra` is an independent personal analytical tool. Nothing displayed by the UI, CLI, API, or MCP tools constitutes investment, financial, legal, or tax advice.

5. **100% Local Privacy & Zero Telemetry:**  
   No personal data, portfolio records, or analytics ever leave the user's computer. Optional at-rest encryption (`scrypt` + `AES-256-GCM`) protects personal records locally.

6. **Estimated Tax / Withholding (Stopaj):**  
   All withholding tax and net P&L calculations are informational estimates only. Official tax figures are determined solely by your bank, broker, and Takasbank.

7. **No Official Affiliation:**  
   `fonekstra` is an independent open-source project with no affiliation with or endorsement from Takasbank, TEFAS, MKK, KAP, Borsa Istanbul, TCMB, or SPK.

8. **No Warranty (MIT License):**  
   Provided "AS IS", without warranty of any kind. Maintainers assume no liability for data delays, format changes, parsing discrepancies, or financial decisions.
