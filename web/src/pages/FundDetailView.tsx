import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { ArrowLeft, ExternalLink, Loader2 } from "lucide-react";
import { EChart } from "../components/EChart";
import { api, type BenchmarkPoint, type FundDetail, type FundHoldingsReport } from "../lib/api";
import {
  BENCHMARK_META,
  cn,
  formatDate,
  formatPct,
  formatTL,
  formatTLCompact,
  formatUnits,
  pnlColorClass,
} from "../lib/format";

type FundRange = "1M" | "3M" | "6M" | "YTD" | "1Y" | "3Y" | "ALL";

const RANGES: Array<{ key: FundRange; label: string }> = [
  { key: "1M", label: "1A" },
  { key: "3M", label: "3A" },
  { key: "6M", label: "6A" },
  { key: "YTD", label: "YTD" },
  { key: "1Y", label: "1Y" },
  { key: "3Y", label: "3Y" },
  { key: "ALL", label: "Tümü" },
];

const OVERLAY_KEYS = ["CPI_TR", "USD_TRY", "GOLD_TRY", "BIST100"] as const;

interface FundDetailViewProps {
  fundCode: string;
  privacyMode: boolean;
  dark: boolean;
  onBack: () => void;
}

export function FundDetailView({ fundCode, privacyMode, dark, onBack }: FundDetailViewProps) {
  const [detail, setDetail] = useState<FundDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const [range, setRange] = useState<FundRange>("1Y");
  const [overlays, setOverlays] = useState<string[]>(["CPI_TR"]);
  const [benchSeries, setBenchSeries] = useState<Record<string, BenchmarkPoint[]>>({});
  const [holdings, setHoldings] = useState<FundHoldingsReport | null>(null);
  const [loadingHoldings, setLoadingHoldings] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr(null);
    setHoldings(null);
    api
      .getFundDetail(fundCode, true)
      .then((d) => {
        if (!alive) return;
        setDetail(d);
        setHoldings(d.holdings_report);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : "Fon detayı yüklenemedi");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [fundCode]);

  const filteredHistory = useMemo(() => {
    const h = detail?.history ?? [];
    if (!h.length || range === "ALL") return h;
    const last = new Date(h[h.length - 1].date);
    let cut: Date;
    if (range === "YTD") cut = new Date(last.getFullYear(), 0, 1);
    else {
      const days =
        range === "1M" ? 30 : range === "3M" ? 90 : range === "6M" ? 180 : range === "1Y" ? 365 : 1095;
      cut = new Date(last);
      cut.setDate(cut.getDate() - days);
    }
    const cutStr = cut.toISOString().slice(0, 10);
    return h.filter((pt) => pt.date >= cutStr);
  }, [detail, range]);

  useEffect(() => {
    if (!filteredHistory.length || overlays.length === 0) return;
    const start = filteredHistory[0].date;
    const end = filteredHistory[filteredHistory.length - 1].date;
    let alive = true;
    api
      .getBenchmarkSeries(start, end)
      .then((res) => {
        if (alive) setBenchSeries(res);
      })
      .catch(() => {});
    return () => {
      alive = false;
    };
  }, [filteredHistory, overlays]);

  const toggleOverlay = (k: string) => {
    setOverlays((prev) => (prev.includes(k) ? prev.filter((x) => x !== k) : [...prev, k]));
  };

  const loadHoldingsLive = async () => {
    setLoadingHoldings(true);
    try {
      const h = await api.getFundHoldings(fundCode, true);
      setHoldings(h);
    } finally {
      setLoadingHoldings(false);
    }
  };

  const priceChartOption = useMemo<EChartsOption>(() => {
    const dates = filteredHistory.map((p) => p.date);
    if (!dates.length) return {};
    const basePx = filteredHistory[0].price;
    const fundPct = filteredHistory.map((p) => Number(((p.price / basePx - 1) * 100).toFixed(2)));

    // User BUY/SELL markers inside range
    const dateSet = new Set(dates);
    const buyMarks: Array<[string, number]> = [];
    const sellMarks: Array<[string, number]> = [];
    for (const tx of detail?.user_transactions ?? []) {
      const td = tx.tx_date.slice(0, 10);
      if (!dateSet.has(td)) continue;
      const y = Number(((tx.unit_price / basePx - 1) * 100).toFixed(2));
      if (tx.tx_type === "BUY") buyMarks.push([td, y]);
      else sellMarks.push([td, y]);
    }

    const series: EChartsOption["series"] = [
      {
        name: fundCode,
        type: "line",
        showSymbol: false,
        smooth: 0.15,
        lineStyle: { width: 2.5, color: "#0f766e" },
        itemStyle: { color: "#0f766e" },
        data: fundPct,
      },
    ];

    for (const k of overlays) {
      const arr = benchSeries[k] ?? [];
      if (!arr.length) continue;
      const m = new Map(arr.map((p) => [p.date, p.index]));
      let lastIdx: number | null = null;
      const aligned = dates.map((d) => {
        if (m.has(d)) lastIdx = m.get(d)!;
        return lastIdx !== null ? Number((lastIdx - 100).toFixed(2)) : null;
      });
      series.push({
        name: BENCHMARK_META[k].label,
        type: "line",
        showSymbol: false,
        smooth: 0.1,
        lineStyle: {
          width: 1.6,
          type: k === "CPI_TR" ? "dashed" : "solid",
          color: BENCHMARK_META[k].color,
        },
        itemStyle: { color: BENCHMARK_META[k].color },
        data: aligned,
      });
    }

    if (buyMarks.length) {
      series.push({
        name: "Alışların",
        type: "scatter",
        symbol: "triangle",
        symbolSize: 10,
        itemStyle: { color: "#059669" },
        data: buyMarks,
      });
    }
    if (sellMarks.length) {
      series.push({
        name: "Satışların",
        type: "scatter",
        symbol: "triangle",
        symbolRotate: 180,
        symbolSize: 10,
        itemStyle: { color: "#dc2626" },
        data: sellMarks,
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
  }, [filteredHistory, overlays, benchSeries, detail, fundCode, dark]);

  const flowChartOption = useMemo<EChartsOption>(() => {
    const dates = filteredHistory.map((p) => p.date);
    return {
      tooltip: { trigger: "axis" },
      legend: { bottom: 0, textStyle: { fontSize: 11, color: dark ? "#9ca3af" : "#6b7280" } },
      grid: { left: 60, right: 55, top: 14, bottom: 40 },
      xAxis: {
        type: "category",
        data: dates,
        axisLabel: { fontSize: 10, color: dark ? "#9ca3af" : "#6b7280" },
      },
      yAxis: [
        {
          type: "value",
          name: "AUM (Mn ₺)",
          nameTextStyle: { fontSize: 10, color: dark ? "#9ca3af" : "#6b7280" },
          axisLabel: { fontSize: 10, color: dark ? "#9ca3af" : "#6b7280" },
          splitLine: { lineStyle: { color: dark ? "#1f2430" : "#f1f3f5" } },
        },
        {
          type: "value",
          name: "Yatırımcı",
          nameTextStyle: { fontSize: 10, color: dark ? "#9ca3af" : "#6b7280" },
          axisLabel: { fontSize: 10, color: dark ? "#9ca3af" : "#6b7280" },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "Büyüklük (Mn ₺)",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.8, color: "#0f766e" },
          areaStyle: { color: "rgba(15, 118, 110, 0.1)" },
          data: filteredHistory.map((p) =>
            p.portfolio_size !== null ? Number((p.portfolio_size / 1_000_000).toFixed(1)) : null
          ),
        },
        {
          name: "Yatırımcı Sayısı",
          type: "line",
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 1.6, color: "#6366f1" },
          data: filteredHistory.map((p) => p.person_count),
        },
      ],
    };
  }, [filteredHistory, dark]);

  const allocOption = useMemo<EChartsOption>(() => {
    const entries = Object.entries(detail?.allocation ?? {})
      .sort((a, b) => b[1] - a[1])
      .slice(0, 10)
      .reverse();
    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        valueFormatter: (v) => (typeof v === "number" ? `%${v.toFixed(2)}` : "—"),
      },
      grid: { left: 130, right: 20, top: 8, bottom: 24 },
      xAxis: {
        type: "value",
        axisLabel: {
          fontSize: 10,
          color: dark ? "#9ca3af" : "#6b7280",
          formatter: (v: number) => `%${v}`,
        },
      },
      yAxis: {
        type: "category",
        data: entries.map(([k]) => k),
        axisLabel: { fontSize: 10.5, color: dark ? "#d1d5db" : "#374151" },
      },
      series: [
        {
          type: "bar",
          barWidth: 14,
          itemStyle: { color: "#0f766e", borderRadius: [0, 4, 4, 0] },
          data: entries.map(([, v]) => v),
        },
      ],
    };
  }, [detail, dark]);

  if (loading) {
    return (
      <div className="card p-12 flex flex-col items-center justify-center gap-2 text-xs text-[var(--fg-muted)]">
        <Loader2 className="w-5 h-5 animate-spin text-[var(--accent)]" />
        <span>{fundCode} detayları yükleniyor…</span>
      </div>
    );
  }

  if (err || !detail) {
    return (
      <div className="space-y-4">
        <button type="button" onClick={onBack} className="btn-ghost py-1.5 text-xs">
          <ArrowLeft className="w-3.5 h-3.5" />
          Fonlara Dön
        </button>
        <div className="card p-6 text-xs text-[var(--negative)]">{err ?? "Fon bulunamadı."}</div>
      </div>
    );
  }

  const pf = detail.profile as Record<string, unknown>;
  const m = detail.metrics;
  const managers = Array.isArray(pf.portfolio_managers)
    ? (pf.portfolio_managers as Array<Record<string, unknown>>)
    : [];
  const holdingItems = holdings?.holdings ?? [];

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1.5">
          <button type="button" onClick={onBack} className="btn-ghost py-1 px-2.5 text-xs">
            <ArrowLeft className="w-3.5 h-3.5" />
            Geri
          </button>
          <div className="flex flex-wrap items-center gap-2 pt-1">
            <h1 className="text-2xl font-semibold tracking-tight">{detail.fund_code}</h1>
            <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] text-[var(--fg-muted)] font-medium">
              {detail.fund_type}
            </span>
            {Boolean(pf.is_equity_intensive) && (
              <span className="text-xs px-2 py-0.5 rounded-full bg-emerald-500/12 text-[var(--positive)] font-medium">
                HSYF (%0 Stopaj)
              </span>
            )}
            {pf.risk_value ? (
              <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] font-medium">
                Risk {String(pf.risk_value)}/7
              </span>
            ) : null}
            {typeof pf.kap_link === "string" && pf.kap_link && (
              <a
                href={pf.kap_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs text-[var(--accent)] hover:underline"
              >
                KAP <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>
          <div className="text-sm text-[var(--fg-muted)]">
            {detail.title}
            {typeof pf.founder === "string" ? ` · ${pf.founder}` : ""}
          </div>
        </div>
        <div className="text-right tabular-nums">
          <div className="text-2xl font-semibold">
            {m.latest_price ? `${m.latest_price.toFixed(6)} ₺` : "—"}
          </div>
          <div className="text-[11px] text-[var(--fg-muted)]">
            {formatDate(m.latest_date)} · {formatTLCompact(m.portfolio_size)}
            {m.person_count ? ` · ${m.person_count.toLocaleString("tr-TR")} yatırımcı` : ""}
          </div>
        </div>
      </div>

      {/* Period Metrics Strip */}
      <div className="grid grid-cols-2 sm:grid-cols-4 lg:grid-cols-8 gap-2.5 tabular-nums">
        {(
          [
            ["1A", m.ret_1m, true],
            ["3A", m.ret_3m, true],
            ["6A", m.ret_6m, true],
            ["YTD", m.ret_ytd, true],
            ["1Y", m.ret_1y, true],
            ["3Y", m.ret_3y, true],
            ["Max DD (1Y)", m.max_drawdown_1y, true],
            ["Volatilite", m.volatility_1y, false],
          ] as const
        ).map(([lbl, val, isPnl]) => (
          <div key={lbl} className="card px-3 py-2.5">
            <div className="text-[10.5px] text-[var(--fg-muted)]">{lbl}</div>
            <div
              className={cn(
                "text-sm font-semibold mt-0.5",
                isPnl ? pnlColorClass(val) : "text-[var(--fg)]"
              )}
            >
              {formatPct(val, isPnl)}
            </div>
          </div>
        ))}
      </div>

      {/* Price & Benchmark Chart */}
      <div className="card p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold">Getiri & Kıyas Grafiği</h2>
            <p className="text-[11px] text-[var(--fg-muted)]">
              Varsa senin alım (▲) ve satış (▼) noktaların doğrudan eğride gösterilir
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap gap-1">
              {OVERLAY_KEYS.map((k) => {
                const active = overlays.includes(k);
                return (
                  <button
                    key={k}
                    type="button"
                    onClick={() => toggleOverlay(k)}
                    className={cn(
                      "px-2 py-1 rounded-full text-[11px] border cursor-pointer",
                      active
                        ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)] font-medium"
                        : "border-[var(--border)] text-[var(--fg-muted)]"
                    )}
                  >
                    + {BENCHMARK_META[k].label}
                  </button>
                );
              })}
            </div>
            <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-[11px] font-medium">
              {RANGES.map((r) => (
                <button
                  key={r.key}
                  type="button"
                  onClick={() => setRange(r.key)}
                  className={cn(
                    "px-2 py-1 rounded-md cursor-pointer",
                    range === r.key
                      ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs"
                      : "text-[var(--fg-muted)]"
                  )}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>
        </div>
        <EChart option={priceChartOption} height={320} dark={dark} />
      </div>

      {/* Flow + Allocation */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <div className="card p-5">
          <h2 className="text-sm font-semibold mb-1">Fon Büyüklüğü & Yatırımcı Akışı</h2>
          <p className="text-[11px] text-[var(--fg-muted)] mb-2">
            Zaman içinde fona para giriş/çıkışı ve yatırımcı ilgisi
          </p>
          <EChart option={flowChartOption} height={250} dark={dark} />
        </div>

        <div className="card p-5">
          <h2 className="text-sm font-semibold mb-1">TEFAS Varlık Dağılımı</h2>
          <p className="text-[11px] text-[var(--fg-muted)] mb-2">
            {detail.allocation_date ? `${formatDate(detail.allocation_date)} itibarıyla` : "Veri bekleniyor"}
          </p>
          {detail.allocation && Object.keys(detail.allocation).length > 0 ? (
            <EChart option={allocOption} height={250} dark={dark} />
          ) : (
            <div className="h-[250px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
              Bu fon için henüz varlık dağılım verisi yok.
            </div>
          )}
        </div>
      </div>

      {/* KAP Profile & Managers */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="card p-5 xl:col-span-2 space-y-3 text-xs">
          <h2 className="text-sm font-semibold">KAP Fon Profili</h2>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <InfoCell
              label="Yönetim Ücreti (Yıllık)"
              value={
                typeof pf.management_fee_annual === "number"
                  ? formatPct(pf.management_fee_annual, false)
                  : "—"
              }
            />
            <InfoCell
              label="Alım / Satım Valörü"
              value={`T+${String(pf.buy_valor ?? "—")} / T+${String(pf.sell_valor ?? "—")}`}
            />
            <InfoCell label="ISIN" value={String(pf.isin ?? "—")} mono />
            <InfoCell label="İşlem Saatleri" value={String(pf.trading_hours ?? "—")} />
          </div>
          {typeof pf.benchmark === "string" && pf.benchmark && (
            <div>
              <div className="text-[11px] font-medium text-[var(--fg-muted)] mb-0.5">
                Karşılaştırma Ölçütü
              </div>
              <div className="leading-relaxed">{pf.benchmark}</div>
            </div>
          )}
          {typeof pf.strategy === "string" && pf.strategy && (
            <div>
              <div className="text-[11px] font-medium text-[var(--fg-muted)] mb-0.5">
                Yatırım Stratejisi
              </div>
              <div className="leading-relaxed text-[var(--fg-muted)]">{pf.strategy}</div>
            </div>
          )}
        </div>

        <div className="card p-5 space-y-3">
          <h2 className="text-sm font-semibold">Portföy Yöneticileri ({managers.length})</h2>
          {managers.length === 0 ? (
            <div className="text-xs text-[var(--fg-muted)]">Yönetici bilgisi bulunamadı.</div>
          ) : (
            <div className="space-y-2.5">
              {managers.map((mgr, i) => (
                <div key={i} className="p-2.5 rounded-lg bg-[var(--surface-subtle)] text-xs">
                  <div className="font-medium">{String(mgr.name ?? "—")}</div>
                  <div className="text-[11px] text-[var(--fg-muted)]">
                    {String(mgr.title ?? mgr.role ?? "")}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* KAP Holdings (X-Ray) */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold">KAP Portföy İçeriği (X-Ray)</h2>
            <p className="text-[11px] text-[var(--fg-muted)]">
              {holdings?.report_date
                ? `Dönem: ${holdings.report_date} · Toplam ağırlık: %${holdings.sum_weight_pct ?? "—"}`
                : "Son resmi Portföy Dağılım Raporu"}
            </p>
          </div>
          {holdingItems.length === 0 && (
            <button
              type="button"
              onClick={() => void loadHoldingsLive()}
              disabled={loadingHoldings}
              className="btn-ghost py-1 text-xs"
            >
              {loadingHoldings ? "Ayrıştırılıyor…" : "PDF Raporu Çek"}
            </button>
          )}
        </div>
        {holdingItems.length > 0 && (
          <div className="overflow-x-auto max-h-80">
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] sticky top-0">
                <tr>
                  <th className="text-left px-5 py-2 font-medium">Enstrüman</th>
                  <th className="text-left px-3 py-2 font-medium">Sınıf</th>
                  <th className="text-right px-5 py-2 font-medium">Ağırlık</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {holdingItems.slice(0, 40).map((it, idx) => (
                  <tr key={idx}>
                    <td className="px-5 py-2">
                      <span className="font-medium">{it.ticker || it.canonical_id}</span>{" "}
                      <span className="text-[var(--fg-muted)]">{it.raw_name ?? it.name ?? ""}</span>
                    </td>
                    <td className="px-3 py-2 text-[var(--fg-muted)]">{it.asset_class}</td>
                    <td className="px-5 py-2 text-right font-medium">
                      {it.weight_pct !== undefined ? formatPct(it.weight_pct, false) : "—"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* User's trades in this fund */}
      {detail.user_transactions.length > 0 && (
        <div className="card overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--border)] text-sm font-semibold">
            Bu Fondaki İşlemlerin ({detail.user_transactions.length})
          </div>
          <div className="overflow-x-auto max-h-72">
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] sticky top-0">
                <tr>
                  <th className="text-left px-5 py-2 font-medium">Tarih</th>
                  <th className="text-left px-3 py-2 font-medium">Tip</th>
                  <th className="text-right px-3 py-2 font-medium">Pay</th>
                  <th className="text-right px-3 py-2 font-medium">Fiyat</th>
                  <th className="text-right px-5 py-2 font-medium">Tutar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {detail.user_transactions.map((tx) => (
                  <tr key={tx.id}>
                    <td className="px-5 py-2">{formatDate(tx.tx_date)}</td>
                    <td className="px-3 py-2">
                      <span
                        className={cn(
                          "px-1.5 py-0.5 rounded-full font-medium",
                          tx.tx_type === "BUY"
                            ? "bg-emerald-500/10 text-[var(--positive)]"
                            : "bg-red-500/10 text-[var(--negative)]"
                        )}
                      >
                        {tx.tx_type === "BUY" ? "ALIŞ" : "SATIŞ"}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right">{formatUnits(tx.units)}</td>
                    <td className="px-3 py-2 text-right">{tx.unit_price.toFixed(6)}</td>
                    <td className="px-5 py-2 text-right font-medium">
                      {formatTL(tx.amount_tl, privacyMode)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}

function InfoCell({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="p-2.5 rounded-lg bg-[var(--surface-subtle)]">
      <div className="text-[10.5px] text-[var(--fg-muted)]">{label}</div>
      <div className={cn("font-medium mt-0.5 break-all", mono && "font-mono text-[11px]")}>
        {value}
      </div>
    </div>
  );
}
