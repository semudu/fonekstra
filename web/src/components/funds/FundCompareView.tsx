import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { Plus, Search, X } from "lucide-react";
import { api, type CatalogFund, type FundCompareResponse, type ScreenerFund } from "../../lib/api";
import { cn, formatAumShort, formatPct, pnlColorClass, STOPAJ_LABELS } from "../../lib/format";
import { EChart } from "../EChart";
import { RiskBar } from "../ui/RiskBar";
import { ScoreBadge } from "../ui/ScoreBadge";

const LINE_COLORS = ["#14b8a6", "#6366f1", "#f59e0b", "#ec4899", "#38bdf8"];

const RANGE_OPTIONS = [
  { days: 30, label: "1A" },
  { days: 90, label: "3A" },
  { days: 180, label: "6A" },
  { days: 365, label: "1Y" },
  { days: 1095, label: "3Y" },
  { days: 1825, label: "5Y" },
] as const;

interface FundCompareViewProps {
  codes: string[];
  dark: boolean;
  onAddCode: (code: string) => void;
  onRemoveCode: (code: string) => void;
  onSelectFund: (code: string) => void;
}

export function FundCompareView({
  codes,
  dark,
  onAddCode,
  onRemoveCode,
  onSelectFund,
}: FundCompareViewProps) {
  const [days, setDays] = useState(365);
  const [data, setData] = useState<FundCompareResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const [search, setSearch] = useState("");
  const [hits, setHits] = useState<CatalogFund[]>([]);
  const [showHits, setShowHits] = useState(false);

  useEffect(() => {
    const q = search.trim();
    if (!q) {
      setHits([]);
      return;
    }
    let alive = true;
    const t = window.setTimeout(() => {
      api
        .searchFunds(q, 8)
        .then((res) => {
          if (alive) setHits(res.funds);
        })
        .catch(() => {
          if (alive) setHits([]);
        });
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [search]);

  useEffect(() => {
    if (codes.length < 2) {
      setData(null);
      setErr(null);
      return;
    }
    let alive = true;
    setLoading(true);
    setErr(null);
    api
      .compareFunds(codes, days)
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : "Karşılaştırma yüklenemedi");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [codes, days]);

  const chartOption = useMemo<EChartsOption>(() => {
    if (!data) return {};
    const dates = data.dates;
    const series: EChartsOption["series"] = data.fund_codes.map((code, i) => {
      const m = new Map((data.series[code] ?? []).map((pt) => [pt.date, pt.index]));
      let last: number | null = null;
      return {
        name: code,
        type: "line",
        showSymbol: false,
        smooth: 0.15,
        lineStyle: { width: 2.3, color: LINE_COLORS[i % LINE_COLORS.length] },
        itemStyle: { color: LINE_COLORS[i % LINE_COLORS.length] },
        data: dates.map((d) => {
          if (m.has(d)) last = m.get(d)!;
          return last !== null ? Number((last - 100).toFixed(2)) : null;
        }),
      };
    });

    return {
      tooltip: {
        trigger: "axis",
        valueFormatter: (v) =>
          typeof v === "number" ? `${v >= 0 ? "+" : ""}%${v.toFixed(2)}` : "—",
      },
      legend: {
        bottom: 0,
        textStyle: { color: dark ? "#cbd5e1" : "#475569", fontSize: 12 },
      },
      grid: { left: 48, right: 18, top: 18, bottom: 42 },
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
  }, [data, dark]);

  const corrColor = (val: number | null, same: boolean) => {
    if (same) return "bg-[var(--surface-subtle)] text-[var(--fg-muted)]";
    if (val === null) return "text-[var(--fg-subtle)]";
    if (val >= 0.8) return "bg-rose-500/18 text-[var(--negative)] font-semibold";
    if (val >= 0.5) return "bg-amber-500/15 text-amber-600 dark:text-amber-300";
    if (val <= 0.25) return "bg-emerald-500/18 text-[var(--positive)] font-semibold";
    return "bg-[var(--surface-subtle)] text-[var(--fg)]";
  };

  const metricRows: Array<{
    label: string;
    render: (f: ScreenerFund) => React.ReactNode;
    bestValue?: (f: ScreenerFund) => number | null | undefined;
    preferLower?: boolean;
  }> = [
    {
      label: "Son Fiyat",
      render: (f) => (f.latest_price != null ? `${f.latest_price.toFixed(4)} ₺` : "—"),
    },
    { label: "1 Gün", render: (f) => <span className={pnlColorClass(f.ret_1d)}>{formatPct(f.ret_1d)}</span>, bestValue: (f) => f.ret_1d },
    { label: "1 Ay", render: (f) => <span className={pnlColorClass(f.ret_1m)}>{formatPct(f.ret_1m)}</span>, bestValue: (f) => f.ret_1m },
    { label: "3 Ay", render: (f) => <span className={pnlColorClass(f.ret_3m)}>{formatPct(f.ret_3m)}</span>, bestValue: (f) => f.ret_3m },
    { label: "YBB", render: (f) => <span className={pnlColorClass(f.ret_ytd)}>{formatPct(f.ret_ytd)}</span>, bestValue: (f) => f.ret_ytd },
    { label: "1 Yıl", render: (f) => <span className={cn("font-semibold", pnlColorClass(f.ret_1y))}>{formatPct(f.ret_1y)}</span>, bestValue: (f) => f.ret_1y },
    { label: "3 Yıl", render: (f) => <span className={pnlColorClass(f.ret_3y)}>{formatPct(f.ret_3y)}</span>, bestValue: (f) => f.ret_3y },
    { label: "Risk (1–7)", render: (f) => <RiskBar value={f.risk_value} source={f.risk_source} compact /> },
    { label: "Volatilite (1Y)", render: (f) => formatPct(f.volatility_1y, false), bestValue: (f) => f.volatility_1y, preferLower: true },
    { label: "Max DD (1Y)", render: (f) => <span className="text-[var(--negative)]">{formatPct(f.max_drawdown_1y)}</span>, bestValue: (f) => f.max_drawdown_1y },
    { label: "Sharpe (1Y)", render: (f) => (f.sharpe_1y != null ? f.sharpe_1y.toFixed(2) : "—"), bestValue: (f) => f.sharpe_1y },
    { label: "Skor", render: (f) => <ScoreBadge score={f.score} />, bestValue: (f) => f.score },
    { label: "Büyüklük", render: (f) => formatAumShort(f.portfolio_size), bestValue: (f) => f.portfolio_size },
    { label: "Yatırımcı", render: (f) => (f.person_count != null ? f.person_count.toLocaleString("tr-TR") : "—"), bestValue: (f) => f.person_count },
    { label: "Yönetim Ücreti", render: (f) => formatPct(f.management_fee_annual, false), bestValue: (f) => f.management_fee_annual, preferLower: true },
    { label: "Tahmini Stopaj", render: (f) => (f.stopaj_bucket ? STOPAJ_LABELS[f.stopaj_bucket] ?? f.stopaj_bucket : "—") },
  ];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Karşılaştırma (2–5 Fon)</h2>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Normalize getiri grafiği, yan yana metrikler, günlük korelasyon ve KAP X-Ray çakışma
          </p>
        </div>

        <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
          {RANGE_OPTIONS.map((opt) => (
            <button
              key={opt.days}
              type="button"
              onClick={() => setDays(opt.days)}
              className={cn(
                "px-2.5 py-1 rounded-full cursor-pointer tabular-nums",
                days === opt.days
                  ? "bg-[var(--fg)] text-[var(--bg)] font-semibold"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              {opt.label}
            </button>
          ))}
        </div>
      </div>

      {/* Picker bar */}
      <div className="card p-4 flex flex-wrap items-center gap-2">
        {codes.map((c, i) => (
          <span
            key={c}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-[var(--surface-subtle)] border border-[var(--border-strong)] text-xs font-mono font-semibold"
          >
            <span
              className="w-2.5 h-2.5 rounded-full"
              style={{ backgroundColor: LINE_COLORS[i % LINE_COLORS.length] }}
            />
            <button type="button" onClick={() => onSelectFund(c)} className="hover:underline cursor-pointer">
              {c}
            </button>
            <button
              type="button"
              onClick={() => onRemoveCode(c)}
              className="text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          </span>
        ))}

        {codes.length < 5 && (
          <div className="relative min-w-[210px] flex-1 max-w-[300px]">
            <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2" />
            <input
              className="input pl-8 rounded-full py-1.5 text-xs"
              placeholder="Fon kodu veya adı ekle…"
              value={search}
              onFocus={() => setShowHits(true)}
              onBlur={() => window.setTimeout(() => setShowHits(false), 180)}
              onChange={(e) => {
                setSearch(e.target.value);
                setShowHits(true);
              }}
            />
            {showHits && hits.length > 0 && (
              <div className="absolute left-0 right-0 mt-1 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-xl z-20 max-h-60 overflow-y-auto p-1">
                {hits.map((h) => (
                  <button
                    key={h.fund_code}
                    type="button"
                    onMouseDown={(e) => e.preventDefault()}
                    onClick={() => {
                      onAddCode(h.fund_code);
                      setSearch("");
                      setShowHits(false);
                    }}
                    className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-[var(--surface-subtle)] flex items-center justify-between gap-2 text-xs cursor-pointer"
                  >
                    <div className="min-w-0">
                      <span className="font-mono font-semibold mr-1.5">{h.fund_code}</span>
                      <span className="text-[var(--fg-muted)] truncate">{h.title}</span>
                    </div>
                    <Plus className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
                  </button>
                ))}
              </div>
            )}
          </div>
        )}
      </div>

      {codes.length < 2 ? (
        <div className="card p-10 text-center space-y-3">
          <p className="text-sm text-[var(--fg-muted)]">
            Karşılaştırmaya başlamak için en az <b>2 fon</b> seçin. Tarayıcıdaki <b>+</b> düğmesine
            tıklayabilir veya yukarıdan arayabilirsiniz.
          </p>
          <div className="flex flex-wrap justify-center gap-2 pt-1">
            {["AFT", "YAY", "TTA", "IIH"].map((sample) => (
              <button
                key={sample}
                type="button"
                onClick={() => onAddCode(sample)}
                className="chip hover:border-[var(--accent)]"
              >
                <Plus className="w-3 h-3" />
                {sample} ekle
              </button>
            ))}
          </div>
        </div>
      ) : loading ? (
        <div className="card p-12 text-center text-xs text-[var(--fg-muted)]">
          Karşılaştırma hesaplanıyor…
        </div>
      ) : err ? (
        <div className="card p-8 text-center text-xs text-[var(--negative)]">{err}</div>
      ) : data ? (
        <>
          <div className="card p-5">
            <h3 className="text-sm font-semibold mb-3">Dönem İçi Normalize Getiri (%)</h3>
            <EChart option={chartOption} height={320} dark={dark} />
          </div>

          <div className="card overflow-hidden">
            <div className="overflow-x-auto">
              <table className="w-full text-[12.5px] tabular-nums">
                <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[11px]">
                  <tr>
                    <th className="text-left px-4 py-2.5 font-medium">Metrik</th>
                    {data.funds.map((f, i) => (
                      <th key={f.fund_code} className="text-right px-4 py-2.5 font-semibold text-[var(--fg)]">
                        <button
                          type="button"
                          onClick={() => onSelectFund(f.fund_code)}
                          className="inline-flex items-center gap-1.5 hover:underline cursor-pointer"
                        >
                          <span
                            className="w-2 h-2 rounded-full"
                            style={{ backgroundColor: LINE_COLORS[i % LINE_COLORS.length] }}
                          />
                          {f.fund_code}
                        </button>
                        <div className="text-[10px] font-normal text-[var(--fg-muted)] truncate max-w-[140px] ml-auto">
                          {f.category_label}
                        </div>
                      </th>
                    ))}
                  </tr>
                </thead>
                <tbody className="divide-y divide-[var(--border)]">
                  {metricRows.map((row) => {
                    let bestVal: number | null = null;
                    if (row.bestValue) {
                      const nums = data.funds
                        .map((f) => row.bestValue!(f))
                        .filter((v): v is number => v !== null && v !== undefined);
                      if (nums.length >= 2) {
                        bestVal = row.preferLower ? Math.min(...nums) : Math.max(...nums);
                      }
                    }
                    return (
                      <tr key={row.label} className="hover:bg-[var(--surface-subtle)]/40">
                        <td className="px-4 py-2.5 text-[var(--fg-muted)] font-medium">{row.label}</td>
                        {data.funds.map((f) => {
                          const v = row.bestValue ? row.bestValue(f) : undefined;
                          const isBest = bestVal !== null && v === bestVal;
                          return (
                            <td
                              key={f.fund_code}
                              className={cn(
                                "px-4 py-2.5 text-right",
                                isBest && "bg-emerald-500/8 font-semibold"
                              )}
                            >
                              {row.render(f)}
                            </td>
                          );
                        })}
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>

          <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
            {/* Correlation matrix */}
            <div className="card p-5 space-y-3">
              <div>
                <h3 className="text-sm font-semibold">Günlük Getiri Korelasyonu</h3>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  1,00 = birebir aynı hareket · &lt;0,25 = güçlü çeşitlendirme
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums text-center border-separate border-spacing-1">
                  <thead>
                    <tr>
                      <th />
                      {data.fund_codes.map((c) => (
                        <th key={c} className="font-mono font-semibold py-1">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.fund_codes.map((a) => (
                      <tr key={a}>
                        <td className="font-mono font-semibold text-left pr-2">{a}</td>
                        {data.fund_codes.map((b) => {
                          const val = data.correlation_matrix[a]?.[b] ?? null;
                          return (
                            <td
                              key={b}
                              className={cn("py-2 px-2 rounded-lg", corrColor(val, a === b))}
                            >
                              {val !== null ? val.toFixed(2) : "—"}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>

            {/* Overlap matrix */}
            <div className="card p-5 space-y-3">
              <div>
                <h3 className="text-sm font-semibold">KAP Portföy (X-Ray) Çakışması</h3>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  Önbellekteki son KAP dağılım raporlarına göre ortak varlık ağırlığı
                </p>
              </div>
              <div className="overflow-x-auto">
                <table className="w-full text-xs tabular-nums text-center border-separate border-spacing-1">
                  <thead>
                    <tr>
                      <th />
                      {data.fund_codes.map((c) => (
                        <th key={c} className="font-mono font-semibold py-1">
                          {c}
                        </th>
                      ))}
                    </tr>
                  </thead>
                  <tbody>
                    {data.fund_codes.map((a) => (
                      <tr key={a}>
                        <td className="font-mono font-semibold text-left pr-2">{a}</td>
                        {data.fund_codes.map((b) => {
                          const val = data.overlap_matrix[a]?.[b] ?? null;
                          return (
                            <td
                              key={b}
                              className={cn(
                                "py-2 px-2 rounded-lg",
                                a === b
                                  ? "bg-[var(--surface-subtle)] text-[var(--fg-muted)]"
                                  : val !== null && val >= 25
                                    ? "bg-amber-500/18 text-amber-600 dark:text-amber-300 font-semibold"
                                    : "bg-[var(--surface-subtle)]/60 text-[var(--fg-muted)]"
                              )}
                            >
                              {val !== null ? `%${val.toFixed(1)}` : "—"}
                            </td>
                          );
                        })}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          </div>
        </>
      ) : null}
    </div>
  );
}
