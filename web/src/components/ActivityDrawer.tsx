import { useEffect, useState } from "react";
import { CheckCircle2, Clock, Database, HardDrive, Loader2, Play, Target, Terminal, X } from "lucide-react";
import { api, type ActivityResponse, type HydrationStatus } from "../lib/api";
import { cn, formatDate, formatDuration } from "../lib/format";

interface ActivityDrawerProps {
  open: boolean;
  hydration: HydrationStatus | null;
  onClose: () => void;
  onTriggerSync: () => void;
  syncStarting: boolean;
}

const SOURCE_FILTERS = ["Tümü", "TEFAS", "KAP", "TCMB", "Yahoo", "Sync"] as const;

const SOURCE_BADGE_COLORS: Record<string, string> = {
  TEFAS: "bg-teal-500/12 text-teal-600 dark:text-teal-400",
  KAP: "bg-indigo-500/12 text-indigo-600 dark:text-indigo-400",
  TCMB: "bg-amber-500/12 text-amber-600 dark:text-amber-400",
  Yahoo: "bg-blue-500/12 text-blue-600 dark:text-blue-400",
  Sync: "bg-slate-500/12 text-[var(--fg-muted)]",
  Hidrasyon: "bg-emerald-500/12 text-emerald-600 dark:text-emerald-400",
  Sistem: "bg-slate-500/12 text-[var(--fg-muted)]",
};

