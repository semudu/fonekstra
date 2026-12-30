# Güvenlik Politikası / Security Policy

## Güvenlik Modeli / Threat Model

- **Localhost varsayılanı:** Sunucu varsayılan olarak yalnızca `127.0.0.1` üzerinde dinler ve DNS rebinding koruması aktiftir.
- **İki ayrı veritabanı:** Kişisel veriler (`portfolio.sqlite`) ile kamuya açık piyasa önbelleği (`market.duckdb`) fiziksel olarak ayrıdır.
- **İsteğe bağlı kasa şifrelemesi (At-Rest):** Parola etkinleştirildiğinde anahtar `scrypt` (`n=16384, r=8, p=1`) ile türetilir ve kişisel veritabanı `AES-256-GCM` ile şifrelenip (`portfolio.sqlite.enc`) düz metin dosya silinir.
- **MCP Bearer Token:** Oluşturulan `fk_...` token'ları diskte düz metin değil yalnızca **SHA-256 özeti** olarak saklanır ve istenildiği an iptal edilebilir.
- **Hız limitleri:** Dış servislere yük oluşturmamak için TEFAS (`≥ 10.5 sn`) ve KAP (`≥ 1.0 sn`) istekleri merkezi hız sınırlayıcıdan geçer.

## Güvenlik Açığı Bildirimi / Reporting a Vulnerability

Lütfen güvenlik açıklarını herkese açık GitHub Issue olarak paylaşmayın. GitHub Security Advisories üzerinden özel olarak bildirin:  
https://github.com/semudu/fonekstra/security/advisories/new
