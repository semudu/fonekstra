(() => {
  // 1. OS-aware hero download label & card highlight
  const ua = navigator.userAgent.toLowerCase();
  const isWin = ua.includes("windows");
  const isMac = ua.includes("macintosh") || ua.includes("mac os");
  const isLinux = ua.includes("linux") && !ua.includes("android");

  const heroLbl = document.getElementById("hero-download-label");
  if (heroLbl) {
    if (isWin) heroLbl.textContent = "Windows için İndir (.exe)";
    else if (isMac) heroLbl.textContent = "macOS için İndir (.dmg)";
    else if (isLinux) heroLbl.textContent = "Linux için İndir (.deb)";
  }
  const activeOs = isWin ? "windows" : isMac ? "macos" : isLinux ? "linux" : null;
  if (activeOs) {
    document.querySelector(`.install-card[data-os="${activeOs}"]`)?.classList.add("recommended");
  }

  // 2. Interactive 9-Screen Gallery
  const shots = [
    {
      src: "docs/screenshots/dashboard.png",
      title: "Portföy Genel Bakış & 6'lı Makro Kıyaslama",
      desc: "Çoklu portföy yönetimi, Brüt/Net stopaj görünümü, TWR ve XIRR metrikleri; TÜFE, TL Mevduat, USD, EUR, Gram Altın ve BIST 100 ile etkileşimli performans grafiği.",
      tags: ["TWR & XIRR", "FIFO Stopaj", "TL Mevduat & TÜFE", "Çoklu Portföy"],
    },
    {
      src: "docs/screenshots/scorecard.png",
      title: "Portföy Karnesi ('Kendi Fonun') & Portföy Radarı",
      desc: "Portföyünü tek bir fonmuş gibi puanlar: Fon Kalitesi, Riske Göre Getiri, Çeşitlendirme Kazancı, SPK Eşdeğer Risk (1–7), valör hızı ve otomatik radar uyarıları.",
      tags: ["Sağlık Skoru", "SPK Risk 1–7", "Çeşitlendirme Kazancı", "Valör Hızı"],
    },
    {
      src: "docs/screenshots/xray-sectors.png",
      title: "Dolaylı Sektör Dağılımı, En Büyük Gerçek Enstrümanlar & X-Ray",
      desc: "Fon sepeti fonlarının içindeki alt fonlara kadar özyinelemeli inerek portföyünün gerçek sektör, hisse, DİBS/Eurobond ağırlıklarını ve fonlar arası çakışma oranlarını çıkarır.",
      tags: ["Look-Through X-Ray", "Sektör / Ülke / Tür", "Ortak Enstrümanlar", "Tahvil Vade & Kupon"],
    },
    {
      src: "docs/screenshots/screener.png",
      title: "Fon Piyasası Tarayıcısı (2.400+ Aktif TEFAS / BEFAS Fonu)",
      desc: "Yerel DuckDB motoruyla 2.400+ fon üzerinde kategori, risk, stopaj, büyüklük, yatırımcı sayısı, 1Y trend kıvılcımları ve 1–99 kalite skoru ile milisaniyeler içinde filtreleme.",
      tags: ["2.400+ Fon", "<60 ms Yerel Tarama", "1Y Sparkline", "CSV Dışa Aktarım"],
    },
    {
      src: "docs/screenshots/fund-detail.png",
      title: "Fon Detayı, Şeffaf Puan Analizi & Performans Karnesi",
      desc: "Listedeki 1–99 skorun tüm alt bileşenleri, Sharpe/Sortino oranları, pozitif gün oranı, '1 Yılda Neyi Geçti?' rozetleri ve takvim yılı getirileri tek ekranda.",
      tags: ["Şeffaf Skor Bileşenleri", "Sharpe & Sortino", "1 Yılda Neyi Geçti", "Takvim Yılları"],
    },
    {
      src: "docs/screenshots/fund-holdings.png",
      title: "KAP Portföy İçeriği (Aylık Geçmiş & Sektör Yoğunlaşması)",
      desc: "Ayrıştırılmış KAP Portföy Dağılım Raporları üzerinden önceki aylara göre pozisyon değişimleri (+p / -p), sektör dağılımı ve alt fon dolaylı içerikleri.",
      tags: ["KAP PDR PDF Ayrıştırıcı", "Aylık Değişimler", "Security Master v3", "0 PDF Şişkinliği"],
    },
    {
      src: "docs/screenshots/quick-search.png",
      title: "Niyet Odaklı Hızlı Arama (Ctrl+K)",
      desc: "Bir hisse (NVDA, THYAO), tahvil, ISIN veya fon kodu arattığında önce doğrudan eşleşen varlığı, hemen altında ise onu portföyünde taşıyan fonları ağırlık % ile listeler.",
      tags: ["Ctrl+K", "Hisse → Taşıyan Fonlar", "ISIN Eşleştirme", "Klavye Gezinimi"],
    },
    {
      src: "docs/screenshots/exposure-search.png",
      title: "Sektör, Ülke & İçerik Bazlı Detaylı Fon Keşfi",
      desc: "Belirli bir sektöre, ülkeye, varlık türüne (Eurobond, DİBS, Yabancı Hisse, ETF) ve minimum ağırlık eşiğine göre tüm taranmış fonlar arasında anlık keşif.",
      tags: ["Sektör & Tema", "Ülke & Varlık Türü", "Min. Ağırlık Eşiği", "Dolaylı Ağırlık"],
    },
    {
      src: "docs/screenshots/activity-drawer.png",
      title: "Şeffaf Arka Plan Veri Akışı & Düzenli Canlı Takip",
      desc: "Hangi verinin nereden çekildiği, fon başına gerçek hız, kalan süre, ayarlanabilir canlı takip sıklıkları ve yerel veritabanı boyutları tek bir şeffaf çekmecede.",
      tags: ["Şeffaf İlerleme", "Eksik Gün Tamamlama", "Ayarlanabilir Sıklık", "Etkileşim Önceliği"],
    },
  ];

  const shotImg = document.getElementById("shot-img");
  const shotTitle = document.getElementById("shot-title");
  const shotDesc = document.getElementById("shot-desc");
  const shotTags = document.getElementById("shot-tags");
  let activeShot = 0;

  function renderShot(idx) {
    activeShot = idx;
    const s = shots[idx];
    if (!s || !shotImg || !shotTitle || !shotDesc || !shotTags) return;
    shotImg.style.opacity = "0.25";
    window.setTimeout(() => {
      shotImg.src = s.src;
      shotImg.alt = s.title;
      shotImg.dataset.caption = `${s.title} — ${s.desc}`;
      shotTitle.textContent = s.title;
      shotDesc.textContent = s.desc;
      shotTags.innerHTML = s.tags.map((t) => `<span>${t}</span>`).join("");
      shotImg.style.opacity = "1";
    }, 110);

    document.querySelectorAll(".gtab").forEach((btn, i) => {
      const on = i === idx;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
  }

  document.querySelectorAll(".gtab").forEach((btn) => {
    btn.addEventListener("click", () => renderShot(Number(btn.dataset.shot || 0)));
  });
  renderShot(0);

  // 3. Interactive MCP Prompt Demo
  const prompts = [
    {
      user: '"100 bin TL\'lik AFT al, kaç tam pay edildiğini ve kalan küsüratı söyle."',
      tool: "MCP → record_transaction(fund_code='AFT', tx_type='ALIS', amount_tl=100000)",
      json: JSON.stringify(
        {
          portfolio_name: "Ana Portföy",
          fund_code: "AFT",
          tx_type: "BUY",
          price_date: "2026-12-30",
          unit_price: 0.858455,
          units: 116488,
          actual_amount_tl: 99999.71,
          remainder_tl: 0.29,
          open_units_after: 116488,
        },
        null,
        2
      ),
    },
    {
      user: '"Portföyümün sağlık skorunu, riskini ve fonlar arası çakışma oranlarını analiz et."',
      tool: "MCP → get_portfolio_scorecard(mode='net')",
      json: JSON.stringify(
        {
          health_score: 77,
          spk_risk_level: "4 / 7 (Dengeli)",
          diversification_benefit_pct: -23.1,
          sharpe_1y: 0.94,
          sortino_1y: 1.45,
          weighted_valor_days: 0.7,
          top_overlap: { pair: "AFA ↔ YAY", overlap_pct: 31.5, shared_holdings: 11 },
        },
        null,
        2
      ),
    },
    {
      user: '"İçinde NVIDIA (NVDA) taşıyan fonları ağırlık sırasına göre listele."',
      tool: "MCP → find_funds_by_exposure(instrument='NVDA', min_weight_pct=0.1)",
      json: JSON.stringify(
        {
          instrument: "NVIDIA Corporation (US67066G1040 · Teknoloji)",
          matches: [
            { fund_code: "TMG", weight_pct: 7.8 },
            { fund_code: "AFA", weight_pct: 6.7 },
            { fund_code: "YAY", weight_pct: 4.9 },
            { fund_code: "ITP", weight_pct: 4.7 },
          ],
        },
        null,
        2
      ),
    },
  ];

  const pUser = document.getElementById("prompt-user");
  const pTool = document.getElementById("prompt-tool");
  const pJson = document.getElementById("prompt-json");

  function renderPrompt(idx) {
    const p = prompts[idx];
    if (!p || !pUser || !pTool || !pJson) return;
    pUser.textContent = p.user;
    pTool.textContent = p.tool;
    pJson.textContent = p.json;
    document.querySelectorAll(".ptab").forEach((b, i) => b.classList.toggle("active", i === idx));
  }
  document.querySelectorAll(".ptab").forEach((btn) => {
    btn.addEventListener("click", () => renderPrompt(Number(btn.dataset.prompt || 0)));
  });
  renderPrompt(0);

  // 4. One-Line CLI Switcher + Copy
  const cliCmds = {
    win: "irm https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.ps1 | iex",
    unix: "curl -fsSL https://raw.githubusercontent.com/semudu/fonekstra/main/install/install.sh | sh",
  };
  const cliEl = document.getElementById("cli-cmd");
  const copyBtn = document.getElementById("cli-copy-btn");

  document.querySelectorAll(".ctab").forEach((btn) => {
    btn.addEventListener("click", () => {
      const k = btn.dataset.cli || "win";
      if (cliEl) cliEl.textContent = cliCmds[k];
      document.querySelectorAll(".ctab").forEach((b) => b.classList.toggle("active", b === btn));
    });
  });

  if (!isWin && (isMac || isLinux)) {
    document.querySelector('.ctab[data-cli="unix"]')?.click();
  }

  copyBtn?.addEventListener("click", async () => {
    if (!cliEl) return;
    try {
      await navigator.clipboard.writeText(cliEl.textContent.trim());
      copyBtn.textContent = "Kopyalandı ✓";
      window.setTimeout(() => (copyBtn.textContent = "Kopyala"), 1800);
    } catch {
      // ignore clipboard restrictions
    }
  });

  // 5. Lightbox for full-screen screenshot inspection
  const lb = document.getElementById("lightbox");
  const lbImg = document.getElementById("lb-img");
  const lbCap = document.getElementById("lb-caption");
  const lbClose = document.getElementById("lb-close");

  function openLightbox(src, caption) {
    if (!lb || !lbImg || !lbCap) return;
    lbImg.src = src;
    lbCap.textContent = caption || "";
    lb.hidden = false;
  }

  function closeLightbox() {
    if (lb) lb.hidden = true;
  }

  document.querySelectorAll(".zoomable").forEach((el) => {
    el.addEventListener("click", () => openLightbox(el.src, el.dataset.caption || el.alt));
  });
  document.getElementById("shot-zoom-btn")?.addEventListener("click", () => {
    const s = shots[activeShot];
    if (s) openLightbox(s.src, `${s.title} — ${s.desc}`);
  });
  lbClose?.addEventListener("click", closeLightbox);
  lb?.addEventListener("click", (e) => {
    if (e.target === lb) closeLightbox();
  });
  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") closeLightbox();
  });
})();
