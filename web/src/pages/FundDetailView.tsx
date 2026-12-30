import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import {
  ArrowLeft,
  Award,
  Briefcase,
  Check,
  ChevronDown,
  ChevronUp,
  Clock,
  ExternalLink,
  FileText,
  Loader2,
  Newspaper,
  Plus,
  RefreshCw,
  ShieldCheck,
  Star,
  User,
} from "lucide-react";
import { EChart } from "../components/EChart";
import { categoryBadgeClass } from "../components/NotificationsPopover";
import { FundHoldingsSection } from "../components/funds/FundHoldingsSection";
import { FundScorecardSection } from "../components/funds/FundScorecardSection";
import { ManagerDrawer } from "../components/funds/ManagerDrawer";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { FundAvatar } from "../components/ui/FundAvatar";
import { RiskBar } from "../components/ui/RiskBar";
import { ScoreBadge } from "../components/ui/ScoreBadge";
import {
  api,
  type BenchmarkPoint,
  type FundDetail,
  type FundDisclosureItem,
  type FundHoldingsReport,
} from "../lib/api";
import {
  BENCHMARK_META,
  cn,
  formatDate,
  formatPct,
  formatSignedFlowShort,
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
  { key: "YTD", label: "YBB" },
  { key: "1Y", label: "1Y" },
  { key: "3Y", label: "3Y" },
  { key: "ALL", label: "Tümü" },
];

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
const STACK_COLORS = ["#38bdf8", "#2dd4bf", "#818cf8", "#fbbf24", "#fb7185", "#a78bfa", "#34d399"];
const AUTO_RESOLVED_SESSION = new Set<string>();

function formatKapDate(raw: unknown): string | null {
  if (!raw) return null;
  const s = String(raw).trim();
  if (s.length >= 8 && /^\d{8}/.test(s)) {
    return `${s.slice(6, 8)}.${s.slice(4, 6)}.${s.slice(0, 4)}`;
  }
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return formatDate(s.slice(0, 10));
  return s;
}

function splitLicenses(raw: unknown): string[] {
  if (!raw) return [];
  if (Array.isArray(raw)) return raw.map((x) => String(x).trim()).filter(Boolean);
  return String(raw)
    .split(/[,;\n]+/)
    .map((x) => x.trim())
    .filter(Boolean);
}

interface FundDetailViewProps {
  fundCode: string;
  privacyMode: boolean;
  dark: boolean;
  onBack: () => void;
  onSelectFund?: (code: string) => void;
  onSelectInstrument?: (key: string) => void;
  isWatchlisted?: boolean;
  onToggleWatchlist?: (code: string) => void;
  isInCompare?: boolean;
  onToggleCompare?: (code: string) => void;
}

