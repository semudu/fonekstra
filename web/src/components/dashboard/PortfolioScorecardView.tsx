import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import {
  Activity,
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CheckCircle2,
  Clock,
  Info,
  Layers,
  Percent,
  Shield,
  Sparkles,
  TrendingUp,
  Users,
} from "lucide-react";
import { EChart } from "../EChart";
import { ModernOverlapExplorer } from "./ModernOverlapExplorer";
import { RiskBar } from "../ui/RiskBar";
import { ScoreBadge } from "../ui/ScoreBadge";
import type { PortfolioScorecard } from "../../lib/api";
import { formatAssetClass, isEquityAssetClass, isFixedIncomeOrCashClass } from "../../lib/assetLabels";
import {
  cn,
  formatPct,
  formatSignedFlowShort,
  formatTLCompact,
  pnlColorClass,
} from "../../lib/format";

interface PortfolioScorecardViewProps {
  scorecard: PortfolioScorecard | null;
  loading: boolean;
  privacyMode: boolean;
  dark: boolean;
  onOpenFundDetail: (code: string) => void;
  onSelectInstrument?: (key: string) => void;
}

const BAR_COLORS = ["#38bdf8", "#2dd4bf", "#818cf8", "#fbbf24", "#fb7185", "#a78bfa", "#34d399"];

