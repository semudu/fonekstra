import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { EChart } from "../components/EChart";
import { api, type BenchmarkComparison, type XrayResponse } from "../lib/api";
import { BENCHMARK_META, cn, formatPct, formatTL, pnlColorClass } from "../lib/format";

interface AnalysisPageProps {
  selectedPortfolio: string | null;
  benchmarks: BenchmarkComparison | null;
  mode: "gross" | "net";
  privacyMode: boolean;
  dark: boolean;
}

const ASSET_CLASS_LABELS: Record<string, string> = {
  equity_foreign: "Yabancı Hisse",
  equity_domestic: "Yerli Hisse",
  repo: "Ters Repo",
  bond_corp: "Tahvil / Bono",
  eurobond: "Eurobond",
  deposit: "Mevduat",
  fund: "Yatırım Fonu",
  precious_metal: "Kıymetli Maden",
  cash_collateral: "Nakit Teminat",
  fx_cash: "Döviz Nakit",
  sukuk: "Kira Sertifikası",
  other: "Diğer",
};

const BENCH_KEYS = ["CPI_TR", "USD_TRY", "EUR_TRY", "GOLD_TRY", "BIST100"] as const;

export function AnalysisPage({
  selectedPortfolio,
  benchmarks,
  mode,
  privacyMode,
  dark,
}: AnalysisPageProps) {
  const [tab, setTab] = useState<"xray" | "benchmarks">("xray");
  const [xray, setXray] = useState<XrayResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr(null);
    api
      .getXray(selectedPortfolio, false)
      .then((res) => {
        if (alive) setXray(res);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : "X-Ray yüklenemedi");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [selectedPortfolio]);

  const topBarOption = useMemo<EChartsOption>(() => {
    const items = (xray?.top_instruments ?? []).slice(0, 12).reverse();
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v) => (typeof v === "number" ? `%${v.toFixed(2)}` : "—"),
      },
      grid: { left: 130, right: 24, top: 10, bottom: 26 },
      xAxis: {
        type: "value",
        axisLabel: {
          fontSize: 11,
          color: dark ? "#9ca3af" : "#6b7280",
          formatter: (v: number) => `%${v}`,
        },
        splitLine: { lineStyle: { color: dark ? "#1f2430" : "#f1f3f5" } },
      },
      yAxis: {
        type: "category",
        data: items.map((i) => {
          const label = i.ticker || i.name || i.raw_name || i.canonical_id || "—";
          return String(label).slice(0, 18);
        }),
        axisLabel: { fontSize: 11, color: dark ? "#d1d5db" : "#374151" },
      },
      series: [
        {
          type: "bar",
          barWidth: 16,
          itemStyle: { color: "#0f766e", borderRadius: [0, 5, 5, 0] },
          data: items.map((i) => Number((i.effective_weight_pct ?? 0).toFixed(2))),
        },
      ],
    };
  }, [xray, dark]);

  const assetBarOption = useMemo<EChartsOption>(() => {
    const entries = Object.entries(xray?.asset_class_exposure ?? {})
      .sort((a, b) => b[1] - a[1])
      .slice(0, 10)
      .reverse();
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v) => (typeof v === "number" ? `%${v.toFixed(2)}` : "—"),
      },
      grid: { left: 115, right: 24, top: 10, bottom: 26 },
      xAxis: {
        type: "value",
        axisLabel: {
          fontSize: 11,
          color: dark ? "#9ca3af" : "#6b7280",
          formatter: (v: number) => `%${v}`,
        },
        splitLine: { lineStyle: { color: dark ? "#1f2430" : "#f1f3f5" } },
      },
      yAxis: {
        type: "category",
        data: entries.map(([k]) => ASSET_CLASS_LABELS[k] ?? k),
        axisLabel: { fontSize: 11, color: dark ? "#d1d5db" : "#374151" },
      },
      series: [
        {
          type: "bar",
          barWidth: 16,
          itemStyle: { color: "#6366f1", borderRadius: [0, 5, 5, 0] },
          data: entries.map(([, v]) => Number(v.toFixed(2))),
        },
      ],
    };
  }, [xray, dark]);

  const heatmapOption = useMemo<EChartsOption>(() => {
    const pairs = xray?.pairs ?? [];
    const codeSet = new Set<string>();
    for (const p of pairs) {
      codeSet.add(p.fund_a);
      codeSet.add(p.fund_b);
    }
    const codes = Array.from(codeSet).sort();
    const matrix: Array<[number, number, number]> = [];
    for (let i = 0; i < codes.length; i++) matrix.push([i, i, 100]);
    for (const p of pairs) {
      const ia = codes.indexOf(p.fund_a);
      const ib = codes.indexOf(p.fund_b);
      if (ia >= 0 && ib >= 0) {
        const val = Number((p.overlap_pct ?? 0).toFixed(1));
        matrix.push([ia, ib, val]);
        matrix.push([ib, ia, val]);
      }
    }
    return {
      tooltip: {
        position: "top",
        formatter: (p: unknown) => {
          const item = p as { data: [number, number, number] };
          return `${codes[item.data[0]]} × ${codes[item.data[1]]}: <b>%${item.data[2]}</b> çakışma`;
        },
      },
      grid: { left: 56, right: 16, top: 12, bottom: 40 },
      xAxis: {
        type: "category",
        data: codes,
        axisLabel: { fontSize: 11, color: dark ? "#d1d5db" : "#374151" },
      },
      yAxis: {
        type: "category",
        data: codes,
        axisLabel: { fontSize: 11, color: dark ? "#d1d5db" : "#374151" },
      },
      visualMap: {
        min: 0,
        max: 100,
        show: false,
        inRange: {
          color: dark
            ? ["#191d27", "#115e59", "#14b8a6"]
            : ["#f1f5f9", "#5eead4", "#0f766e"],
        },
      },
      series: [
        {
          type: "heatmap",
          data: matrix,
          label: {
            show: true,
            fontSize: 10,
            color: dark ? "#f3f4f6" : "#111827",
            formatter: (p) => `%${(p.data as number[])[2]}`,
          },
        },
      ],
    };
  }, [xray, dark]);

  const growthOption = useMemo<EChartsOption>(() => {
    const dateSet = new Set<string>();
    const pfPts = benchmarks?.portfolio_series ?? [];
    for (const p of pfPts) dateSet.add(p.date);
    const bSeries = benchmarks?.benchmark_series ?? {};
    for (const arr of Object.values(bSeries)) {
      for (const p of arr) dateSet.add(p.date);
    }
    const dates = Array.from(dateSet).sort();

    const align = (pts: Array<{ date: string; index: number }>) => {
      const m = new Map(pts.map((p) => [p.date, p.index]));
      let last: number | null = null;
      return dates.map((d) => {
        if (m.has(d)) last = m.get(d)!;
        return last !== null ? Number(last.toFixed(2)) : null;
      });
    };

    const series: EChartsOption["series"] = [];
    if (pfPts.length) {
      series.push({
        name: BENCHMARK_META.PORTFOLIO.label,
        type: "line",
        showSymbol: false,
        smooth: 0.2,
        lineStyle: { width: 2.5, color: BENCHMARK_META.PORTFOLIO.color },
        itemStyle: { color: BENCHMARK_META.PORTFOLIO.color },
        data: align(pfPts),
      });
    }
    for (const k of BENCH_KEYS) {
      const arr = bSeries[k] ?? [];
      if (!arr.length) continue;
      series.push({
        name: BENCHMARK_META[k].label,
        type: "line",
        showSymbol: false,
        smooth: 0.15,
        lineStyle: {
          width: 1.7,
          type: k === "CPI_TR" ? "dashed" : "solid",
          color: BENCHMARK_META[k].color,
        },
        itemStyle: { color: BENCHMARK_META[k].color },
        data: align(arr),
      });
    }

    return {
      tooltip: { trigger: "axis" },
      legend: { bottom: 0, textStyle: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" } },
      grid: { left: 48, right: 18, top: 18, bottom: 42 },
      xAxis: {
        type: "category",
        data: dates,
        boundaryGap: false,
        axisLabel: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" },
        splitLine: { lineStyle: { color: dark ? "#1f2430" : "#f1f3f5" } },
      },
      series,
    };
  }, [benchmarks, dark]);

  const ddOption = useMemo<EChartsOption>(() => {
    const pts = benchmarks?.portfolio_series ?? [];
    return {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) => (typeof v === "number" ? `%${v.toFixed(2)}` : "—"),
      },
      grid: { left: 48, right: 18, top: 18, bottom: 28 },
      xAxis: {
        type: "category",
        data: pts.map((p) => p.date),
        boundaryGap: false,
        axisLabel: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" },
      },
      yAxis: {
        type: "value",
        max: 0,
        axisLabel: {
          fontSize: 11,
          color: dark ? "#9ca3af" : "#6b7280",
          formatter: (v: number) => `%${v}`,
        },
        splitLine: { lineStyle: { color: dark ? "#1f2430" : "#f1f3f5" } },
      },
      series: [
        {
          name: "Drawdown",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.8, color: "#dc2626" },
          areaStyle: { color: "rgba(220, 38, 38, 0.14)" },
          data: pts.map((p) => p.drawdown_pct),
        },
      ],
    };
  }, [benchmarks, dark]);

  const founderEntries = Object.entries(xray?.founder_concentration ?? {}).sort(
    (a, b) => b[1] - a[1]
  );
  const annualCost =
    xray?.cost_analysis?.estimated_annual_cost_tl ?? xray?.cost_analysis?.annual_fee_est_tl ?? null;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">Analiz</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Portföy içi çakışma, gerçek varlık maruziyeti, maliyet analizi ve 5&apos;li kıyaslama
          </p>
        </div>
        <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
          <button
            type="button"
            onClick={() => setTab("xray")}
            className={cn(
              "px-3 py-1.5 rounded-md cursor-pointer",
              tab === "xray"
                ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            X-Ray & Çakışma
          </button>
          <button
            type="button"
            onClick={() => setTab("benchmarks")}
            className={cn(
              "px-3 py-1.5 rounded-md cursor-pointer",
              tab === "benchmarks"
                ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            5&apos;li Kıyas & Risk
          </button>
        </div>
      </div>

      {tab === "xray" && (
        <div className="space-y-5">
          {err && <div className="card p-4 text-xs text-[var(--negative)]">{err}</div>}
          {loading && !xray && (
            <div className="card p-8 text-xs text-center text-[var(--fg-muted)]">
              X-Ray hesaplanıyor…
            </div>
          )}

          {xray && (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">X-Ray Kapsama</div>
                  <div className="text-2xl font-semibold tabular-nums mt-1 text-[var(--accent)]">
                    {formatPct(xray.holdings_covered_pct, false)}
                  </div>
                </div>
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">Ağırlıklı Yönetim Ücreti</div>
                  <div className="text-2xl font-semibold tabular-nums mt-1">
                    {formatPct(xray.cost_analysis?.weighted_management_fee_pct, false)}
                  </div>
                </div>
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">Gerçekleşen TER</div>
                  <div className="text-2xl font-semibold tabular-nums mt-1">
                    {formatPct(xray.cost_analysis?.weighted_realized_ter_pct, false)}
                  </div>
                </div>
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">Tahmini Yıllık Ücret</div>
                  <div className="text-2xl font-semibold tabular-nums mt-1 text-[var(--warn)]">
                    {formatTL(annualCost, privacyMode)}
                  </div>
                </div>
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
                <div className="card p-5">
                  <h2 className="text-sm font-semibold mb-1">En Büyük Dolaylı Pozisyonlar</h2>
                  <p className="text-[11px] text-[var(--fg-muted)] mb-3">
                    KAP portföy dağılım raporlarına göre efektif ağırlık (%)
                  </p>
                  {(xray.top_instruments?.length ?? 0) > 0 ? (
                    <EChart option={topBarOption} height={310} dark={dark} />
                  ) : (
                    <div className="h-[310px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
                      Henüz KAP portföy raporu indirilmemiş — arka planda hazırlanıyor.
                    </div>
                  )}
                </div>

                <div className="card p-5">
                  <h2 className="text-sm font-semibold mb-1">Gerçek Varlık Sınıfı Dağılımı</h2>
                  <p className="text-[11px] text-[var(--fg-muted)] mb-3">
                    Tüm fonların içinden toplanan net varlık maruziyeti (%)
                  </p>
                  {Object.keys(xray.asset_class_exposure ?? {}).length > 0 ? (
                    <EChart option={assetBarOption} height={310} dark={dark} />
                  ) : (
                    <div className="h-[310px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
                      Varlık sınıfı verisi bekleniyor.
                    </div>
                  )}
                </div>
              </div>

              <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
                <div className="card p-5 xl:col-span-2">
                  <h2 className="text-sm font-semibold mb-1">Fon Çakışma Matrisi</h2>
                  <p className="text-[11px] text-[var(--fg-muted)] mb-3">
                    İki fonun paylaştığı ortak enstrüman ağırlık kesişimi (%)
                  </p>
                  {(xray.pairs?.length ?? 0) > 0 ? (
                    <EChart option={heatmapOption} height={340} dark={dark} />
                  ) : (
                    <div className="h-[340px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
                      Matris için en az 2 fonun portföy raporu gereklidir.
                    </div>
                  )}
                </div>

                <div className="card p-5 space-y-3">
                  <div>
                    <h2 className="text-sm font-semibold">Kurucu (PYŞ) Yoğunluğu</h2>
                    <p className="text-[11px] text-[var(--fg-muted)]">
                      Portföyün yönetim şirketi bazında dağılımı
                    </p>
                  </div>
                  {founderEntries.length === 0 ? (
                    <div className="text-xs text-[var(--fg-muted)] pt-4">
                      Kurucu bilgisi bekleniyor.
                    </div>
                  ) : (
                    <div className="space-y-3 pt-1">
                      {founderEntries.map(([founder, pct]) => (
                        <div key={founder} className="space-y-1">
                          <div className="flex justify-between gap-2 text-xs">
                            <span className="font-medium truncate">{founder}</span>
                            <span className="tabular-nums text-[var(--fg-muted)] shrink-0">
                              {formatPct(pct, false)}
                            </span>
                          </div>
                          <div className="h-2 rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                            <div
                              className="h-full bg-[var(--accent)] rounded-full"
                              style={{ width: `${Math.min(100, pct)}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              </div>
            </>
          )}
        </div>
      )}

      {tab === "benchmarks" && (
        <div className="space-y-5">
          {!benchmarks || benchmarks.error ? (
            <div className="card p-8 text-center text-sm text-[var(--fg-muted)]">
              {benchmarks?.error ?? "Kıyaslama verisi hazırlanıyor."}
            </div>
          ) : (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3.5">
                {BENCH_KEYS.map((key) => {
                  const m = benchmarks.benchmarks[key];
                  const rel = mode === "net" ? m?.relative_net_pct : m?.relative_gross_pct;
                  const excess = mode === "net" ? m?.excess_net_pct : m?.excess_gross_pct;
                  return (
                    <div key={key} className="card p-4 space-y-1.5">
                      <div className="flex items-center gap-2 text-xs font-medium text-[var(--fg-muted)]">
                        <span
                          className="w-2 h-2 rounded-full"
                          style={{ backgroundColor: BENCHMARK_META[key].color }}
                        />
                        {BENCHMARK_META[key].label}
                      </div>
                      {!m?.available ? (
                        <div className="text-xs text-[var(--fg-subtle)] pt-1">Hazırlanıyor…</div>
                      ) : (
                        <>
                          <div
                            className={cn("text-xl font-semibold tabular-nums", pnlColorClass(rel))}
                          >
                            {formatPct(rel)}
                          </div>
                          <div className="text-[11px] text-[var(--fg-muted)] tabular-nums">
                            Kıyas getirisi: {formatPct(m.return_pct)}
                          </div>
                          <div className="text-[11px] text-[var(--fg-subtle)] tabular-nums">
                            Fark:{" "}
                            {excess !== undefined
                              ? `${excess >= 0 ? "+" : ""}${excess.toFixed(2)} puan`
                              : "—"}
                          </div>
                        </>
                      )}
                    </div>
                  );
                })}
              </div>

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">
                    Portföy Dönem Getirisi ({mode === "net" ? "Net" : "Brüt"})
                  </div>
                  <div
                    className={cn(
                      "text-xl font-semibold tabular-nums mt-1",
                      pnlColorClass(
                        mode === "net"
                          ? benchmarks.portfolio_net_return_pct
                          : benchmarks.portfolio_gross_return_pct
                      )
                    )}
                  >
                    {formatPct(
                      mode === "net"
                        ? benchmarks.portfolio_net_return_pct
                        : benchmarks.portfolio_gross_return_pct
                    )}
                  </div>
                </div>
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">Maksimum Düşüş (Drawdown)</div>
                  <div className="text-xl font-semibold tabular-nums mt-1 text-[var(--negative)]">
                    {formatPct(benchmarks.twr_max_drawdown_pct)}
                  </div>
                </div>
                <div className="card p-4">
                  <div className="text-xs text-[var(--fg-muted)]">Yıllıklandırılmış Oynaklık</div>
                  <div className="text-xl font-semibold tabular-nums mt-1">
                    {formatPct(benchmarks.twr_annualized_volatility_pct, false)}
                  </div>
                </div>
              </div>

              <div className="card p-5">
                <h2 className="text-sm font-semibold mb-1">100 Bazlı Büyüme Karşılaştırması</h2>
                <p className="text-[11px] text-[var(--fg-muted)] mb-3">
                  {benchmarks.start_date} – {benchmarks.end_date} döneminde 100 TL&apos;nin gelişimi
                </p>
                <EChart option={growthOption} height={320} dark={dark} />
              </div>

              <div className="card p-5">
                <h2 className="text-sm font-semibold mb-1">Zirveden Düşüş (Drawdown)</h2>
                <p className="text-[11px] text-[var(--fg-muted)] mb-3">
                  Portföyün en yüksek noktasına göre yüzdesel gerilemesi
                </p>
                <EChart option={ddOption} height={220} dark={dark} />
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}
