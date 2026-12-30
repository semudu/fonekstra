# Gizlilik Politikası / Privacy Policy

**🇹🇷 Türkçe** | [🇬🇧 English](#english)

## Türkçe

- **%100 Yerel Mimari (Local-First):** Tüm kişisel portföy, işlem, limit ve stopaj ayarlarınız yalnızca kendi bilgisayarınızda (`~/.fonekstra/portfolio.sqlite`) saklanır.
- **Sıfır Telemetri & Sıfır Bulut:** `fonekstra` hiçbir geliştirici sunucusuna, analitik servisine veya üçüncü taraf izleyiciye veri göndermez. Hesap oluşturma veya giriş zorunluluğu yoktur.
- **İsteğe Bağlı Şifreleme & AI Erişim Kontrolü:**
  - Ayarlar → **Güvenlik & YZ (MCP)** bölümünden parola belirlediğinizde kişisel `portfolio.sqlite` veritabanınız kilitliyken / kapanışta diskte **`scrypt` + `AES-256-GCM`** (`portfolio.sqlite.enc`) ile şifrelenir.
  - Yapay zeka istemcilerinin (Claude Desktop, Cursor, Antigravity vb.) yerel `/mcp` ucuna erişimi yalnızca ürettiğiniz **`Authorization: Bearer`** token'larıyla sınırlandırılabilir.
- **Doğrudan Dış İstekler:** Uygulama yalnızca güncel/geçmiş piyasa verisi almak için kullanıcının cihazından resmi kaynaklara (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr`, Yahoo Finance) doğrudan bağlanır.

---

<a id="english"></a>

## English

- **100% Local-First:** All personal portfolios, transactions, limits, and tax settings stay strictly on your own device (`~/.fonekstra/portfolio.sqlite`).
- **Zero Telemetry & Zero Cloud:** `fonekstra` collects no analytics, sends no usage data to developer servers, and requires no accounts.
- **Optional Encryption & AI Access Control:**
  - Enabling a local password encrypts `portfolio.sqlite` at rest with **`scrypt` + `AES-256-GCM`** (`portfolio.sqlite.enc`).
  - Local `/mcp` access can be gated with revocable **`Authorization: Bearer`** tokens stored only as SHA-256 hashes.
- **Direct Outbound Requests:** External requests go directly from your machine to public market data endpoints (`tefas.gov.tr`, `kap.org.tr`, `tcmb.gov.tr`, Yahoo Finance).
