import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { ChevronDown, ChevronRight, Download, Layers, Loader2, RefreshCw, Sparkles } from "lucide-react";
import { EChart } from "../EChart";
import type { FundExposureBreakdown, FundHoldingItem, FundHoldingsReport } from "../../lib/api";
import { formatAssetClass } from "../../lib/assetLabels";
import { cn, formatPct } from "../../lib/format";

interface FundHoldingsSectionProps {
  reports: FundHoldingsReport[];
  fallbackReport: FundHoldingsReport | null;
  exposureBreakdown?: FundExposureBreakdown | null;
  dark?: boolean;
  loadingSync: boolean;
  resolvingNames?: boolean;
  onFetchLatest: () => void;
  onSyncHistory: (months: number) => void;
  onResolveInstruments?: () => void;
  onSelectInstrument?: (key: string) => void;
  onSelectFund?: (code: string) => void;
}

const GROUP_COLORS = ["#38bdf8", "#2dd4bf", "#818cf8", "#fbbf24", "#fb7185", "#a78bfa", "#34d399"];

export function FundHoldingsSection({
  reports,
  fallbackReport,
  exposureBreakdown,
  dark = false,
  loadingSync,
  resolvingNames = false,
  onFetchLatest,
  onSyncHistory,
  onResolveInstruments,
  onSelectInstrument,
  onSelectFund,
}: FundHoldingsSectionProps) {
  const effectiveReports = useMemo(() => {
    if (reports.length > 0) return reports;
    if (fallbackReport && (fallbackReport.holdings?.length ?? 0) > 0) return [fallbackReport];
    return [];
  }, [reports, fallbackReport]);

  const [selectedIdx, setSelectedIdx] = useState(0);
  const [collapsedGroups, setCollapsedGroups] = useState<Set<string>>(new Set());
  const [exposureTab, setExposureTab] = useState<"sectors" | "countries" | "asset_classes">("sectors");

  const activeReport = effectiveReports[Math.min(selectedIdx, Math.max(0, effectiveReports.length - 1))] ?? null;
  const items = activeReport?.holdings ?? [];
  const exited = activeReport?.exited_holdings ?? [];
  const hasPrev = selectedIdx < effectiveReports.length - 1;
  // Yoğunlaşma seçili rapora aittir; sayfa geneli değer yalnızca en güncel rapor için geçerli.
  const breakdown =
    activeReport?.exposure_breakdown ?? (selectedIdx === 0 ? exposureBreakdown : null) ?? null;

  const grouped = useMemo(() => {
    const map = new Map<string, { key: string; label: string; totalPct: number; items: FundHoldingItem[] }>();
    for (const it of items) {
      const k = String(it.asset_class || "other").toLowerCase();
      const lbl = formatAssetClass(k);
      let grp = map.get(k);
      if (!grp) {
        grp = { key: k, label: lbl, totalPct: 0, items: [] };
        map.set(k, grp);
      }
      grp.totalPct += Number(it.weight_pct ?? 0);
      grp.items.push(it);
    }
    return Array.from(map.values()).sort((a, b) => b.totalPct - a.totalPct);
  }, [items]);

  const toggleGroup = (k: string) => {
    setCollapsedGroups((prev) => {
      const next = new Set(prev);
      if (next.has(k)) next.delete(k);
      else next.add(k);
      return next;
    });
  };

  const exposureRows = useMemo(() => {
    if (!breakdown) return [];
    const list =
      exposureTab === "sectors"
        ? breakdown.sectors
        : exposureTab === "countries"
          ? breakdown.countries
          : breakdown.asset_classes;
    return list.slice(0, 10);
  }, [breakdown, exposureTab]);

  const exposureChartOption = useMemo<EChartsOption>(() => {
    if (!exposureRows.length) return {};
    const ordered = [...exposureRows].reverse();
    const axisColor = dark ? "#94a3b8" : "#64748b";
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (val) => `%${Number(val ?? 0).toFixed(2).replace(".", ",")}`,
      },
      grid: { left: 12, right: 48, top: 8, bottom: 8, containLabel: true },
      xAxis: {
        type: "value",
        max: (val) => Math.min(100, Math.ceil((val.max + 4) / 5) * 5),
        axisLabel: { color: axisColor, fontSize: 10.5, formatter: "%{value}" },
        splitLine: { lineStyle: { color: dark ? "rgba(148,163,184,0.12)" : "rgba(148,163,184,0.22)" } },
      },
      yAxis: {
        type: "category",
        data: ordered.map((r) => r.label),
        axisTick: { show: false },
        axisLine: { show: false },
        axisLabel: {
          color: dark ? "#e2e8f0" : "#1e293b",
          fontSize: 11.5,
          width: 170,
          overflow: "truncate",
        },
      },
      series: [
        {
          type: "bar",
          barMaxWidth: 16,
          data: ordered.map((r, i) => ({
            value: Number(r.pct.toFixed(2)),
            itemStyle: {
              color: GROUP_COLORS[(ordered.length - 1 - i) % GROUP_COLORS.length],
              borderRadius: [0, 6, 6, 0],
            },
          })),
          label: {
            show: true,
            position: "right",
            fontSize: 11,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            color: axisColor,
            formatter: (p: unknown) => {
              const v = (p as { value?: number }).value ?? 0;
              return `%${v.toFixed(1).replace(".", ",")}`;
            },
          },
        },
      ],
    };
  }, [exposureRows, dark]);

  const hasExposureChart =
    Boolean(breakdown) &&
    ((breakdown?.sectors.length ?? 0) > 0 ||
      (breakdown?.countries.length ?? 0) > 0 ||
      (breakdown?.asset_classes.length ?? 0) > 0);

  return (
    <div className="card overflow-hidden">
      <div className="px-5 py-4 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold tracking-tight">KAP Portföy İçeriği (X-Ray)</h2>
          <p className="text-[11px] text-[var(--fg-muted)] mt-0.5 tabular-nums">
            {activeReport?.report_date
              ? `Dönem: ${activeReport.report_date} · Toplam ağırlık: %${activeReport.sum_weight_pct ?? "—"} · ${items.length} kalem`
              : "Resmi aylık Portföy Dağılım Raporu"}
            {hasPrev && " · önceki aya göre değişim gösteriliyor"}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {effectiveReports.length > 1 && (
            <div className="flex flex-wrap items-center gap-1">
              {effectiveReports.slice(0, 6).map((rep, idx) => (
                <button
                  key={rep.report_id ?? rep.report_date ?? idx}
                  type="button"
                  onClick={() => setSelectedIdx(idx)}
                  className={cn(
                    "px-2.5 py-1 rounded-full text-[11px] font-mono border cursor-pointer transition-colors",
                    selectedIdx === idx
                      ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                      : "border-[var(--border)] text-[var(--fg-muted)] hover:text-[var(--fg)]"
                  )}
                >
                  {(rep.report_date ?? `R${idx + 1}`).length >= 10
                    ? `${(rep.report_date ?? "").slice(8, 10)}.${(rep.report_date ?? "").slice(5, 7)}.${(rep.report_date ?? "").slice(2, 4)}`
                    : (rep.report_date ?? `R${idx + 1}`).slice(0, 7)}
                </button>
              ))}
            </div>
          )}

          {effectiveReports.length === 0 ? (
            <button
              type="button"
              onClick={onFetchLatest}
              disabled={loadingSync}
              className="btn-primary py-1.5 text-xs"
            >
              {loadingSync ? (
                <Loader2 className="w-3.5 h-3.5 animate-spin" />
              ) : (
                <Download className="w-3.5 h-3.5" />
              )}
              {loadingSync ? "Ayrıştırılıyor…" : "PDF Raporu Çek"}
            </button>
          ) : (
            <>
              {onResolveInstruments &&
                items.some(
                  (it) =>
                    !it.resolved_source &&
                    !["repo", "deposit", "cash_collateral", "fx_cash"].includes(
                      String(it.asset_class || "").toLowerCase()
                    )
                ) && (
                  <button
                    type="button"
                    onClick={onResolveInstruments}
                    disabled={resolvingNames}
                    className="btn-ghost py-1.5 px-2.5 text-xs"
                    title="Ham ISIN/kodları resmi şirket, ETF, Eurobond ve sektör bilgileriyle eşle"
                  >
                    {resolvingNames ? (
                      <Loader2 className="w-3.5 h-3.5 animate-spin" />
                    ) : (
                      <Sparkles className="w-3.5 h-3.5 text-[var(--accent)]" />
                    )}
                    {resolvingNames ? "Eşleniyor…" : "Enstrümanları Eşle"}
                  </button>
                )}
              <button
                type="button"
                onClick={() => onSyncHistory(6)}
                disabled={loadingSync}
                className="btn-ghost py-1.5 px-2.5 text-xs"
                title="Son 6 ayın KAP portföy dağılım raporlarını çek ve karşılaştır"
              >
                {loadingSync ? (
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                ) : (
                  <RefreshCw className="w-3.5 h-3.5" />
                )}
                {loadingSync ? "Çekiliyor…" : "Geçmiş Ayları Çek"}
              </button>
            </>
          )}
        </div>
      </div>

      {items.length === 0 ? (
        <div className="p-10 text-center text-xs text-[var(--fg-muted)]">
          Bu fon için henüz ayrıştırılmış KAP Portföy Dağılım Raporu bulunmuyor.
        </div>
      ) : (
        <div className="p-5 space-y-4">
          {/* Look-Through Sector / Country / Asset-Class Exposure Chart */}
          {hasExposureChart && (
            <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface-subtle)]/35 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2.5">
                <div className="flex items-center gap-2 min-w-0">
                  <span className="w-7 h-7 rounded-lg bg-indigo-500/14 text-indigo-500 dark:text-indigo-300 flex items-center justify-center shrink-0">
                    <Layers className="w-3.5 h-3.5" />
                  </span>
                  <div className="min-w-0">
                    <div className="text-xs font-semibold text-[var(--fg)]">
                      Sektör, Ülke & Tür Yoğunlaşması
                    </div>
                    <div className="text-[10.5px] text-[var(--fg-muted)] truncate">
                      Eşleştirilmiş enstrüman ağırlıkları (en büyük 10 kalem)
                    </div>
                  </div>
                </div>

                <div className="seg-group">
                  {(
                    [
                      ["sectors", "Sektör"],
                      ["countries", "Ülke"],
                      ["asset_classes", "Tür"],
                    ] as const
                  ).map(([k, lbl]) => (
                    <button
                      key={k}
                      type="button"
                      onClick={() => setExposureTab(k)}
                      className={cn(
                        "seg-btn px-2.5 text-[11px]",
                        exposureTab === k && "seg-btn-active"
                      )}
                    >
                      {lbl}
                    </button>
                  ))}
                </div>
              </div>

              {(breakdown?.lookthrough_funds?.length ?? 0) > 0 && (
                <div className="flex flex-wrap items-center gap-1.5 px-2.5 py-1.5 rounded-xl bg-teal-500/8 border border-teal-500/20 text-[11px] text-[var(--fg-muted)]">
                  <span className="font-semibold text-teal-600 dark:text-teal-300">
                    Dolaylı fon içeriği dahil:
                  </span>
                  {breakdown!.lookthrough_funds.slice(0, 6).map((lf) => (
                    <button
                      key={lf.fund_code}
                      type="button"
                      onClick={() => onSelectFund?.(lf.fund_code)}
                      className={cn(
                        "inline-flex items-center gap-1 px-1.5 py-0.2 rounded-md bg-[var(--surface)] border border-[var(--border)] font-mono text-[10.5px] text-[var(--fg)]",
                        onSelectFund && "hover:border-[var(--accent)] hover:text-[var(--accent)] cursor-pointer"
                      )}
                      title={
                        lf.source === "kap_pdf"
                          ? "Alt fonun KAP portföy PDF içeriği ağırlıklandırılarak dahil edildi"
                          : "Alt fonun TEFAS varlık dağılımı ağırlıklandırılarak dahil edildi"
                      }
                    >
                      <span>{lf.fund_code}</span>
                      <span className="text-[var(--fg-subtle)]">%{lf.weight_pct.toFixed(1)}</span>
                    </button>
                  ))}
                  {breakdown!.lookthrough_funds.length > 6 && (
                    <span className="text-[10.5px] text-[var(--fg-subtle)]">
                      +{breakdown!.lookthrough_funds.length - 6} fon
                    </span>
                  )}
                </div>
              )}

              {exposureRows.length > 0 ? (
                <EChart
                  option={exposureChartOption}
                  height={Math.max(150, exposureRows.length * 28 + 26)}
                  dark={dark}
                />
              ) : (
                <div className="py-6 text-center text-xs text-[var(--fg-muted)]">
                  Bu görünüm için eşleştirilmiş veri henüz oluşmadı.
                </div>
              )}
            </div>
          )}

          {/* Group Weight Overview Bar */}
          <div className="h-2.5 w-full rounded-full overflow-hidden flex gap-[2px] bg-[var(--surface-subtle)]">
            {grouped.map((g, idx) => (
              <div
                key={g.key}
                className="h-full first:rounded-l-full last:rounded-r-full"
                style={{
                  width: `${Math.max(1.5, g.totalPct)}%`,
                  backgroundColor: GROUP_COLORS[idx % GROUP_COLORS.length],
                }}
                title={`${g.label}: %${g.totalPct.toFixed(2)}`}
              />
            ))}
          </div>

          {/* Accordion Groups */}
          <div className="space-y-2.5">
            {grouped.map((grp, idx) => {
              const color = GROUP_COLORS[idx % GROUP_COLORS.length];
              const isCollapsed = collapsedGroups.has(grp.key);
              return (
                <div
                  key={grp.key}
                  className="rounded-2xl border border-[var(--border)] overflow-hidden"
                >
                  <button
                    type="button"
                    onClick={() => toggleGroup(grp.key)}
                    className="w-full px-4 py-2.5 bg-[var(--surface-subtle)]/55 hover:bg-[var(--surface-subtle)] flex items-center justify-between gap-2 text-xs cursor-pointer transition-colors"
                  >
                    <div className="flex items-center gap-2.5">
                      {isCollapsed ? (
                        <ChevronRight className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                      ) : (
                        <ChevronDown className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                      )}
                      <span
                        className="w-2.5 h-2.5 rounded-full shrink-0"
                        style={{ backgroundColor: color }}
                      />
                      <span className="font-semibold text-[var(--fg)]">{grp.label}</span>
                      <span className="text-[11px] text-[var(--fg-subtle)] tabular-nums">
                        {grp.items.length} kalem
                      </span>
                    </div>
                    <span className="font-mono font-semibold tabular-nums text-[var(--fg)]">
                      {formatPct(grp.totalPct, false)}
                    </span>
                  </button>

                  {!isCollapsed && (
                    <div className="divide-y divide-[var(--border)] max-h-72 overflow-y-auto">
                      {grp.items.map((it, i) => {
                        const title = it.display_ticker || it.ticker || it.canonical_id || "—";
                        const sub = it.display_name || it.name || it.raw_name || "";
                        const showSub = sub && sub !== title;
                        const instKey = it.canonical_key || it.canonical_id || it.isin || it.ticker;
                        const isClickable =
                          Boolean(onSelectInstrument && instKey) &&
                          !["repo", "deposit", "cash_collateral", "fx_cash"].includes(
                            String(it.asset_class || "").toLowerCase()
                          );
                        return (
                          <div
                            key={`${it.canonical_key ?? it.canonical_id ?? title}-${i}`}
                            onClick={() => {
                              if (isClickable && instKey) onSelectInstrument!(instKey);
                            }}
                            className={cn(
                              "px-4 py-2 flex items-center justify-between gap-3 text-xs hover:bg-[var(--surface-hover)]/75 tabular-nums transition-colors",
                              isClickable && "cursor-pointer"
                            )}
                            title={
                              isClickable
                                ? "Enstrüman detayı ve taşıyan fonları görmek için tıkla"
                                : undefined
                            }
                          >
                            <div className="min-w-0 flex items-center gap-2">
                              <span
                                className={cn(
                                  "font-semibold shrink-0",
                                  isClickable
                                    ? "text-[var(--fg)] hover:text-[var(--accent)]"
                                    : "text-[var(--fg)]"
                                )}
                              >
                                {title}
                              </span>
                              {showSub && (
                                <span className="text-[11px] text-[var(--fg-muted)] truncate">
                                  {sub}
                                </span>
                              )}
                              {(it.sector_tr || it.security_type) && (
                                <span
                                  className={cn(
                                    "hidden sm:inline text-[10px] px-1.5 py-0.2 rounded-full font-medium shrink-0",
                                    it.sector_tr
                                      ? "bg-indigo-500/10 text-indigo-600 dark:text-indigo-300"
                                      : "bg-[var(--surface-subtle)] text-[var(--fg-muted)] border border-[var(--border)]"
                                  )}
                                >
                                  {it.sector_tr || it.security_type}
                                </span>
                              )}
                              {it.is_new && (
                                <span className="text-[10px] px-1.5 py-0.2 rounded-full bg-sky-500/14 text-sky-600 dark:text-sky-300 font-semibold shrink-0">
                                  Yeni
                                </span>
                              )}
                            </div>

                            <div className="flex items-center gap-3 shrink-0">
                              {hasPrev && !it.is_new && it.delta_pct != null && Math.abs(it.delta_pct) >= 0.05 && (
                                <span
                                  className={cn(
                                    "text-[10.5px] font-semibold px-1.5 py-0.2 rounded-full",
                                    it.delta_pct > 0
                                      ? "bg-emerald-500/12 text-[var(--positive)]"
                                      : "bg-rose-500/12 text-[var(--negative)]"
                                  )}
                                >
                                  {it.delta_pct > 0 ? "+" : ""}
                                  {it.delta_pct.toFixed(2).replace(".", ",")}p
                                </span>
                              )}
                              <span className="font-mono font-semibold w-14 text-right">
                                {it.weight_pct !== undefined ? formatPct(it.weight_pct, false) : "—"}
                              </span>
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}
                </div>
              );
            })}
          </div>

          {/* Exited holdings strip */}
          {hasPrev && exited.length > 0 && (
            <div className="pt-2 border-t border-[var(--border)] space-y-2">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                Önceki Aydan Çıkan Pozisyonlar
              </div>
              <div className="flex flex-wrap gap-1.5">
                {exited.map((ex) => (
                  <span
                    key={ex.canonical_id}
                    className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-rose-500/8 border border-rose-500/20 text-[11px] text-[var(--fg-muted)] tabular-nums"
                  >
                    <span className="font-medium text-[var(--fg)]">{ex.ticker || ex.name}</span>
                    <span className="text-[var(--negative)]">−%{ex.prev_weight_pct.toFixed(2)}</span>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