export function PortfolioScorecardView({
  scorecard,
  loading,
  privacyMode,
  dark,
  onOpenFundDetail,
  onSelectInstrument,
}: PortfolioScorecardViewProps) {
  const [exposureTab, setExposureTab] = useState<"sectors" | "countries" | "asset_classes" | "founders">("sectors");
  const [instFilter, setInstFilter] = useState<"equity" | "all" | "fixed">("all");
  const [showAllInsts, setShowAllInsts] = useState(false);
  const [attrPeriod, setAttrPeriod] = useState<"total" | "month" | "week" | "day">("total");
  const [pulseWindow, setPulseWindow] = useState<"30d" | "90d">("30d");

  const exposureRows = useMemo(() => {
    const lt = scorecard?.lookthrough_exposure;
    if (!lt) return [];
    const list =
      exposureTab === "sectors"
        ? lt.sectors
        : exposureTab === "countries"
          ? lt.countries
          : exposureTab === "asset_classes"
            ? lt.asset_classes
            : lt.founders;
    return list.slice(0, 10);
  }, [scorecard, exposureTab]);

  const exposureChartOption = useMemo<EChartsOption>(() => {
    if (!exposureRows.length) return {};
    const ordered = [...exposureRows].reverse();
    const axisColor = dark ? "#94a3b8" : "#64748b";
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : [params];
          const first = arr[0] as { dataIndex?: number } | undefined;
          const row = ordered[first?.dataIndex ?? -1];
          if (!row) return "";
          return `<div style="font-size:12px"><b>${row.label}</b><br/>%${row.pct.toFixed(2).replace(".", ",")} · ${formatTLCompact(row.value_tl, privacyMode)}</div>`;
        },
      },
      grid: { left: 10, right: 54, top: 6, bottom: 6, containLabel: true },
      xAxis: {
        type: "value",
        max: (val) => Math.min(100, Math.ceil((val.max + 5) / 5) * 5),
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
          width: 175,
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
              color: BAR_COLORS[(ordered.length - 1 - i) % BAR_COLORS.length],
              borderRadius: [0, 6, 6, 0],
            },
          })),
          label: {
            show: true,
            position: "right",
            fontSize: 11,
            fontFamily: "ui-monospace, SFMono-Regular, Menlo, monospace",
            color: axisColor,
            formatter: (p: unknown) => `%${Number((p as { value?: number }).value ?? 0).toFixed(1).replace(".", ",")}`,
          },
        },
      ],
    };
  }, [exposureRows, dark, privacyMode]);

  const attrRows = useMemo(() => {
    const raw = scorecard?.attribution?.[attrPeriod] ?? [];
    return [...raw].sort((a, b) => b.impact_pp - a.impact_pp);
  }, [scorecard, attrPeriod]);

  const attrChartOption = useMemo<EChartsOption>(() => {
    if (!attrRows.length) return {};
    const ordered = [...attrRows].reverse();
    const axisColor = dark ? "#94a3b8" : "#64748b";
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : [params];
          const first = arr[0] as { dataIndex?: number } | undefined;
          const row = ordered[first?.dataIndex ?? -1];
          if (!row) return "";
          const sign = row.pnl_tl > 0 ? "+" : "";
          const ppSign = row.impact_pp > 0 ? "+" : "";
          return `<div style="font-size:12px">
            <b>${row.fund_code}</b> · ${row.title}<br/>
            Portföy Etkisi: <b>${ppSign}${row.impact_pp.toFixed(2).replace(".", ",")} puan</b><br/>
            Tutar Katkısı: <b>${sign}${formatTLCompact(row.pnl_tl, privacyMode)}</b> (Fon %${row.return_pct.toFixed(1)})
          </div>`;
        },
      },
      grid: { left: 10, right: 56, top: 8, bottom: 8, containLabel: true },
      xAxis: {
        type: "value",
        axisLabel: { color: axisColor, fontSize: 10.5, formatter: "{value}p" },
        splitLine: { lineStyle: { color: dark ? "rgba(148,163,184,0.12)" : "rgba(148,163,184,0.22)" } },
      },
      yAxis: {
        type: "category",
        data: ordered.map((r) => r.fund_code),
        axisTick: { show: false },
        axisLine: { show: false },
        axisLabel: { color: dark ? "#e2e8f0" : "#1e293b", fontSize: 11.5, fontFamily: "ui-monospace, monospace", fontWeight: 600 },
      },
      series: [
        {
          type: "bar",
          barMaxWidth: 16,
          data: ordered.map((r) => ({
            value: Number(r.impact_pp.toFixed(2)),
            itemStyle: {
              color: r.impact_pp >= 0 ? "#10b981" : "#f43f5e",
              borderRadius: r.impact_pp >= 0 ? [0, 6, 6, 0] : [6, 0, 0, 6],
            },
          })),
          label: {
            show: true,
            position: "right",
            fontSize: 10.5,
            fontFamily: "ui-monospace, monospace",
            color: axisColor,
            formatter: (p: unknown) => {
              const v = Number((p as { value?: number }).value ?? 0);
              return `${v > 0 ? "+" : ""}${v.toFixed(2).replace(".", ",")}p`;
            },
          },
        },
      ],
    };
  }, [attrRows, dark, privacyMode]);

  const pulseChartOption = useMemo<EChartsOption>(() => {
    const list = scorecard?.market_pulse?.per_fund ?? [];
    if (!list.length) return {};
    const ordered = [...list]
      .filter((f) => (pulseWindow === "30d" ? f.flow_30d_pct : f.flow_90d_pct) != null)
      .sort((a, b) => {
        const va = Number((pulseWindow === "30d" ? a.flow_30d_pct : a.flow_90d_pct) ?? 0);
        const vb = Number((pulseWindow === "30d" ? b.flow_30d_pct : b.flow_90d_pct) ?? 0);
        return va - vb;
      });
    if (!ordered.length) return {};
    const axisColor = dark ? "#94a3b8" : "#64748b";
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        formatter: (params: unknown) => {
          const arr = Array.isArray(params) ? params : [params];
          const first = arr[0] as { dataIndex?: number } | undefined;
          const f = ordered[first?.dataIndex ?? -1];
          if (!f) return "";
          const fp = pulseWindow === "30d" ? f.flow_30d_pct : f.flow_90d_pct;
          const nf = pulseWindow === "30d" ? f.net_flow_30d_tl : f.net_flow_90d_tl;
          const id = pulseWindow === "30d" ? f.investor_delta_30d : f.investor_delta_90d;
          return `<div style="font-size:12px">
            <b>${f.fund_code}</b> (Portföy %${f.weight_pct.toFixed(1)})<br/>
            Net Akış: <b>${formatSignedFlowShort(nf)} (${formatPct(fp)})</b><br/>
            Yatırımcı Değişimi: <b>${id != null ? (id > 0 ? `+${id.toLocaleString("tr-TR")}` : id.toLocaleString("tr-TR")) : "—"} kişi</b>
          </div>`;
        },
      },
      grid: { left: 10, right: 56, top: 8, bottom: 8, containLabel: true },
      xAxis: {
        type: "value",
        axisLabel: { color: axisColor, fontSize: 10.5, formatter: "%{value}" },
        splitLine: { lineStyle: { color: dark ? "rgba(148,163,184,0.12)" : "rgba(148,163,184,0.22)" } },
      },
      yAxis: {
        type: "category",
        data: ordered.map((f) => f.fund_code),
        axisTick: { show: false },
        axisLine: { show: false },
        axisLabel: { color: dark ? "#e2e8f0" : "#1e293b", fontSize: 11.5, fontFamily: "ui-monospace, monospace", fontWeight: 600 },
      },
      series: [
        {
          type: "bar",
          barMaxWidth: 16,
          data: ordered.map((f) => {
            const v = Number((pulseWindow === "30d" ? f.flow_30d_pct : f.flow_90d_pct) ?? 0);
            return {
              value: Number(v.toFixed(2)),
              itemStyle: {
                color: v >= 0 ? "#2dd4bf" : "#fb7185",
                borderRadius: v >= 0 ? [0, 6, 6, 0] : [6, 0, 0, 6],
              },
            };
          }),
          label: {
            show: true,
            position: "right",
            fontSize: 10.5,
            fontFamily: "ui-monospace, monospace",
            color: axisColor,
            formatter: (p: unknown) => {
              const v = Number((p as { value?: number }).value ?? 0);
              return `${v > 0 ? "+" : ""}%${v.toFixed(1).replace(".", ",")}`;
            },
          },
        },
      ],
    };
  }, [scorecard, pulseWindow, dark]);

  const filteredInstruments = useMemo(() => {
    const all = scorecard?.xray?.top_instruments ?? [];
    if (instFilter === "equity") return all.filter((i) => isEquityAssetClass(i.asset_class));
    if (instFilter === "fixed") return all.filter((i) => isFixedIncomeOrCashClass(i.asset_class));
    return all;
  }, [scorecard, instFilter]);

  if (loading && !scorecard) {
    return (
      <div className="space-y-4 animate-pulse">
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
          <div className="lg:col-span-5 card h-52 bg-[var(--surface-subtle)]/30" />
          <div className="lg:col-span-7 card h-52 bg-[var(--surface-subtle)]/30" />
        </div>
        <div className="card h-64 bg-[var(--surface-subtle)]/30" />
      </div>
    );
  }

  if (!scorecard || !scorecard.has_open_positions) {
    return (
      <div className="card p-10 text-center text-xs text-[var(--fg-muted)]">
        Portföy karnesi ve X-Ray analizi için en az bir açık pozisyon gereklidir.
      </div>
    );
  }

  const sb = scorecard.score_breakdown;
  const rp = scorecard.risk_profile;
  const st = scorecard.stability_metrics;
  const cl = scorecard.cost_and_liquidity;
  const mp = scorecard.market_pulse;
  const lt = scorecard.lookthrough_exposure;
  const xr = scorecard.xray;

  const subScores = sb
    ? [sb.fund_quality, sb.risk_adjusted, sb.diversification, sb.cost_tax]
    : [];
  const visibleInsts = showAllInsts ? filteredInstruments.slice(0, 25) : filteredInstruments.slice(0, 8);

  return (
    <div className="space-y-5">
      {/* Row 1: Portfolio Health Scorecard + Risk Profile + Radar Insights */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Scorecard Hero */}
        <div className="xl:col-span-5 card p-5 space-y-4">
          <div className="flex items-start justify-between gap-3">
            <div>
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                Portföy Karnesi (Kendi Fonun)
              </div>
              <h2 className="text-base font-semibold tracking-tight mt-0.5">
                Sağlık Skoru & Risk Profili
              </h2>
            </div>
            <ScoreBadge score={scorecard.score} />
          </div>

          {/* 4 Transparent Sub-Score Bars */}
          <div className="space-y-2.5">
            {subScores.map((item) => (
              <div key={item.label} className="space-y-1">
                <div className="flex items-center justify-between text-xs tabular-nums">
                  <span className="text-[var(--fg-muted)]">
                    {item.label}{" "}
                    <span className="text-[10.5px] text-[var(--fg-subtle)]">(%{item.weight})</span>
                  </span>
                  <span className="font-mono font-semibold text-[var(--fg)]">
                    {Math.round(item.score)} / 100
                  </span>
                </div>
                <div className="h-1.5 w-full rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                  <div
                    className={cn(
                      "h-full rounded-full",
                      item.score >= 70
                        ? "bg-emerald-500"
                        : item.score >= 50
                          ? "bg-sky-500"
                          : "bg-amber-500"
                    )}
                    style={{ width: `${Math.min(100, Math.max(4, item.score))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>

          {/* SPK Risk & Diversification Benefit */}
          {rp && (
            <div className="pt-3 border-t border-[var(--border)] flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1">
                <div className="text-[11px] text-[var(--fg-subtle)]">
                  SPK Eşdeğer Risk · <strong className="text-[var(--fg)]">{rp.risk_label}</strong>
                </div>
                <RiskBar value={rp.display_spk_risk} />
              </div>
              <div className="text-right text-[11px] tabular-nums">
                {rp.weighted_spk_risk != null && (
                  <div className="text-[var(--fg-muted)]">
                    Fon ort.: <b className="text-[var(--fg)]">{rp.weighted_spk_risk}/7</b>
                  </div>
                )}
                {rp.diversification_benefit_pct != null && rp.diversification_benefit_pct > 1 && (
                  <div className="text-emerald-600 dark:text-emerald-300 font-medium">
                    −%{rp.diversification_benefit_pct.toFixed(0)} çeşitlendirme kazancı
                  </div>
                )}
              </div>
            </div>
          )}
        </div>

        {/* Right: CIO Radar Insights + Strengths/Weaknesses */}
        <div className="xl:col-span-7 card p-5 space-y-4">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="w-8 h-8 rounded-xl bg-indigo-500/14 text-indigo-500 dark:text-indigo-300 flex items-center justify-center shrink-0">
                <Sparkles className="w-4 h-4" />
              </span>
              <div>
                <h2 className="text-sm font-semibold tracking-tight">Portföy Radarı</h2>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  Gerçek ağırlık, çakışma, likidite ve piyasa akışından otomatik gözlemler
                </p>
              </div>
            </div>
          </div>

          {scorecard.radar_insights.length > 0 && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-2.5">
              {scorecard.radar_insights.map((ins, i) => (
                <div
                  key={i}
                  className={cn(
                    "p-3 rounded-xl border text-xs space-y-1",
                    ins.severity === "warn"
                      ? "border-amber-500/25 bg-amber-500/7"
                      : ins.severity === "positive"
                        ? "border-emerald-500/25 bg-emerald-500/7"
                        : "border-[var(--border)] bg-[var(--surface-subtle)]/45"
                  )}
                >
                  <div className="flex items-center gap-1.5 font-semibold text-[var(--fg)]">
                    {ins.severity === "warn" ? (
                      <AlertTriangle className="w-3.5 h-3.5 text-amber-500 shrink-0" />
                    ) : ins.severity === "positive" ? (
                      <CheckCircle2 className="w-3.5 h-3.5 text-emerald-500 shrink-0" />
                    ) : (
                      <Info className="w-3.5 h-3.5 text-sky-500 shrink-0" />
                    )}
                    <span>{ins.title}</span>
                  </div>
                  <p className="text-[11px] text-[var(--fg-muted)] leading-relaxed">{ins.detail}</p>
                </div>
              ))}
            </div>
          )}

          {sb && (sb.strengths.length > 0 || sb.weaknesses.length > 0) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-2 border-t border-[var(--border)] text-[11.5px]">
              <div className="space-y-1">
                <div className="text-[10.5px] font-semibold uppercase tracking-wider text-emerald-600 dark:text-emerald-300">
                  Güçlü Yönler
                </div>
                {sb.strengths.length === 0 ? (
                  <p className="text-[var(--fg-subtle)]">—</p>
                ) : (
                  sb.strengths.map((s, i) => (
                    <div key={i} className="text-[var(--fg-muted)] flex items-start gap-1.5">
                      <span className="text-emerald-500 mt-0.5">•</span>
                      <span>{s}</span>
                    </div>
                  ))
                )}
              </div>
              <div className="space-y-1">
                <div className="text-[10.5px] font-semibold uppercase tracking-wider text-amber-600 dark:text-amber-300">
                  İyileştirme Alanları
                </div>
                {sb.weaknesses.length === 0 ? (
                  <p className="text-[var(--fg-subtle)]">Öne çıkan belirgin risk sinyali yok.</p>
                ) : (
                  sb.weaknesses.map((w, i) => (
                    <div key={i} className="text-[var(--fg-muted)] flex items-start gap-1.5">
                      <span className="text-amber-500 mt-0.5">•</span>
                      <span>{w}</span>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Row 2: Stability Metrics + Cost/Tax + Liquidity (Sell Valor) */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Stability KPIs */}
        <div className="xl:col-span-7 card p-5 space-y-3.5">
          <div className="flex items-center gap-2">
            <Activity className="w-4 h-4 text-[var(--accent)]" />
            <div>
              <h2 className="text-sm font-semibold tracking-tight">İstikrar & Risk Metrikleri (1Y TWR)</h2>
              <p className="text-[11px] text-[var(--fg-muted)]">
                Nakit giriş-çıkışından arındırılmış gerçek portföy performansı
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 tabular-nums">
            <StatTile label="Sharpe Oranı" value={st?.sharpe_1y != null ? st.sharpe_1y.toFixed(2) : "—"} />
            <StatTile label="Sortino Oranı" value={st?.sortino_1y != null ? st.sortino_1y.toFixed(2) : "—"} />
            <StatTile
              label="Yıllık Volatilite"
              value={st?.volatility_1y != null ? formatPct(st.volatility_1y, false) : "—"}
            />
            <StatTile
              label="Max Düşüş (DD)"
              value={st?.max_drawdown_pct != null ? formatPct(st.max_drawdown_pct, false) : "—"}
              tone="neg"
            />
            <StatTile
              label="Pozitif Gün"
              value={st?.positive_days_pct != null ? `%${st.positive_days_pct.toFixed(1)}` : "—"}
            />
            <StatTile
              label="Efektif Pozisyon"
              value={st?.effective_positions_count ? `${st.effective_positions_count} fon` : "—"}
            />
            <StatTile
              label="En İyi Ay"
              value={st?.best_month ? formatPct(st.best_month.return_pct) : "—"}
              sub={st?.best_month?.month}
              tone="pos"
            />
            <StatTile
              label="En Kötü Ay"
              value={st?.worst_month ? formatPct(st.worst_month.return_pct) : "—"}
              sub={st?.worst_month?.month}
              tone="neg"
            />
          </div>
        </div>

        {/* Cost, Stopaj & Liquidity (Valor) */}
        <div className="xl:col-span-5 card p-5 space-y-4">
          <div className="flex items-center gap-2">
            <Clock className="w-4 h-4 text-teal-500" />
            <div>
              <h2 className="text-sm font-semibold tracking-tight">Maliyet, Vergi & Nakde Dönüş</h2>
              <p className="text-[11px] text-[var(--fg-muted)]">
                Yıllık yönetim gideri (TER), stopaj ve satış valörü profili
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2.5 tabular-nums">
            <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
              <div className="text-[10.5px] text-[var(--fg-subtle)] flex items-center gap-1">
                <Percent className="w-3 h-3" /> Ağırlıklı Yıllık TER
              </div>
              <div className="text-sm font-bold mt-1">
                {cl?.weighted_ter_pct != null ? formatPct(cl.weighted_ter_pct, false) : "—"}
              </div>
              <div className="text-[10.5px] text-[var(--fg-muted)]">
                ~{formatTLCompact(cl?.estimated_annual_fee_tl, privacyMode)} / yıl
              </div>
            </div>

            <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
              <div className="text-[10.5px] text-[var(--fg-subtle)] flex items-center gap-1">
                <Shield className="w-3 h-3" /> Stopaj Muaf (%0)
              </div>
              <div className="text-sm font-bold mt-1 text-emerald-600 dark:text-emerald-300">
                %{cl?.tax_exempt_pct.toFixed(1).replace(".", ",")}
              </div>
              <div className="text-[10.5px] text-[var(--fg-muted)]">
                Tahmini vergi: {formatTLCompact(cl?.estimated_tax_tl, privacyMode)}
              </div>
            </div>
          </div>

          {/* Liquidity / Valor Bar */}
          {cl && cl.liquidity_buckets.length > 0 && (
            <div className="space-y-2 pt-1">
              <div className="flex items-center justify-between text-[11px] tabular-nums">
                <span className="text-[var(--fg-muted)] font-medium">Satış Valörü (Likidite)</span>
                {cl.weighted_sell_valor_days != null && (
                  <span className="font-mono font-semibold text-[var(--fg)]">
                    Ort. T+{cl.weighted_sell_valor_days.toFixed(1)} gün
                  </span>
                )}
              </div>
              <div className="h-2.5 w-full rounded-full overflow-hidden flex gap-[2px] bg-[var(--surface-subtle)]">
                {cl.liquidity_buckets.map((b, i) => (
                  <div
                    key={b.label}
                    className="h-full first:rounded-l-full last:rounded-r-full"
                    style={{
                      width: `${Math.max(3, b.pct)}%`,
                      backgroundColor: ["#10b981", "#38bdf8", "#818cf8"][i % 3],
                    }}
                    title={`${b.label}: %${b.pct}`}
                  />
                ))}
              </div>
              <div className="flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-[var(--fg-muted)] tabular-nums">
                {cl.liquidity_buckets.map((b, i) => (
                  <span key={b.label} className="inline-flex items-center gap-1.5">
                    <span
                      className="w-2 h-2 rounded-full"
                      style={{ backgroundColor: ["#10b981", "#38bdf8", "#818cf8"][i % 3] }}
                    />
                    <span>{b.label}</span>
                    <b className="text-[var(--fg)]">%{b.pct.toFixed(0)}</b>
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>

      {/* Row 3: Look-Through Exposure (Sector/Country/Asset/Founder) + Top Underlying Instruments */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        <div className="xl:col-span-6 card p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold tracking-tight">Dolaylı Portföy Yoğunlaşması</h2>
              <p className="text-[11px] text-[var(--fg-muted)] mt-0.5 tabular-nums">
                KAP PDF kapsamı %{lt?.covered_pdf_pct ?? 0}
                {(lt?.lookthrough_funds_expanded ?? 0) > 0 &&
                  ` · ${lt!.lookthrough_funds_expanded} alt fon dolaylı açıldı`}
              </p>
            </div>
            <div className="seg-group">
              {(
                [
                  ["sectors", "Sektör"],
                  ["countries", "Ülke"],
                  ["asset_classes", "Tür"],
                  ["founders", "Kurucu"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setExposureTab(k)}
                  className={cn("seg-btn px-2 text-[11px]", exposureTab === k && "seg-btn-active")}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {exposureRows.length > 0 ? (
            <EChart
              option={exposureChartOption}
              height={Math.max(190, exposureRows.length * 28 + 20)}
              dark={dark}
            />
          ) : (
            <div className="py-10 text-center text-xs text-[var(--fg-muted)]">
              Yoğunlaşma verisi bekleniyor.
            </div>
          )}
        </div>

        {/* Top Underlying Instruments (X-Ray) */}
        <div className="xl:col-span-6 card overflow-hidden flex flex-col">
          <div className="px-5 py-4 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold tracking-tight">En Büyük Gerçek Enstrümanlar</h2>
              <p className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                Tüm fonların birleştirilmiş net portföy ağırlığı (detay için tıkla)
              </p>
            </div>
            <div className="seg-group">
              {(
                [
                  ["all", "Tümü"],
                  ["equity", "Hisse"],
                  ["fixed", "Tahvil/Nakit"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setInstFilter(k)}
                  className={cn("seg-btn px-2 text-[11px]", instFilter === k && "seg-btn-active")}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {visibleInsts.length === 0 ? (
            <div className="p-10 text-center text-xs text-[var(--fg-muted)]">
              Bu filtrede ayrıştırılmış enstrüman bulunmuyor.
            </div>
          ) : (
            <div className="divide-y divide-[var(--border)] flex-1">
              {visibleInsts.map((ins, i) => {
                const key = ins.canonical_key || ins.canonical_id;
                const title = ins.ticker || ins.canonical_id;
                const sub = ins.name || ins.raw_name || "";
                const heldCodes = Object.keys(ins.held_by ?? {});
                const clickable = Boolean(onSelectInstrument && key);

                return (
                  <div
                    key={`${key}-${i}`}
                    onClick={() => clickable && onSelectInstrument!(key)}
                    className={cn(
                      "px-5 py-2.5 flex items-center justify-between gap-3 text-xs tabular-nums transition-colors",
                      clickable && "hover:bg-[var(--surface-hover)]/75 cursor-pointer"
                    )}
                  >
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="font-mono font-bold text-[var(--fg)] shrink-0">{title}</span>
                        {sub && sub !== title && (
                          <span className="text-[11px] text-[var(--fg-muted)] truncate">{sub}</span>
                        )}
                        <span className="hidden sm:inline text-[10px] px-1.5 py-0.2 rounded-full bg-indigo-500/10 text-indigo-600 dark:text-indigo-300 shrink-0">
                          {ins.sector_tr || formatAssetClass(ins.asset_class)}
                        </span>
                      </div>
                      {heldCodes.length > 0 && (
                        <div className="text-[10.5px] text-[var(--fg-subtle)] mt-0.5 truncate">
                          Taşıyan fonlar: {heldCodes.join(", ")}
                        </div>
                      )}
                    </div>
                    <span className="font-mono font-bold text-[var(--fg)] shrink-0">
                      %{Number(ins.effective_weight_pct).toFixed(2).replace(".", ",")}
                    </span>
                  </div>
                );
              })}
            </div>
          )}

          {filteredInstruments.length > 8 && (
            <div className="px-5 py-2.5 border-t border-[var(--border)] bg-[var(--surface-subtle)]/35">
              <button
                type="button"
                onClick={() => setShowAllInsts((v) => !v)}
                className="text-[11px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
              >
                {showAllInsts
                  ? "İlk 8'i göster"
                  : `Daha fazla göster (${Math.min(25, filteredInstruments.length)} / ${filteredInstruments.length})`}
              </button>
            </div>
          )}
        </div>
      </div>

      {/* Row 4: Modern Scannable Overlap Explorer (replaces old N×N matrix) */}
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span className="w-8 h-8 rounded-xl bg-sky-500/14 text-sky-500 dark:text-sky-300 flex items-center justify-center shrink-0">
              <Layers className="w-4 h-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold tracking-tight">Fonlar Arası İçerik Çakışması (X-Ray)</h2>
              <p className="text-[11px] text-[var(--fg-muted)]">
                Yalnızca gerçek örtüşmesi olan fon çiftleri · ortak hisseleri görmek için çifte tıkla
              </p>
            </div>
          </div>

          {xr?.fixed_income_summary && xr.fixed_income_summary.total_weight_pct > 0.5 && (
            <span className="text-[11px] px-2.5 py-1 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)] tabular-nums">
              Tahvil/Eurobond: <b className="text-[var(--fg)]">%{xr.fixed_income_summary.total_weight_pct.toFixed(1)}</b>
              {xr.fixed_income_summary.weighted_avg_maturity_years != null &&
                ` · Ort. vade ${xr.fixed_income_summary.weighted_avg_maturity_years.toFixed(1)} yıl`}
            </span>
          )}
        </div>

        <ModernOverlapExplorer
          pairs={xr?.pairs ?? []}
          onOpenFundDetail={onOpenFundDetail}
          onSelectInstrument={onSelectInstrument}
        />
      </div>

      {/* Row 5: Market Pulse (Held Funds Cash/Investor Flow) + Attribution Chart */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-4">
        {/* Held Funds Market Pulse */}
        <div className="xl:col-span-6 card p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <Users className="w-4 h-4 text-teal-500" />
              <div>
                <h2 className="text-sm font-semibold tracking-tight">
                  Tuttuğun Fonların Piyasa Nabzı
                </h2>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  Portföyündeki fonlara piyasa genelinde para & yatırımcı giriş-çıkışı
                </p>
              </div>
            </div>

            <div className="seg-group">
              <button
                type="button"
                onClick={() => setPulseWindow("30d")}
                className={cn("seg-btn px-2.5 text-[11px]", pulseWindow === "30d" && "seg-btn-active")}
              >
                30 Gün
              </button>
              <button
                type="button"
                onClick={() => setPulseWindow("90d")}
                className={cn("seg-btn px-2.5 text-[11px]", pulseWindow === "90d" && "seg-btn-active")}
              >
                90 Gün
              </button>
            </div>
          </div>

          {mp && (
            <div className="grid grid-cols-3 gap-2 tabular-nums">
              <div className="p-2.5 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
                <div className="text-[10px] text-[var(--fg-subtle)]">Ağırlıklı Akış</div>
                <div
                  className={cn(
                    "text-xs font-bold mt-0.5",
                    pnlColorClass(pulseWindow === "30d" ? mp.weighted_flow_30d_pct : mp.weighted_flow_90d_pct)
                  )}
                >
                  {formatPct(pulseWindow === "30d" ? mp.weighted_flow_30d_pct : mp.weighted_flow_90d_pct)}
                </div>
              </div>
              <div className="p-2.5 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
                <div className="text-[10px] text-[var(--fg-subtle)]">Toplam Net Akış</div>
                <div
                  className={cn(
                    "text-xs font-bold mt-0.5",
                    pnlColorClass(pulseWindow === "30d" ? mp.total_funds_net_flow_30d_tl : mp.total_funds_net_flow_90d_tl)
                  )}
                >
                  {formatSignedFlowShort(
                    pulseWindow === "30d" ? mp.total_funds_net_flow_30d_tl : mp.total_funds_net_flow_90d_tl
                  )}
                </div>
              </div>
              <div className="p-2.5 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
                <div className="text-[10px] text-[var(--fg-subtle)]">Yatırımcı Değişimi</div>
                <div
                  className={cn(
                    "text-xs font-bold mt-0.5",
                    pnlColorClass(pulseWindow === "30d" ? mp.total_funds_investor_delta_30d : mp.total_funds_investor_delta_90d)
                  )}
                >
                  {(() => {
                    const v =
                      pulseWindow === "30d"
                        ? mp.total_funds_investor_delta_30d
                        : mp.total_funds_investor_delta_90d;
                    return `${v > 0 ? "+" : ""}${v.toLocaleString("tr-TR")} kişi`;
                  })()}
                </div>
              </div>
            </div>
          )}

          {(mp?.per_fund?.length ?? 0) > 0 ? (
            <EChart
              option={pulseChartOption}
              height={Math.max(190, (mp?.per_fund.length ?? 5) * 26 + 24)}
              dark={dark}
            />
          ) : (
            <div className="py-10 text-center text-xs text-[var(--fg-muted)]">
              Nakit akışı verisi henüz oluşmadı.
            </div>
          )}
        </div>

        {/* Return Attribution (Contributors vs Detractors) */}
        <div className="xl:col-span-6 card p-5 space-y-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <TrendingUp className="w-4 h-4 text-emerald-500" />
              <div>
                <h2 className="text-sm font-semibold tracking-tight">Portföye Getiri Katkısı</h2>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  Her fonun toplam portföye puan (p) ve TL etkisi
                </p>
              </div>
            </div>

            <div className="seg-group">
              {(
                [
                  ["day", "Bugün"],
                  ["week", "1H"],
                  ["month", "1A"],
                  ["total", "Toplam"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setAttrPeriod(k)}
                  className={cn("seg-btn px-2 text-[11px]", attrPeriod === k && "seg-btn-active")}
                >
                  {lbl}
                </button>
              ))}
            </div>
          </div>

          {attrRows.length > 0 ? (
            <>
              <div className="grid grid-cols-2 gap-2 text-[11px] tabular-nums">
                {attrRows[0] && attrRows[0].pnl_tl > 0 && (
                  <button
                    type="button"
                    onClick={() => onOpenFundDetail(attrRows[0].fund_code)}
                    className="p-2.5 rounded-xl border border-emerald-500/20 bg-emerald-500/7 text-left hover:bg-emerald-500/12 cursor-pointer"
                  >
                    <div className="text-[10px] text-emerald-600 dark:text-emerald-300 flex items-center gap-1 font-semibold">
                      <ArrowUpRight className="w-3 h-3" /> En Çok Taşıyan
                    </div>
                    <div className="font-mono font-bold text-xs text-[var(--fg)] mt-0.5">
                      {attrRows[0].fund_code}{" "}
                      <span className="text-[var(--positive)]">
                        +{attrRows[0].impact_pp.toFixed(2)}p
                      </span>
                    </div>
                  </button>
                )}
                {attrRows[attrRows.length - 1] && attrRows[attrRows.length - 1].pnl_tl < 0 && (
                  <button
                    type="button"
                    onClick={() => onOpenFundDetail(attrRows[attrRows.length - 1].fund_code)}
                    className="p-2.5 rounded-xl border border-rose-500/20 bg-rose-500/7 text-left hover:bg-rose-500/12 cursor-pointer"
                  >
                    <div className="text-[10px] text-rose-600 dark:text-rose-300 flex items-center gap-1 font-semibold">
                      <ArrowDownRight className="w-3 h-3" /> En Çok Düşüren
                    </div>
                    <div className="font-mono font-bold text-xs text-[var(--fg)] mt-0.5">
                      {attrRows[attrRows.length - 1].fund_code}{" "}
                      <span className="text-[var(--negative)]">
                        {attrRows[attrRows.length - 1].impact_pp.toFixed(2)}p
                      </span>
                    </div>
                  </button>
                )}
              </div>
              <EChart
                option={attrChartOption}
                height={Math.max(190, attrRows.length * 26 + 24)}
                dark={dark}
              />
            </>
          ) : (
            <div className="py-10 text-center text-xs text-[var(--fg-muted)]">
              Bu dönem için getiri katkısı verisi bulunmuyor.
            </div>
          )}
        </div>
      </div>
    </div>
  );
}

function StatTile({
  label,
  value,
  sub,
  tone,
}: {
  label: string;
  value: string;
  sub?: string;
  tone?: "pos" | "neg";
}) {
  return (
    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/60 border border-[var(--border)]">
      <div className="text-[10px] text-[var(--fg-subtle)] truncate">{label}</div>
      <div
        className={cn(
          "text-sm font-bold font-mono mt-1",
          tone === "pos"
            ? "text-[var(--positive)]"
            : tone === "neg"
              ? "text-[var(--negative)]"
              : "text-[var(--fg)]"
        )}
      >
        {value}
      </div>
      {sub && <div className="text-[10px] text-[var(--fg-subtle)] font-mono">{sub}</div>}
    </div>
  );
}
