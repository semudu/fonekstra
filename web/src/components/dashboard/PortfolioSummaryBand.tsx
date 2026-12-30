import { Activity, Layers, TrendingUp, Wallet } from "lucide-react";
import type { BenchmarkComparison, PortfolioSummary } from "../../lib/api";
import { cn, formatPct, formatTLCompact, formatTLParts, pnlColorClass } from "../../lib/format";

interface PortfolioSummaryBandProps {
  summary: PortfolioSummary;
  benchmarks: BenchmarkComparison | null;
  mode: "gross" | "net";
  privacyMode: boolean;
}

function DeltaBadge({ val, suffix }: { val: number | null | undefined; suffix?: string }) {
  if (val === null || val === undefined || Number.isNaN(val)) return null;
  const isPos = val > 0.005;
  const isNeg = val < -0.005;
  return (
    <span
      className={cn(
        "delta-pill",
        isPos ? "delta-pill-pos" : isNeg ? "delta-pill-neg" : "delta-pill-flat"
      )}
    >
      {isPos ? "▲" : isNeg ? "▼" : "•"}
      <span>{formatPct(val, false)}</span>
      {suffix && <span className="opacity-75 font-medium">{suffix}</span>}
    </span>
  );
}

export function PortfolioSummaryBand({
  summary,
  benchmarks,
  mode,
  privacyMode,
}: PortfolioSummaryBandProps) {
  const parts = formatTLParts(summary.total_market_value_tl, privacyMode);
  const day = summary.period_kpis?.day;
  const week = summary.period_kpis?.week;
  const month = summary.period_kpis?.month;

  const openPnl =
    mode === "net" ? summary.unrealized_net_pnl_tl : summary.unrealized_gross_pnl_tl;
  const openPct =
    mode === "net" ? summary.unrealized_net_return_pct : summary.unrealized_gross_return_pct;
  const realizedPnl =
    mode === "net" ? summary.realized_net_pnl_tl : summary.realized_gross_pnl_tl;
  const cumPnl =
    mode === "net"
      ? summary.total_net_pnl_tl
      : (summary.total_gross_pnl_tl ??
        summary.unrealized_gross_pnl_tl + summary.realized_gross_pnl_tl);
  const realPct =
    mode === "net" ? benchmarks?.real_net_return_pct : benchmarks?.real_gross_return_pct;
  const xirrVal = mode === "net" ? summary.xirr_net_pct : summary.xirr_gross_pct;
  const missingCount = summary.missing_price_funds?.length ?? 0;

  return (
    <div className="space-y-3">
      {/* 4 Tactile Luminous KPI Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4 tabular-nums">
        {/* Card 1: Portfolio Value */}
        <div className="card-kpi p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-muted)]">
              <span className="w-7 h-7 rounded-lg bg-sky-500/14 text-sky-500 dark:text-sky-400 flex items-center justify-center shrink-0">
                <Wallet className="w-3.5 h-3.5" />
              </span>
              <span>Portföy Değeri</span>
            </div>
            {missingCount > 0 && (
              <span className="text-[10px] px-2 py-0.5 rounded-full bg-amber-500/14 text-[var(--warn)] font-semibold">
                {missingCount} eksik
              </span>
            )}
          </div>

          <div className="font-display tracking-tight leading-none">
            <span className="text-[26px] font-bold text-[var(--fg)]">{parts.main}</span>
            <span className="text-sm font-medium text-[var(--fg-subtle)]">{parts.dec}</span>
          </div>

          <div className="flex items-center justify-between text-[11.5px] text-[var(--fg-muted)]">
            <span>
              Maliyet:{" "}
              <b className="font-medium text-[var(--fg)]">
                {formatTLCompact(summary.total_cost_basis_tl, privacyMode)}
              </b>
            </span>
            {day?.return_pct !== undefined && day?.return_pct !== null && (
              <DeltaBadge val={day.return_pct} suffix="bugün" />
            )}
          </div>
        </div>

        {/* Card 2: Total Cumulative P&L */}
        <div className="card-kpi p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-muted)]">
              <span className="w-7 h-7 rounded-lg bg-emerald-500/14 text-emerald-500 dark:text-emerald-400 flex items-center justify-center shrink-0">
                <TrendingUp className="w-3.5 h-3.5" />
              </span>
              <span>Toplam Kazanç ({mode === "net" ? "Net" : "Brüt"})</span>
            </div>
          </div>

          <div className="flex items-baseline flex-wrap gap-2">
            <span className={cn("font-display text-[25px] font-bold tracking-tight leading-none", pnlColorClass(cumPnl))}>
              {cumPnl > 0 ? "+" : ""}
              {formatTLCompact(cumPnl, privacyMode)}
            </span>
          </div>

          <div className="flex items-center justify-between gap-2 text-[11.5px] text-[var(--fg-muted)]">
            <span>
              Günlük:{" "}
              <span className={cn("font-semibold", pnlColorClass(day?.pnl_tl))}>
                {day?.pnl_tl !== undefined && day?.pnl_tl !== null
                  ? `${day.pnl_tl > 0 ? "+" : ""}${formatTLCompact(day.pnl_tl, privacyMode)}`
                  : "—"}
              </span>
            </span>
            <span className="text-[10.5px] text-[var(--fg-subtle)]">satışlar dahil</span>
          </div>
        </div>

        {/* Card 3: XIRR & Real Return */}
        <div className="card-kpi p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-muted)]">
              <span className="w-7 h-7 rounded-lg bg-indigo-500/14 text-indigo-500 dark:text-indigo-400 flex items-center justify-center shrink-0">
                <Activity className="w-3.5 h-3.5" />
              </span>
              <span>Yıllık Getiri (XIRR)</span>
            </div>
          </div>

          <div className="flex items-center gap-2.5">
            <span className={cn("font-display text-[25px] font-bold tracking-tight leading-none", pnlColorClass(xirrVal))}>
              {xirrVal !== null && xirrVal !== undefined ? formatPct(xirrVal) : "—"}
            </span>
            <DeltaBadge val={realPct} suffix="reel" />
          </div>

          <div className="text-[11.5px] text-[var(--fg-muted)]">
            TÜFE enflasyon arındırılmış:{" "}
            <span className={cn("font-semibold", pnlColorClass(realPct))}>
              {realPct !== undefined ? formatPct(realPct) : "—"}
            </span>
          </div>
        </div>

        {/* Card 4: Open Positions P&L & Estimated Tax */}
        <div className="card-kpi p-5 flex flex-col justify-between gap-3">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-muted)]">
              <span className="w-7 h-7 rounded-lg bg-violet-500/14 text-violet-500 dark:text-violet-400 flex items-center justify-center shrink-0">
                <Layers className="w-3.5 h-3.5" />
              </span>
              <span>Açık Pozisyon K/Z</span>
            </div>
            <DeltaBadge val={openPct} />
          </div>

          <div className={cn("font-display text-[25px] font-bold tracking-tight leading-none", pnlColorClass(openPnl))}>
            {openPnl > 0 ? "+" : ""}
            {formatTLCompact(openPnl, privacyMode)}
          </div>

          <div className="flex items-center justify-between text-[11.5px] text-[var(--fg-muted)]">
            <span>
              Stopaj:{" "}
              <span className="font-semibold text-[var(--warn)]">
                {formatTLCompact(summary.estimated_tax_tl, privacyMode)}
              </span>
            </span>
            <span className="text-[10.5px] text-[var(--fg-subtle)]">
              {summary.open_positions_count ?? 0} açık fon
            </span>
          </div>
        </div>
      </div>

      {/* Compact secondary pulse strip */}
      <div className="px-4 py-2.5 rounded-xl border border-[var(--border)] bg-[var(--surface)]/70 flex flex-wrap items-center gap-x-6 gap-y-1.5 text-[11.5px] text-[var(--fg-muted)] tabular-nums">
        <span className="inline-flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-teal-400" />
          Haftalık:
          <b className={cn("font-semibold", pnlColorClass(week?.pnl_tl))}>
            {week?.pnl_tl !== undefined && week?.pnl_tl !== null
              ? `${week.pnl_tl > 0 ? "+" : ""}${formatTLCompact(week.pnl_tl, privacyMode)} (${formatPct(week.return_pct)})`
              : "—"}
          </b>
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-sky-400" />
          Son 30 Gün:
          <b className={cn("font-semibold", pnlColorClass(month?.pnl_tl))}>
            {month?.pnl_tl !== undefined && month?.pnl_tl !== null
              ? `${month.pnl_tl > 0 ? "+" : ""}${formatTLCompact(month.pnl_tl, privacyMode)} (${formatPct(month.return_pct)})`
              : "—"}
          </b>
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-indigo-400" />
          Gerçekleşen K/Z:
          <b className={cn("font-semibold", pnlColorClass(realizedPnl))}>
            {realizedPnl > 0 ? "+" : ""}
            {formatTLCompact(realizedPnl, privacyMode)}
          </b>
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="w-1.5 h-1.5 rounded-full bg-amber-400" />
          Net Nakit Girişi:
          <b className="font-semibold text-[var(--fg)]">
            {formatTLCompact(summary.net_cash_invested_tl ?? summary.total_cost_basis_tl, privacyMode)}
          </b>
        </span>
      </div>
    </div>
  );
}
