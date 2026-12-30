import { useEffect, useState } from "react";
import {
  Activity,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Clock,
  Database,
  Loader2,
  Pause,
  Play,
  Radio,
  SlidersHorizontal,
  Terminal,
  X,
} from "lucide-react";
import { api, type ActivityResponse, type HydrationStatus } from "../lib/api";
import { cn, formatDate, formatDuration } from "../lib/format";

function formatLocalClock(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return null;
  return d.toLocaleTimeString("tr-TR", { hour: "2-digit", minute: "2-digit" });
}

interface ActivityDrawerProps {
  open: boolean;
  hydration: HydrationStatus | null;
  onClose: () => void;
  onOpenScheduleSettings?: () => void;
}

const SOURCE_FILTERS = ["Tümü", "Zenginleştirme", "TEFAS", "KAP", "TCMB", "Yahoo", "Sync"] as const;

const SOURCE_BADGE_COLORS: Record<string, string> = {
  Zenginleştirme: "bg-sky-500/14 text-sky-600 dark:text-sky-300",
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
  onOpenScheduleSettings,
}: ActivityDrawerProps) {
  const [activity, setActivity] = useState<ActivityResponse | null>(null);
  const [tab, setTab] = useState<"live" | "sources" | "logs">("live");
  const [sourceFilter, setSourceFilter] = useState<(typeof SOURCE_FILTERS)[number]>("Tümü");
  const [togglingEnricher, setTogglingEnricher] = useState(false);
  const [showCompleted, setShowCompleted] = useState(false);

  const loadActivity = async () => {
    try {
      const res = await api.getActivity(150);
      setActivity(res);
    } catch {
      // ignore transient poll error
    }
  };

  useEffect(() => {
    if (!open) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onEsc);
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
      window.removeEventListener("keydown", onEsc);
    };
  }, [open, onClose]);

  if (!open) return null;

  const h = activity?.hydration ?? hydration;
  const tel = activity?.telemetry;
  const st = tel?.storage;
  const rt = tel?.runtime;
  const fr = tel?.freshness;
  const enricher = rt?.enricher ?? h?.readiness?.enricher;
  const targets = tel?.targets ?? [];
  const monitors = tel?.monitors ?? [];
  const activeTasks = targets.filter((t) => t.status !== "done");
  const completedTasks = targets.filter((t) => t.status === "done");
  const logs = (activity?.logs ?? []).filter(
    (entry) => sourceFilter === "Tümü" || entry.source === sourceFilter
  );

  const handleToggleEnricher = async () => {
    if (!enricher) return;
    setTogglingEnricher(true);
    try {
      if (enricher.paused) await api.resumeEnrichment();
      else await api.pauseEnrichment();
      await loadActivity();
    } finally {
      setTogglingEnricher(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/40 backdrop-blur-xs" onClick={onClose}>
      <div
        className="w-full max-w-xl bg-[var(--surface)] h-full border-l border-[var(--border-strong)] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Clean Header */}
        <div className="px-5 py-4 border-b border-[var(--border)] flex items-center justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-base font-semibold tracking-tight">Veri Akışı & Sistem Durumu</h2>
            <p className="text-[11.5px] text-[var(--fg-muted)] mt-0.5 tabular-nums truncate">
              {fr
                ? fr.is_awaiting_today
                  ? `${formatDate(fr.expected_market_date ?? null)} fiyatları bekleniyor · Portföy ${fr.open_today_priced}/${fr.open_funds_count}`
                  : `${formatDate(fr.market_latest_date)} güncel · Portföy ${fr.open_today_priced}/${fr.open_funds_count} · Piyasa %${fr.market_today_pct.toFixed(0)}`
                : "Yerel veritabanı ve arka plan servisleri"}
            </p>
          </div>
          <div className="flex items-center gap-1.5 shrink-0">
            {enricher && (
              <button
                type="button"
                disabled={togglingEnricher}
                onClick={() => void handleToggleEnricher()}
                className="btn-ghost py-1.5 px-2.5 text-xs"
                title={enricher.paused ? "Arka plan toplamayı sürdür" : "Arka plan toplamayı duraklat"}
              >
                {enricher.paused ? (
                  <>
                    <Play className="w-3.5 h-3.5 text-[var(--positive)]" />
                    <span>Devam</span>
                  </>
                ) : (
                  <>
                    <Pause className="w-3.5 h-3.5 text-[var(--warn)]" />
                    <span>Duraklat</span>
                  </>
                )}
              </button>
            )}
            <button type="button" onClick={onClose} className="btn-ghost p-1.5" aria-label="Kapat">
              <X className="w-4 h-4" />
            </button>
          </div>
        </div>

        {/* Minimal Tabs */}
        <div className="px-5 pt-2.5 border-b border-[var(--border)] flex items-center gap-5 text-xs font-medium">
          <button
            type="button"
            onClick={() => setTab("live")}
            className={cn(
              "inline-flex items-center gap-1.5 pb-2.5 border-b-2 -mb-px cursor-pointer transition-colors",
              tab === "live"
                ? "border-[var(--accent)] text-[var(--accent)]"
                : "border-transparent text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            <Activity className="w-3.5 h-3.5" />
            Canlı Durum
            {activeTasks.length > 0 && (
              <span className="text-[10px] px-1.5 py-0 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] font-semibold tabular-nums">
                {activeTasks.length}
              </span>
            )}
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
            Veritabanı ({activity?.sources.length ?? 0})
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
            Günlük ({activity?.logs.length ?? 0})
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {tab === "live" && (
            <>
              {/* Section 1: Active Running Jobs (Front & Center, Zero Layout Shift) */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between">
                  <span className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                    Şu An Çalışanlar
                  </span>
                  {enricher?.paused && (
                    <span className="text-[10.5px] px-2 py-0.5 rounded-full bg-amber-500/14 text-amber-600 dark:text-amber-300 font-medium">
                      Duraklatıldı
                    </span>
                  )}
                </div>

                {activeTasks.length === 0 ? (
                  <div className="p-4 rounded-2xl border border-emerald-500/20 bg-emerald-500/6 flex items-center gap-3 text-xs">
                    <CheckCircle2 className="w-4 h-4 text-[var(--positive)] shrink-0" />
                    <div>
                      <div className="font-semibold text-[var(--fg)]">Tüm arşiv görevleri tamamlandı</div>
                      <div className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                        Aşağıdaki düzenli canlı takip servisleri yeni verileri otomatik yakalamaya devam eder.
                      </div>
                    </div>
                  </div>
                ) : (
                  <div className="space-y-2.5">
                    {activeTasks.map((t) => {
                      const activeCode = (t as { active_fund?: string | null }).active_fund;
                      return (
                        <div
                          key={t.key}
                          className="p-4 rounded-2xl border border-[var(--border-strong)] bg-[var(--surface-subtle)]/35 space-y-2.5"
                        >
                          {/* Top row: Fixed height title + active code pill + pct/ETA */}
                          <div className="flex items-center justify-between gap-2">
                            <div className="flex items-center gap-2 min-w-0">
                              {t.status === "running" && !enricher?.paused ? (
                                <Loader2 className="w-3.5 h-3.5 text-[var(--accent)] animate-spin shrink-0" />
                              ) : (
                                <Clock className="w-3.5 h-3.5 text-[var(--fg-subtle)] shrink-0" />
                              )}
                              <span className="text-[13px] font-semibold text-[var(--fg)] truncate">
                                {t.title}
                              </span>
                              <span
                                className={cn(
                                  "shrink-0 w-11 text-center font-mono text-[10.5px] font-semibold py-0.5 rounded-md transition-opacity",
                                  activeCode && !enricher?.paused
                                    ? "bg-[var(--accent-soft)] text-[var(--accent)] opacity-100"
                                    : "opacity-0"
                                )}
                              >
                                {activeCode || "---"}
                              </span>
                            </div>
                            <div className="flex items-center gap-2 shrink-0 tabular-nums">
                              <span className="text-xs font-mono font-bold text-[var(--fg)]">
                                %{t.progress_pct.toFixed(0)}
                              </span>
                              {t.remaining > 0 && (
                                <span className="text-[10.5px] text-[var(--fg-subtle)]">
                                  ~{formatDuration(t.eta_seconds)}
                                </span>
                              )}
                            </div>
                          </div>

                          {/* Progress bar */}
                          <div className="h-1.5 w-full rounded-full bg-[var(--surface)] overflow-hidden">
                            <div
                              className="h-full rounded-full bg-[var(--accent)] transition-all duration-500"
                              style={{
                                width: `${Math.max(t.status === "running" ? 3 : 0, Math.min(100, t.progress_pct))}%`,
                              }}
                            />
                          </div>

                          {/* Stable single-line footer (fixed height — zero jitter!) */}
                          <div className="flex items-center justify-between gap-3 text-[11px] text-[var(--fg-muted)] tabular-nums">
                            <span className="shrink-0">
                              <b className="text-[var(--fg)]">{t.completed.toLocaleString("tr-TR")}</b> /{" "}
                              {t.target.toLocaleString("tr-TR")} {t.unit}
                            </span>
                            <span className="truncate text-right text-[var(--fg-subtle)]">
                              {t.detail}
                            </span>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}
              </div>

              {/* Section 2: Compact Ongoing Live Monitors */}
              {monitors.length > 0 && (
                <div className="space-y-2.5">
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-1.5 text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                      <Radio className="w-3.5 h-3.5 text-[var(--accent)]" />
                      Düzenli Canlı Takip
                    </div>
                    {onOpenScheduleSettings && (
                      <button
                        type="button"
                        onClick={() => {
                          onClose();
                          onOpenScheduleSettings();
                        }}
                        className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                      >
                        <SlidersHorizontal className="w-3 h-3" />
                        Sıklıklar
                      </button>
                    )}
                  </div>

                  <div className="rounded-2xl border border-[var(--border)] divide-y divide-[var(--border)] overflow-hidden">
                    {monitors.map((mon) => {
                      const lastClock = formatLocalClock(mon.last_run_at);
                      return (
                        <div
                          key={mon.key}
                          className="px-4 py-2.5 bg-[var(--surface-subtle)]/25 flex items-center justify-between gap-3"
                        >
                          <div className="min-w-0 flex-1 space-y-0.5">
                            <div className="flex items-center gap-2">
                              <span
                                className={cn(
                                  "w-2 h-2 rounded-full shrink-0",
                                  mon.status === "running"
                                    ? "bg-[var(--accent)] animate-pulse"
                                    : mon.status === "paused"
                                      ? "bg-[var(--fg-subtle)]"
                                      : mon.status === "waiting"
                                        ? "bg-sky-400"
                                        : mon.status === "partial"
                                          ? "bg-amber-400"
                                          : "bg-[var(--positive)]"
                                )}
                              />
                              <span className="text-xs font-semibold text-[var(--fg)] truncate">
                                {mon.title}
                              </span>
                            </div>
                            <div className="text-[11px] text-[var(--fg-muted)] truncate pl-4 tabular-nums">
                              {mon.summary}
                            </div>
                          </div>

                          <div className="shrink-0 text-right tabular-nums space-y-0.5">
                            <div className="text-[10.5px] font-medium px-2 py-0.5 rounded-full bg-[var(--surface)] border border-[var(--border)] text-[var(--fg-muted)] inline-block">
                              {mon.cadence}
                            </div>
                            <div className="text-[10px] text-[var(--fg-subtle)]">
                              {lastClock ? `Son ${lastClock}` : "Sırada"}
                            </div>
                          </div>
                        </div>
                      );
                    })}
                  </div>
                </div>
              )}

              {/* Section 3: Collapsible Completed Tasks (Hidden by default to prevent clutter) */}
              {completedTasks.length > 0 && (
                <div className="rounded-2xl border border-[var(--border)] overflow-hidden">
                  <button
                    type="button"
                    onClick={() => setShowCompleted((s) => !s)}
                    className="w-full px-4 py-2.5 bg-[var(--surface-subtle)]/35 hover:bg-[var(--surface-subtle)]/65 flex items-center justify-between gap-2 text-xs cursor-pointer transition-colors"
                  >
                    <span className="inline-flex items-center gap-2 font-medium text-[var(--fg-muted)]">
                      <CheckCircle2 className="w-3.5 h-3.5 text-[var(--positive)]" />
                      Tamamlanan Arşiv ({completedTasks.length})
                    </span>
                    {showCompleted ? (
                      <ChevronUp className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                    ) : (
                      <ChevronDown className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                    )}
                  </button>

                  {showCompleted && (
                    <div className="divide-y divide-[var(--border)]">
                      {completedTasks.map((t) => (
                        <div
                          key={t.key}
                          className="px-4 py-2.5 flex items-center justify-between gap-3 text-xs tabular-nums"
                        >
                          <div className="min-w-0">
                            <div className="font-medium text-[var(--fg)] truncate">{t.title}</div>
                            <div className="text-[10.5px] text-[var(--fg-subtle)] truncate">
                              {t.detail}
                            </div>
                          </div>
                          <span className="shrink-0 text-[10.5px] font-semibold text-[var(--positive)]">
                            Hazır ✓
                          </span>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              )}

              {/* Section 4: Clean Compact Storage Footer (No PDF attachments box!) */}
              {st && (
                <div className="pt-1 grid grid-cols-3 gap-2.5 tabular-nums">
                  <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
                    <div className="text-[10px] text-[var(--fg-subtle)]">Piyasa DB</div>
                    <div className="text-sm font-bold mt-0.5 text-[var(--fg)]">
                      {st.market_db_mb.toFixed(1)} MB
                    </div>
                    <div className="text-[10px] text-[var(--fg-muted)] truncate">
                      {st.market_catalog_funds.toLocaleString("tr-TR")} fon · {st.market_distinct_days} gün
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
                    <div className="text-[10px] text-[var(--fg-subtle)]">Kişisel DB</div>
                    <div className="text-sm font-bold mt-0.5 text-[var(--fg)]">
                      {st.portfolio_db_kb >= 1024
                        ? `${(st.portfolio_db_kb / 1024).toFixed(1)} MB`
                        : `${st.portfolio_db_kb.toFixed(0)} KB`}
                    </div>
                    <div className="text-[10px] text-[var(--fg-muted)] truncate">
                      {st.portfolio_tx_count.toLocaleString("tr-TR")} işlem
                    </div>
                  </div>
                  <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
                    <div className="text-[10px] text-[var(--fg-subtle)]">Çalışma Süresi</div>
                    <div className="text-sm font-bold mt-0.5 text-[var(--fg)]">
                      {rt ? formatDuration(rt.uptime_seconds) : "—"}
                    </div>
                    <div className="text-[10px] text-[var(--fg-muted)] truncate">
                      TEFAS {rt?.tefas_limiter?.total_requests ?? 0} · KAP {rt?.kap_limiter?.total_requests ?? 0}
                    </div>
                  </div>
                </div>
              )}
            </>
          )}

          {tab === "sources" && (
            <div className="space-y-2.5">
              {(activity?.sources ?? []).map((src) => (
                <div
                  key={src.key}
                  className="p-3.5 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]/25 space-y-1.5"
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
