import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { ScatterChart } from "lucide-react";
import { api, type RiskReturnMapResponse, type RiskReturnPoint } from "../../lib/api";
import { cn, formatAumShort, formatPct } from "../../lib/format";
import { EChart } from "../EChart";

const CAT_COLORS: Record<string, string> = {
  yabanci_hisse: "#3b82f6",
  hisse: "#8b5cf6",
  altin_gumus: "#eab308",
  para_piyasasi: "#10b981",
  borclanma: "#ec4899",
  katilim: "#f97316",
  degisken: "#84cc16",
  fon_sepeti: "#a855f7",
  serbest: "#94a3b8",
  gsyf: "#06b6d4",
  gyf: "#14b8a6",
  diger: "#64748b",
};

interface RiskReturnMapToolProps {
  dark: boolean;
  onSelectFund: (code: string) => void;
}

export function RiskReturnMapTool({ dark, onSelectFund }: RiskReturnMapToolProps) {
  const [scope, setScope] = useState("YAT");
  const [period, setPeriod] = useState("ret_1y");
  const [minAum, setMinAum] = useState(100_000_000);
  const [category, setCategory] = useState("");
  const [data, setData] = useState<RiskReturnMapResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .getRiskReturnMap({
        scope,
        period,
        min_aum: minAum,
        category: category || undefined,
      })
      .then((res) => {
        if (alive) setData(res);
      })
      .catch(() => {
        if (alive) setData(null);
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [scope, period, minAum, category]);

  const categories = useMemo(() => {
    const mp = new Map<string, string>();
    for (const p of data?.points ?? []) mp.set(p.category, p.category_label);
    return Array.from(mp.entries()).sort((a, b) => a[1].localeCompare(b[1], "tr"));
  }, [data]);

  const chartOption = useMemo<EChartsOption>(() => {
    if (!data) return {};
    const axisColor = dark ? "#9ca3af" : "#64748b";
    const splitColor = dark ? "rgba(255,255,255,0.06)" : "rgba(15,23,42,0.07)";

    const held = data.points.filter((p) => p.is_held);
    const others = data.points.filter((p) => !p.is_held);

    const toScatter = (p: RiskReturnPoint) => ({
      name: p.fund_code,
      value: [p.volatility_1y, p.return_pct, p.portfolio_size],
      fund: p,
      itemStyle: {
        color: CAT_COLORS[p.category] ?? "#64748b",
        opacity: p.is_held ? 1 : 0.72,
        borderColor: p.is_held ? (dark ? "#ffffff" : "#0f172a") : "transparent",
        borderWidth: p.is_held ? 2.2 : 0,
      },
    });

    const markLines: Array<Record<string, unknown>> = [];
    if (data.median_vol != null) {
      markLines.push({ xAxis: data.median_vol, name: "Medyan Vol.", lineStyle: { type: "dashed", color: axisColor, width: 1 } });
    }
    if (data.benchmark_refs?.CPI_TR != null && period === "ret_1y") {
      markLines.push({
        yAxis: data.benchmark_refs.CPI_TR,
        name: `TÜFE ${formatPct(data.benchmark_refs.CPI_TR)}`,
        label: { formatter: `TÜFE +%${data.benchmark_refs.CPI_TR.toFixed(1)}`, color: "#6366f1", fontSize: 10 },
        lineStyle: { type: "dashed", color: "#6366f1", width: 1.4 },
      });
    }

    return {
      tooltip: {
        trigger: "item",
        formatter: (params: unknown) => {
          const item = params as { data?: { fund?: RiskReturnPoint } };
          const f = item.data?.fund;
          if (!f) return "";
          return [
            `<b>${f.fund_code}</b>${f.is_held ? " ⭐ (Portföyünde)" : ""}`,
            f.title,
            `Kategori: ${f.category_label}`,
            `Getiri: <b>${formatPct(f.return_pct)}</b> · Volatilite: %${f.volatility_1y.toFixed(2)}`,
            `Büyüklük: ${formatAumShort(f.portfolio_size)}${f.risk_value ? ` · Risk: ${f.risk_value}/7` : ""}`,
          ].join("<br/>");
        },
      },
      grid: { left: 54, right: 24, top: 24, bottom: 44 },
      xAxis: {
        type: "value",
        name: "Volatilite (1Y %)",
        nameLocation: "middle",
        nameGap: 26,
        nameTextStyle: { color: axisColor, fontSize: 11 },
        axisLabel: { color: axisColor, fontSize: 10.5, formatter: (v: number) => `%${v}` },
        splitLine: { lineStyle: { color: splitColor } },
      },
      yAxis: {
        type: "value",
        name: "Getiri (%)",
        nameTextStyle: { color: axisColor, fontSize: 11 },
        axisLabel: { color: axisColor, fontSize: 10.5, formatter: (v: number) => `%${v}` },
        splitLine: { lineStyle: { color: splitColor } },
      },
      series: [
        {
          name: "Fonlar",
          type: "scatter",
          symbolSize: (val: number[]) => {
            const aum = Number(val[2] || 0);
            return Math.max(7, Math.min(28, Math.log10(Math.max(aum, 1e6)) * 4.2 - 20));
          },
          data: others.map(toScatter),
          markLine: { silent: true, symbol: "none", data: markLines as never },
        },
        {
          name: "Portföyündeki Fonlar",
          type: "scatter",
          z: 10,
          symbolSize: (val: number[]) => {
            const aum = Number(val[2] || 0);
            return Math.max(12, Math.min(30, Math.log10(Math.max(aum, 1e6)) * 4.5 - 19));
          },
          label: {
            show: true,
            position: "top",
            formatter: "{b}",
            fontSize: 10,
            fontWeight: "bold",
            color: dark ? "#f8fafc" : "#0f172a",
          },
          data: held.map(toScatter),
        },
      ],
    };
  }, [data, dark, period]);

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-bold tracking-tight flex items-center gap-2">
            <ScatterChart className="w-4 h-4 text-[var(--accent)]" />
            Risk & Getiri Haritası
          </h2>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            {data ? `${data.count} aktif fon` : "Yükleniyor…"} · Baloncuk boyutu = Büyüklük ·
            Çerçeveli etiketliler portföyündeki fonlardır · Detay için baloncuğa tıkla
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
            {["YAT", "EMK", "BYF", "ALL"].map((s) => (
              <button
                key={s}
                type="button"
                onClick={() => setScope(s)}
                className={cn("px-2.5 py-1 rounded-full cursor-pointer", scope === s ? "bg-[var(--fg)] text-[var(--bg)] font-semibold" : "text-[var(--fg-muted)]")}
              >
                {s === "ALL" ? "Hepsi" : s === "EMK" ? "BES" : s}
              </button>
            ))}
          </div>

          <select className="input w-auto rounded-full text-xs py-1" value={period} onChange={(e) => setPeriod(e.target.value)}>
            <option value="ret_1y">1 Yıl</option>
            <option value="ret_ytd">YBB</option>
            <option value="ret_6m">6 Ay</option>
            <option value="ret_1m">1 Ay</option>
            <option value="ret_3y">3 Yıl</option>
          </select>

          <select className="input w-auto rounded-full text-xs py-1" value={minAum} onChange={(e) => setMinAum(Number(e.target.value))}>
            <option value={10_000_000}>≥ 10 mn ₺</option>
            <option value={100_000_000}>≥ 100 mn ₺</option>
            <option value={1_000_000_000}>≥ 1 mlr ₺</option>
          </select>

          <select className="input w-auto rounded-full text-xs py-1" value={category} onChange={(e) => setCategory(e.target.value)}>
            <option value="">Tüm Kategoriler</option>
            {categories.map(([k, lbl]) => (
              <option key={k} value={k}>
                {lbl}
              </option>
            ))}
          </select>
        </div>
      </div>

      <div className="card p-4">
        {loading && !data ? (
          <div className="h-[460px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
            Harita hesaplanıyor…
          </div>
        ) : (
          <EChart
            option={chartOption}
            height={460}
            dark={dark}
            onChartClick={(params) => {
              const d = params.data as { fund?: RiskReturnPoint } | undefined;
              if (d?.fund?.fund_code) onSelectFund(d.fund.fund_code);
            }}
          />
        )}
      </div>
    </div>
  );
}
