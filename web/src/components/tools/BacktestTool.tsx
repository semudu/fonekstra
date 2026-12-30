import { useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { Briefcase, History, Plus, Trash2 } from "lucide-react";
import { api, type BacktestAllocation, type BacktestResponse, type PortfolioSummary } from "../../lib/api";
import { BENCHMARK_META, cn, formatDate, formatPct, formatTLCompact, pnlColorClass } from "../../lib/format";
import { EChart } from "../EChart";
import { FundPickerInput } from "./FundPickerInput";

function isoMonthsAgo(months: number): string {
  const d = new Date();
  d.setMonth(d.getMonth() - months);
  return d.toISOString().slice(0, 10);
}

interface BacktestToolProps {
  summary: PortfolioSummary | null;
  dark: boolean;
  privacyMode: boolean;
}

export function BacktestTool({ summary, dark, privacyMode }: BacktestToolProps) {
  const [rows, setRows] = useState<BacktestAllocation[]>([
    { fund_code: "AFT", weight_pct: 40 },
    { fund_code: "TKM", weight_pct: 35 },
    { fund_code: "TTA", weight_pct: 25 },
  ]);
  const [capital, setCapital] = useState(100000);
  const [startDate, setStartDate] = useState(() => isoMonthsAgo(24));
  const [rebalance, setRebalance] = useState<"none" | "monthly" | "quarterly" | "yearly">("yearly");
  const [data, setData] = useState<BacktestResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const totalWeight = rows.reduce((s, r) => s + (Number(r.weight_pct) || 0), 0);

  const loadCurrentPortfolio = () => {
    const open = (summary?.positions ?? [])
      .filter((p) => p.open_units > 1e-6 && p.weight_pct > 0.2)
      .sort((a, b) => b.weight_pct - a.weight_pct)
      .slice(0, 10);
    if (!open.length) return;
    setRows(open.map((p) => ({ fund_code: p.fund_code, weight_pct: Number(p.weight_pct.toFixed(1)) })));
  };

  const run = async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await api.backtestPortfolio({
        allocations: rows.filter((r) => r.fund_code.trim() && r.weight_pct > 0),
        start_date: startDate,
        initial_capital_tl: capital,
        rebalance,
      });
      setData(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Geri test hatası");
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  const chartOption = useMemo<EChartsOption>(() => {
    if (!data) return {};
    const dates = data.series.map((p) => p.date);
    const axisColor = dark ? "#9ca3af" : "#64748b";
    const lineColor = dark ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.06)";
    const align = (pts?: Array<{ date: string; index: number }>) => {
      if (!pts?.length) return dates.map(() => null);
      const m = new Map(pts.map((p) => [p.date, p.index]));
      let last: number | null = null;
      return dates.map((d) => {
        if (m.has(d)) last = m.get(d)!;
        return last !== null ? Number((last - 100).toFixed(2)) : null;
      });
    };

    const series: EChartsOption["series"] = [
      {
        name: "Test Sepeti",
        type: "line",
        showSymbol: false,
        smooth: 0.15,
        lineStyle: { width: 2.6, color: "#14b8a6" },
        itemStyle: { color: "#14b8a6" },
        data: data.series.map((p) => Number((p.index - 100).toFixed(2))),
      },
    ];
    for (const k of ["CPI_TR", "GOLD_TRY", "USD_TRY", "BIST100"]) {
      const bPts = data.benchmark_series?.[k];
      if (!bPts?.length) continue;
      series.push({
        name: BENCHMARK_META[k].label,
        type: "line",
        showSymbol: false,
        lineStyle: { width: 1.5, type: k === "CPI_TR" ? "dashed" : "solid", color: BENCHMARK_META[k].color },
        itemStyle: { color: BENCHMARK_META[k].color },
        data: align(bPts),
      });
    }

    return {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) => (typeof v === "number" ? `${v >= 0 ? "+" : ""}%${v.toFixed(2)}` : "—"),
      },
      legend: { bottom: 0, textStyle: { color: axisColor, fontSize: 11 } },
      grid: { left: 48, right: 18, top: 18, bottom: 40 },
      xAxis: { type: "category", data: dates, boundaryGap: false, axisLabel: { color: axisColor, fontSize: 10.5 } },
      yAxis: {
        type: "value",
        axisLabel: { color: axisColor, fontSize: 10.5, formatter: (v: number) => `%${v}` },
        splitLine: { lineStyle: { color: lineColor } },
      },
      series,
    };
  }, [data, dark]);

  return (
    <div className="space-y-4">
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <History className="w-4 h-4 text-[var(--accent)]" />
            <h2 className="text-base font-semibold">Portföy Geri Testi (Backtest)</h2>
          </div>
          {summary && summary.positions.some((p) => p.open_units > 1e-6) && (
            <button type="button" onClick={loadCurrentPortfolio} className="btn-ghost rounded-full py-1 px-3 text-xs">
              <Briefcase className="w-3.5 h-3.5" />
              Mevcut portföyümü yükle
            </button>
          )}
        </div>

        <div className="space-y-2">
          {rows.map((r, i) => (
            <div key={i} className="flex flex-wrap items-center gap-2">
              <FundPickerInput
                className="flex-1 min-w-[160px] max-w-[260px]"
                value={r.fund_code}
                onSelect={(c) =>
                  setRows((prev) => prev.map((x, idx) => (idx === i ? { ...x, fund_code: c } : x)))
                }
              />
              <div className="relative w-28">
                <input
                  type="number"
                  min={0}
                  step="0.5"
                  className="input pr-7 text-xs tabular-nums text-right"
                  value={r.weight_pct}
                  onChange={(e) =>
                    setRows((prev) =>
                      prev.map((x, idx) =>
                        idx === i ? { ...x, weight_pct: Number(e.target.value) } : x
                      )
                    )
                  }
                />
                <span className="text-[11px] text-[var(--fg-muted)] absolute right-2.5 top-1/2 -translate-y-1/2">%</span>
              </div>
              {rows.length > 1 && (
                <button
                  type="button"
                  onClick={() => setRows((prev) => prev.filter((_, idx) => idx !== i))}
                  className="p-1.5 text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                >
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
          ))}
          <div className="flex flex-wrap items-center gap-3 pt-1">
            {rows.length < 10 && (
              <button
                type="button"
                onClick={() => setRows((prev) => [...prev, { fund_code: "", weight_pct: 10 }])}
                className="chip"
              >
                <Plus className="w-3 h-3" /> Fon ekle
              </button>
            )}
            <span className="text-[11px] text-[var(--fg-muted)] tabular-nums">
              Toplam ağırlık: <b>%{totalWeight.toFixed(1)}</b>{" "}
              {Math.abs(totalWeight - 100) > 0.2 && "(otomatik %100'e normalize edilir)"}
            </span>
          </div>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end pt-2 border-t border-[var(--border)]">
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Başlangıç Sermayesi (₺)</label>
            <input type="number" min={1} className="input text-xs tabular-nums" value={capital} onChange={(e) => setCapital(Number(e.target.value))} />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Başlangıç Tarihi</label>
            <input type="date" className="input text-xs" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Yeniden Dengeleme</label>
            <select
              className="input text-xs"
              value={rebalance}
              onChange={(e) => setRebalance(e.target.value as typeof rebalance)}
            >
              <option value="none">Yok (Al & Tut)</option>
              <option value="monthly">Aylık</option>
              <option value="quarterly">Çeyreklik</option>
              <option value="yearly">Yıllık</option>
            </select>
          </div>
          <button type="button" disabled={loading} onClick={() => void run()} className="btn-primary justify-center py-2">
            {loading ? "Test ediliyor…" : "Geri Testi Çalıştır"}
          </button>
        </div>
      </div>

      {err && <div className="card p-4 text-xs text-[var(--negative)]">{err}</div>}

      {data && (
        <>
          <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3 tabular-nums">
            <div className="card p-3.5">
              <div className="text-[10.5px] text-[var(--fg-muted)]">Son Değer</div>
              <div className="text-base font-bold mt-0.5">{formatTLCompact(data.final_value_tl, privacyMode)}</div>
              <div className="text-[10px] text-[var(--fg-subtle)]">{formatDate(data.start_date)}→{formatDate(data.end_date)}</div>
            </div>
            <div className="card p-3.5">
              <div className="text-[10.5px] text-[var(--fg-muted)]">Toplam Getiri</div>
              <div className={cn("text-base font-bold mt-0.5", pnlColorClass(data.total_return_pct))}>
                {formatPct(data.total_return_pct)}
              </div>
              {data.cagr_pct !== null && (
                <div className="text-[10px] text-[var(--fg-subtle)]">CAGR {formatPct(data.cagr_pct)}</div>
              )}
            </div>
            <div className="card p-3.5">
              <div className="text-[10.5px] text-[var(--fg-muted)]">Reel (TÜFE)</div>
              <div className={cn("text-base font-bold mt-0.5", pnlColorClass(data.real_return_pct))}>
                {formatPct(data.real_return_pct)}
              </div>
            </div>
            <div className="card p-3.5">
              <div className="text-[10.5px] text-[var(--fg-muted)]">Volatilite</div>
              <div className="text-base font-bold mt-0.5">{formatPct(data.volatility_pct, false)}</div>
            </div>
            <div className="card p-3.5">
              <div className="text-[10.5px] text-[var(--fg-muted)]">Max DD</div>
              <div className="text-base font-bold text-[var(--negative)] mt-0.5">{formatPct(data.max_drawdown_pct)}</div>
            </div>
            <div className="card p-3.5">
              <div className="text-[10.5px] text-[var(--fg-muted)]">Sharpe</div>
              <div className="text-base font-bold mt-0.5">{data.sharpe !== null ? data.sharpe.toFixed(2) : "—"}</div>
              <div className="text-[10px] text-[var(--fg-subtle)]">{data.rebalance_count} dengeleme</div>
            </div>
          </div>

          <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
            <div className="card p-5 xl:col-span-2">
              <h3 className="text-sm font-semibold mb-2">Sepet vs Piyasa Kıyasları (%)</h3>
              <EChart option={chartOption} height={310} dark={dark} />
            </div>
            <div className="card p-5">
              <h3 className="text-sm font-semibold mb-3">Dönem Sonu Ağırlık Sapması</h3>
              <table className="w-full text-xs tabular-nums">
                <thead className="text-[var(--fg-muted)] text-[10.5px] border-b border-[var(--border)]">
                  <tr>
                    <th className="text-left pb-2">Fon</th>
                    <th className="text-right pb-2">Hedef</th>
                    <th className="text-right pb-2">Sonuç</th>
                    <th className="text-right pb-2">Değer</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {data.final_weights.map((fw) => (
                    <tr key={fw.fund_code}>
                      <td className="py-2 font-mono font-semibold">{fw.fund_code}</td>
                      <td className="py-2 text-right text-[var(--fg-muted)]">%{fw.target_pct.toFixed(1)}</td>
                      <td className="py-2 text-right font-semibold">%{fw.final_pct.toFixed(1)}</td>
                      <td className="py-2 text-right">{formatTLCompact(fw.final_value_tl, privacyMode)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </>
      )}
    </div>
  );
}