export function ActivityDrawer({
  open,
  hydration,
  onClose,
  onTriggerSync,
  syncStarting,
}: ActivityDrawerProps) {
  const [activity, setActivity] = useState<ActivityResponse | null>(null);
  const [tab, setTab] = useState<"targets" | "sources" | "logs">("targets");
  const [sourceFilter, setSourceFilter] = useState<(typeof SOURCE_FILTERS)[number]>("Tümü");

  useEffect(() => {
    if (!open) return;
    let alive = true;
    const load = async () => {
      try {
        const res = await api.getActivity(150);
        if (alive) setActivity(res);
      } catch {
        // ignore transient poll error
      }
    };
    void load();
    const id = window.setInterval(() => void load(), 3000);
    return () => {
      alive = false;
      window.clearInterval(id);
    };
  }, [open]);

  if (!open) return null;

  const h = activity?.hydration ?? hydration;
  const tel = activity?.telemetry;
  const st = tel?.storage;
  const rt = tel?.runtime;
  const targets = tel?.targets ?? [];
  const logs = (activity?.logs ?? []).filter(
    (entry) => sourceFilter === "Tümü" || entry.source === sourceFilter
  );

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/35" onClick={onClose}>
      <div
        className="w-full max-w-2xl bg-[var(--surface)] h-full border-l border-[var(--border)] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-start justify-between p-5 border-b border-[var(--border)]">
          <div>
            <h2 className="text-base font-semibold">Veri Kapsamı, Hedefler & Canlı Log</h2>
            <p className="text-xs text-[var(--fg-muted)] mt-0.5">
              Hangi kaynaktan ne kadar veri hedeflendiği, kalan süre ve veritabanı boyutları
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={syncStarting || Boolean(h?.running)}
              onClick={onTriggerSync}
              className="btn-ghost py-1.5 px-2.5 text-xs"
            >
              <Play className="w-3 h-3" />
              {syncStarting ? "Başlatılıyor…" : "Şimdi Senkronize Et"}
            </button>
            <button type="button" onClick={onClose} className="btn-ghost p-1.5" aria-label="Kapat">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Tabs */}
        <div className="px-5 pt-3 border-b border-[var(--border)] flex items-center gap-5 text-xs font-medium">
          <button
            type="button"
            onClick={() => setTab("targets")}
            className={cn(
              "inline-flex items-center gap-1.5 pb-2.5 border-b-2 -mb-px cursor-pointer transition-colors",
              tab === "targets"
                ? "border-[var(--accent)] text-[var(--accent)]"
                : "border-transparent text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            <Target className="w-3.5 h-3.5" />
            Özet & Hedefler
          </button>
          <button
            type="button"
            onClick={() => setTab("sources")}
            className={cn(
              "inline-flex items-center gap-1.5 pb-2.5 border-b-2 -mb-px cursor-pointer transition-colors",
              tab === "sources"
                ? "border-[var(--accent)] text-[var(--accent)]"
                : "border-transparent text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            <Database className="w-3.5 h-3.5" />
            Kaynaklar ({activity?.sources.length ?? 0})
          </button>
          <button
            type="button"
            onClick={() => setTab("logs")}
            className={cn(
              "inline-flex items-center gap-1.5 pb-2.5 border-b-2 -mb-px cursor-pointer transition-colors",
              tab === "logs"
                ? "border-[var(--accent)] text-[var(--accent)]"
                : "border-transparent text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            <Terminal className="w-3.5 h-3.5" />
            Canlı Log ({activity?.logs.length ?? 0})
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {tab === "targets" && (
            <>
              {/* Storage & Runtime Summary */}
              {st && (
                <div className="space-y-3">
                  <div className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
                    <HardDrive className="w-3.5 h-3.5" />
                    Veritabanı Boyutu & Kapsam
                  </div>
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 tabular-nums">
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]">
                      <div className="text-[10.5px] text-[var(--fg-muted)]">market.duckdb</div>
                      <div className="text-base font-semibold mt-0.5">{st.market_db_mb.toFixed(1)} MB</div>
                      <div className="text-[10px] text-[var(--fg-subtle)]">
                        {st.market_distinct_funds.toLocaleString("tr-TR")} fon · {st.market_distinct_days} gün
                      </div>
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]">
                      <div className="text-[10.5px] text-[var(--fg-muted)]">portfolio.sqlite</div>
                      <div className="text-base font-semibold mt-0.5">{st.portfolio_db_kb.toFixed(0)} KB</div>
                      <div className="text-[10px] text-[var(--fg-subtle)]">
                        {st.portfolio_tx_count.toLocaleString("tr-TR")} işlem · {st.portfolio_benchmark_rows.toLocaleString("tr-TR")} kıyas
                      </div>
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]">
                      <div className="text-[10.5px] text-[var(--fg-muted)]">KAP PDF Ekleri</div>
                      <div className="text-base font-semibold mt-0.5">{st.attachments_mb.toFixed(1)} MB</div>
                      <div className="text-[10px] text-[var(--fg-subtle)]">
                        {st.attachments_files} dosya
                      </div>
                    </div>
                    <div className="p-3 rounded-xl border border-[var(--border)]">
                      <div className="text-[10.5px] text-[var(--fg-muted)]">Toplam Disk</div>
                      <div className="text-base font-semibold mt-0.5 text-[var(--accent)]">
                        {st.total_db_mb.toFixed(1)} MB
                      </div>
                      <div className="text-[10px] text-[var(--fg-subtle)]">
                        {st.market_price_rows.toLocaleString("tr-TR")} fiyat satırı
                      </div>
                    </div>
                  </div>

                  {st.market_date_min && st.market_date_max && (
                    <div className="text-[11px] text-[var(--fg-muted)] px-1 tabular-nums">
                      Fiyat tarih kapsamı:{" "}
                      <b className="text-[var(--fg)]">
                        {formatDate(st.market_date_min)} → {formatDate(st.market_date_max)}
                      </b>{" "}
                      · Katalog: <b>{st.market_catalog_funds.toLocaleString("tr-TR")}</b> fon ·
                      Profilli: <b>{st.market_profile_count}</b> · X-Ray PDF:{" "}
                      <b>{st.market_holdings_count}</b>
                    </div>
                  )}
                </div>
              )}

              {/* Runtime counters */}
              {rt && (
                <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 px-3.5 py-2.5 rounded-xl bg-[var(--surface-subtle)]/70 border border-[var(--border)] text-[11px] text-[var(--fg-muted)] tabular-nums">
                  <span className="inline-flex items-center gap-1">
                    <Clock className="w-3 h-3" />
                    Çalışma süresi: <b className="text-[var(--fg)]">{formatDuration(rt.uptime_seconds)}</b>
                  </span>
                  {rt.hydration_elapsed_seconds !== null && (
                    <span>
                      Son hazırlık: <b className="text-[var(--fg)]">{formatDuration(rt.hydration_elapsed_seconds)}</b>
                    </span>
                  )}
                  <span>
                    TEFAS istek: <b className="text-[var(--fg)]">{rt.tefas_limiter?.total_requests ?? 0}</b>
                    {(rt.tefas_limiter?.total_rate_limits ?? 0) > 0 && (
                      <span className="text-[var(--warn)]"> ({rt.tefas_limiter.total_rate_limits} limit)</span>
                    )}
                  </span>
                  <span>
                    KAP istek: <b className="text-[var(--fg)]">{rt.kap_limiter?.total_requests ?? 0}</b>
                  </span>
                  <span>
                    Döngü: <b className="text-[var(--fg)]">{rt.cycles_completed}</b>
                  </span>
                </div>
              )}

              {/* Target Breakdown */}
              <div className="space-y-2.5">
                <div className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
                  Hedeflenen Veri & İlerleme
                </div>
                {targets.length === 0 ? (
                  <div className="text-xs text-[var(--fg-muted)] py-6 text-center">
                    Hedef bilgileri yükleniyor…
                  </div>
                ) : (
                  targets.map((t) => (
                    <div
                      key={t.key}
                      className="p-3.5 rounded-xl border border-[var(--border)] space-y-2"
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            {t.status === "done" ? (
                              <CheckCircle2 className="w-3.5 h-3.5 text-[var(--positive)] shrink-0" />
                            ) : t.status === "running" ? (
                              <Loader2 className="w-3.5 h-3.5 text-[var(--accent)] animate-spin shrink-0" />
                            ) : (
                              <Clock className="w-3.5 h-3.5 text-[var(--fg-subtle)] shrink-0" />
                            )}
                            <span className="text-[13px] font-medium truncate">{t.title}</span>
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] text-[var(--fg-muted)] shrink-0">
                              {t.source}
                            </span>
                          </div>
                          <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                            Hedef: {t.target_desc}
                          </div>
                        </div>
                        <div className="text-right tabular-nums shrink-0">
                          <div
                            className={cn(
                              "text-xs font-semibold",
                              t.status === "done" ? "text-[var(--positive)]" : "text-[var(--fg)]"
                            )}
                          >
                            %{t.progress_pct.toFixed(0)}
                          </div>
                          <div className="text-[10px] text-[var(--fg-subtle)]">
                            {t.remaining === 0 ? "Tamamlandı" : `~${formatDuration(t.eta_seconds)}`}
                          </div>
                        </div>
                      </div>

                      <div className="h-1.5 w-full rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                        <div
                          className={cn(
                            "h-full rounded-full transition-all duration-500",
                            t.status === "done" ? "bg-[var(--positive)]" : "bg-[var(--accent)]"
                          )}
                          style={{ width: `${Math.max(t.status === "running" ? 4 : 0, Math.min(100, t.progress_pct))}%` }}
                        />
                      </div>

                      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--fg-muted)] tabular-nums">
                        <span>
                          Çekilen: <b className="text-[var(--fg)]">{t.completed.toLocaleString("tr-TR")}</b> /{" "}
                          {t.target.toLocaleString("tr-TR")} {t.unit}
                          {t.remaining > 0 && (
                            <span className="text-[var(--warn)]"> · {t.remaining.toLocaleString("tr-TR")} {t.unit} kaldı</span>
                          )}
                        </span>
                        <span className="text-[var(--fg-subtle)]">{t.detail}</span>
                      </div>
                    </div>
                  ))
                )}
              </div>
            </>
          )}

          {tab === "sources" && (
            <div className="space-y-2.5">
              {(activity?.sources ?? []).map((src) => (
                <div
                  key={src.key}
                  className="p-3.5 rounded-xl border border-[var(--border)] space-y-1.5"
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <div className="text-[13px] font-medium">{src.name}</div>
                      <div className="text-[11px] text-[var(--fg-muted)]">{src.origin}</div>
                    </div>
                    <span className="text-[10px] font-mono px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                      {src.storage}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--fg-muted)] tabular-nums">
                    <span>
                      Kayıt: <b className="text-[var(--fg)]">{src.rows.toLocaleString("tr-TR")}</b>
                    </span>
                    <span>Aralık: {src.range}</span>
                    {src.extra && <span className="text-[var(--fg-subtle)]">{src.extra}</span>}
                  </div>
                </div>
              ))}
            </div>
          )}

          {tab === "logs" && (
            <div className="space-y-3">
              <div className="flex flex-wrap gap-1.5">
                {SOURCE_FILTERS.map((f) => (
                  <button
                    key={f}
                    type="button"
                    onClick={() => setSourceFilter(f)}
                    className={cn(
                      "px-2.5 py-1 rounded-full text-[11px] font-medium cursor-pointer border",
                      sourceFilter === f
                        ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                        : "border-[var(--border)] text-[var(--fg-muted)] hover:text-[var(--fg)]"
                    )}
                  >
                    {f}
                  </button>
                ))}
              </div>
              {logs.length === 0 ? (
                <div className="text-xs text-center text-[var(--fg-muted)] py-10">
                  Henüz kaydedilmiş arka plan aktivitesi yok.
                </div>
              ) : (
                <div className="space-y-1.5 font-mono text-[11px]">
                  {logs.map((entry, idx) => (
                    <div
                      key={idx}
                      className="flex items-start gap-2 px-2.5 py-1.5 rounded-lg bg-[var(--surface-subtle)]/70"
                    >
                      <span className="text-[var(--fg-subtle)] shrink-0">{entry.time}</span>
                      <span
                        className={cn(
                          "px-1.5 py-0.5 rounded text-[10px] font-sans font-medium shrink-0",
                          SOURCE_BADGE_COLORS[entry.source] ?? SOURCE_BADGE_COLORS.Sistem
                        )}
                      >
                        {entry.source}
                      </span>
                      <span className="font-sans text-[var(--fg)] break-words min-w-0">
                        {entry.message}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
