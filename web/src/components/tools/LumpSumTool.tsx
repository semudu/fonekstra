import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { Calculator } from "lucide-react";
import { api, type LumpSumResponse } from "../../lib/api";
import { BENCHMARK_META, cn, formatDate, formatPct, formatTL, formatTLCompact, pnlColorClass } from "../../lib/format";
import { EChart } from "../EChart";
import { FundPickerInput } from "./FundPickerInput";

function isoMonthsAgo(months: number): string {
  const d = new Date();
  d.setMonth(d.getMonth() - months);
  return d.toISOString().slice(0, 10);
}

interface LumpSumToolProps {
  dark: boolean;
  privacyMode: boolean;
}

export function LumpSumTool({ dark, privacyMode }: LumpSumToolProps) {
  const [fundCode, setFundCode] = useState("AFT");
  const [amountTl, setAmountTl] = useState(100000);
  const [startDate, setStartDate] = useState(() => isoMonthsAgo(12));
  const [data, setData] = useState<LumpSumResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const run = async (code = fundCode, amt = amountTl, sDate = startDate) => {
    if (!code.trim() || amt <= 0 || !sDate) return;
    setLoading(true);
    setErr(null);
    try {
      const res = await api.simulateLumpSum({ fund_code: code, amount_tl: amt, start_date: sDate });
      setData(res);
    } catch (e) {
      setErr(e instanceof Error ? e.message : "Simülasyon hatası");
      setData(null);
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void run("AFT", 100000, isoMonthsAgo(12));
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
        scale: true,
        axisLabel: {
          color: axisColor,
          fontSize: 10.5,
          formatter: (v: number) => (privacyMode ? "•••" : `${(v / 1000).toFixed(0)}B`),
        },
        splitLine: { lineStyle: { color: lineColor } },
      },
      series: [
        {
          name: data.fund_code,
          type: "line",
          showSymbol: false,
          smooth: 0.2,
          lineStyle: { width: 2.6, color: "#14b8a6" },
          itemStyle: { color: "#14b8a6" },
          data: data.series.map((p) => p.fund_tl),
        },
        {
          name: "Gram Altın",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.6, color: BENCHMARK_META.GOLD_TRY.color },
          itemStyle: { color: BENCHMARK_META.GOLD_TRY.color },
          data: data.series.map((p) => p.gold_try_tl),
        },
        {
          name: "USD/TRY",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.6, color: BENCHMARK_META.USD_TRY.color },
          itemStyle: { color: BENCHMARK_META.USD_TRY.color },
          data: data.series.map((p) => p.usd_try_tl),
        },
        {
          name: "BIST 100",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.5, color: BENCHMARK_META.BIST100.color },
          itemStyle: { color: BENCHMARK_META.BIST100.color },
          data: data.series.map((p) => p.bist100_tl),
        },
        {
          name: "TÜFE (Enflasyon)",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.5, type: "dashed", color: BENCHMARK_META.CPI_TR.color },
          itemStyle: { color: BENCHMARK_META.CPI_TR.color },
          data: data.series.map((p) => p.cpi_tr_tl),
        },
      ],
    };
  }, [data, dark, privacyMode]);

  const altEntries: Array<{ key: string; label: string }> = [
    { key: "GOLD_TRY", label: "Gram Altın" },
    { key: "USD_TRY", label: "USD / TRY" },
    { key: "EUR_TRY", label: "EUR / TRY" },
    { key: "BIST100", label: "BIST 100" },
    { key: "CPI_TR", label: "TÜFE (Enflasyon)" },
  ];

  return (
    <div className="space-y-4">
      <div className="card p-5 space-y-4">
        <div className="flex items-center gap-2">
          <Calculator className="w-4 h-4 text-[var(--accent)]" />
          <h2 className="text-sm font-semibold">Tek Seferlik Yatırım Simülasyonu</h2>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-4 gap-3 items-end">
          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Fon Kodu</label>
            <FundPickerInput value={fundCode} onSelect={(c) => setFundCode(c)} />
          </div>

          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Yatırım Tutarı (₺)</label>
            <input
              type="number"
              min={1}
              className="input tabular-nums text-xs"
              value={amountTl}
              onChange={(e) => setAmountTl(Number(e.target.value))}
            />
          </div>

          <div className="space-y-1">
            <label className="text-[11px] font-medium text-[var(--fg-muted)]">Alış Tarihi</label>
            <input
              type="date"
              className="input text-xs"
              value={startDate}
              onChange={(e) => setStartDate(e.target.value)}
            />
          </div>

          <button
            type="button"
            disabled={loading}
            onClick={() => void run()}
            className="btn-primary justify-center py-2"
          >
            {loading ? "Hesaplanıyor…" : "Hesapla"}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-[11px]">
          <span className="text-[var(--fg-subtle)]">Hızlı tutar:</span>
          {[10000, 50000, 100000, 500000].map((v) => (
            <button key={v} type="button" onClick={() => setAmountTl(v)} className={cn("chip", amountTl === v && "chip-active")}>
              {v.toLocaleString("tr-TR")} ₺
            </button>
          ))}
          <span className="text-[var(--fg-subtle)] ml-2">Hızlı dönem:</span>
          {[
            [6, "6A"],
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
                void run(fundCode, amountTl, sd);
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
              <div className="text-[11px] text-[var(--fg-muted)]">Bugünkü Değer</div>
              <div className="text-xl font-bold mt-1">{formatTL(data.final_value_tl, privacyMode)}</div>
              <div className="text-[10.5px] text-[var(--fg-subtle)] mt-0.5">
                {formatDate(data.start_date)} → {formatDate(data.end_date)}
              </div>
            </div>
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Nominal Kazanç</div>
              <div className={cn("text-xl font-bold mt-1", pnlColorClass(data.nominal_pnl_tl))}>
                {formatTLCompact(data.nominal_pnl_tl, privacyMode)}
              </div>
              <div className={cn("text-[11px] font-semibold mt-0.5", pnlColorClass(data.nominal_return_pct))}>
                {formatPct(data.nominal_return_pct)}
                {data.cagr_pct !== null && ` · CAGR ${formatPct(data.cagr_pct)}`}
              </div>
            </div>
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Reel Getiri (TÜFE)</div>
              <div className={cn("text-xl font-bold mt-1", pnlColorClass(data.real_return_pct))}>
                {formatPct(data.real_return_pct)}
              </div>
              <div className="text-[10.5px] text-[var(--fg-subtle)] mt-0.5">
                Alım gücü: {formatTLCompact(data.real_value_tl, privacyMode)}
              </div>
            </div>
            <div className="card p-4">
              <div className="text-[11px] text-[var(--fg-muted)]">Maks. Düşüş (Max DD)</div>
              <div className="text-xl font-bold text-[var(--negative)] mt-1">
                {formatPct(data.max_drawdown_pct)}
              </div>
              <div className="text-[10.5px] text-[var(--fg-subtle)] mt-0.5">
                {data.units.toLocaleString("tr-TR")} pay
              </div>
            </div>
          </div>

          <div className="card p-5">
            <h3 className="text-sm font-semibold mb-2">Alternatif Kıyaslama</h3>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-5 gap-2.5 tabular-nums mb-4">
              {altEntries.map((alt) => {
                const info = data.alternatives[alt.key];
                if (!info?.available) return null;
                return (
                  <div key={alt.key} className="p-3 rounded-xl bg-[var(--surface-subtle)] border border-[var(--border)]">
                    <div className="text-[11px] text-[var(--fg-muted)]">{alt.label}</div>
                    <div className="text-sm font-bold mt-0.5">
                      {formatTLCompact(info.final_value_tl, privacyMode)}
                    </div>
                    <div className={cn("text-[10.5px] font-semibold mt-0.5", pnlColorClass(info.return_pct))}>
                      {formatPct(info.return_pct)}
                    </div>
                    <div className={cn("text-[10px] mt-0.5", pnlColorClass(info.diff_tl))}>
                      Fon farkı: {info.diff_tl && info.diff_tl > 0 ? "+" : ""}
                      {formatTLCompact(info.diff_tl, privacyMode)}
                    </div>
                  </div>
                );
              })}
            </div>
            <EChart option={chartOption} height={310} dark={dark} />
          </div>
        </>
      )}
    </div>
  );
}
