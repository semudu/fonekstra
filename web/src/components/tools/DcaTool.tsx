import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { CalendarClock } from "lucide-react";
import { api, type DcaResponse } from "../../lib/api";
import { BENCHMARK_META, cn, formatDate, formatPct, formatTL, formatTLCompact, pnlColorClass } from "../../lib/format";
import { EChart } from "../EChart";
import { FundPickerInput } from "./FundPickerInput";

function isoMonthsAgo(months: number): string {
  const d = new Date();
  d.setMonth(d.getMonth() - months);
  return d.toISOString().slice(0, 10);
}

interface DcaToolProps {
  dark: boolean;
  privacyMode: boolean;
}

export function DcaTool({ dark, privacyMode }: DcaToolProps) {
  const [fundCode, setFundCode] = useState("AFT");
  const [monthlyTl, setMonthlyTl] = useState(10000);
  const [startDate, setStartDate] = useState(() => isoMonthsAgo(36));
  const [dayOfMonth, setDayOfMonth] = useState(1);
  const [inflAdj, setInflAdj] = useState(false);
  const [data, setData] = useState<DcaResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const run = async (code = fundCode, amt = monthlyTl, sd = startDate, dom = dayOfMonth, adj = inflAdj) => {
    if (!code.trim() || amt <= 0 || !sd) return;
    setLoading(true);
    setErr(null);
    try {
      const res = await api.simulateDca({
        fund_code: code,
        monthly_amount_tl: amt,
        start_date: sd,
        day_of_month: dom,
        inflation_adjust: adj,
      });
      setData(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "DCA simülasyon hatası");
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void run("AFT", 10000, isoMonthsAgo(36), 1, false);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const chartOption = useMemo<EChartsOption>(() => {
    if (!data) return {};
    const dates = data.series.map((p) => p.date);
    const axisColor = dark ? "#9ca3af" : "#64748b";
    const lineColor = dark ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.06)";
    return {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) => (typeof v === "number" ? formatTL(v, privacyMode) : "—"),
      },
      legend: { bottom: 0, textStyle: { color: axisColor, fontSize: 11 } },
      grid: { left: 60, right: 18, top: 18, bottom: 40 },
      xAxis: { type: "category", data: dates, boundaryGap: false, axisLabel: { color: axisColor, fontSize: 10.5 } },
      yAxis: {
        type: "value",
        axisLabel: {
          color: axisColor,
          fontSize: 10.5,
          formatter: (v: number) => (privacyMode ? "•••" : `${(v / 1000).toFixed(0)}B`),
        },
        splitLine: { lineStyle: { color: lineColor } },
      },
      series: [
        {
          name: `${data.fund_code} Birikimi`,
          type: "line",
          showSymbol: false,
          smooth: 0.2,
          lineStyle: { width: 2.6, color: "#14b8a6" },
          itemStyle: { color: "#14b8a6" },
          data: data.series.map((p) => p.fund_value_tl),
        },
        {
          name: "Gram Altın DCA",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.6, color: BENCHMARK_META.GOLD_TRY.color },
          itemStyle: { color: BENCHMARK_META.GOLD_TRY.color },
          data: data.series.map((p) => p.gold_value_tl),
        },
        {
          name: "USD/TRY DCA",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.6, color: BENCHMARK_META.USD_TRY.color },
          itemStyle: { color: BENCHMARK_META.USD_TRY.color },
          data: data.series.map((p) => p.usd_value_tl),
        },
        {
          name: "Yatırılan Anapara",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.6, type: "dashed", color: dark ? "#94a3b8" : "#64748b" },
          itemStyle: { color: dark ? "#94a3b8" : "#64748b" },
          data: data.series.map((p) => p.invested_tl),
        },
      ],
    };
  }, [data, dark, privacyMode]);

  return (
    <div className="space-y-4">
      <div className="card p-5 space-y-4">
        <div className="flex items-center gap-2">
          <CalendarClock className="w-4 h-4 text-[var(--accent)]" />
          <h2 className="text-base font-semibold">Düzenli Yatırım (DCA) Simülatörü</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-5 gap-3 items-end">
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Fon Kodu</label>
            <FundPickerInput value={fundCode} onSelect={setFundCode} />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Aylık Katkı (₺)</label>
            <input
              type="number"
              min={1}
              className="input tabular-nums text-xs"
              value={monthlyTl}
              onChange={(e) => setMonthlyTl(Number(e.target.value))}
            />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Başlangıç</label>
            <input type="date" className="input text-xs" value={startDate} onChange={(e) => setStartDate(e.target.value)} />
          </div>
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Ayın Günü</label>
            <select className="input text-xs" value={dayOfMonth} onChange={(e) => setDayOfMonth(Number(e.target.value))}>
              <option value={1}>Her ayın 1&apos;i</option>
              <option value={15}>Her ayın 15&apos;i</option>
            </select>
          </div>
          <button type="button" disabled={loading} onClick={() => void run()} className="btn-primary justify-center py-2">
            {loading ? "Hesaplanıyor…" : "Simüle Et"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          {[2500, 5000, 10000, 25000].map((v) => (
            <button key={v} type="button" onClick={() => setMonthlyTl(v)} className={cn("chip", monthlyTl === v && "chip-active")}>
              {v.toLocaleString("tr-TR")} ₺
            </button>
          ))}
          <button
            type="button"
            onClick={() => setInflAdj((a) => !a)}
            className={cn("chip ml-2", inflAdj && "chip-active")}
          >
            TÜFE artışlı aylık katkı
          </button>
          <span className="text-[var(--fg-subtle)] ml-2">Dönem:</span>
          {[
            [12, "1Y"],
            [36, "3Y"],
            [58, "5Y"],
          ].map(([m, lbl]) => (
            <button
              key={String(m)}
              type="button"
              onClick={() => {
                const sd = isoMonthsAgo(Number(m));
                setStartDate(sd);
                void run(fundCode, monthlyTl, sd, dayOfMonth, inflAdj);
              }}
              className="chip"
            >
              {lbl}
            </button>
          ))}
        </div>
      </div>

      {err && <div className="card p-4 text-xs text-[var(--negative)]">{err}</div>}

      {data && (
        <>
          <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 tabular-nums">
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Toplam Yatırılan</div>
              <div className="text-xl font-bold mt-1">{formatTLCompact(data.total_invested_tl, privacyMode)}</div>
              <div className="text-[10.5px] text-[var(--fg-subtle)] mt-0.5">
                {data.months_count} ay · {formatDate(data.start_date)} → {formatDate(data.end_date)}
              </div>
            </div>
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Güncel Birikim</div>
              <div className="text-xl font-bold mt-1">{formatTLCompact(data.final_value_tl, privacyMode)}</div>
              <div className={cn("text-[11px] font-semibold mt-0.5", pnlColorClass(data.nominal_return_pct))}>
                {formatPct(data.nominal_return_pct)} ({data.nominal_pnl_tl > 0 ? "+" : ""}
                {formatTLCompact(data.nominal_pnl_tl, privacyMode)})
              </div>
            </div>
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Yıllık İç Verim (XIRR)</div>
              <div className={cn("text-xl font-bold mt-1", pnlColorClass(data.xirr_pct))}>
                {formatPct(data.xirr_pct)}
              </div>
              <div className="text-[10.5px] text-[var(--fg-subtle)] mt-0.5">
                Ort. maliyet: {data.avg_cost_price.toFixed(4)} ₺
              </div>
            </div>
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Altın & Dolar DCA</div>
              <div className="text-xs font-semibold mt-1.5 space-y-1">
                <div className="flex justify-between">
                  <span className="text-[var(--fg-muted)]">Altın:</span>
                  <span>{formatTLCompact(data.gold_final_value_tl, privacyMode)}</span>
                </div>
                <div className="flex justify-between">
                  <span className="text-[var(--fg-muted)]">USD:</span>
                  <span>{formatTLCompact(data.usd_final_value_tl, privacyMode)}</span>
                </div>
              </div>
            </div>
          </div>

          <div className="card p-5">
            <h3 className="text-sm font-semibold mb-2">Birikim Eğrisi (Anapara vs Fon vs Altın / Dolar)</h3>
            <EChart option={chartOption} height={320} dark={dark} />
          </div>
        </>
      )}
    </div>
  );
}
