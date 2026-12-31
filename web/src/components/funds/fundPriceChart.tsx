import { useEffect, useState } from "react";
import type { EChartsOption } from "echarts";
import { api, type BenchmarkPoint } from "../../lib/api";
import { BENCHMARK_META, cn, formatDate, formatTL, formatUnits } from "../../lib/format";

const OVERLAY_KEYS = ["CPI_TR", "DEPOSIT_TRY", "USD_TRY", "GOLD_TRY", "BIST100"] as const;
const FUND_OVERLAY_STORAGE_KEY = "fonekstra_fund_overlays";

function loadSavedFundOverlays(): string[] {
  try {
    const raw = localStorage.getItem(FUND_OVERLAY_STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const valid = new Set<string>(OVERLAY_KEYS);
    return parsed.filter((k): k is string => typeof k === "string" && valid.has(k));
  } catch {
    return [];
  }
}

/** Selected comparison series (shared preference) and their data for the shown dates. */
export function useFundOverlays(history: Array<{ date: string }>) {
  const [overlays, setOverlays] = useState<string[]>(loadSavedFundOverlays);
  const [benchSeries, setBenchSeries] = useState<Record<string, BenchmarkPoint[]>>({});
  const start = history[0]?.date;
  const end = history[history.length - 1]?.date;

  useEffect(() => {
    if (!start || !end || overlays.length === 0) return;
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
  }, [start, end, overlays]);

  const toggleOverlay = (k: string) => {
    setOverlays((prev) => {
      const next = prev.includes(k) ? prev.filter((x) => x !== k) : [...prev, k];
      try {
        localStorage.setItem(FUND_OVERLAY_STORAGE_KEY, JSON.stringify(next));
      } catch {
        // ignore storage errors
      }
      return next;
    });
  };

  return { overlays, toggleOverlay, benchSeries };
}

export function OverlayChips({
  overlays,
  onToggle,
}: {
  overlays: string[];
  onToggle: (key: string) => void;
}) {
  return (
    <div className="flex flex-wrap gap-1.5">
      {OVERLAY_KEYS.map((k) => {
        const active = overlays.includes(k);
        const meta = BENCHMARK_META[k];
        return (
          <button
            key={k}
            type="button"
            onClick={() => onToggle(k)}
            className={cn(
              "inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border text-[11px] cursor-pointer transition-all",
              active
                ? "border-[var(--border-strong)] bg-[var(--surface-elevated)] text-[var(--fg)] font-medium shadow-xs"
                : "border-transparent bg-[var(--surface-subtle)]/60 opacity-65 hover:opacity-100 text-[var(--fg-muted)]"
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
          </button>
        );
      })}
    </div>
  );
}

interface ChartTransaction {
  tx_type: "BUY" | "SELL";
  tx_date: string;
  unit_price: number;
  units: number;
  amount_tl?: number;
  notes?: string;
}

interface FundPriceOptionArgs {
  history: Array<{ date: string; price: number }>;
  transactions: ChartTransaction[];
  overlays: string[];
  benchSeries: Record<string, BenchmarkPoint[]>;
  fundCode: string;
  dark: boolean;
  privacyMode: boolean;
}

const MARK_KINDS = [
  ["BUY", "Alış", "#16a34a"],
  ["SELL", "Satış", "#e11d48"],
  ["MIXED", "Alış + Satış", "#64748b"],
] as const;

/** Bölünme olarak doğrulanamayan fiyat kırılmaları için uyarı. */
export function PriceBreakNotice({ breaks }: { breaks?: Array<{ date: string }> }) {
  if (!breaks?.length) return null;
  return (
    <p className="text-[11px] text-[var(--warn)]">
      {breaks.map((b) => formatDate(b.date)).join(", ")} tarihinde birim fiyatta KAP
      duyurusuyla doğrulanamayan bir kırılma var; düzeltilmedi. Bu tarihi kapsayan getirileri
      doğrulayın.
    </p>
  );
}

/** Return-% price line with buy/sell markers and comparison series. */
export function buildFundPriceOption({
  history,
  transactions,
  overlays,
  benchSeries,
  fundCode,
  dark,
  privacyMode,
}: FundPriceOptionArgs): EChartsOption {
  const dates = history.map((p) => p.date);
  if (!dates.length) return {};
  const basePx = history[0].price;
  const fundPct = history.map((p) => Number(((p.price / basePx - 1) * 100).toFixed(2)));
  const axisColor = dark ? "#8b94a0" : "#64748b";

  const dateSet = new Set(dates);
  const dateMs = dates.map((d) => Date.parse(d));
  const snapDate = (isoDate: string): string | null => {
    if (dateSet.has(isoDate)) return isoDate;
    const target = Date.parse(isoDate);
    if (Number.isNaN(target)) return null;
    const maxDiff = 4 * 86_400_000;
    let bestIdx = -1;
    let bestDiff = maxDiff + 1;
    for (let i = 0; i < dateMs.length; i++) {
      const diff = Math.abs(dateMs[i] - target);
      if (diff < bestDiff) {
        bestDiff = diff;
        bestIdx = i;
      }
    }
    return bestIdx >= 0 ? dates[bestIdx] : null;
  };

  type MarkerTx = {
    tx_type: "BUY" | "SELL";
    tx_date: string;
    snapped_date: string;
    unit_price: number;
    units: number;
    amount_tl: number;
    notes?: string;
  };

  // Birbirine yakın işlemler tek işarette toplanır; işaretler üst üste binmez.
  const dateIndex = new Map(dates.map((d, i) => [d, i]));
  const matched: MarkerTx[] = [];
  for (const tx of transactions) {
    const td = tx.tx_date.slice(0, 10);
    const snapped = snapDate(td);
    if (!snapped) continue;
    matched.push({
      tx_type: tx.tx_type,
      tx_date: td,
      snapped_date: snapped,
      unit_price: tx.unit_price,
      units: tx.units,
      amount_tl: tx.amount_tl ?? tx.units * tx.unit_price,
      notes: tx.notes,
    });
  }
  matched.sort((x, y) => x.tx_date.localeCompare(y.tx_date));
  const minGap = Math.max(1, Math.ceil(dates.length / 32));
  const clusters: Array<{ start: number; txs: MarkerTx[] }> = [];
  for (const t of matched) {
    const i = dateIndex.get(t.snapped_date)!;
    const last = clusters[clusters.length - 1];
    if (last && i - last.start < minGap) last.txs.push(t);
    else clusters.push({ start: i, txs: [t] });
  }

  const tradesByDate = new Map<string, MarkerTx[]>();
  const marks: Record<"BUY" | "SELL" | "MIXED", object[]> = { BUY: [], SELL: [], MIXED: [] };
  for (const c of clusters) {
    tradesByDate.set(dates[c.start], c.txs);
    const kind = c.txs.every((t) => t.tx_type === c.txs[0].tx_type) ? c.txs[0].tx_type : "MIXED";
    const many = c.txs.length > 1;
    marks[kind].push({
      value: [dates[c.start], fundPct[c.start]],
      symbolSize: many ? 17 : 10,
      label: { show: many, formatter: String(c.txs.length), color: "#fff", fontSize: 9.5, fontWeight: 700 },
    });
  }

  const lineColor = dark ? "#2dd4bf" : "#0d9488";
  const series: EChartsOption["series"] = [
    {
      name: fundCode,
      type: "line",
      showSymbol: false,
      symbol: "circle",
      symbolSize: 6,
      smooth: 0.25,
      z: 2,
      lineStyle: {
        width: 2.5,
        color: lineColor,
        shadowBlur: 10,
        shadowColor: dark ? "rgba(45, 212, 191, 0.28)" : "rgba(13, 148, 136, 0.18)",
        shadowOffsetY: 4,
      },
      itemStyle: { color: lineColor },
      areaStyle: {
        color: {
          type: "linear",
          x: 0,
          y: 0,
          x2: 0,
          y2: 1,
          colorStops: [
            { offset: 0, color: dark ? "rgba(45,212,191,0.22)" : "rgba(13,148,136,0.14)" },
            { offset: 1, color: "rgba(13,148,136,0)" },
          ],
        },
      },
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
      z: 1,
      lineStyle: {
        width: 1.5,
        type: k === "CPI_TR" ? "dashed" : "solid",
        color: BENCHMARK_META[k].color,
      },
      itemStyle: { color: BENCHMARK_META[k].color },
      data: aligned,
    });
  }

  for (const [kind, name, color] of MARK_KINDS) {
    if (!marks[kind].length) continue;
    series.push({
      name,
      type: "scatter",
      symbol: "circle",
      z: 10,
      itemStyle: {
        color,
        borderColor: dark ? "#181e2d" : "#ffffff",
        borderWidth: 2,
        shadowBlur: 6,
        shadowColor: `${color}66`,
      },
      emphasis: { scale: 1.25 },
      data: marks[kind],
    });
  }

  const esc = (s: string) =>
    s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

  return {
    tooltip: {
      trigger: "axis",
      confine: true,
      backgroundColor: dark ? "#0f1523" : "#ffffff",
      borderColor: dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.1)",
      textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
      formatter: (params: unknown) => {
        const items = (Array.isArray(params) ? params : [params]) as Array<{
          axisValue?: string;
          seriesName?: string;
          color?: string;
          value?: number | [string, number] | null;
        }>;
        const dateLabel = String(items[0]?.axisValue ?? "");
        const lines: string[] = [
          `<div style="font-weight:600;margin-bottom:4px;font-size:11.5px">${esc(formatDate(dateLabel))}</div>`,
        ];
        const seen = new Set<string>();
        for (const it of items) {
          const name = String(it.seriesName ?? "");
          if (MARK_KINDS.some((m) => m[1] === name) || seen.has(name)) continue;
          seen.add(name);
          const rawV = Array.isArray(it.value) ? it.value[1] : it.value;
          if (typeof rawV !== "number") continue;
          const dot = `<span style="display:inline-block;width:8px;height:8px;border-radius:99px;background:${esc(String(it.color ?? lineColor))};margin-right:6px"></span>`;
          lines.push(
            `<div style="display:flex;justify-content:space-between;gap:16px;font-size:11.5px"><span>${dot}${esc(name)}</span><b>${rawV >= 0 ? "+" : ""}%${rawV.toFixed(2)}</b></div>`
          );
        }
        const txs = tradesByDate.get(dateLabel) ?? [];
        if (txs.length) {
          lines.push(
            `<div style="margin-top:6px;padding-top:5px;border-top:1px solid rgba(128,128,128,0.22);font-size:11px;display:flex;flex-direction:column;gap:4px">`
          );
          if (txs.length > 1) {
          for (const [kind, label] of [["BUY", "alış"], ["SELL", "satış"]] as const) {
            const same = txs.filter((t) => t.tx_type === kind);
            if (!same.length) continue;
            const total = same.reduce((sum, t) => sum + t.amount_tl, 0);
            lines.push(`<div><b>${same.length} ${label}</b> · toplam ${esc(formatTL(total, privacyMode))}</div>`);
          }
        }
        for (const t of txs.slice(0, 5)) {
            const isBuy = t.tx_type === "BUY";
            const badgeColor = isBuy ? "#16a34a" : "#e11d48";
            const arrow = isBuy ? "▲ Alış" : "▼ Satış";
            const snappedNote = txs.length > 1 || t.tx_date !== dateLabel ? ` (${esc(formatDate(t.tx_date))})` : "";
            lines.push(
              `<div><span style="color:${badgeColor};font-weight:600">${arrow}</span>${snappedNote}: ${esc(formatUnits(t.units))} pay @ ${t.unit_price.toFixed(4)} ₺ · <b>${esc(formatTL(t.amount_tl, privacyMode))}</b>${
                t.notes ? `<div style="opacity:.7;font-size:10.5px">${esc(t.notes)}</div>` : ""
              }</div>`
            );
          }
          if (txs.length > 5) lines.push(`<div style="opacity:.7">… ve ${txs.length - 5} işlem daha</div>`);
        lines.push(`</div>`);
        }
        return lines.join("");
      },
    },
    legend: { bottom: 0, type: "scroll", textStyle: { fontSize: 11, color: axisColor } },
    grid: { left: 48, right: 18, top: 18, bottom: 38 },
    xAxis: {
      type: "category",
      data: dates,
      boundaryGap: false,
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { fontSize: 10.5, color: axisColor, margin: 10 },
    },
    yAxis: {
      type: "value",
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { fontSize: 10.5, color: axisColor, formatter: (v: number) => `%${v}` },
      splitLine: { lineStyle: { color: dark ? "rgba(148,163,184,0.08)" : "rgba(15,23,42,0.06)", type: "dashed" } },
    },
    series,
  };
}
