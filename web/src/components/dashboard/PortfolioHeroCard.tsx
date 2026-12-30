import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { EChart } from "../EChart";
import type { BenchmarkComparison, PortfolioSummary } from "../../lib/api";
import { BENCHMARK_META, cn, formatPct, formatTL, pnlColorClass } from "../../lib/format";

export type HeroRangeKey = "1M" | "3M" | "6M" | "YTD" | "1Y" | "ALL";
type ChartMode = "return" | "value" | "real";

const RANGES: Array<{ key: HeroRangeKey; label: string }> = [
  { key: "1M", label: "1A" },
  { key: "3M", label: "3A" },
  { key: "6M", label: "6A" },
  { key: "YTD", label: "YBB" },
  { key: "1Y", label: "1Y" },
  { key: "ALL", label: "Tümü" },
];

const OVERLAY_KEYS = ["CPI_TR", "DEPOSIT_TRY", "BIST100", "USD_TRY", "GOLD_TRY", "EUR_TRY"] as const;
const OVERLAY_STORAGE_KEY = "fonekstra_portfolio_overlays";

function loadSavedOverlays(): string[] {
  try {
    const raw = localStorage.getItem(OVERLAY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const valid = new Set<string>(OVERLAY_KEYS);
    return parsed.filter((k): k is string => typeof k === "string" && valid.has(k));
  } catch {
    return [];
  }
}

interface PortfolioHeroCardProps {
  summary: PortfolioSummary;
  benchmarks: BenchmarkComparison | null;
  mode: "gross" | "net";
  privacyMode: boolean;
  dark: boolean;
  range: HeroRangeKey;
  onRangeChange: (r: HeroRangeKey) => void;
}

/** Spacious full-width Performance Canvas with toggleable macro comparison strip. */
export function PortfolioHeroCard({
  benchmarks,
  mode,
  privacyMode,
  dark,
  range,
  onRangeChange,
}: PortfolioHeroCardProps) {
  const [chartMode, setChartMode] = useState<ChartMode>("return");
  const [overlays, setOverlays] = useState<string[]>(loadSavedOverlays);

  const toggleOverlay = (k: string) => {
    setOverlays((prev) => {
      const next = prev.includes(k) ? prev.filter((x) => x !== k) : [...prev, k];
      try {
        localStorage.setItem(OVERLAY_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  const accentHex = dark ? "#2dd4bf" : "#0d9488";
  const areaTop = dark ? "rgba(45, 212, 191, 0.24)" : "rgba(13, 148, 136, 0.16)";
  const areaBot = dark ? "rgba(56, 189, 248, 0.0)" : "rgba(2, 132, 199, 0.0)";

  const rangeRetPct =
    mode === "net"
      ? benchmarks?.portfolio_net_return_pct
      : benchmarks?.portfolio_gross_return_pct;
  const realPct =
    mode === "net" ? benchmarks?.real_net_return_pct : benchmarks?.real_gross_return_pct;

  const chartOption = useMemo<EChartsOption>(() => {
    const pfPts = benchmarks?.portfolio_series ?? [];
    const bSeries = benchmarks?.benchmark_series ?? {};
    const axisColor = dark ? "#94a3b8" : "#64748b";
    const splitColor = dark ? "rgba(148,163,184,0.08)" : "rgba(15,23,42,0.06)";
    const pointerColor = dark ? "rgba(148,163,184,0.35)" : "rgba(15,23,42,0.22)";
    const tooltipBase = {
      trigger: "axis" as const,
      backgroundColor: dark ? "rgba(15, 23, 42, 0.94)" : "rgba(255, 255, 255, 0.97)",
      borderColor: dark ? "rgba(148,163,184,0.18)" : "rgba(15,23,42,0.08)",
      borderWidth: 1,
      padding: [10, 14] as [number, number],
      textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
      extraCssText:
        "border-radius: 12px; backdrop-filter: blur(8px); box-shadow: 0 12px 32px -8px rgba(0,0,0,0.28);",
      axisPointer: {
        type: "line" as const,
        lineStyle: { color: pointerColor, type: "dashed" as const, width: 1 },
      },
    };

    if (chartMode === "value") {
      return {
        animationDuration: 450,
        tooltip: {
          ...tooltipBase,
          valueFormatter: (v) => (typeof v === "number" ? formatTL(v, privacyMode) : "—"),
        },
        grid: { left: 56, right: 16, top: 18, bottom: 26 },
        xAxis: {
          type: "category",
          data: pfPts.map((p) => p.date),
          boundaryGap: false,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { fontSize: 10.5, color: axisColor, margin: 12 },
        },
        yAxis: {
          type: "value",
          scale: true,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: {
            fontSize: 10.5,
            color: axisColor,
            formatter: (v: number) =>
              privacyMode ? "•••" : v >= 1e6 ? `${(v / 1e6).toFixed(1)}M` : `${(v / 1e3).toFixed(0)}B`,
          },
          splitLine: { lineStyle: { color: splitColor, type: "dashed" } },
        },
        series: [
          {
            name: "Portföy Değeri",
            type: "line",
            showSymbol: false,
            symbol: "circle",
            symbolSize: 6,
            smooth: 0.25,
            lineStyle: {
              width: 2.4,
              color: accentHex,
              shadowBlur: 10,
              shadowColor: dark ? "rgba(45, 212, 191, 0.28)" : "rgba(13, 148, 136, 0.18)",
              shadowOffsetY: 4,
            },
            itemStyle: { color: accentHex },
            areaStyle: {
              color: {
                type: "linear",
                x: 0,
                y: 0,
                x2: 0,
                y2: 1,
                colorStops: [
                  { offset: 0, color: areaTop },
                  { offset: 1, color: areaBot },
                ],
              },
            },
            data: pfPts.map((p) => Number(p.value_tl.toFixed(2))),
          },
        ],
      };
    }

    if (chartMode === "real") {
      const cpiPts = bSeries.CPI_TR ?? [];
      let cpiIdx = 0;
      let lastCpi = cpiPts.length > 0 ? cpiPts[0].index : 100;
      const realData = pfPts.map((pt) => {
        while (cpiIdx < cpiPts.length && cpiPts[cpiIdx].date <= pt.date) {
          lastCpi = cpiPts[cpiIdx].index;
          cpiIdx++;
        }
        return lastCpi > 0 ? Number((((pt.index / lastCpi) - 1) * 100).toFixed(2)) : null;
      });
      return {
        animationDuration: 450,
        tooltip: {
          ...tooltipBase,
          valueFormatter: (v) =>
            typeof v === "number" ? `${v >= 0 ? "+" : ""}%${v.toFixed(2)} (reel)` : "—",
        },
        grid: { left: 48, right: 16, top: 18, bottom: 26 },
        xAxis: {
          type: "category",
          data: pfPts.map((p) => p.date),
          boundaryGap: false,
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { fontSize: 10.5, color: axisColor, margin: 12 },
        },
        yAxis: {
          type: "value",
          axisLine: { show: false },
          axisTick: { show: false },
          axisLabel: { fontSize: 10.5, color: axisColor, formatter: (v: number) => `%${v}` },
          splitLine: { lineStyle: { color: splitColor, type: "dashed" } },
        },
        series: [
          {
            name: "Reel Getiri (TÜFE)",
            type: "line",
            showSymbol: false,
            symbol: "circle",
            symbolSize: 6,
            smooth: 0.25,
            lineStyle: {
              width: 2.4,
              color: "#6366f1",
              shadowBlur: 10,
              shadowColor: "rgba(99, 102, 241, 0.25)",
              shadowOffsetY: 4,
            },
            itemStyle: { color: "#6366f1" },
            areaStyle: {
              color: {
                type: "linear",
                x: 0,
                y: 0,
                x2: 0,
                y2: 1,
                colorStops: [
                  { offset: 0, color: "rgba(99,102,241,0.18)" },
                  { offset: 1, color: "rgba(99,102,241,0)" },
                ],
              },
            },
            markLine: {
              symbol: "none",
              silent: true,
              lineStyle: { color: pointerColor, type: "dashed", width: 1 },
              data: [{ yAxis: 0 }],
            },
            data: realData,
          },
        ],
      };
    }

    const dateSet = new Set<string>();
    for (const p of pfPts) dateSet.add(p.date);
    for (const k of overlays) {
      for (const p of bSeries[k] ?? []) dateSet.add(p.date);
    }
    const dates = Array.from(dateSet).sort();

    const align = (pts: Array<{ date: string; index: number }>) => {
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
        name: "Portföy (TWR)",
        type: "line",
        showSymbol: false,
        symbol: "circle",
        symbolSize: 6,
        smooth: 0.25,
        lineStyle: {
          width: 2.5,
          color: accentHex,
          shadowBlur: 10,
          shadowColor: dark ? "rgba(45, 212, 191, 0.28)" : "rgba(13, 148, 136, 0.18)",
          shadowOffsetY: 4,
        },
        itemStyle: { color: accentHex },
        areaStyle: {
          color: {
            type: "linear",
            x: 0,
            y: 0,
            x2: 0,
            y2: 1,
            colorStops: [
              { offset: 0, color: areaTop },
              { offset: 1, color: areaBot },
            ],
          },
        },
        data: align(pfPts),
      });
    }
    for (const k of overlays) {
      const arr = bSeries[k] ?? [];
      if (!arr.length) continue;
      const meta = BENCHMARK_META[k];
      series.push({
        name: meta.label,
        type: "line",
        showSymbol: false,
        symbol: "circle",
        symbolSize: 5,
        smooth: 0.2,
        lineStyle: { width: 1.6, type: k === "CPI_TR" ? "dashed" : "solid", color: meta.color },
        itemStyle: { color: meta.color },
        data: align(arr),
      });
    }

    return {
      animationDuration: 450,
      tooltip: {
        ...tooltipBase,
        valueFormatter: (v) =>
          typeof v === "number" ? `${v >= 0 ? "+" : ""}%${v.toFixed(2)}` : "—",
      },
      grid: { left: 48, right: 16, top: 18, bottom: 26 },
      xAxis: {
        type: "category",
        data: dates,
        boundaryGap: false,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { fontSize: 10.5, color: axisColor, margin: 12 },
      },
      yAxis: {
        type: "value",
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { fontSize: 10.5, color: axisColor, formatter: (v: number) => `%${v}` },
        splitLine: { lineStyle: { color: splitColor, type: "dashed" } },
      },
      series,
    };
  }, [benchmarks, chartMode, overlays, dark, privacyMode, accentHex, areaTop, areaBot]);

  const hasChartData =
    (benchmarks?.portfolio_series?.length ?? 0) > 0 ||
    Object.values(benchmarks?.benchmark_series ?? {}).some((a) => a.length > 0);

  return (
    <div className="card overflow-hidden">
      <div className="px-5 py-4 flex flex-wrap items-center justify-between gap-3 border-b border-[var(--border)]">
        <div>
          <div className="text-sm font-semibold tracking-tight">Performans</div>
          <div className="text-[11.5px] text-[var(--fg-muted)] mt-0.5 tabular-nums">
            {rangeRetPct !== undefined ? (
              <>
                Zaman ağırlıklı (TWR):{" "}
                <span className={cn("font-medium", pnlColorClass(rangeRetPct))}>
                  {formatPct(rangeRetPct)}
                </span>
                {realPct !== undefined && (
                  <>
                    {" · "}TÜFE reel:{" "}
                    <span className={cn("font-medium", pnlColorClass(realPct))}>
                      {formatPct(realPct)}
                    </span>
                  </>
                )}
              </>
            ) : (
              "Seçili dönem getiri eğrisi"
            )}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="seg-group">
            {(
              [
                ["return", "TWR %"],
                ["value", "₺ Değer"],
                ["real", "Reel"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setChartMode(k)}
                className={cn("seg-btn", chartMode === k && "seg-btn-active")}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="seg-group">
            {RANGES.map((r) => (
              <button
                key={r.key}
                type="button"
                onClick={() => onRangeChange(r.key)}
                className={cn("seg-btn px-2", range === r.key && "seg-btn-active")}
              >
                {r.label}
              </button>
            ))}
          </div>
        </div>
      </div>

      <div className="px-4 py-3">
        {hasChartData ? (
          <EChart option={chartOption} height={285} dark={dark} />
        ) : (
          <div className="h-[285px] flex flex-col items-center justify-center text-xs text-[var(--fg-muted)] gap-1">
            <span>Grafik verileri hazırlanıyor…</span>
          </div>
        )}
      </div>

      {chartMode === "return" && (
        <div className="px-5 py-3 border-t border-[var(--border)] bg-[var(--surface-subtle)]/35 flex flex-wrap items-center gap-2.5 text-[11.5px] tabular-nums">
          <span className="text-[var(--fg-subtle)] font-medium mr-1">Kıyas serileri:</span>
          {OVERLAY_KEYS.map((k) => {
            const active = overlays.includes(k);
            const meta = BENCHMARK_META[k];
            const ret = benchmarks?.benchmarks?.[k]?.return_pct;
            return (
              <button
                key={k}
                type="button"
                onClick={() => toggleOverlay(k)}
                className={cn(
                  "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border cursor-pointer transition-all",
                  active
                    ? "border-[var(--border-strong)] bg-[var(--surface-elevated)] text-[var(--fg)] font-medium shadow-xs"
                    : "border-transparent bg-transparent opacity-55 hover:opacity-90 text-[var(--fg-muted)]"
                )}
              >
                <span
                  className="w-2 h-2 rounded-full"
                  style={{
                    backgroundColor: meta.color,
                    boxShadow: active ? `0 0 8px ${meta.color}88` : undefined,
                  }}
                />
                <span>{meta.label}</span>
                {ret !== null && ret !== undefined && (
                  <span className={cn("font-semibold", pnlColorClass(ret))}>{formatPct(ret)}</span>
                )}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}
