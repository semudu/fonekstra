import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { ArrowUpDown, Plus, Upload } from "lucide-react";
import { EChart } from "../components/EChart";
import type { BenchmarkComparison, PortfolioSummary, Position } from "../lib/api";
import {
  BENCHMARK_META,
  cn,
  formatPct,
  formatTL,
  formatUnits,
  pnlColorClass,
} from "../lib/format";

type RangeKey = "1M" | "3M" | "6M" | "YTD" | "1Y" | "ALL";

const RANGES: Array<{ key: RangeKey; label: string }> = [
  { key: "1M", label: "1A" },
  { key: "3M", label: "3A" },
  { key: "6M", label: "6A" },
  { key: "YTD", label: "YTD" },
  { key: "1Y", label: "1Y" },
  { key: "ALL", label: "Tümü" },
];

export function computeRangeStart(range: RangeKey): string | undefined {
  if (range === "ALL") return undefined;
  const now = new Date();
  if (range === "YTD") return `${now.getFullYear()}-01-01`;
  const days = range === "1M" ? 30 : range === "3M" ? 90 : range === "6M" ? 180 : 365;
  now.setDate(now.getDate() - days);
  return now.toISOString().slice(0, 10);
}

interface DashboardPageProps {
  summary: PortfolioSummary | null;
  benchmarks: BenchmarkComparison | null;
  mode: "gross" | "net";
  privacyMode: boolean;
  dark: boolean;
  range: RangeKey;
  onRangeChange: (r: RangeKey) => void;
  onSelectPosition: (pos: Position) => void;
  onGoTransactions: () => void;
  onQuickCreatePortfolio: () => void;
}

