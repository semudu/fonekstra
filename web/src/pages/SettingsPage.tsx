import { useEffect, useState } from "react";
import { Download, ExternalLink, Trash2, Upload } from "lucide-react";
import {
  api,
  type AlertsResponse,
  type SystemStatus,
  type TaxOverride,
  type TaxRule,
  type TelemetryOverview,
} from "../lib/api";
import { cn, formatDate, formatDuration, formatPct } from "../lib/format";

interface SettingsPageProps {
  onOpenActivity: () => void;
}

export function SettingsPage({ onOpenActivity }: SettingsPageProps) {
  const [tab, setTab] = useState<"tax" | "system">("tax");
  const [taxRules, setTaxRules] = useState<TaxRule[]>([]);
  const [taxOverrides, setTaxOverrides] = useState<TaxOverride[]>([]);
  const [sys, setSys] = useState<SystemStatus | null>(null);
  const [telemetry, setTelemetry] = useState<TelemetryOverview | null>(null);
  const [alerts, setAlerts] = useState<AlertsResponse | null>(null);
  const [loadingAlerts, setLoadingAlerts] = useState(false);
  const [whMsg, setWhMsg] = useState<string | null>(null);

  // Global tax override form (portfolio_id = 0)
  const [ovrFund, setOvrFund] = useState("");
  const [ovrRate, setOvrRate] = useState("");
  const [ovrReason, setOvrReason] = useState("");

  const loadAll = async () => {
    const [taxRes, sysRes, actRes] = await Promise.all([
      api.getTax(null),
      api.getSystem(),
      api.getActivity(10),
    ]);
    setTaxRules(taxRes.rules);
    setTaxOverrides(taxRes.overrides.filter((o) => o.portfolio_id === 0));
    setSys(sysRes);
    setTelemetry(actRes.telemetry ?? null);
  };

  useEffect(() => {
    void loadAll();
  }, []);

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
      setWhMsg("Piyasa veri ambarı indirildi (kişisel portföy verisi içermez).");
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

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Ayarlar</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Tüm portföyleri kapsayan genel vergi kuralları, sistem durumu ve yedekleme (portföye
            özel limitler ilgili portföyün &ldquo;Limitler&rdquo; menüsündedir)
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
          {(
            [
              ["tax", "Genel Stopaj & Vergi"],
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
                  <div
                    key={o.fund_code}
                    className="px-5 py-3 flex items-center justify-between"
                  >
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
              CBK Stopaj Kural Tablosu (SQLite)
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

      {tab === "system" && (
        <div className="space-y-4">
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            <div className="card p-5 space-y-3">
              <div className="flex items-center justify-between">
                <h2 className="text-sm font-semibold">Depolama & Arka Plan İşleri</h2>
                <button
                  type="button"
                  onClick={onOpenActivity}
                  className="btn-ghost py-1 text-xs"
                >
                  Canlı Log & Kaynaklar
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
                    {telemetry ? `${telemetry.storage.market_distinct_funds.toLocaleString("tr-TR")} fon` : "—"}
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
                        {t.completed.toLocaleString("tr-TR")}/{t.target.toLocaleString("tr-TR")} {t.unit} (%{t.progress_pct.toFixed(0)}
                        {t.remaining > 0 ? ` · ~${formatDuration(t.eta_seconds)}` : ""})
                      </span>
                    </div>
                  ))}
                </div>
              )}
              <div className="text-[11px] text-[var(--fg-muted)] space-y-1 font-mono break-all pt-1">
                <div>portfolio: {sys?.portfolio_db ?? "—"} ({sys?.portfolio_count ?? 0} portföy, {sys?.transaction_count ?? 0} işlem)</div>
                <div>market: {sys?.market_db ?? "—"}</div>
              </div>
            </div>

            <div className="card p-5 space-y-3">
              <h2 className="text-sm font-semibold">Taşınabilir Piyasa Veri Ambarı (Parquet ZIP)</h2>
              <p className="text-xs text-[var(--fg-muted)] leading-relaxed">
                <code>market.duckdb</code> içindeki fiyat, dağılım ve KAP raporlarını kişisel portföy
                verin olmadan ZSTD Parquet ZIP olarak yedekleyip başka cihaza aktarabilirsin.
              </p>
              <div className="flex flex-wrap gap-2 pt-1">
                <button type="button" className="btn-primary" onClick={() => void exportZip()}>
                  <Download className="w-3.5 h-3.5" />
                  ZIP Dışa Aktar
                </button>
                <label className="btn-ghost cursor-pointer">
                  <Upload className="w-3.5 h-3.5" />
                  ZIP İçe Aktar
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
        </div>
      )}
    </div>
  );
}