export function FundDetailView({
  fundCode,
  privacyMode,
  dark,
  onBack,
  onSelectFund,
  onSelectInstrument,
  isWatchlisted = false,
  onToggleWatchlist,
  isInCompare = false,
  onToggleCompare,
}: FundDetailViewProps) {
  const [detail, setDetail] = useState<FundDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [err, setErr] = useState<string | null>(null);

  const [range, setRange] = useState<FundRange>("1Y");
  const [overlays, setOverlays] = useState<string[]>(loadSavedFundOverlays);
  const [benchSeries, setBenchSeries] = useState<Record<string, BenchmarkPoint[]>>({});
  const [flowMode, setFlowMode] = useState<"monthly" | "aum">("monthly");
  const [allocMode, setAllocMode] = useState<"current" | "history">("current");
  const [strategyExpanded, setStrategyExpanded] = useState(false);
  const [tradingRulesExpanded, setTradingRulesExpanded] = useState(false);
  const [enrichingProfile, setEnrichingProfile] = useState(false);

  const [holdingsHistory, setHoldingsHistory] = useState<FundHoldingsReport[]>([]);
  const [holdingsFallback, setHoldingsFallback] = useState<FundHoldingsReport | null>(null);
  const [loadingHoldings, setLoadingHoldings] = useState(false);
  const [resolvingInstruments, setResolvingInstruments] = useState(false);
  const [disclosures, setDisclosures] = useState<FundDisclosureItem[]>([]);
  const [disclosureFilter, setDisclosureFilter] = useState<"important" | "all">("important");
  const [loadingDisclosures, setLoadingDisclosures] = useState(false);
  const [activeManager, setActiveManager] = useState<string | null>(null);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    setErr(null);
    setHoldingsHistory([]);
    setHoldingsFallback(null);
    setDisclosures([]);
    setDisclosureFilter("important");
    setStrategyExpanded(false);
    setTradingRulesExpanded(false);
    setEnrichingProfile(false);
    setActiveManager(null);

    // Phase 1: Instant local-first render from DuckDB (<30ms)
    api
      .getFundDetail(fundCode, false)
      .then((d) => {
        if (!alive) return;
        setDetail(d);
        setHoldingsHistory(d.holdings_history ?? []);
        setHoldingsFallback(d.holdings_report ?? null);
        setDisclosures(d.recent_disclosures ?? []);
        if ((d.cash_flow?.monthly?.length ?? 0) === 0) setFlowMode("aum");
        else setFlowMode("monthly");
        setLoading(false);

        // Phase 2: Only fetch live KAP/TEFAS profile in background if genuinely missing
        const p = (d.profile ?? {}) as Record<string, unknown>;
        const tStatus = typeof p.tefas_status === "string" ? p.tefas_status : "";
        const tLow = tStatus.toLowerCase();
        const isTefasTraded = tLow.includes("görüyor") && !tLow.includes("görmüyor");
        const missingKap = !p.founder;
        const missingTefas = p.risk_value == null && !tStatus;
        const missingHours = isTefasTraded && !p.start_time && !p.tefas_details_enriched;
        if (missingKap || missingTefas || missingHours) {
          setEnrichingProfile(true);
          api
            .getFundDetail(fundCode, true)
            .then((fresh) => {
              if (!alive) return;
              setDetail(fresh);
              if ((fresh.holdings_history?.length ?? 0) > 0) {
                setHoldingsHistory(fresh.holdings_history ?? []);
                setHoldingsFallback(fresh.holdings_report ?? null);
              }
              if ((fresh.recent_disclosures?.length ?? 0) > 0) {
                setDisclosures(fresh.recent_disclosures ?? []);
              }
            })
            .catch(() => {})
            .finally(() => {
              if (alive) setEnrichingProfile(false);
            });
        }

        // Phase 3: Silently auto-resolve unresolved non-cash holdings once per session
        const fcUpper = fundCode.trim().toUpperCase();
        const latestHoldings = d.holdings_history?.[0]?.holdings ?? d.holdings_report?.holdings ?? [];
        const hasUnresolved = latestHoldings.some(
          (it) =>
            (!it.resolved_source || it.resolved_source === "raw") &&
            !["repo", "deposit", "cash_collateral", "fx_cash"].includes(
              String(it.asset_class || "").toLowerCase()
            )
        );
        if (hasUnresolved && !AUTO_RESOLVED_SESSION.has(fcUpper)) {
          AUTO_RESOLVED_SESSION.add(fcUpper);
          setResolvingInstruments(true);
          api
            .resolveInstruments(fundCode, 30)
            .then((r) => {
              if (!alive || !r.resolved) return;
              return api.getFundDetail(fundCode, false).then((refreshed) => {
                if (!alive) return;
                setDetail(refreshed);
                setHoldingsHistory(refreshed.holdings_history ?? []);
                setHoldingsFallback(refreshed.holdings_report ?? null);
              });
            })
            .catch(() => {})
            .finally(() => {
              if (alive) setResolvingInstruments(false);
            });
        }
      })
      .catch((e) => {
        if (alive) {
          setErr(e instanceof Error ? e.message : "Fon detayı yüklenemedi");
          setLoading(false);
        }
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

  const loadHoldingsLive = async () => {
    setLoadingHoldings(true);
    try {
      const h = await api.getFundHoldings(fundCode, true);
      setHoldingsFallback(h);
      if ((h.holdings?.length ?? 0) > 0) setHoldingsHistory([h]);
    } finally {
      setLoadingHoldings(false);
    }
  };

  const syncHoldingsHistory = async (months: number) => {
    setLoadingHoldings(true);
    try {
      const res = await api.syncFundHoldingsHistory(fundCode, months);
      if (res.holdings_history.length > 0) {
        setHoldingsHistory(res.holdings_history);
        setHoldingsFallback(res.holdings_history[0]);
      }
    } finally {
      setLoadingHoldings(false);
    }
  };

  const refreshDisclosuresLive = async () => {
    setLoadingDisclosures(true);
    try {
      const res = await api.getFundDisclosures(fundCode, { days: 180, fetchLive: true, limit: 25 });
      setDisclosures(res.disclosures);
    } finally {
      setLoadingDisclosures(false);
    }
  };

  const resolveFundInstruments = async () => {
    setResolvingInstruments(true);
    try {
      await api.resolveInstruments(fundCode, 30);
      const fresh = await api.getFundDetail(fundCode, false);
      setDetail(fresh);
      setHoldingsHistory(fresh.holdings_history ?? []);
      setHoldingsFallback(fresh.holdings_report ?? null);
    } finally {
      setResolvingInstruments(false);
    }
  };

  const priceChartOption = useMemo<EChartsOption>(() => {
    const dates = filteredHistory.map((p) => p.date);
    if (!dates.length) return {};
    const basePx = filteredHistory[0].price;
    const fundPct = filteredHistory.map((p) => Number(((p.price / basePx - 1) * 100).toFixed(2)));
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

    const tradesByDate = new Map<string, MarkerTx[]>();
    const buyMarks: Array<{ value: [string, number] }> = [];
    const sellMarks: Array<{ value: [string, number] }> = [];

    for (const tx of detail?.user_transactions ?? []) {
      const td = tx.tx_date.slice(0, 10);
      const snapped = snapDate(td);
      if (!snapped) continue;
      const y = Number(((tx.unit_price / basePx - 1) * 100).toFixed(2));
      const mTx: MarkerTx = {
        tx_type: tx.tx_type,
        tx_date: td,
        snapped_date: snapped,
        unit_price: tx.unit_price,
        units: tx.units,
        amount_tl: tx.amount_tl ?? tx.units * tx.unit_price,
        notes: tx.notes,
      };
      const bucket = tradesByDate.get(snapped) ?? [];
      bucket.push(mTx);
      tradesByDate.set(snapped, bucket);
      if (tx.tx_type === "BUY") buyMarks.push({ value: [snapped, y] });
      else sellMarks.push({ value: [snapped, y] });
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

    if (buyMarks.length) {
      series.push({
        name: "Alışların",
        type: "scatter",
        symbol: "triangle",
        symbolSize: 13,
        symbolOffset: [0, 8],
        z: 10,
        itemStyle: {
          color: "#16a34a",
          borderColor: dark ? "#181e2d" : "#ffffff",
          borderWidth: 2,
        },
        data: buyMarks,
      });
    }
    if (sellMarks.length) {
      series.push({
        name: "Satışların",
        type: "scatter",
        symbol: "triangle",
        symbolRotate: 180,
        symbolSize: 13,
        symbolOffset: [0, -8],
        z: 10,
        itemStyle: {
          color: "#e11d48",
          borderColor: dark ? "#181e2d" : "#ffffff",
          borderWidth: 2,
        },
        data: sellMarks,
      });
    }

    const esc = (s: string) =>
      s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

    return {
      tooltip: {
        trigger: "axis",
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
            if (name === "Alışların" || name === "Satışların" || seen.has(name)) continue;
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
            for (const t of txs) {
              const isBuy = t.tx_type === "BUY";
              const badgeColor = isBuy ? "#16a34a" : "#e11d48";
              const arrow = isBuy ? "▲ Alış" : "▼ Satış";
              const snappedNote = t.tx_date !== t.snapped_date ? ` (${esc(formatDate(t.tx_date))})` : "";
              lines.push(
                `<div><span style="color:${badgeColor};font-weight:600">${arrow}</span>${snappedNote}: ${esc(formatUnits(t.units))} pay @ ${t.unit_price.toFixed(4)} ₺ · <b>${esc(formatTL(t.amount_tl, privacyMode))}</b>${
                  t.notes ? `<div style="opacity:.7;font-size:10.5px">${esc(t.notes)}</div>` : ""
                }</div>`
              );
            }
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
  }, [filteredHistory, overlays, benchSeries, detail, fundCode, dark, privacyMode]);

  const flowChartOption = useMemo<EChartsOption>(() => {
    const axisColor = dark ? "#8b94a0" : "#64748b";
    const splitColor = dark ? "rgba(255,255,255,0.05)" : "rgba(15,23,42,0.06)";

    if (flowMode === "monthly" && (detail?.cash_flow?.monthly?.length ?? 0) > 0) {
      const mRows = detail!.cash_flow!.monthly;
      return {
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "shadow" },
          backgroundColor: dark ? "#0f1523" : "#ffffff",
          borderColor: dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.1)",
          textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
        },
        legend: { bottom: 0, textStyle: { fontSize: 11, color: axisColor } },
        grid: { left: 56, right: 54, top: 18, bottom: 42 },
        xAxis: {
          type: "category",
          data: mRows.map((r) => r.month),
          axisLabel: { fontSize: 10, color: axisColor },
        },
        yAxis: [
          {
            type: "value",
            name: "Net Akış (Mn ₺)",
            nameTextStyle: { fontSize: 10, color: axisColor },
            axisLabel: { fontSize: 10, color: axisColor },
            splitLine: { lineStyle: { color: splitColor } },
          },
          {
            type: "value",
            name: "Yatırımcı Δ",
            nameTextStyle: { fontSize: 10, color: axisColor },
            axisLabel: { fontSize: 10, color: axisColor },
            splitLine: { show: false },
          },
        ],
        series: [
          {
            name: "Net Nakit Akışı (Mn ₺)",
            type: "bar",
            barMaxWidth: 22,
            data: mRows.map((r) => {
              const mn = Number((r.net_flow_tl / 1_000_000).toFixed(1));
              return {
                value: mn,
                itemStyle: {
                  color: mn >= 0 ? "#10b981" : "#fb7185",
                  borderRadius: mn >= 0 ? [4, 4, 0, 0] : [0, 0, 4, 4],
                },
              };
            }),
          },
          {
            name: "Yatırımcı Değişimi",
            type: "line",
            yAxisIndex: 1,
            smooth: 0.2,
            symbolSize: 5,
            lineStyle: { width: 2, color: "#818cf8" },
            itemStyle: { color: "#818cf8" },
            data: mRows.map((r) => r.investor_delta),
          },
        ],
      };
    }

    const dates = filteredHistory.map((p) => p.date);
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: dark ? "rgba(15, 23, 42, 0.94)" : "rgba(255, 255, 255, 0.97)",
        borderColor: dark ? "rgba(148,163,184,0.18)" : "rgba(15,23,42,0.08)",
        borderWidth: 1,
        textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
        extraCssText:
          "border-radius: 12px; backdrop-filter: blur(8px); box-shadow: 0 12px 32px -8px rgba(0,0,0,0.28);",
      },
      legend: { bottom: 0, textStyle: { fontSize: 11, color: axisColor } },
      grid: { left: 60, right: 55, top: 18, bottom: 38 },
      xAxis: {
        type: "category",
        data: dates,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { fontSize: 10, color: axisColor },
      },
      yAxis: [
        {
          type: "value",
          name: "AUM (Mn ₺)",
          nameTextStyle: { fontSize: 10, color: axisColor },
          axisLabel: { fontSize: 10, color: axisColor },
          splitLine: { lineStyle: { color: splitColor } },
        },
        {
          type: "value",
          name: "Yatırımcı",
          nameTextStyle: { fontSize: 10, color: axisColor },
          axisLabel: { fontSize: 10, color: axisColor },
          splitLine: { show: false },
        },
      ],
      series: [
        {
          name: "Büyüklük (Mn ₺)",
          type: "line",
          showSymbol: false,
          lineStyle: { width: 1.9, color: dark ? "#2dd4bf" : "#0d9488" },
          areaStyle: { color: dark ? "rgba(45, 212, 191, 0.12)" : "rgba(13, 148, 136, 0.1)" },
          data: filteredHistory.map((p) =>
            p.portfolio_size !== null ? Number((p.portfolio_size / 1_000_000).toFixed(1)) : null
          ),
        },
        {
          name: "Yatırımcı Sayısı",
          type: "line",
          yAxisIndex: 1,
          showSymbol: false,
          lineStyle: { width: 1.7, color: "#818cf8" },
          data: filteredHistory.map((p) => p.person_count),
        },
      ],
    };
  }, [detail, flowMode, filteredHistory, dark]);

  const allocOption = useMemo<EChartsOption>(() => {
    const axisColor = dark ? "#8b94a0" : "#64748b";
    if (allocMode === "history" && (detail?.allocation_history?.length ?? 0) > 0) {
      const hist = detail!.allocation_history!;
      const bucketTotals = new Map<string, number>();
      for (const h of hist) {
        for (const [b, v] of Object.entries(h.buckets)) {
          bucketTotals.set(b, (bucketTotals.get(b) ?? 0) + v);
        }
      }
      const sortedBuckets = Array.from(bucketTotals.entries()).sort((a, b) => b[1] - a[1]);
      const topBuckets = sortedBuckets.slice(0, 6).map(([k]) => k);
      const topSet = new Set(topBuckets);
      const hasOther = sortedBuckets.length > 6;

      const seriesList = topBuckets.map((bucket, idx) => ({
        name: bucket,
        type: "bar" as const,
        stack: "alloc",
        barMaxWidth: 28,
        itemStyle: { color: STACK_COLORS[idx % STACK_COLORS.length] },
        data: hist.map((h) => Number((h.buckets[bucket] ?? 0).toFixed(1))),
      }));

      if (hasOther) {
        seriesList.push({
          name: "Diğer",
          type: "bar" as const,
          stack: "alloc",
          barMaxWidth: 28,
          itemStyle: { color: "#64748b" },
          data: hist.map((h) => {
            let sum = 0;
            for (const [k, v] of Object.entries(h.buckets)) {
              if (!topSet.has(k)) sum += v;
            }
            return Number(sum.toFixed(1));
          }),
        });
      }

      return {
        tooltip: {
          trigger: "axis",
          axisPointer: { type: "shadow" },
          backgroundColor: dark ? "#0f1523" : "#ffffff",
          borderColor: dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.1)",
          textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
          valueFormatter: (v) => (typeof v === "number" ? `%${v.toFixed(1)}` : "—"),
        },
        legend: { bottom: 0, type: "scroll", textStyle: { fontSize: 10.5, color: axisColor } },
        grid: { left: 42, right: 16, top: 14, bottom: 52 },
        xAxis: {
          type: "category",
          data: hist.map((h) => h.month),
          axisLabel: { fontSize: 10, color: axisColor },
        },
        yAxis: {
          type: "value",
          max: 100,
          axisLabel: { fontSize: 10, color: axisColor, formatter: (v: number) => `%${v}` },
          splitLine: { lineStyle: { color: dark ? "rgba(255,255,255,0.05)" : "rgba(15,23,42,0.06)" } },
        },
        series: seriesList,
      };
    }

    const named =
      detail?.allocation_named && detail.allocation_named.length > 0
        ? detail.allocation_named
        : Object.entries(detail?.allocation ?? {})
            .sort((a, b) => b[1] - a[1])
            .map(([code, pct]) => ({ code, label: code.toUpperCase(), pct }));
    const entries = named.slice(0, 10).reverse();

    return {
      tooltip: {
        trigger: "axis",
        axisPointer: { type: "shadow" },
        backgroundColor: dark ? "#0f1523" : "#ffffff",
        borderColor: dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.1)",
        textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
        valueFormatter: (v) => (typeof v === "number" ? `%${v.toFixed(2)}` : "—"),
      },
      grid: { left: 175, right: 24, top: 8, bottom: 26 },
      xAxis: {
        type: "value",
        axisLabel: { fontSize: 10, color: axisColor, formatter: (v: number) => `%${v}` },
        splitLine: { lineStyle: { color: dark ? "rgba(255,255,255,0.05)" : "rgba(15,23,42,0.06)" } },
      },
      yAxis: {
        type: "category",
        data: entries.map((e) => e.label),
        axisLabel: { fontSize: 10.5, color: dark ? "#cbd5e1" : "#334155" },
      },
      series: [
        {
          type: "bar",
          barWidth: 15,
          data: entries.map((e, idx) => ({
            value: e.pct,
            itemStyle: {
              color: STACK_COLORS[(entries.length - 1 - idx) % STACK_COLORS.length],
              borderRadius: [0, 6, 6, 0],
            },
          })),
        },
      ],
    };
  }, [detail, allocMode, dark]);

  if (loading) {
    return (
      <div className="card p-14 flex flex-col items-center justify-center gap-2.5 text-xs text-[var(--fg-muted)]">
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
  const cfSum = detail.cash_flow?.summary;
  const hasMonthlyFlows = (detail.cash_flow?.monthly?.length ?? 0) > 0;
  const hasAllocHistory = (detail.allocation_history?.length ?? 0) > 1;

  // Separate crisp clock hours from long KAP legal paragraphs ("Alım / Satım Esasları")
  const rawTradingHours =
    typeof pf.trading_hours === "string" ? pf.trading_hours.trim() : "";
  const isLongTradingRules = rawTradingHours.length > 36;
  const tradingHoursShort =
    pf.start_time && pf.end_time
      ? `${String(pf.start_time)} – ${String(pf.end_time)}`
      : !isLongTradingRules && rawTradingHours
        ? rawTradingHours
        : (() => {
            const mTime = rawTradingHours.match(/\b(\d{1,2}[:.]\d{2})\b/);
            return mTime ? `Son ${mTime[1].replace(".", ":")}` : "—";
          })();
  const valorText =
    pf.buy_valor != null || pf.sell_valor != null
      ? `${pf.buy_valor != null ? `T+${pf.buy_valor}` : "—"} / ${pf.sell_valor != null ? `T+${pf.sell_valor}` : "—"}`
      : "—";

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="card p-5 flex flex-wrap items-start justify-between gap-4">
        <div className="space-y-2 min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <button type="button" onClick={onBack} className="btn-ghost py-1 px-2.5 text-xs">
              <ArrowLeft className="w-3.5 h-3.5" />
              Geri
            </button>
            {typeof pf.kap_link === "string" && pf.kap_link && (
              <a
                href={pf.kap_link}
                target="_blank"
                rel="noreferrer"
                className="inline-flex items-center gap-1 text-xs text-[var(--accent)] hover:underline font-medium"
              >
                KAP Sayfası <ExternalLink className="w-3 h-3" />
              </a>
            )}
          </div>

          <div className="flex items-start gap-3.5 pt-1">
            <FundAvatar code={detail.fund_code} category={detail.category} />
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-2xl font-bold tracking-tight">
                  {detail.fund_code}
                </h1>
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] text-[var(--fg-muted)] font-semibold">
                  {detail.fund_type}
                </span>
                {detail.category_label && (
                  <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] font-semibold">
                    {detail.category_label}
                  </span>
                )}
                {Boolean(pf.is_equity_intensive) && (
                  <span className="text-[11px] px-2.5 py-0.5 rounded-full bg-emerald-500/14 text-[var(--positive)] font-semibold">
                    HSYF · %0 Stopaj
                  </span>
                )}
                {detail.scorecard?.score != null && <ScoreBadge score={detail.scorecard.score} />}
                {detail.risk_value || pf.risk_value ? (
                  <span className="text-xs px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] inline-flex items-center gap-1.5">
                    <RiskBar
                      value={detail.risk_value ?? Number(pf.risk_value)}
                      source={detail.risk_source ?? "official"}
                      compact
                    />
                  </span>
                ) : null}
              </div>
              <div className="text-sm text-[var(--fg-muted)] mt-1">
                {detail.title}
                {detail.founder || typeof pf.founder === "string"
                  ? ` · ${detail.founder ?? String(pf.founder)}`
                  : ""}
              </div>
            </div>
          </div>
        </div>

        <div className="flex flex-col items-end gap-2.5">
          <div className="flex items-center gap-2">
            {onToggleWatchlist && (
              <button
                type="button"
                onClick={() => onToggleWatchlist(detail.fund_code)}
                className={cn(
                  "btn-ghost rounded-full py-1.5 px-3 text-xs",
                  isWatchlisted &&
                    "border-amber-500/40 bg-amber-500/12 text-amber-600 dark:text-amber-300"
                )}
              >
                <Star className={cn("w-3.5 h-3.5", isWatchlisted && "fill-amber-400 text-amber-400")} />
                {isWatchlisted ? "Takipte" : "Takip Et"}
              </button>
            )}
            {onToggleCompare && (
              <button
                type="button"
                onClick={() => onToggleCompare(detail.fund_code)}
                className={cn(
                  "btn-ghost rounded-full py-1.5 px-3 text-xs",
                  isInCompare && "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
                )}
              >
                {isInCompare ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                {isInCompare ? "Karşılaştırmada" : "Karşılaştır"}
              </button>
            )}
          </div>
          <div className="text-right tabular-nums">
            <div className="flex items-center justify-end gap-2">
              <span className="font-display text-2xl font-bold">
                {m.latest_price ? `${m.latest_price.toFixed(6)} ₺` : "—"}
              </span>
              {m.ret_1d != null && (
                <span
                  className={cn(
                    "delta-pill",
                    m.ret_1d > 0
                      ? "delta-pill-pos"
                      : m.ret_1d < 0
                        ? "delta-pill-neg"
                        : "delta-pill-flat"
                  )}
                >
                  {m.ret_1d > 0 ? "▲" : m.ret_1d < 0 ? "▼" : "•"} {formatPct(m.ret_1d, false)}
                </span>
              )}
            </div>
            <div className="text-[11px] text-[var(--fg-muted)] mt-0.5 inline-flex items-center justify-end gap-1.5 flex-wrap">
              <FreshnessBadge latestDate={m.latest_date} showTodayLabel />
              <span>
                {formatDate(m.latest_date)} · {formatTLCompact(m.portfolio_size)}
                {m.person_count ? ` · ${m.person_count.toLocaleString("tr-TR")} yatırımcı` : ""}
              </span>
            </div>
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
          <div key={lbl} className="card-kpi px-3.5 py-3">
            <div className="text-[10.5px] text-[var(--fg-muted)]">{lbl}</div>
            <div
              className={cn(
                "text-sm font-bold mt-0.5",
                isPnl ? pnlColorClass(val) : "text-[var(--fg)]"
              )}
            >
              {formatPct(val, isPnl)}
            </div>
          </div>
        ))}
      </div>

      {/* Score Breakdown & Performance Scorecard */}
      <FundScorecardSection scorecard={detail.scorecard} categoryLabel={detail.category_label} />

      {/* Price & Benchmark Chart */}
      <div className="card p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <h2 className="text-sm font-semibold tracking-tight">Getiri & Kıyas Grafiği</h2>
            <p className="text-[11px] text-[var(--fg-muted)]">
              Varsa senin alış (▲) ve satış (▼) noktaların doğrudan eğride gösterilir
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <div className="flex flex-wrap gap-1.5">
              {OVERLAY_KEYS.map((k) => {
                const active = overlays.includes(k);
                const meta = BENCHMARK_META[k];
                return (
                  <button
                    key={k}
                    type="button"
                    onClick={() => toggleOverlay(k)}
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
            <div className="seg-group">
              {RANGES.map((r) => (
                <button
                  key={r.key}
                  type="button"
                  onClick={() => setRange(r.key)}
                  className={cn("seg-btn px-2", range === r.key && "seg-btn-active")}
                >
                  {r.label}
                </button>
              ))}
            </div>
          </div>
        </div>
        <EChart option={priceChartOption} height={330} dark={dark} />
      </div>

      {/* Net Cash Flow + Allocation */}
      <div className="grid grid-cols-1 xl:grid-cols-2 gap-4">
        <div className="card p-5 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold tracking-tight">
                {flowMode === "monthly" ? "Net Nakit Akışı & Yatırımcı Değişimi" : "Büyüklük & Yatırımcı Trendi"}
              </h2>
              <p className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                {flowMode === "monthly"
                  ? "Fiyat etkisi arındırılmış aylık gerçek para giriş/çıkışı"
                  : "Zaman içinde toplam fon büyüklüğü (AUM) ve yatırımcı sayısı"}
              </p>
            </div>
            <div className="seg-group">
              <button
                type="button"
                onClick={() => setFlowMode("monthly")}
                disabled={!hasMonthlyFlows}
                className={cn("seg-btn px-2.5 text-[11px]", flowMode === "monthly" && "seg-btn-active")}
              >
                Net Akış
              </button>
              <button
                type="button"
                onClick={() => setFlowMode("aum")}
                className={cn("seg-btn px-2.5 text-[11px]", flowMode === "aum" && "seg-btn-active")}
              >
                AUM
              </button>
            </div>
          </div>

          {cfSum && (cfSum.net_flow_30d_tl != null || cfSum.net_flow_90d_tl != null || cfSum.net_flow_1y_tl != null) && (
            <div className="grid grid-cols-3 gap-2 tabular-nums">
              {(
                [
                  ["30 Gün", cfSum.net_flow_30d_tl, cfSum.investor_delta_30d],
                  ["90 Gün", cfSum.net_flow_90d_tl, cfSum.investor_delta_90d],
                  ["1 Yıl", cfSum.net_flow_1y_tl, cfSum.investor_delta_1y],
                ] as const
              ).map(([lbl, nf, idelta]) => (
                <div
                  key={lbl}
                  className="px-3 py-2 rounded-xl bg-[var(--surface-subtle)]/65 border border-[var(--border)]"
                >
                  <div className="text-[10px] text-[var(--fg-subtle)]">{lbl}</div>
                  <div className={cn("text-xs font-bold mt-0.5", pnlColorClass(nf))}>
                    {formatSignedFlowShort(nf)}
                  </div>
                  {idelta != null && (
                    <div className="text-[10px] text-[var(--fg-muted)]">
                      {idelta > 0 ? `+${idelta.toLocaleString("tr-TR")}` : idelta.toLocaleString("tr-TR")} kişi
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          <EChart option={flowChartOption} height={245} dark={dark} />
        </div>

        <div className="card p-5 space-y-3">
          <div className="flex flex-wrap items-start justify-between gap-2">
            <div>
              <h2 className="text-sm font-semibold tracking-tight">TEFAS Varlık Dağılımı</h2>
              <p className="text-[11px] text-[var(--fg-muted)] mt-0.5">
                {allocMode === "history"
                  ? "Son 12 aylık TEFAS enstrüman dağılımı değişimi"
                  : detail.allocation_date
                    ? `${formatDate(detail.allocation_date)} itibarıyla`
                    : "Veri bekleniyor"}
              </p>
            </div>
            {hasAllocHistory && (
              <div className="seg-group">
                <button
                  type="button"
                  onClick={() => setAllocMode("current")}
                  className={cn("seg-btn px-2.5 text-[11px]", allocMode === "current" && "seg-btn-active")}
                >
                  Güncel
                </button>
                <button
                  type="button"
                  onClick={() => setAllocMode("history")}
                  className={cn("seg-btn px-2.5 text-[11px]", allocMode === "history" && "seg-btn-active")}
                >
                  12A Değişim
                </button>
              </div>
            )}
          </div>
          {(detail.allocation && Object.keys(detail.allocation).length > 0) ||
          (allocMode === "history" && hasAllocHistory) ? (
            <EChart option={allocOption} height={285} dark={dark} />
          ) : (
            <div className="h-[285px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
              Bu fon için henüz varlık dağılım verisi yok.
            </div>
          )}
        </div>
      </div>

      {/* KAP Profile & Clickable Portfolio Managers */}
      <div className="grid grid-cols-1 xl:grid-cols-3 gap-4">
        <div className="card p-5 xl:col-span-2 space-y-4">
          <div className="flex items-center justify-between gap-2.5">
            <div className="flex items-center gap-2.5">
              <span className="w-8 h-8 rounded-xl bg-sky-500/14 text-sky-500 dark:text-sky-400 flex items-center justify-center shrink-0">
                <FileText className="w-4 h-4" />
              </span>
              <div>
                <h2 className="text-sm font-semibold tracking-tight">KAP Fon Profili & Koşullar</h2>
                <p className="text-[11px] text-[var(--fg-muted)]">
                  Resmi TEFAS / KAP ücret, valör ve işlem saatleri
                </p>
              </div>
            </div>
            {enrichingProfile && (
              <span className="inline-flex items-center gap-1.5 text-[11px] text-[var(--accent)] px-2.5 py-1 rounded-full bg-[var(--accent-soft)]">
                <Loader2 className="w-3 h-3 animate-spin" />
                KAP profili çekiliyor…
              </span>
            )}
          </div>

          <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-xs">
            <InfoTile
              label="Yönetim Ücreti (Yıllık)"
              value={
                typeof pf.management_fee_annual === "number"
                  ? formatPct(pf.management_fee_annual, false)
                  : "—"
              }
            />
            <InfoTile label="Alım / Satım Valörü" value={valorText} />
            <InfoTile
              label="TEFAS Durumu"
              value={typeof pf.tefas_status === "string" && pf.tefas_status ? pf.tefas_status : "—"}
              badge
            />
            <InfoTile
              label="İşlem Saatleri"
              value={tradingHoursShort}
              icon={<Clock className="w-3 h-3 text-[var(--fg-subtle)]" />}
            />
            <InfoTile label="ISIN Kodu" value={String(pf.isin ?? "—")} mono />
            <InfoTile
              label="Giriş / Çıkış Komisyonu"
              value={`${pf.entry_commission != null ? `%${pf.entry_commission}` : "—"} / ${pf.exit_commission != null ? `%${pf.exit_commission}` : "—"}`}
            />
            <InfoTile
              label="Stopaj Tahmini"
              value={
                detail.stopaj_bucket === "0"
                  ? "%0 (HSYF)"
                  : detail.stopaj_bucket === "bes"
                    ? "Stopajsız (BES)"
                    : "%17,5"
              }
            />
            <InfoTile
              label="Katılım Uygunluğu"
              value={String(pf.interest_content ?? (detail.category === "katilim" ? "Katılım" : "—"))}
              icon={<ShieldCheck className="w-3 h-3 text-emerald-400" />}
            />
          </div>

          {isLongTradingRules && (
            <div className="rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]/40 overflow-hidden">
              <button
                type="button"
                onClick={() => setTradingRulesExpanded((s) => !s)}
                className="w-full px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs font-medium text-[var(--fg)] hover:bg-[var(--surface-subtle)] cursor-pointer transition-colors"
              >
                <span className="inline-flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                  Alım / Satım Esasları (KAP Metni)
                </span>
                {tradingRulesExpanded ? (
                  <ChevronUp className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                ) : (
                  <ChevronDown className="w-3.5 h-3.5 text-[var(--fg-subtle)]" />
                )}
              </button>
              {tradingRulesExpanded && (
                <div className="px-3.5 pb-3.5 pt-1 text-xs leading-relaxed text-[var(--fg-muted)] border-t border-[var(--border)]">
                  {rawTradingHours}
                </div>
              )}
            </div>
          )}

          {typeof pf.benchmark === "string" && pf.benchmark && (
            <div className="p-3.5 rounded-xl border border-indigo-500/20 bg-indigo-500/7 space-y-1">
              <div className="text-[10.5px] font-semibold uppercase tracking-wider text-indigo-600 dark:text-indigo-300">
                Karşılaştırma Ölçütü
              </div>
              <div className="text-xs leading-relaxed text-[var(--fg)]">{pf.benchmark}</div>
            </div>
          )}

          {typeof pf.strategy === "string" && pf.strategy && (
            <div className="space-y-1.5">
              <div className="text-[11px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                Yatırım Stratejisi
              </div>
              <p
                className={cn(
                  "text-xs leading-relaxed text-[var(--fg-muted)]",
                  !strategyExpanded && "line-clamp-3"
                )}
              >
                {pf.strategy}
              </p>
              {pf.strategy.length > 220 && (
                <button
                  type="button"
                  onClick={() => setStrategyExpanded((s) => !s)}
                  className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)] hover:underline cursor-pointer"
                >
                  {strategyExpanded ? (
                    <>
                      Daha az göster <ChevronUp className="w-3 h-3" />
                    </>
                  ) : (
                    <>
                      Tamamını oku <ChevronDown className="w-3 h-3" />
                    </>
                  )}
                </button>
              )}
            </div>
          )}
        </div>

        {/* Clickable Rich Portfolio Managers Card */}
        <div className="card p-5 space-y-3.5">
          <div className="flex items-center justify-between gap-2">
            <div className="flex items-center gap-2">
              <span className="w-7 h-7 rounded-lg bg-violet-500/14 text-violet-500 dark:text-violet-400 flex items-center justify-center shrink-0">
                <User className="w-3.5 h-3.5" />
              </span>
              <h2 className="text-sm font-semibold tracking-tight">
                Portföy Yöneticileri ({managers.length})
              </h2>
            </div>
          </div>

          {managers.length === 0 ? (
            <div className="text-xs text-[var(--fg-muted)] py-4">Yönetici bilgisi bulunamadı.</div>
          ) : (
            <div className="space-y-2.5">
              {managers.map((mgr, i) => {
                const name = String(mgr.name ?? "—");
                const exp = mgr.experience_years ? `${mgr.experience_years} yıl deneyim` : null;
                const appt = formatKapDate(mgr.appointed_date);
                const lics = splitLicenses(mgr.licenses);
                const roles = String(mgr.recent_roles ?? mgr.title ?? mgr.role ?? "").trim();

                return (
                  <button
                    key={i}
                    type="button"
                    onClick={() => name !== "—" && setActiveManager(name)}
                    className="w-full text-left p-3 rounded-xl border border-[var(--border)] bg-[var(--surface-subtle)]/55 hover:border-[var(--accent)]/50 hover:bg-[var(--surface-hover)] transition-all cursor-pointer space-y-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-semibold text-xs text-[var(--fg)]">{name}</span>
                      <span className="text-[10px] text-[var(--accent)] font-medium shrink-0">
                        Karnesi →
                      </span>
                    </div>

                    {(exp || appt) && (
                      <div className="flex flex-wrap items-center gap-x-2.5 gap-y-0.5 text-[10.5px] text-[var(--fg-muted)]">
                        {exp && (
                          <span className="inline-flex items-center gap-1">
                            <Briefcase className="w-2.5 h-2.5 text-sky-400" />
                            {exp}
                          </span>
                        )}
                        {appt && <span>Atanma: {appt}</span>}
                      </div>
                    )}

                    {lics.length > 0 && (
                      <div className="flex flex-wrap gap-1 pt-0.5">
                        {lics.slice(0, 2).map((l, li) => (
                          <span
                            key={li}
                            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full bg-amber-500/12 text-amber-700 dark:text-amber-300 text-[10px] font-medium"
                          >
                            <Award className="w-2.5 h-2.5" />
                            {l.length > 28 ? `${l.slice(0, 28)}…` : l}
                          </span>
                        ))}
                        {lics.length > 2 && (
                          <span className="text-[10px] text-[var(--fg-subtle)] self-center">
                            +{lics.length - 2}
                          </span>
                        )}
                      </div>
                    )}

                    {roles && (
                      <p className="text-[10.5px] text-[var(--fg-subtle)] line-clamp-2 leading-snug">
                        {roles}
                      </p>
                    )}
                  </button>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Recent Important KAP Disclosures */}
      {(() => {
        const importantCount = disclosures.filter((d) => d.is_important).length;
        const visibleDisclosures =
          disclosureFilter === "important"
            ? disclosures.filter((d) => d.is_important)
            : disclosures;
        return (
          <div className="card p-5 space-y-3.5">
            <div className="flex flex-wrap items-center justify-between gap-2.5">
              <div className="flex items-center gap-2.5">
                <span className="w-8 h-8 rounded-xl bg-teal-500/14 text-teal-600 dark:text-teal-300 flex items-center justify-center shrink-0">
                  <Newspaper className="w-4 h-4" />
                </span>
                <div>
                  <h2 className="text-sm font-semibold tracking-tight">Son KAP Bildirimleri</h2>
                  <p className="text-[11px] text-[var(--fg-muted)]">
                    Portföy dağılımı, izahname, ücret ve özel durum açıklamaları
                  </p>
                </div>
              </div>
              <div className="flex items-center gap-2">
                <div className="seg-group">
                  <button
                    type="button"
                    onClick={() => setDisclosureFilter("important")}
                    className={cn(
                      "seg-btn px-2.5 text-[11px]",
                      disclosureFilter === "important" && "seg-btn-active"
                    )}
                  >
                    Önemli ({importantCount})
                  </button>
                  <button
                    type="button"
                    onClick={() => setDisclosureFilter("all")}
                    className={cn(
                      "seg-btn px-2.5 text-[11px]",
                      disclosureFilter === "all" && "seg-btn-active"
                    )}
                  >
                    Tümü ({disclosures.length})
                  </button>
                </div>
                <button
                  type="button"
                  onClick={() => void refreshDisclosuresLive()}
                  disabled={loadingDisclosures}
                  className="btn-ghost py-1.5 px-2.5 text-xs"
                  title="KAP'tan son 180 günün bildirimlerini çek"
                >
                  <RefreshCw className={cn("w-3.5 h-3.5", loadingDisclosures && "animate-spin")} />
                  <span>{loadingDisclosures ? "Çekiliyor…" : "KAP'tan Yenile"}</span>
                </button>
              </div>
            </div>

            {visibleDisclosures.length === 0 ? (
              <div className="py-5 text-center text-xs text-[var(--fg-muted)]">
                {disclosures.length === 0
                  ? "Bu fon için yerel veritabanında kayıtlı KAP bildirimi henüz yok. \"KAP'tan Yenile\" ile çekebilirsin."
                  : "Önemli kategorisinde bildirim yok — tümünü görmek için \"Tümü\" sekmesine geçebilirsin."}
              </div>
            ) : (
              <div className="divide-y divide-[var(--border)] rounded-xl border border-[var(--border)] overflow-hidden">
                {visibleDisclosures.slice(0, 10).map((d) => (
                  <div
                    key={d.id}
                    className="px-4 py-3 bg-[var(--surface-subtle)]/30 hover:bg-[var(--surface-hover)]/65 transition-colors flex items-start justify-between gap-3"
                  >
                    <div className="space-y-1 min-w-0">
                      <div className="flex flex-wrap items-center gap-2">
                        <span
                          className={cn(
                            "text-[10px] font-semibold px-2 py-0.5 rounded-full border",
                            categoryBadgeClass(d.category)
                          )}
                        >
                          {d.category_label}
                        </span>
                        <span className="text-[11px] text-[var(--fg-subtle)] tabular-nums">
                          {formatDate(d.publish_datetime?.slice(0, 10) ?? null)}
                        </span>
                      </div>
                      <div className="text-xs font-semibold text-[var(--fg)] leading-snug">
                        {d.subject}
                      </div>
                      {d.summary && d.summary !== d.subject && (
                        <p className="text-[11.5px] text-[var(--fg-muted)] line-clamp-2 leading-relaxed">
                          {d.summary}
                        </p>
                      )}
                    </div>
                    {d.url && (
                      <a
                        href={d.url}
                        target="_blank"
                        rel="noreferrer"
                        className="shrink-0 btn-ghost py-1 px-2 text-[11px]"
                        title="KAP bildirimini aç"
                      >
                        KAP <ExternalLink className="w-3 h-3" />
                      </a>
                    )}
                  </div>
                ))}
              </div>
            )}
          </div>
        );
      })()}

      {/* Grouped KAP Holdings + Exposure Breakdown + MoM History */}
      <FundHoldingsSection
        reports={holdingsHistory}
        fallbackReport={holdingsFallback}
        exposureBreakdown={detail.exposure_breakdown}
        dark={dark}
        loadingSync={loadingHoldings}
        resolvingNames={resolvingInstruments}
        onFetchLatest={() => void loadHoldingsLive()}
        onSyncHistory={(months) => void syncHoldingsHistory(months)}
        onResolveInstruments={() => void resolveFundInstruments()}
        onSelectInstrument={onSelectInstrument}
        onSelectFund={onSelectFund}
      />

      {/* User's trades in this fund */}
      {detail.user_transactions.length > 0 && (
        <div className="card overflow-hidden">
          <div className="px-5 py-3.5 border-b border-[var(--border)] text-sm font-semibold">
            Bu Fondaki İşlemlerin ({detail.user_transactions.length})
          </div>
          <div className="overflow-x-auto max-h-72">
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-[var(--surface-subtle)]/70 text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider sticky top-0">
                <tr>
                  <th className="text-left px-5 py-2.5 font-medium">Tarih</th>
                  <th className="text-left px-3 py-2.5 font-medium">Tip</th>
                  <th className="text-right px-3 py-2.5 font-medium">Pay</th>
                  <th className="text-right px-3 py-2.5 font-medium">Fiyat</th>
                  <th className="text-right px-5 py-2.5 font-medium">Tutar</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {detail.user_transactions.map((tx) => (
                  <tr key={tx.id} className="hover:bg-[var(--surface-hover)]/60">
                    <td className="px-5 py-2.5">{formatDate(tx.tx_date)}</td>
                    <td className="px-3 py-2.5">
                      <span
                        className={cn(
                          "px-2 py-0.5 rounded-full font-semibold text-[10.5px]",
                          tx.tx_type === "BUY"
                            ? "bg-emerald-500/14 text-[var(--positive)]"
                            : "bg-rose-500/14 text-[var(--negative)]"
                        )}
                      >
                        {tx.tx_type === "BUY" ? "▲ ALIŞ" : "▼ SATIŞ"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">{formatUnits(tx.units)}</td>
                    <td className="px-3 py-2.5 text-right">{tx.unit_price.toFixed(6)}</td>
                    <td className="px-5 py-2.5 text-right font-semibold">
                      {formatTL(tx.amount_tl, privacyMode)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      <ManagerDrawer
        managerName={activeManager}
        onClose={() => setActiveManager(null)}
        onSelectFund={(code) => {
          if (onSelectFund) onSelectFund(code);
        }}
      />
    </div>
  );
}

function InfoTile({
  label,
  value,
  mono = false,
  badge = false,
  icon,
}: {
  label: string;
  value: string;
  mono?: boolean;
  badge?: boolean;
  icon?: React.ReactNode;
}) {
  return (
    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/65 border border-[var(--border)]">
      <div className="text-[10px] text-[var(--fg-subtle)] flex items-center gap-1">
        {icon}
        <span className="truncate">{label}</span>
      </div>
      <div
        className={cn(
          "font-semibold mt-1 break-words",
          mono && "font-mono text-[11px]",
          badge && "text-[11px] text-[var(--accent)]"
        )}
      >
        {value}
      </div>
    </div>
  );
}