export function DashboardPage({
  summary,
  benchmarks,
  mode,
  privacyMode,
  dark,
  range,
  onRangeChange,
  onSelectPosition,
  onGoTransactions,
  onQuickCreatePortfolio,
}: DashboardPageProps) {
  const [sortBy, setSortBy] = useState<"weight" | "pnl" | "value">("weight");
  const [sortDesc, setSortDesc] = useState(true);
  const [posTab, setPosTab] = useState<"open" | "closed">("open");
  const [search, setSearch] = useState("");

  const allPositions = summary?.positions ?? [];

  const openPositions = useMemo(() => {
    const q = search.trim().toUpperCase();
    const list = allPositions.filter(
      (p) =>
        p.open_units > 1e-6 &&
        (!q || p.fund_code.includes(q) || (p.title ?? "").toUpperCase().includes(q))
    );
    list.sort((a, b) => {
      const av =
        sortBy === "weight"
          ? a.weight_pct
          : sortBy === "value"
            ? a.market_value_tl
            : mode === "net"
              ? a.unrealized_net_pnl_tl
              : a.unrealized_gross_pnl_tl;
      const bv =
        sortBy === "weight"
          ? b.weight_pct
          : sortBy === "value"
            ? b.market_value_tl
            : mode === "net"
              ? b.unrealized_net_pnl_tl
              : b.unrealized_gross_pnl_tl;
      return sortDesc ? bv - av : av - bv;
    });
    return list;
  }, [allPositions, sortBy, sortDesc, mode, search]);

  const closedPositions = useMemo(() => {
    const q = search.trim().toUpperCase();
    const list = allPositions.filter(
      (p) =>
        p.open_units <= 1e-6 &&
        (!q || p.fund_code.includes(q) || (p.title ?? "").toUpperCase().includes(q))
    );
    list.sort((a, b) => {
      const av = mode === "net" ? a.realized_net_pnl_tl : a.realized_gross_pnl_tl;
      const bv = mode === "net" ? b.realized_net_pnl_tl : b.realized_gross_pnl_tl;
      return sortDesc ? bv - av : av - bv;
    });
    return list;
  }, [allPositions, mode, sortDesc, search]);

  const openCount = summary?.open_positions_count ?? allPositions.filter((p) => p.open_units > 1e-6).length;
  const closedCount = summary?.closed_positions_count ?? allPositions.filter((p) => p.open_units <= 1e-6).length;

  const toggleSort = (col: "weight" | "pnl" | "value") => {
    if (sortBy === col) setSortDesc((d) => !d);
    else {
      setSortBy(col);
      setSortDesc(true);
    }
  };

  const mainChartOption = useMemo<EChartsOption>(() => {
    const dateSet = new Set<string>();
    const pfPts = benchmarks?.portfolio_series ?? [];
    for (const p of pfPts) dateSet.add(p.date);
    const bSeries = benchmarks?.benchmark_series ?? {};
    for (const arr of Object.values(bSeries)) {
      for (const p of arr) dateSet.add(p.date);
    }
    const dates = Array.from(dateSet).sort();

    const toAligned = (pts: Array<{ date: string; index: number }>) => {
      const m = new Map(pts.map((p) => [p.date, p.index]));
      let last: number | null = null;
      return dates.map((d) => {
        if (m.has(d)) last = m.get(d)!;
        return last !== null ? Number((last - 100).toFixed(2)) : null;
      });
    };

    const series: EChartsOption["series"] = [];
    if (pfPts.length > 0) {
      series.push({
        name: BENCHMARK_META.PORTFOLIO.label,
        type: "line",
        showSymbol: false,
        smooth: 0.2,
        lineStyle: { width: 2.5, color: BENCHMARK_META.PORTFOLIO.color },
        itemStyle: { color: BENCHMARK_META.PORTFOLIO.color },
        data: toAligned(pfPts),
      });
    }
    for (const key of ["CPI_TR", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100"]) {
      const arr = bSeries[key] ?? [];
      if (arr.length === 0) continue;
      const meta = BENCHMARK_META[key];
      series.push({
        name: meta.label,
        type: "line",
        showSymbol: false,
        smooth: 0.15,
        lineStyle: {
          width: 1.6,
          type: key === "CPI_TR" ? "dashed" : "solid",
          color: meta.color,
        },
        itemStyle: { color: meta.color },
        data: toAligned(arr),
      });
    }

    return {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) =>
          typeof v === "number" ? `${v >= 0 ? "+" : ""}%${v.toFixed(2)}` : "—",
      },
      legend: {
        bottom: 0,
        type: "scroll",
        textStyle: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" },
      },
      grid: { left: 48, right: 18, top: 18, bottom: 44 },
      xAxis: {
        type: "category",
        data: dates,
        boundaryGap: false,
        axisLabel: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" },
        axisLine: { lineStyle: { color: dark ? "#232836" : "#e5e7eb" } },
      },
      yAxis: {
        type: "value",
        axisLabel: {
          fontSize: 11,
          color: dark ? "#9ca3af" : "#6b7280",
          formatter: (v: number) => `%${v}`,
        },
        splitLine: { lineStyle: { color: dark ? "#1f2430" : "#f1f3f5" } },
      },
      series,
    };
  }, [benchmarks, dark]);

  const donutOption = useMemo<EChartsOption>(() => {
    const palette = ["#0f766e", "#6366f1", "#d97706", "#2563eb", "#e11d48", "#0891b2", "#84cc16"];
    const data = allPositions
      .filter((p) => p.open_units > 1e-6 && p.market_value_tl > 0)
      .sort((a, b) => b.market_value_tl - a.market_value_tl)
      .slice(0, 8)
      .map((p, i) => ({
        name: p.fund_code,
        value: Number(p.market_value_tl.toFixed(2)),
        itemStyle: { color: palette[i % palette.length] },
      }));
    return {
      tooltip: {
        trigger: "item",
        formatter: (p: unknown) => {
          const item = p as { name: string; percent: number; value: number };
          return `<b>${item.name}</b><br/>${formatTL(item.value, privacyMode)} (%${item.percent.toFixed(1)})`;
        },
      },
      series: [
        {
          type: "pie",
          radius: ["56%", "80%"],
          center: ["50%", "50%"],
          padAngle: 2,
          itemStyle: { borderRadius: 5 },
          label: {
            color: dark ? "#d1d5db" : "#374151",
            fontSize: 11,
            formatter: "{b} %{d}",
          },
          data,
        },
      ],
    };
  }, [allPositions, dark, privacyMode]);

  if (!summary || allPositions.length === 0) {
    return (
      <div className="max-w-xl mx-auto mt-14 card p-8 text-center space-y-4">
        <div className="w-12 h-12 rounded-2xl bg-[var(--accent-soft)] text-[var(--accent)] mx-auto flex items-center justify-center font-semibold text-xl">
          f
        </div>
        <div>
          <h1 className="text-xl font-semibold">Portföyünü oluşturmaya hazır</h1>
          <p className="text-sm text-[var(--fg-muted)] mt-1.5 leading-relaxed">
            Tüm verilerin yalnızca bu bilgisayarda (<code className="text-xs">portfolio.sqlite</code>{" "}
            ve <code className="text-xs">market.duckdb</code>) tutulur. CSV yükleyerek veya ilk
            işlemini ekleyerek başlayabilirsin.
          </p>
        </div>
        <div className="flex flex-wrap items-center justify-center gap-2.5 pt-2">
          <button type="button" className="btn-primary" onClick={onGoTransactions}>
            <Upload className="w-4 h-4" />
            CSV İçe Aktar / İşlem Ekle
          </button>
          <button type="button" className="btn-ghost" onClick={onQuickCreatePortfolio}>
            <Plus className="w-4 h-4" />
            Yeni Portföy
          </button>
        </div>
      </div>
    );
  }

  const pnlVal = mode === "net" ? summary.unrealized_net_pnl_tl : summary.unrealized_gross_pnl_tl;
  const pnlPct =
    mode === "net" ? summary.unrealized_net_return_pct : summary.unrealized_gross_return_pct;
  const realPnlVal =
    mode === "net" ? summary.realized_net_pnl_tl : summary.realized_gross_pnl_tl;
  const totalCumPnl =
    mode === "net"
      ? summary.total_net_pnl_tl
      : (summary.total_gross_pnl_tl ?? summary.unrealized_gross_pnl_tl + summary.realized_gross_pnl_tl);
  const xirrVal = mode === "net" ? summary.xirr_net_pct : summary.xirr_gross_pct;
  const realPct =
    mode === "net" ? benchmarks?.real_net_return_pct : benchmarks?.real_gross_return_pct;
  const missingPriceCount = summary.missing_price_funds?.length ?? 0;

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">{summary.portfolio}</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            {openCount} açık · {closedCount} kapanmış fon · Değerleme: {summary.as_of_date} ·{" "}
            {mode === "net" ? "Stopaj sonrası net" : "Brüt"}
          </p>
        </div>
      </div>

      {/* Row 1: Current Open Portfolio */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="card p-5">
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs font-medium text-[var(--fg-muted)]">Güncel Portföy Değeri</span>
            {missingPriceCount > 0 && (
              <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-[var(--warn)] font-medium">
                {missingPriceCount} fiyat eksik
              </span>
            )}
          </div>
          <div className="text-2xl font-semibold tabular-nums mt-1.5 tracking-tight">
            {formatTL(summary.total_market_value_tl, privacyMode)}
          </div>
          <div className="text-[11px] text-[var(--fg-muted)] mt-1 tabular-nums">
            Açık Maliyet: {formatTL(summary.total_cost_basis_tl, privacyMode)}
          </div>
        </div>

        <div className="card p-5">
          <div className="text-xs font-medium text-[var(--fg-muted)]">
            Açık K/Z ({mode === "net" ? "Net" : "Brüt"})
          </div>
          <div className={cn("text-2xl font-semibold tabular-nums mt-1.5", pnlColorClass(pnlVal))}>
            {formatTL(pnlVal, privacyMode)}
          </div>
          <div className={cn("text-[11px] font-medium mt-1 tabular-nums", pnlColorClass(pnlPct))}>
            {formatPct(pnlPct)}
          </div>
        </div>

        <div className="card p-5">
          <div className="text-xs font-medium text-[var(--fg-muted)]">Tahmini Stopaj Yükü</div>
          <div className="text-2xl font-semibold tabular-nums mt-1.5 text-[var(--warn)]">
            {formatTL(summary.estimated_tax_tl, privacyMode)}
          </div>
          <div className="text-[11px] text-[var(--fg-muted)] mt-1 tabular-nums">
            Satışta oluşacak tahmini vergi
          </div>
        </div>

        <div className="card p-5">
          <div className="text-xs font-medium text-[var(--fg-muted)]">
            XIRR / Reel Getiri (TÜFE)
          </div>
          <div className={cn("text-2xl font-semibold tabular-nums mt-1.5", pnlColorClass(xirrVal))}>
            {formatPct(xirrVal)}
          </div>
          <div className={cn("text-[11px] font-medium mt-1 tabular-nums", pnlColorClass(realPct))}>
            Reel: {realPct !== undefined ? formatPct(realPct) : "Kıyas verisi bekleniyor"}
          </div>
        </div>
      </div>

      {/* Row 2: All-Time Cumulative Summary */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3.5">
        <div className="card px-4 py-3.5">
          <div className="text-[11px] text-[var(--fg-muted)]">Net Yatırılan Anapara</div>
          <div className="text-base font-semibold tabular-nums mt-0.5">
            {formatTL(summary.net_cash_invested_tl ?? summary.total_cost_basis_tl, privacyMode)}
          </div>
        </div>
        <div className="card px-4 py-3.5">
          <div className="text-[11px] text-[var(--fg-muted)]">
            Gerçekleşen K/Z ({mode === "net" ? "Net" : "Brüt"})
          </div>
          <div className={cn("text-base font-semibold tabular-nums mt-0.5", pnlColorClass(realPnlVal))}>
            {formatTL(realPnlVal, privacyMode)}
          </div>
        </div>
        <div className="card px-4 py-3.5">
          <div className="text-[11px] text-[var(--fg-muted)]">Ödenen Gerçekleşen Stopaj</div>
          <div className="text-base font-semibold tabular-nums mt-0.5 text-[var(--warn)]">
            {formatTL(summary.realized_tax_tl, privacyMode)}
          </div>
        </div>
        <div className="card px-4 py-3.5">
          <div className="text-[11px] text-[var(--fg-muted)]">
            Toplam Kümülatif K/Z ({mode === "net" ? "Net" : "Brüt"})
          </div>
          <div className={cn("text-base font-semibold tabular-nums mt-0.5", pnlColorClass(totalCumPnl))}>
            {formatTL(totalCumPnl, privacyMode)}
          </div>
        </div>
      </div>

      {/* Charts Row */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="card p-5 xl:col-span-2">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
            <div>
              <h2 className="text-sm font-semibold">Portföy vs 5&apos;li Kıyaslama</h2>
              <p className="text-[11px] text-[var(--fg-muted)]">
                Yüzdesel birikimli değişim — efsaneden serileri açıp kapatabilirsin
              </p>
            </div>
            <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-[11px] font-medium">
              {RANGES.map((r) => (
                <button
                  key={r.key}
                  type="button"
                  onClick={() => onRangeChange(r.key)}
                  className={cn(
                    "px-2 py-1 rounded-md cursor-pointer",
                    range === r.key
                      ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                      : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                  )}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>

          {benchmarks &&
          ((benchmarks.portfolio_series?.length ?? 0) > 0 ||
            Object.values(benchmarks.benchmark_series ?? {}).some((a) => a.length > 0)) ? (
            <EChart option={mainChartOption} height={290} dark={dark} />
          ) : (
            <div className="h-[290px] flex flex-col items-center justify-center text-xs text-[var(--fg-muted)] gap-1.5">
              <span>Grafik verileri arka planda hazırlanıyor…</span>
              <span className="text-[11px] text-[var(--fg-subtle)]">
                Durumu sağ üstteki durum rozetinden izleyebilirsin.
              </span>
            </div>
          )}
        </div>

        <div className="card p-5 flex flex-col">
          <h2 className="text-sm font-semibold">Açık Fon Dağılımı</h2>
          <p className="text-[11px] text-[var(--fg-muted)] mb-2">
            Güncel piyasa değeri ağırlıkları ({openCount} fon)
          </p>
          <div className="flex-1 flex items-center justify-center">
            <EChart option={donutOption} height={280} dark={dark} />
          </div>
        </div>
      </div>

      {/* Positions Table with Open / Closed Tabs */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-3">
          <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
            <button
              type="button"
              onClick={() => setPosTab("open")}
              className={cn(
                "px-3 py-1.5 rounded-md cursor-pointer",
                posTab === "open"
                  ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              Açık Pozisyonlar ({openCount})
            </button>
            <button
              type="button"
              onClick={() => setPosTab("closed")}
              className={cn(
                "px-3 py-1.5 rounded-md cursor-pointer",
                posTab === "closed"
                  ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              Kapanmış Pozisyonlar ({closedCount})
            </button>
          </div>
          <input
            className="input w-52 py-1 text-xs"
            placeholder="Fon ara (örn. AFT)…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>

        <div className="overflow-x-auto">
          {posTab === "open" ? (
            <table className="w-full text-[13px]">
              <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[11px] uppercase tracking-wide">
                <tr>
                  <th className="text-left px-5 py-3 font-medium">Fon</th>
                  <th className="text-right px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("weight")}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]"
                    >
                      Ağırlık <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="text-right px-4 py-3 font-medium">Pay</th>
                  <th className="text-right px-4 py-3 font-medium">Ort. Maliyet</th>
                  <th className="text-right px-4 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("value")}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]"
                    >
                      Güncel Değer <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                  <th className="text-right px-4 py-3 font-medium">Stopaj</th>
                  <th className="text-right px-5 py-3 font-medium">
                    <button
                      type="button"
                      onClick={() => toggleSort("pnl")}
                      className="inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]"
                    >
                      {mode === "net" ? "Net K/Z" : "Brüt K/Z"} <ArrowUpDown className="w-3 h-3" />
                    </button>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] tabular-nums">
                {openPositions.map((pos) => {
                  const pnl =
                    mode === "net" ? pos.unrealized_net_pnl_tl : pos.unrealized_gross_pnl_tl;
                  const retPct = pos.cost_basis_tl > 0 ? (pnl / pos.cost_basis_tl) * 100 : 0;
                  return (
                    <tr
                      key={pos.fund_code}
                      onClick={() => onSelectPosition(pos)}
                      className="hover:bg-[var(--surface-subtle)]/70 transition-colors cursor-pointer"
                    >
                      <td className="px-5 py-3.5">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-[var(--fg)]">{pos.fund_code}</span>
                          {pos.price_available === false && (
                            <span className="text-[10px] px-1.5 py-0.5 rounded bg-amber-500/15 text-[var(--warn)] font-medium">
                              Fiyat bekleniyor
                            </span>
                          )}
                        </div>
                        <div className="text-[11px] text-[var(--fg-muted)] max-w-[260px] truncate">
                          {pos.title ?? pos.tax_class ?? ""}
                        </div>
                      </td>
                      <td className="px-4 py-3.5 text-right">{formatPct(pos.weight_pct, false)}</td>
                      <td className="px-4 py-3.5 text-right text-[var(--fg-muted)]">
                        {formatUnits(pos.open_units)}
                      </td>
                      <td className="px-4 py-3.5 text-right text-[var(--fg-muted)]">
                        {pos.avg_cost_price ? pos.avg_cost_price.toFixed(4) : "—"}
                      </td>
                      <td className="px-4 py-3.5 text-right font-medium">
                        {formatTL(pos.market_value_tl, privacyMode)}
                      </td>
                      <td className="px-4 py-3.5 text-right text-[var(--warn)] text-xs">
                        {formatTL(pos.estimated_tax_tl, privacyMode)}
                      </td>
                      <td className="px-5 py-3.5 text-right">
                        <div className={cn("font-semibold", pnlColorClass(pnl))}>
                          {formatTL(pnl, privacyMode)}
                        </div>
                        <div className={cn("text-[11px]", pnlColorClass(retPct))}>
                          {formatPct(retPct)}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          ) : (
            <table className="w-full text-[13px]">
              <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[11px] uppercase tracking-wide">
                <tr>
                  <th className="text-left px-5 py-3 font-medium">Fon</th>
                  <th className="text-right px-4 py-3 font-medium">Gerçekleşen Brüt K/Z</th>
                  <th className="text-right px-4 py-3 font-medium">Ödenen Stopaj</th>
                  <th className="text-right px-4 py-3 font-medium">Komisyon</th>
                  <th className="text-right px-5 py-3 font-medium">Gerçekleşen Net K/Z</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] tabular-nums">
                {closedPositions.map((pos) => (
                  <tr
                    key={pos.fund_code}
                    onClick={() => onSelectPosition(pos)}
                    className="hover:bg-[var(--surface-subtle)]/70 transition-colors cursor-pointer"
                  >
                    <td className="px-5 py-3">
                      <div className="font-semibold text-[var(--fg)]">{pos.fund_code}</div>
                      <div className="text-[11px] text-[var(--fg-muted)] max-w-[260px] truncate">
                        {pos.title ?? pos.tax_class ?? ""}
                      </div>
                    </td>
                    <td
                      className={cn(
                        "px-4 py-3 text-right font-medium",
                        pnlColorClass(pos.realized_gross_pnl_tl)
                      )}
                    >
                      {formatTL(pos.realized_gross_pnl_tl, privacyMode)}
                    </td>
                    <td className="px-4 py-3 text-right text-[var(--warn)] text-xs">
                      {formatTL(pos.realized_tax_tl, privacyMode)}
                    </td>
                    <td className="px-4 py-3 text-right text-[var(--fg-muted)] text-xs">
                      {formatTL(pos.total_fees_tl, privacyMode)}
                    </td>
                    <td
                      className={cn(
                        "px-5 py-3 text-right font-semibold",
                        pnlColorClass(pos.realized_net_pnl_tl)
                      )}
                    >
                      {formatTL(pos.realized_net_pnl_tl, privacyMode)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  );
}
