import { useEffect, useState } from "react";
import {
  Clock,
  Copy,
  Download,
  ExternalLink,
  KeyRound,
  Lock,
  Monitor,
  RefreshCw,
  RotateCcw,
  ShieldCheck,
  Trash2,
  Upload,
} from "lucide-react";
import {
  api,
  type AlertsResponse,
  type ScheduleConfig,
  type SecurityStatus,
  type SystemStatus,
  type TaxOverride,
  type TaxRule,
  type TelemetryOverview,
} from "../lib/api";
import type { DesktopStatus, McpClientInfo, UpdateCheckResult } from "../api/system";
import { cn, formatDate, formatDuration, formatPct } from "../lib/format";

export type SettingsTab = "tax" | "schedule" | "security" | "system";

interface SettingsPageProps {
  onOpenActivity: () => void;
  onSecurityChanged?: (st: SecurityStatus) => void;
  initialTab?: SettingsTab;
}

export function SettingsPage({
  onOpenActivity,
  onSecurityChanged,
  initialTab = "tax",
}: SettingsPageProps) {
  const [tab, setTab] = useState<SettingsTab>(initialTab);
  const [taxRules, setTaxRules] = useState<TaxRule[]>([]);
  const [taxOverrides, setTaxOverrides] = useState<TaxOverride[]>([]);
  const [sys, setSys] = useState<SystemStatus | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryOverview | null>(null);
  const [sec, setSec] = useState<SecurityStatus | null>(null);
  const [schedule, setSchedule] = useState<ScheduleConfig | null>(null);
  const [scheduleDefaults, setScheduleDefaults] = useState<ScheduleConfig | null>(null);
  const [savingSched, setSavingSched] = useState(false);
  const [schedMsg, setSchedMsg] = useState<string | null>(null);
  const [alerts, setAlerts] = useState<AlertsResponse | null>(null);
  const [loadingAlerts, setLoadingAlerts] = useState(false);
  const [whMsg, setWhMsg] = useState<string | null>(null);

  // Global tax override form (portfolio_id = 0)
  const [ovrFund, setOvrFund] = useState("");
  const [ovrRate, setOvrRate] = useState("");
  const [ovrReason, setOvrReason] = useState("");

  // Security forms
  const [pwNew, setPwNew] = useState("");
  const [pwConfirm, setPwConfirm] = useState("");
  const [pwDisable, setPwDisable] = useState("");
  const [secMsg, setSecMsg] = useState<string | null>(null);
  const [secErr, setSecErr] = useState<string | null>(null);

  // MCP Token forms
  const [tokLabel, setTokLabel] = useState("Claude Desktop");
  const [createdToken, setCreatedToken] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  // Desktop autostart, MCP clients & update state
  const [desktop, setDesktop] = useState<DesktopStatus | null>(null);
  const [mcpClients, setMcpClients] = useState<McpClientInfo[]>([]);
  const [busyClient, setBusyClient] = useState<string | null>(null);
  const [mcpClientMsg, setMcpClientMsg] = useState<string | null>(null);
  const [togglingAutostart, setTogglingAutostart] = useState(false);
  const [updateInfo, setUpdateInfo] = useState<UpdateCheckResult | null>(null);
  const [checkingUpdate, setCheckingUpdate] = useState(false);

  const loadAll = async () => {
    const [taxRes, sysRes, actRes, secRes, schedRes, deskRes, mcpRes] = await Promise.all([
      api.getTax(null),
      api.getSystem(),
      api.getActivity(10),
      api.getSecurityStatus(),
      api.getSchedule().catch(() => null),
      api.getDesktopStatus().catch(() => null),
      api.listMcpClients().catch(() => null),
    ]);
    setTaxRules(taxRes.rules);
    setTaxOverrides(taxRes.overrides.filter((o) => o.portfolio_id === 0));
    setSys(sysRes);
    setTelemetry(actRes.telemetry ?? null);
    setSec(secRes);
    if (schedRes) {
      setSchedule(schedRes.schedule);
      setScheduleDefaults(schedRes.defaults);
    }
    if (deskRes) setDesktop(deskRes);
    if (mcpRes) setMcpClients(mcpRes.clients);
    onSecurityChanged?.(secRes);
  };

  const handleRegisterMcp = async (clientId: string) => {
    setBusyClient(clientId);
    setMcpClientMsg(null);
    try {
      await api.registerMcpClient(clientId, createdToken || undefined);
      const refreshed = await api.listMcpClients();
      setMcpClients(refreshed.clients);
      setMcpClientMsg(
        clientId === "all"
          ? "Kurulu tüm yapay zeka araçlarına Fonekstra MCP eklendi (ilgili uygulamayı yeniden başlatman yeterli)."
          : "MCP yapılandırması güncellendi."
      );
    } catch (e) {
      setMcpClientMsg(e instanceof Error ? e.message : "MCP kaydı başarısız");
    } finally {
      setBusyClient(null);
    }
  };

  const handleUnregisterMcp = async (clientId: string) => {
    setBusyClient(clientId);
    setMcpClientMsg(null);
    try {
      await api.unregisterMcpClient(clientId);
      const refreshed = await api.listMcpClients();
      setMcpClients(refreshed.clients);
      setMcpClientMsg("MCP kaydı kaldırıldı.");
    } catch (e) {
      setMcpClientMsg(e instanceof Error ? e.message : "Kaldırma başarısız");
    } finally {
      setBusyClient(null);
    }
  };

  const handleToggleAutostart = async () => {
    if (!desktop) return;
    setTogglingAutostart(true);
    try {
      const next = !desktop.autostart.enabled;
      const res = await api.setAutostart(next);
      setDesktop((prev) =>
        prev ? { ...prev, autostart: { ...prev.autostart, enabled: res.enabled } } : prev
      );
    } finally {
      setTogglingAutostart(false);
    }
  };

  const handleCheckUpdate = async () => {
    setCheckingUpdate(true);
    try {
      const res = await api.checkUpdate(true);
      setUpdateInfo(res);
    } finally {
      setCheckingUpdate(false);
    }
  };

  useEffect(() => {
    setTab(initialTab);
  }, [initialTab]);

  useEffect(() => {
    void loadAll();
  }, []);

  const patchSchedule = async (patch: Partial<ScheduleConfig>) => {
    setSavingSched(true);
    setSchedMsg(null);
    try {
      const res = await api.updateSchedule(patch);
      setSchedule(res.schedule);
      setScheduleDefaults(res.defaults);
      setSchedMsg("Zamanlama güncellendi ve anında devreye alındı.");
    } catch (e) {
      setSchedMsg(e instanceof Error ? e.message : "Güncellenemedi");
    } finally {
      setSavingSched(false);
    }
  };

  const addGlobalTaxOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ovrFund.trim() || ovrRate === "") return;
    await api.setTaxOverride({
      fund_code: ovrFund.trim().toUpperCase(),
      tax_rate_pct: Number(ovrRate),
      portfolio: null,
      reason: ovrReason.trim(),
    });
    setOvrFund("");
    setOvrRate("");
    setOvrReason("");
    await loadAll();
  };

  const handleEnablePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setSecErr(null);
    setSecMsg(null);
    if (pwNew.length < 6) {
      setSecErr("Parola en az 6 karakter olmalıdır.");
      return;
    }
    if (pwNew !== pwConfirm) {
      setSecErr("Parolalar eşleşmiyor.");
      return;
    }
    try {
      const updated = await api.enablePassword(pwNew);
      setSec(updated);
      onSecurityChanged?.(updated);
      setPwNew("");
      setPwConfirm("");
      setSecMsg("Parola kilidi ve AES-256-GCM şifreleme etkinleştirildi.");
    } catch (error) {
      setSecErr(error instanceof Error ? error.message : "Etkinleştirilemedi");
    }
  };

  const handleDisablePassword = async (e: React.FormEvent) => {
    e.preventDefault();
    setSecErr(null);
    setSecMsg(null);
    try {
      const updated = await api.disablePassword(pwDisable);
      setSec(updated);
      onSecurityChanged?.(updated);
      setPwDisable("");
      setSecMsg("Parola kilidi kaldırıldı.");
    } catch (error) {
      setSecErr(error instanceof Error ? error.message : "Parola hatalı");
    }
  };

  const handleCreateToken = async (e: React.FormEvent) => {
    e.preventDefault();
    setSecErr(null);
    try {
      const res = await api.createMcpToken(tokLabel);
      setCreatedToken(res.token);
      setSecMsg("Yeni MCP token oluşturuldu — güvenle kopyalayın, tekrar gösterilmeyecektir.");
      await loadAll();
    } catch (error) {
      setSecErr(error instanceof Error ? error.message : "Token oluşturulamadı");
    }
  };

  const handleCopy = async (text: string, id: string) => {
    await navigator.clipboard.writeText(text);
    setCopied(id);
    window.setTimeout(() => setCopied(null), 1800);
  };

  const loadAlerts = async () => {
    setLoadingAlerts(true);
    try {
      setAlerts(await api.getAlerts(null, 30));
    } finally {
      setLoadingAlerts(false);
    }
  };

  const exportZip = async () => {
    setWhMsg("Parquet ZIP hazırlanıyor…");
    try {
      const blob = await api.exportMarketZip();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "fonekstra-market-warehouse.zip";
      a.click();
      URL.revokeObjectURL(url);
      setWhMsg("Kişisel piyasa verisi yedeği indirildi.");
    } catch (e) {
      setWhMsg(e instanceof Error ? e.message : "Export hatası");
    }
  };

  const importZip = async (file: File) => {
    setWhMsg("Paket içe aktarılıyor…");
    try {
      const res = await api.importMarketZip(file, "merge");
      setWhMsg(`İçe aktarım tamamlandı: ${JSON.stringify(res.tables ?? res)}`);
      await loadAll();
    } catch (e) {
      setWhMsg(e instanceof Error ? e.message : "Import hatası");
    }
  };

  const mcpOrigin =
    typeof window !== "undefined" ? window.location.origin : "http://127.0.0.1:8780";
  const mcpSnippet = JSON.stringify(
    {
      mcpServers: {
        fonekstra: {
          url: `${mcpOrigin}/mcp`,
          ...(sec?.mcp_auth_required
            ? {
                headers: {
                  Authorization: `Bearer ${createdToken ?? "BURAYA_FK_TOKEN_YAZIN"}`,
                },
              }
            : {}),
        },
      },
    },
    null,
    2
  );

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Ayarlar</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Tüm portföyleri kapsayan genel vergi kuralları, yerel güvenlik, MCP token ve yedekleme
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
          {(
            [
              ["tax", "Genel Stopaj"],
              ["schedule", "Zamanlama"],
              ["security", "Güvenlik & YZ (MCP)"],
              ["system", "Sistem, KAP & Yedek"],
            ] as const
          ).map(([k, lbl]) => (
            <button
              key={k}
              type="button"
              onClick={() => setTab(k)}
              className={cn(
                "px-3 py-1.5 rounded-md cursor-pointer",
                tab === k
                  ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {tab === "tax" && (
        <div className="space-y-4">
          <form onSubmit={addGlobalTaxOverride} className="card p-4 flex flex-wrap items-end gap-3">
            <div className="w-28">
              <label className="block text-xs font-medium mb-1">Fon Kodu</label>
              <input
                className="input uppercase"
                placeholder="AFT"
                value={ovrFund}
                onChange={(e) => setOvrFund(e.target.value)}
                required
              />
            </div>
            <div className="w-28">
              <label className="block text-xs font-medium mb-1">Oran (%)</label>
              <input
                type="number"
                step="0.5"
                min="0"
                max="100"
                className="input"
                value={ovrRate}
                onChange={(e) => setOvrRate(e.target.value)}
                required
              />
            </div>
            <div className="flex-1 min-w-[180px]">
              <label className="block text-xs font-medium mb-1">Gerekçe (Genel)</label>
              <input
                className="input"
                placeholder="Tüm portföylerde geçerli olacak açıklama…"
                value={ovrReason}
                onChange={(e) => setOvrReason(e.target.value)}
              />
            </div>
            <button type="submit" className="btn-primary">
              Genel Override Kaydet
            </button>
          </form>

          {taxOverrides.length > 0 && (
            <div className="card overflow-hidden">
              <div className="px-5 py-3 border-b border-[var(--border)] text-sm font-semibold">
                Genel Fon Stopaj Override&apos;ları
              </div>
              <div className="divide-y divide-[var(--border)] text-xs">
                {taxOverrides.map((o) => (
                  <div key={o.fund_code} className="px-5 py-3 flex items-center justify-between">
                    <div>
                      <b>{o.fund_code}</b> — {formatPct(o.tax_rate_pct, false)}{" "}
                      <span className="text-[var(--fg-muted)]">{o.reason}</span>
                    </div>
                    <button
                      type="button"
                      className="text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                      onClick={() =>
                        void api
                          .setTaxOverride({ fund_code: o.fund_code, tax_rate_pct: null })
                          .then(loadAll)
                      }
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div className="card overflow-hidden">
            <div className="px-5 py-3 border-b border-[var(--border)] text-sm font-semibold">
              CBK Stopaj Kural Tablosu (Bilgi Amaçlı Tahmin)
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                  <tr>
                    <th className="text-left px-5 py-2.5 font-medium">Sınıf</th>
                    <th className="text-left px-3 py-2.5 font-medium">Başlangıç</th>
                    <th className="text-left px-3 py-2.5 font-medium">Bitiş</th>
                    <th className="text-right px-3 py-2.5 font-medium">Oran</th>
                    <th className="text-left px-5 py-2.5 font-medium">Açıklama</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)] tabular-nums">
                  {taxRules.map((r) => (
                    <tr key={r.id}>
                      <td className="px-5 py-2.5 font-medium">{r.fund_class}</td>
                      <td className="px-3 py-2.5">{formatDate(r.effective_from)}</td>
                      <td className="px-3 py-2.5">
                        {r.effective_to ? formatDate(r.effective_to) : "Süresiz"}
                      </td>
                      <td className="px-3 py-2.5 text-right font-semibold">
                        {formatPct(r.rate_pct, false)}
                      </td>
                      <td className="px-5 py-2.5 text-[var(--fg-muted)]">{r.notes}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {tab === "schedule" && (
        <div className="space-y-4">
          <div className="card p-5 space-y-4">
            <div className="flex flex-wrap items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <Clock className="w-4 h-4 text-[var(--accent)]" />
                  Düzenli Canlı Takip Sıklıkları
                </div>
                <p className="text-xs text-[var(--fg-muted)] mt-1 leading-relaxed">
                  İlk kurulum tamamlandıktan sonra Fonekstra arka planda bu aralıklarla güncel
                  fiyatları, KAP bildirimlerini, yeni aylık raporları ve yönetici/ücret
                  değişikliklerini otomatik kontrol eder. Değişiklikler yeniden başlatma gerekmeden
                  anında geçerli olur.
                </p>
              </div>
              {scheduleDefaults && (
                <button
                  type="button"
                  disabled={savingSched}
                  onClick={() => void patchSchedule(scheduleDefaults)}
                  className="btn-ghost py-1.5 px-3 text-xs shrink-0"
                >
                  <RotateCcw className="w-3.5 h-3.5" />
                  Varsayılanlara Dön
                </button>
              )}
            </div>

            {schedMsg && (
              <div className="px-3.5 py-2 rounded-xl bg-[var(--accent-soft)] text-xs text-[var(--accent)] font-medium">
                {schedMsg}
              </div>
            )}

            {schedule && (
              <div className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] overflow-hidden">
                {(
                  [
                    {
                      key: "daily_prices_market_min" as const,
                      title: "Günlük TEFAS Fiyatları (İş Saatleri · 07:00–19:00)",
                      desc: "İş günlerinde kademeli yayınlanan fon fiyatlarını çekme sıklığı",
                      options: [
                        [5, "5 dk"],
                        [10, "10 dk"],
                        [15, "15 dk"],
                        [30, "30 dk"],
                        [60, "60 dk"],
                        [0, "Kapalı"],
                      ],
                    },
                    {
                      key: "daily_prices_offhours_min" as const,
                      title: "Günlük TEFAS Fiyatları (Mesai Dışı / Hafta Sonu)",
                      desc: "07:00–19:00 dışındaki saatlerde kontrol sıklığı",
                      options: [
                        [15, "15 dk"],
                        [30, "30 dk"],
                        [60, "1 saat"],
                        [120, "2 saat"],
                        [0, "Kapalı"],
                      ],
                    },
                    {
                      key: "benchmarks_hours" as const,
                      title: "Piyasa Göstergeleri (TÜFE, USD, EUR, Altın, BIST 100)",
                      desc: "TCMB ve Yahoo Finance kıyas serilerini tazeleme aralığı",
                      options: [
                        [6, "6 sa"],
                        [12, "12 sa"],
                        [24, "Günlük"],
                        [72, "3 gün"],
                        [0, "Kapalı"],
                      ],
                    },
                    {
                      key: "kap_disclosures_hours" as const,
                      title: "KAP Bildirim & Profil Değişiklik Takibi",
                      desc: "Yeni izahname, ücret, valör, yönetici değişikliği veya özel durum bildirimi geldiğinde fon profili otomatik tazelenir ve bildirim çanına düşer",
                      options: [
                        [1, "1 sa"],
                        [3, "3 sa"],
                        [6, "6 sa"],
                        [12, "12 sa"],
                        [24, "Günlük"],
                        [0, "Kapalı"],
                      ],
                    },
                    {
                      key: "monthly_pdr_hours" as const,
                      title: "Yeni Portföy Dağılım Raporları (Haftalık / Aylık PDF)",
                      desc: "Yeni yayınlanan haftalık veya aylık PDF raporunu kontrol etme sıklığı (bildirim gelirse anında indirilir)",
                      options: [
                        [12, "12 sa"],
                        [24, "Günlük"],
                        [72, "3 gün"],
                        [168, "Haftalık"],
                        [0, "Kapalı"],
                      ],
                    },
                  ] as const
                ).map((row) => {
                  const curVal = schedule[row.key];
                  return (
                    <div
                      key={row.key}
                      className="p-4 flex flex-wrap items-center justify-between gap-3 bg-[var(--surface-subtle)]/25"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="text-xs font-semibold text-[var(--fg)]">{row.title}</div>
                        <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">{row.desc}</div>
                      </div>
                      <div className="seg-group shrink-0">
                        {row.options.map(([val, lbl]) => (
                          <button
                            key={val}
                            type="button"
                            disabled={savingSched}
                            onClick={() => void patchSchedule({ [row.key]: val })}
                            className={cn(
                              "seg-btn px-2.5 text-[11px]",
                              curVal === val && "seg-btn-active"
                            )}
                          >
                            {lbl}
                          </button>
                        ))}
                      </div>
                    </div>
                  );
                })}

                <div className="p-4 flex flex-wrap items-center justify-between gap-3 bg-[var(--surface-subtle)]/25">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-[var(--fg)]">
                      Portföy Dağılım PDF Kapsamı (X-Ray & Enstrüman Tarama)
                    </div>
                    <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                      Önce portföy ve takip fonlarını bitirir; &ldquo;Tüm Fonlar&rdquo; seçiliyse
                      ardından tüm aktif fonların PDF&apos;lerini de arka planda toplar ve haftalık/aylık yeniler
                    </div>
                  </div>
                  <div className="seg-group shrink-0">
                    <button
                      type="button"
                      disabled={savingSched}
                      onClick={() => void patchSchedule({ holdings_scope: "all" })}
                      className={cn(
                        "seg-btn px-3 text-[11px]",
                        schedule.holdings_scope === "all" && "seg-btn-active"
                      )}
                    >
                      Tüm Fonlar (Önce Portföy)
                    </button>
                    <button
                      type="button"
                      disabled={savingSched}
                      onClick={() => void patchSchedule({ holdings_scope: "portfolio" })}
                      className={cn(
                        "seg-btn px-3 text-[11px]",
                        schedule.holdings_scope === "portfolio" && "seg-btn-active"
                      )}
                    >
                      Yalnızca Portföy & Takip
                    </button>
                  </div>
                </div>

                <div className="p-4 flex flex-wrap items-center justify-between gap-3 bg-[var(--surface-subtle)]/25">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-[var(--fg)]">
                      Portföy Dağılım PDF Geçmiş Derinliği
                    </div>
                    <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                      Her fon için geriye dönük kaç adet (haftalık/aylık) KAP Portföy Dağılım Raporu arşivleneceği
                    </div>
                  </div>
                  <div className="seg-group shrink-0">
                    {(
                      [
                        [1, "1 rapor"],
                        [3, "3 rapor"],
                        [6, "6 rapor"],
                        [12, "12 rapor"],
                      ] as const
                    ).map(([mVal, mLbl]) => (
                      <button
                        key={mVal}
                        type="button"
                        disabled={savingSched}
                        onClick={() => void patchSchedule({ holdings_history_months: mVal })}
                        className={cn(
                          "seg-btn px-2.5 text-[11px]",
                          schedule.holdings_history_months === mVal && "seg-btn-active"
                        )}
                      >
                        {mLbl}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="p-4 flex flex-wrap items-center justify-between gap-3 bg-[var(--surface-subtle)]/25">
                  <div className="min-w-0 flex-1">
                    <div className="text-xs font-semibold text-[var(--fg)]">
                      Otomatik Enstrüman Eşleme (ISIN / Hisse / Eurobond / Sektör)
                    </div>
                    <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                      Yeni KAP Portföy Dağılım PDF&apos;i indiğinde bilinmeyen ISIN ve kodları OpenFIGI + Yahoo üzerinden otomatik eşler
                    </div>
                  </div>
                  <div className="seg-group shrink-0">
                    <button
                      type="button"
                      disabled={savingSched}
                      onClick={() => void patchSchedule({ auto_resolve_instruments: true })}
                      className={cn(
                        "seg-btn px-3 text-[11px]",
                        schedule.auto_resolve_instruments && "seg-btn-active"
                      )}
                    >
                      Açık
                    </button>
                    <button
                      type="button"
                      disabled={savingSched}
                      onClick={() => void patchSchedule({ auto_resolve_instruments: false })}
                      className={cn(
                        "seg-btn px-3 text-[11px]",
                        !schedule.auto_resolve_instruments && "seg-btn-active"
                      )}
                    >
                      Kapalı
                    </button>
                  </div>
                </div>
              </div>
            )}
          </div>
        </div>
      )}

      {tab === "security" && (
        <div className="space-y-4">
          {secErr && <div className="card p-3.5 text-xs text-[var(--negative)]">{secErr}</div>}
          {secMsg && <div className="card p-3.5 text-xs text-[var(--accent)]">{secMsg}</div>}

          {/* Password Vault Encryption */}
          <div className="card p-5 space-y-4">
            <div className="flex items-start justify-between gap-3">
              <div>
                <div className="flex items-center gap-2 text-sm font-semibold">
                  <Lock className="w-4 h-4 text-[var(--accent)]" />
                  Kişisel Veri Şifreleme (Parola Kilidi)
                </div>
                <p className="text-xs text-[var(--fg-muted)] mt-1 leading-relaxed">
                  Etkinleştirildiğinde <code>portfolio.sqlite</code> kilitlendiğinde veya uygulama
                  kapandığında diskte <b>scrypt + AES-256-GCM</b> ile şifrelenir (
                  <code>portfolio.sqlite.enc</code>) ve düz metin dosya silinir. Kamuya açık{" "}
                  <code>market.duckdb</code> etkilenmez.
                </p>
              </div>
              <span
                className={cn(
                  "text-[11px] font-medium px-2.5 py-0.5 rounded-full shrink-0",
                  sec?.password_enabled
                    ? "bg-emerald-500/12 text-[var(--positive)]"
                    : "bg-[var(--surface-subtle)] text-[var(--fg-muted)]"
                )}
              >
                {sec?.password_enabled ? "Etkin" : "Kapalı"}
              </span>
            </div>

            {!sec?.password_enabled ? (
              <form onSubmit={handleEnablePassword} className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                <input
                  type="password"
                  className="input"
                  placeholder="Yeni parola (en az 6 karakter)"
                  value={pwNew}
                  onChange={(e) => setPwNew(e.target.value)}
                  required
                />
                <input
                  type="password"
                  className="input"
                  placeholder="Parola tekrar"
                  value={pwConfirm}
                  onChange={(e) => setPwConfirm(e.target.value)}
                  required
                />
                <button type="submit" className="btn-primary justify-center">
                  <ShieldCheck className="w-4 h-4" />
                  Parola Belirle & Şifrele
                </button>
              </form>
            ) : (
              <div className="flex flex-wrap items-end gap-3 pt-1">
                <form onSubmit={handleDisablePassword} className="flex flex-wrap items-center gap-2">
                  <input
                    type="password"
                    className="input w-56"
                    placeholder="Mevcut parola"
                    value={pwDisable}
                    onChange={(e) => setPwDisable(e.target.value)}
                    required
                  />
                  <button type="submit" className="btn-ghost text-[var(--negative)]">
                    Parolayı Kaldır
                  </button>
                </form>
              </div>
            )}
          </div>

          {/* MCP Bearer Token */}
          <div className="card p-5 space-y-4">
            <div>
              <div className="flex items-center gap-2 text-sm font-semibold">
                <KeyRound className="w-4 h-4 text-[var(--accent)]" />
                Yapay Zeka (MCP) Bearer Token & Bağlantı
              </div>
              <p className="text-xs text-[var(--fg-muted)] mt-1 leading-relaxed">
                Parola kilidi aktifken veya en az bir token oluşturduğunuzda <code>/mcp</code> ucu{" "}
                <code>Authorization: Bearer fk_...</code> başlığı ister. Token&apos;lar diskte düz
                metin değil yalnızca <b>SHA-256 özeti</b> olarak saklanır.
              </p>
            </div>

            <form onSubmit={handleCreateToken} className="flex flex-wrap gap-2">
              <input
                className="input w-56"
                placeholder="İstemci adı (örn. Claude Desktop)"
                value={tokLabel}
                onChange={(e) => setTokLabel(e.target.value)}
              />
              <button type="submit" className="btn-primary">
                Token Oluştur
              </button>
            </form>

            {createdToken && (
              <div className="p-3 rounded-xl border border-amber-500/40 bg-amber-500/[0.06] flex items-center justify-between gap-2 text-xs">
                <code className="font-mono break-all">{createdToken}</code>
                <button
                  type="button"
                  onClick={() => void handleCopy(createdToken, "tok")}
                  className="btn-ghost py-1 px-2 shrink-0 text-[11px]"
                >
                  <Copy className="w-3.5 h-3.5" />
                  {copied === "tok" ? "Kopyalandı" : "Kopyala"}
                </button>
              </div>
            )}

            {(sec?.mcp_tokens.length ?? 0) > 0 && (
              <div className="divide-y divide-[var(--border)] border border-[var(--border)] rounded-xl overflow-hidden text-xs">
                {sec!.mcp_tokens.map((t) => (
                  <div key={t.id} className="px-4 py-2.5 flex items-center justify-between gap-2">
                    <div>
                      <span className="font-medium">{t.label}</span>{" "}
                      <span className="font-mono text-[var(--fg-subtle)]">{t.prefix}</span>
                    </div>
                    <button
                      type="button"
                      onClick={() => void api.revokeMcpToken(t.id).then(loadAll)}
                      className="text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                      title="Token iptal et"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}

            {/* Auto-Detected Installed AI Clients (1-Click MCP Registration) */}
            {mcpClients.length > 0 && (
              <div className="space-y-2.5 pt-2 border-t border-[var(--border)]">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <div className="text-xs font-semibold text-[var(--fg)]">
                      Kurulu Yapay Zeka Araçları (Tek Tıkla MCP)
                    </div>
                    <div className="text-[11px] text-[var(--fg-muted)]">
                      Cihazında kurulu araçlar otomatik algılanır; mevcut ayarlarına dokunmadan yalnızca{" "}
                      <code>fonekstra</code> eklenir.
                    </div>
                  </div>
                  <button
                    type="button"
                    disabled={busyClient !== null || !mcpClients.some((c) => c.installed)}
                    onClick={() => void handleRegisterMcp("all")}
                    className="btn-primary py-1.5 px-3 text-xs"
                  >
                    {busyClient === "all" ? "Bağlanıyor…" : "Kurulu Tümüne Bağla"}
                  </button>
                </div>

                {mcpClientMsg && (
                  <div className="px-3 py-2 rounded-xl bg-[var(--accent-soft)]/60 border border-[var(--accent)]/25 text-[11.5px] text-[var(--fg)]">
                    {mcpClientMsg}
                  </div>
                )}

                <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
                  {mcpClients.map((c) => (
                    <div
                      key={c.id}
                      className={cn(
                        "px-3.5 py-2.5 rounded-xl border flex items-center justify-between gap-2 text-xs",
                        c.registered
                          ? "border-emerald-500/30 bg-emerald-500/[0.05]"
                          : c.installed
                            ? "border-[var(--border)] bg-[var(--surface-subtle)]/50"
                            : "border-[var(--border)]/60 bg-[var(--surface-subtle)]/20 opacity-60"
                      )}
                    >
                      <div className="min-w-0">
                        <div className="font-medium flex items-center gap-1.5">
                          <span className="truncate">{c.name}</span>
                          {c.registered ? (
                            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-emerald-500/15 text-emerald-600 dark:text-emerald-300 font-semibold">
                              Bağlı
                            </span>
                          ) : c.installed ? (
                            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-[var(--surface)] border border-[var(--border)] text-[var(--fg-muted)]">
                              Kurulu
                            </span>
                          ) : (
                            <span className="text-[10px] text-[var(--fg-subtle)]">Bulunamadı</span>
                          )}
                        </div>
                        <div className="text-[10px] font-mono text-[var(--fg-subtle)] truncate mt-0.5">
                          {c.config_path}
                        </div>
                      </div>

                      {c.registered ? (
                        <button
                          type="button"
                          disabled={busyClient !== null}
                          onClick={() => void handleUnregisterMcp(c.id)}
                          className="btn-ghost py-1 px-2 text-[11px] shrink-0 text-[var(--fg-muted)] hover:text-[var(--negative)]"
                        >
                          {busyClient === c.id ? "…" : "Kaldır"}
                        </button>
                      ) : c.installed ? (
                        <button
                          type="button"
                          disabled={busyClient !== null}
                          onClick={() => void handleRegisterMcp(c.id)}
                          className="btn-ghost py-1 px-2.5 text-[11px] shrink-0 text-[var(--accent)]"
                        >
                          {busyClient === c.id ? "…" : "Bağla"}
                        </button>
                      ) : null}
                    </div>
                  ))}
                </div>
              </div>
            )}

            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-xs">
                <span className="font-medium text-[var(--fg-muted)]">
                  Manuel MCP Yapılandırması (JSON)
                </span>
                <button
                  type="button"
                  onClick={() => void handleCopy(mcpSnippet, "cfg")}
                  className="btn-ghost py-1 px-2 text-[11px]"
                >
                  <Copy className="w-3 h-3" />
                  {copied === "cfg" ? "Kopyalandı" : "JSON Kopyala"}
                </button>
              </div>
              <pre className="p-3.5 rounded-xl bg-[var(--surface-subtle)] text-[11px] font-mono overflow-x-auto">
                {mcpSnippet}
              </pre>
            </div>
          </div>
        </div>
      )}

      {tab === "system" && (
        <div className="space-y-4">
          {/* Desktop Autostart, Background MCP & Update Card */}
          <div className="card p-5 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="flex items-center gap-2.5">
                <div className="w-8 h-8 rounded-xl bg-[var(--accent-soft)] text-[var(--accent)] flex items-center justify-center">
                  <Monitor className="w-4 h-4" />
                </div>
                <div>
                  <h2 className="text-sm font-semibold">Masaüstü, Arka Plan & Güncelleme</h2>
                  <p className="text-[11.5px] text-[var(--fg-muted)]">
                    Sessiz sistem tepsisi servisi, bilgisayar açılışında otomatik başlama ve sürüm kontrolü
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <span className="font-mono text-xs px-2.5 py-1 rounded-lg bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg)]">
                  v{desktop?.version ?? "0.1.0"}
                </span>
                <button
                  type="button"
                  onClick={() => void handleCheckUpdate()}
                  disabled={checkingUpdate}
                  className="btn-ghost py-1.5 text-xs"
                >
                  <RefreshCw className={cn("w-3.5 h-3.5", checkingUpdate && "animate-spin")} />
                  {checkingUpdate ? "Kontrol ediliyor…" : "Güncelleme Kontrol Et"}
                </button>
              </div>
            </div>

            {updateInfo && (
              <div
                className={cn(
                  "px-4 py-3 rounded-xl border text-xs flex flex-wrap items-center justify-between gap-2",
                  updateInfo.update_available
                    ? "border-[var(--accent)]/40 bg-[var(--accent-soft)]/50 text-[var(--fg)]"
                    : "border-[var(--border)] bg-[var(--surface-subtle)]/50 text-[var(--fg-muted)]"
                )}
              >
                <div>
                  {updateInfo.update_available ? (
                    <>
                      <span className="font-semibold text-[var(--accent)]">
                        Yeni sürüm hazır: v{updateInfo.latest_version}
                      </span>{" "}
                      (mevcut: v{updateInfo.current_version})
                    </>
                  ) : updateInfo.checked_ok ? (
                    <>En güncel sürümü kullanıyorsunuz (v{updateInfo.current_version}).</>
                  ) : (
                    <>Güncelleme sunucusuna şu an ulaşılamadı.</>
                  )}
                </div>
                {updateInfo.update_available && (
                  <a
                    href={updateInfo.release_url}
                    target="_blank"
                    rel="noreferrer"
                    className="btn-primary py-1 px-3 text-xs"
                  >
                    <ExternalLink className="w-3.5 h-3.5" />
                    Sürümü İndir
                  </a>
                )}
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              <div className="p-4 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)] flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-[var(--fg)]">
                    Bilgisayar açılışında arka planda başlat
                  </div>
                  <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                    Fonekstra saat yanında sessizce açılır, kapalı kalan günleri tamamlar ve MCP hep hazır olur.
                  </div>
                </div>
                <button
                  type="button"
                  role="switch"
                  aria-checked={Boolean(desktop?.autostart.enabled)}
                  disabled={!desktop || togglingAutostart}
                  onClick={() => void handleToggleAutostart()}
                  className={cn(
                    "relative inline-flex h-6 w-11 shrink-0 rounded-full border-2 border-transparent transition-colors cursor-pointer",
                    desktop?.autostart.enabled ? "bg-[var(--accent)]" : "bg-[var(--border-strong)]"
                  )}
                >
                  <span
                    className={cn(
                      "pointer-events-none inline-block h-5 w-5 rounded-full bg-white shadow transition-transform",
                      desktop?.autostart.enabled ? "translate-x-5" : "translate-x-0"
                    )}
                  />
                </button>
              </div>

              <div className="p-4 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)] flex items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="text-xs font-semibold text-[var(--fg)] flex items-center gap-1.5">
                    <span className="w-2 h-2 rounded-full bg-emerald-500" />
                    Yerel MCP Sunucusu Aktif
                  </div>
                  <div className="font-mono text-[11px] text-[var(--fg-muted)] truncate mt-0.5">
                    {desktop?.mcp_url ?? "http://127.0.0.1:8780/mcp"}
                  </div>
                </div>
                <button
                  type="button"
                  onClick={() =>
                    void handleCopy(desktop?.mcp_url ?? "http://127.0.0.1:8780/mcp", "mcpurl")
                  }
                  className="btn-ghost py-1.5 px-2.5 text-xs shrink-0"
                >
                  <Copy className="w-3.5 h-3.5" />
                  {copied === "mcpurl" ? "Kopyalandı" : "Kopyala"}
                </button>
              </div>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold">Depolama & Arka Plan İşleri</h2>
                <button type="button" onClick={onOpenActivity} className="btn-ghost py-1 text-xs">
                  Detaylı İlerleme & Log
                </button>
              </div>
              <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs tabular-nums">
                <div className="p-3 rounded-lg bg-[var(--surface-subtle)]">
                  <div className="text-[var(--fg-muted)]">market.duckdb</div>
                  <div className="text-base font-semibold mt-0.5">
                    {telemetry ? `${telemetry.storage.market_db_mb.toFixed(1)} MB` : "—"}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[var(--surface-subtle)]">
                  <div className="text-[var(--fg-muted)]">portfolio.sqlite</div>
                  <div className="text-base font-semibold mt-0.5">
                    {telemetry ? `${telemetry.storage.portfolio_db_kb.toFixed(0)} KB` : "—"}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[var(--surface-subtle)]">
                  <div className="text-[var(--fg-muted)]">Kapsam</div>
                  <div className="text-base font-semibold mt-0.5">
                    {telemetry
                      ? `${telemetry.storage.market_distinct_funds.toLocaleString("tr-TR")} fon`
                      : "—"}
                  </div>
                </div>
                <div className="p-3 rounded-lg bg-[var(--surface-subtle)]">
                  <div className="text-[var(--fg-muted)]">Son TÜFE</div>
                  <div className="text-base font-semibold mt-0.5">
                    {sys?.latest_cpi ? formatDate(sys.latest_cpi.date) : "—"}
                  </div>
                </div>
              </div>
              {telemetry && (
                <div className="space-y-1.5 pt-1 text-[11px] tabular-nums">
                  {telemetry.targets.map((t) => (
                    <div key={t.key} className="flex items-center justify-between gap-2">
                      <span className="text-[var(--fg-muted)] truncate">{t.title}</span>
                      <span className="font-medium shrink-0">
                        {t.completed.toLocaleString("tr-TR")}/{t.target.toLocaleString("tr-TR")}{" "}
                        {t.unit} (%{t.progress_pct.toFixed(0)}
                        {t.remaining > 0 ? ` · ~${formatDuration(t.eta_seconds)}` : ""})
                      </span>
                    </div>
                  ))}
                </div>
              )}
              <div className="text-[11px] text-[var(--fg-muted)] space-y-1 font-mono break-all pt-1">
                <div>
                  portfolio: {sys?.portfolio_db ?? "—"} ({sys?.portfolio_count ?? 0} portföy,{" "}
                  {sys?.transaction_count ?? 0} işlem)
                </div>
                <div>market: {sys?.market_db ?? "—"}</div>
              </div>
            </div>

            <div className="card p-5 space-y-3">
              <h2 className="text-sm font-semibold">Kişisel Cihaz Yedeği (Parquet ZIP)</h2>
              <p className="text-xs text-[var(--fg-muted)] leading-relaxed">
                <code>market.duckdb</code> içindeki önbellekleri kişisel portföy verin olmadan ZSTD
                Parquet ZIP olarak yedekleyip kendi cihazların arasında taşıyabilirsin.{" "}
                <span className="text-[var(--fg)] font-medium">
                  Piyasa verilerinin üçüncü kişilerle yeniden dağıtımı ilgili kurumların kullanım
                  koşullarına tabidir.
                </span>
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <button type="button" className="btn-primary" onClick={() => void exportZip()}>
                  <Download className="w-3.5 h-3.5" />
                  ZIP Yedeği Al
                </button>
                <label className="btn-ghost cursor-pointer">
                  <Upload className="w-3.5 h-3.5" />
                  Yedeği Geri Yükle
                  <input
                    type="file"
                    accept=".zip"
                    className="hidden"
                    onChange={(e) => {
                      const f = e.target.files?.[0];
                      if (f) void importZip(f);
                    }}
                  />
                </label>
              </div>
              {whMsg && <div className="text-xs text-[var(--fg-muted)]">{whMsg}</div>}
            </div>
          </div>

          <div className="card overflow-hidden">
            <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between">
              <div>
                <h2 className="text-sm font-semibold">KAP Bildirim Uyarıları (Tüm Portföyler)</h2>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  Elinizdeki fonların yaklaşan ve son önemli KAP açıklamaları
                </p>
              </div>
              <button
                type="button"
                className="btn-ghost py-1 text-xs"
                disabled={loadingAlerts}
                onClick={() => void loadAlerts()}
              >
                {loadingAlerts ? "Yükleniyor…" : alerts ? "Yenile" : "Getir"}
              </button>
            </div>
            {!alerts ? (
              <div className="p-6 text-xs text-center text-[var(--fg-muted)]">
                KAP bildirimlerini yüklemek için &ldquo;Getir&rdquo; düğmesini kullanabilirsin.
              </div>
            ) : (
              <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-[var(--border)]">
                <div className="p-4 space-y-2">
                  <div className="text-xs font-semibold text-[var(--fg-muted)] uppercase">
                    Beklenen ({alerts.expected.length})
                  </div>
                  {alerts.expected.slice(0, 10).map((e, i) => (
                    <div key={i} className="p-2.5 rounded-lg bg-[var(--surface-subtle)] text-xs">
                      <div className="font-medium">
                        {e.fund_code ? `${e.fund_code} · ` : ""}
                        {String(e.subject ?? "Bildirim")}
                      </div>
                      <div className="text-[11px] text-[var(--fg-muted)]">
                        {String(e.start_date ?? "")} – {String(e.end_date ?? "")}
                      </div>
                    </div>
                  ))}
                </div>
                <div className="p-4 space-y-2">
                  <div className="text-xs font-semibold text-[var(--fg-muted)] uppercase">
                    Son Önemli ({alerts.recent_important.length})
                  </div>
                  {alerts.recent_important.slice(0, 10).map((d, i) => (
                    <div
                      key={i}
                      className="p-2.5 rounded-lg bg-[var(--surface-subtle)] text-xs flex items-start justify-between gap-2"
                    >
                      <div>
                        <div className="font-medium">
                          {d.fund_code ? `${d.fund_code} · ` : ""}
                          {String(d.title ?? d.subject ?? "Bildirim")}
                        </div>
                        <div className="text-[11px] text-[var(--fg-muted)]">
                          {String(d.publish_datetime ?? "")}
                        </div>
                      </div>
                      {d.url && (
                        <a
                          href={String(d.url)}
                          target="_blank"
                          rel="noreferrer"
                          className="text-[var(--accent)] shrink-0"
                        >
                          <ExternalLink className="w-3.5 h-3.5" />
                        </a>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Concise Legal & Privacy Notice */}
          <div className="card px-5 py-3.5 text-[11px] text-[var(--fg-muted)] leading-relaxed">
            <b>Yasal Bilgilendirme:</b> fonekstra hiçbir piyasa verisi barındırmaz veya dağıtmaz;
            tüm veriler cihazınızdan doğrudan resmi kaynaklardan kişisel kullanım için çekilir.
            Yatırım tavsiyesi vermez; stopaj ve net kâr/zarar rakamları bilgi amaçlı tahmindir.
            Takasbank, TEFAS, MKK, KAP, TCMB veya SPK ile resmi bağlantısı yoktur (MIT Lisansı).
          </div>
        </div>
      )}
    </div>
  );
}
