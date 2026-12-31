import { useMemo, useState } from "react";
import { ArrowUpDown, Download, ExternalLink } from "lucide-react";
import type { Position } from "../../lib/api";
import {
  cn,
  formatDate,
  formatHoldingDays,
  formatPct,
  formatTL,
  formatTLCompact,
  formatUnits,
  pnlColorClass,
} from "../../lib/format";
import { FreshnessBadge } from "../ui/FreshnessBadge";
import { FundAvatar } from "../ui/FundAvatar";
import { Sparkline } from "../ui/Sparkline";

type PnlWindow = "day" | "week" | "all";

const VIEW_STORAGE_KEY = "fonekstra_positions_view";

interface PositionsTableProps {
  positions: Position[];
  openCount: number;
  closedCount: number;
  netCashInvestedTl: number;
  realizedPnlTl: number;
  mode: "gross" | "net";
  privacyMode: boolean;
  onSelectPosition: (pos: Position) => void;
  onOpenFundDetail: (code: string) => void;
}

function windowDelta(
  pos: Position,
  win: PnlWindow,
  mode: "gross" | "net"
): { tl: number; pct: number | null } {
  if (win === "all") {
    const tl = mode === "net" ? pos.unrealized_net_pnl_tl : pos.unrealized_gross_pnl_tl;
    const pct = pos.cost_basis_tl > 0 ? (tl / pos.cost_basis_tl) * 100 : null;
    return { tl, pct };
  }
  const pct = win === "day" ? pos.daily_change_pct : pos.weekly_change_pct;
  if (pct === null || pct === undefined || pos.market_value_tl <= 0) {
    return { tl: 0, pct: null };
  }
  const factor = 1 + pct / 100;
  if (factor <= 0.01) return { tl: 0, pct };
  const prev = pos.market_value_tl / factor;
  return { tl: pos.market_value_tl - prev, pct };
}

function DeltaValue({
  delta,
  privacyMode,
}: {
  delta: { tl: number; pct: number | null };
  privacyMode: boolean;
}) {
  if (delta.pct == null) return <span className="text-xs text-[var(--fg-subtle)]">—</span>;
  return (
    <>
      <div className={cn("font-semibold", pnlColorClass(delta.tl))}>
        {delta.tl > 0 ? "+" : ""}
        {formatTLCompact(delta.tl, privacyMode)}
      </div>
      <div
        className={cn(
          "text-[10.5px] font-medium inline-flex items-center gap-0.5",
          pnlColorClass(delta.pct)
        )}
      >
        {Math.abs(delta.pct) >= 0.005 && (
          <span className="text-[9px]">{delta.pct > 0 ? "▲" : "▼"}</span>
        )}
        <span>{formatPct(delta.pct, false)}</span>
      </div>
    </>
  );
}

function downloadPositionsCsv(
  rows: Position[],
  tab: "open" | "closed",
  win: PnlWindow,
  mode: "gross" | "net"
) {
  const esc = (v: unknown) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  const lines: string[] = [];
  if (tab === "open") {
    lines.push(
      ["Kod", "Unvan", "Kategori", "Pay", "Fiyat", "Ort. Maliyet", "Tahmini Stopaj TL", "Günlük %", "Kazanç TL", "Kazanç %", "Değer TL", "Ağırlık %"]
        .map(esc)
        .join(",")
    );
    for (const p of rows) {
      const d = windowDelta(p, win, mode);
      lines.push(
        [
          p.fund_code,
          p.title ?? "",
          p.category_label ?? "",
          p.open_units.toFixed(4),
          p.current_price != null ? p.current_price.toFixed(6) : "",
          p.avg_cost_price ? p.avg_cost_price.toFixed(6) : "",
          p.is_tax_exempt ? "Muaf" : p.estimated_tax_tl.toFixed(2),
          p.daily_change_pct != null ? p.daily_change_pct.toFixed(2) : "",
          d.tl.toFixed(2),
          d.pct != null ? d.pct.toFixed(2) : "",
          p.market_value_tl.toFixed(2),
          p.weight_pct.toFixed(2),
        ]
          .map(esc)
          .join(",")
      );
    }
  } else {
    lines.push(
      [
        "Kod",
        "Unvan",
        "İlk Alış",
        "Son Satış",
        "Ort. Tutma (Gün)",
        "Gerçekleşen Brüt K/Z",
        "Ödenen Stopaj",
        "Komisyon",
        "Gerçekleşen Net K/Z",
      ]
        .map(esc)
        .join(",")
    );
    for (const p of rows) {
      const avgDays = p.realized_avg_holding_days ?? p.total_span_days;
      lines.push(
        [
          p.fund_code,
          p.title ?? "",
          p.first_buy_date ?? "",
          p.last_sell_date ?? "",
          avgDays != null ? avgDays.toFixed(1) : "",
          p.realized_gross_pnl_tl.toFixed(2),
          p.realized_tax_tl.toFixed(2),
          p.total_fees_tl.toFixed(2),
          p.realized_net_pnl_tl.toFixed(2),
        ]
          .map(esc)
          .join(",")
      );
    }
  }
  const blob = new Blob(["\uFEFF" + lines.join("\r\n")], { type: "text/csv;charset=utf-8;" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = tab === "open" ? "fonekstra-pozisyonlar.csv" : "fonekstra-kapanmis.csv";
  a.click();
  URL.revokeObjectURL(url);
}

/** Positions table with progressive "Detaylı" toggle. */
export function PositionsTable({
  positions,
  openCount,
  closedCount,
  mode,
  privacyMode,
  onSelectPosition,
  onOpenFundDetail,
}: PositionsTableProps) {
  const [posTab, setPosTab] = useState<"open" | "closed">("open");
  const [detailed, setDetailed] = useState(
    () => localStorage.getItem(VIEW_STORAGE_KEY) === "detailed"
  );
  const setView = (next: boolean) => {
    localStorage.setItem(VIEW_STORAGE_KEY, next ? "detailed" : "simple");
    setDetailed(next);
  };
  const [pnlWin, setPnlWin] = useState<PnlWindow>("all");
  const [sortBy, setSortBy] = useState<"value" | "day" | "pnl" | "weight">("value");
  const [sortDesc, setSortDesc] = useState(true);
  const [closedSortBy, setClosedSortBy] = useState<"pnl" | "holding">("pnl");
  const [closedSortDesc, setClosedSortDesc] = useState(true);
  const [search, setSearch] = useState("");

  const effWin: PnlWindow = detailed ? pnlWin : "all";

  const openPositions = useMemo(() => {
    const q = search.trim().toUpperCase();
    const list = positions.filter(
      (p) =>
        p.open_units > 1e-6 &&
        (!q || p.fund_code.includes(q) || (p.title ?? "").toUpperCase().includes(q))
    );
    list.sort((a, b) => {
      const av =
        sortBy === "value"
          ? a.market_value_tl
          : sortBy === "weight"
            ? a.weight_pct
            : windowDelta(a, sortBy === "day" ? "day" : effWin, mode).tl;
      const bv =
        sortBy === "value"
          ? b.market_value_tl
          : sortBy === "weight"
            ? b.weight_pct
            : windowDelta(b, sortBy === "day" ? "day" : effWin, mode).tl;
      return sortDesc ? bv - av : av - bv;
    });
    return list;
  }, [positions, search, sortBy, sortDesc, effWin, mode]);

  const closedPositions = useMemo(() => {
    const q = search.trim().toUpperCase();
    const list = positions.filter(
      (p) =>
        p.open_units <= 1e-6 &&
        (!q || p.fund_code.includes(q) || (p.title ?? "").toUpperCase().includes(q))
    );
    list.sort((a, b) => {
      if (closedSortBy === "holding") {
        const ad = a.realized_avg_holding_days ?? a.total_span_days ?? -1;
        const bd = b.realized_avg_holding_days ?? b.total_span_days ?? -1;
        return closedSortDesc ? bd - ad : ad - bd;
      }
      const av = mode === "net" ? a.realized_net_pnl_tl : a.realized_gross_pnl_tl;
      const bv = mode === "net" ? b.realized_net_pnl_tl : b.realized_gross_pnl_tl;
      return closedSortDesc ? bv - av : av - bv;
    });
    return list;
  }, [positions, search, mode, closedSortBy, closedSortDesc]);

  const toggleSort = (col: "value" | "day" | "pnl" | "weight") => {
    if (sortBy === col) setSortDesc((d) => !d);
    else {
      setSortBy(col);
      setSortDesc(true);
    }
  };

  const toggleClosedSort = (col: "pnl" | "holding") => {
    if (closedSortBy === col) setClosedSortDesc((d) => !d);
    else {
      setClosedSortBy(col);
      setClosedSortDesc(true);
    }
  };

  return (
    <div className="card overflow-hidden @container">
      <div className="px-5 pt-2 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-5">
          <button
            type="button"
            onClick={() => setPosTab("open")}
            className={cn("tab-line", posTab === "open" && "tab-line-active")}
          >
            Pozisyonlar
            <span className="text-[11px] text-[var(--fg-subtle)] tabular-nums">{openCount}</span>
          </button>
          <button
            type="button"
            onClick={() => setPosTab("closed")}
            className={cn("tab-line", posTab === "closed" && "tab-line-active")}
          >
            Kapanmış
            <span className="text-[11px] text-[var(--fg-subtle)] tabular-nums">{closedCount}</span>
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2 pb-2">
          {posTab === "open" && detailed && (
            <div className="seg-group">
              {(
                [
                  ["week", "1H"],
                  ["all", "Tümü"],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setPnlWin(k)}
                  className={cn("seg-btn px-2 py-0.5 text-[11px]", pnlWin === k && "seg-btn-active")}
                >
                  {lbl}
                </button>
              ))}
            </div>
          )}

          {posTab === "open" && (
            <div className="seg-group" title="Detaylı görünüm: 1Y trend, pay adedi, stopaj ve dönem seçimi">
              {(
                [
                  [false, "Sade"],
                  [true, "Detaylı"],
                ] as const
              ).map(([value, lbl]) => (
                <button
                  key={lbl}
                  type="button"
                  onClick={() => setView(value)}
                  className={cn("seg-btn px-2 py-0.5 text-[11px]", detailed === value && "seg-btn-active")}
                >
                  {lbl}
                </button>
              ))}
            </div>
          )}

          <input
            className="input w-32 py-1 text-xs"
            placeholder="Filtrele…"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />

          <button
            type="button"
            onClick={() =>
              downloadPositionsCsv(
                posTab === "open" ? openPositions : closedPositions,
                posTab,
                effWin,
                mode
              )
            }
            className="btn-ghost py-1 px-2.5 text-[11.5px]"
            title="Excel uyumlu CSV indir"
          >
            <Download className="w-3 h-3" />
            CSV
          </button>
        </div>
      </div>

      <div className="overflow-x-auto">
        {posTab === "open" ? (
          <table className="w-full text-[12.5px]">
            <thead className="text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider border-b border-[var(--border)] bg-[var(--surface-subtle)]/35">
              <tr>
                <th className="text-left pl-4 pr-2 py-2.5 font-medium @4xl:pl-5">Fon</th>
                <th className="hidden @2xl:table-cell text-right px-2 py-2.5 font-medium">
                  <button
                    type="button"
                    onClick={() => toggleSort("weight")}
                    className="inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]"
                  >
                    Ağırlık <ArrowUpDown className="w-2.5 h-2.5" />
                  </button>
                </th>
                {detailed && <th className="hidden @5xl:table-cell text-center px-2 py-2.5 font-medium">1Y Trend</th>}
                <th className="hidden @xl:table-cell text-right px-2 py-2.5 font-medium">
                  {detailed ? "Pay / Fiyat" : "Fiyat / Maliyet"}
                </th>
                {detailed && <th className="hidden @3xl:table-cell text-right px-2 py-2.5 font-medium">Stopaj*</th>}
                <th className="text-right px-2 py-2.5 font-medium">
                  <button
                    type="button"
                    onClick={() => toggleSort("value")}
                    className={cn(
                      "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
                      sortBy === "value" && "text-[var(--fg)]"
                    )}
                  >
                    Değer <ArrowUpDown className="w-2.5 h-2.5" />
                  </button>
                </th>
                <th className="text-right px-2 py-2.5 font-medium">
                  <button
                    type="button"
                    onClick={() => toggleSort("day")}
                    className={cn(
                      "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
                      sortBy === "day" && "text-[var(--fg)]"
                    )}
                  >
                    Günlük <ArrowUpDown className="w-2.5 h-2.5" />
                  </button>
                </th>
                <th className="text-right pl-2 pr-4 py-2.5 font-medium whitespace-nowrap @4xl:pr-5">
                  <button
                    type="button"
                    onClick={() => toggleSort("pnl")}
                    className={cn(
                      "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
                      sortBy === "pnl" && "text-[var(--fg)]"
                    )}
                  >
                    {effWin === "week" ? "Haftalık" : "Toplam K/Z"} <ArrowUpDown className="w-2.5 h-2.5" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {openPositions.map((pos) => {
                const delta = windowDelta(pos, effWin, mode);
                return (
                  <tr
                    key={pos.fund_code}
                    onClick={() => onSelectPosition(pos)}
                    className="group hover:bg-[var(--surface-hover)] transition-colors cursor-pointer"
                  >
                    <td className="pl-4 pr-2 py-3.5 @4xl:pl-5">
                      <div className="flex items-center gap-3">
                        <FundAvatar code={pos.fund_code} category={pos.category} />
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono font-semibold text-xs text-[var(--fg)]">
                              {pos.fund_code}
                            </span>
                            {pos.category_label && (
                              <span className="hidden @md:inline whitespace-nowrap text-[10.5px] px-1.5 py-0.2 rounded-md bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                                {pos.category_label}
                              </span>
                            )}
                            <button
                              type="button"
                              onClick={(e) => {
                                e.stopPropagation();
                                onOpenFundDetail(pos.fund_code);
                              }}
                              className="opacity-0 group-hover:opacity-100 inline-flex items-center gap-0.5 text-[10.5px] text-[var(--accent)] hover:underline cursor-pointer transition-opacity ml-0.5"
                              title="Fon detayına git"
                            >
                              Detay <ExternalLink className="w-2.5 h-2.5" />
                            </button>
                          </div>
                          <div className="text-[11px] text-[var(--fg-muted)] max-w-[120px] @2xl:max-w-[180px] @5xl:max-w-[260px] truncate mt-0.5">
                            {pos.title ?? pos.fund_code}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="hidden @2xl:table-cell px-2 py-3.5 text-right whitespace-nowrap">
                      <div className="inline-flex items-center gap-2">
                        <div className="hidden @4xl:block w-10 h-1.5 rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                          <div
                            className="h-full rounded-full"
                            style={{
                              width: `${Math.min(100, pos.weight_pct)}%`,
                              background: "linear-gradient(90deg, var(--accent) 0%, var(--accent-2) 100%)",
                            }}
                          />
                        </div>
                        <span className="text-xs font-medium text-[var(--fg-muted)] w-10 text-right">
                          {formatPct(pos.weight_pct, false)}
                        </span>
                      </div>
                    </td>
                    {detailed && (
                      <td className="hidden @5xl:table-cell px-2 py-2 text-center">
                        <div className="inline-flex">
                          <Sparkline values={pos.sparkline_1y} width={74} height={22} />
                        </div>
                      </td>
                    )}
                    <td className="hidden @xl:table-cell px-2 py-3 text-right whitespace-nowrap">
                      {detailed ? (
                        <>
                          <div className="text-xs font-medium">{formatUnits(pos.open_units)}</div>
                          <div className="text-[10.5px] text-[var(--fg-subtle)]">
                            {pos.current_price != null ? `${pos.current_price.toFixed(4)} ₺` : "—"}
                          </div>
                        </>
                      ) : (
                        <>
                          <div className="text-xs font-medium inline-flex items-center justify-end gap-1.5">
                            <span>{pos.current_price != null ? `${pos.current_price.toFixed(4)} ₺` : "—"}</span>
                            <FreshnessBadge
                              latestDate={pos.latest_date}
                              hasTodayPrice={pos.has_today_price}
                            />
                          </div>
                          <div className="text-[10.5px] text-[var(--fg-subtle)]">
                            {pos.avg_cost_price ? `${pos.avg_cost_price.toFixed(4)} ₺` : "—"}
                          </div>
                        </>
                      )}
                    </td>
                    {detailed && (
                      <td className="hidden @3xl:table-cell px-2 py-3 text-right whitespace-nowrap">
                        {pos.is_tax_exempt ? (
                          <span className="text-[10.5px] px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)]">
                            Muaf
                          </span>
                        ) : (
                          <span className="text-xs text-[var(--warn)]">
                            {formatTLCompact(pos.estimated_tax_tl, privacyMode)}
                          </span>
                        )}
                      </td>
                    )}
                    <td className="px-2 py-3 text-right font-semibold whitespace-nowrap">
                      {formatTL(pos.market_value_tl, privacyMode)}
                    </td>
                    <td
                      className="px-2 py-3.5 text-right whitespace-nowrap"
                      title={pos.latest_date ? `${formatDate(pos.latest_date)} fiyatına göre` : undefined}
                    >
                      <DeltaValue delta={windowDelta(pos, "day", mode)} privacyMode={privacyMode} />
                    </td>
                    <td className="pl-2 pr-4 py-3.5 text-right whitespace-nowrap @4xl:pr-5">
                      <DeltaValue delta={delta} privacyMode={privacyMode} />
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        ) : (
          <table className="w-full text-[12.5px]">
            <thead className="text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider border-b border-[var(--border)] bg-[var(--surface-subtle)]/35">
              <tr>
                <th className="text-left px-5 py-2.5 font-medium">Fon</th>
                <th className="text-right px-3 py-2.5 font-medium whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleClosedSort("holding")}
                    className={cn(
                      "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
                      closedSortBy === "holding" && "text-[var(--fg)]"
                    )}
                  >
                    Tutma Süresi <ArrowUpDown className="w-2.5 h-2.5" />
                  </button>
                </th>
                <th className="hidden @xl:table-cell text-right px-3 py-2.5 font-medium">Brüt K/Z</th>
                <th className="hidden @2xl:table-cell text-right px-3 py-2.5 font-medium">Stopaj</th>
                <th className="hidden @3xl:table-cell text-right px-3 py-2.5 font-medium">Komisyon</th>
                <th className="text-right px-5 py-2.5 font-medium whitespace-nowrap">
                  <button
                    type="button"
                    onClick={() => toggleClosedSort("pnl")}
                    className={cn(
                      "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
                      closedSortBy === "pnl" && "text-[var(--fg)]"
                    )}
                  >
                    Net K/Z <ArrowUpDown className="w-2.5 h-2.5" />
                  </button>
                </th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {closedPositions.map((pos) => {
                const avgDays = pos.realized_avg_holding_days ?? pos.total_span_days;
                const tradeCount = pos.realized_trades_count ?? 0;
                return (
                  <tr
                    key={pos.fund_code}
                    onClick={() => onSelectPosition(pos)}
                    className="hover:bg-[var(--surface-subtle)]/55 transition-colors cursor-pointer"
                  >
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2.5">
                        <FundAvatar code={pos.fund_code} category={pos.category} size="sm" />
                        <div className="min-w-0">
                          <div className="font-mono font-semibold text-xs">{pos.fund_code}</div>
                          <div className="text-[10.5px] text-[var(--fg-muted)] max-w-[120px] @3xl:max-w-[230px] truncate">
                            {pos.title ?? pos.tax_class ?? ""}
                          </div>
                        </div>
                      </div>
                    </td>
                    <td className="px-3 py-3 text-right whitespace-nowrap">
                      <div className="text-xs font-medium text-[var(--fg)]">
                        {formatHoldingDays(avgDays)}
                      </div>
                      <div className="text-[10px] text-[var(--fg-subtle)]">
                        {pos.first_buy_date && pos.last_sell_date
                          ? `${formatDate(pos.first_buy_date)} → ${formatDate(pos.last_sell_date)}`
                          : "—"}
                        {tradeCount > 1 ? ` · ${tradeCount} lot` : ""}
                      </div>
                    </td>
                    <td className={cn("hidden @xl:table-cell px-3 py-3 text-right font-medium", pnlColorClass(pos.realized_gross_pnl_tl))}>
                      {formatTL(pos.realized_gross_pnl_tl, privacyMode)}
                    </td>
                    <td className="hidden @2xl:table-cell px-3 py-3 text-right text-[var(--warn)] text-xs">
                      {formatTL(pos.realized_tax_tl, privacyMode)}
                    </td>
                    <td className="hidden @3xl:table-cell px-3 py-3 text-right text-[var(--fg-muted)] text-xs">
                      {formatTL(pos.total_fees_tl, privacyMode)}
                    </td>
                    <td className={cn("px-5 py-3 text-right font-semibold", pnlColorClass(pos.realized_net_pnl_tl))}>
                      {formatTL(pos.realized_net_pnl_tl, privacyMode)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </div>

      {detailed && (
        <div className="px-5 py-2 border-t border-[var(--border)] text-[10.5px] text-[var(--fg-subtle)]">
          Satıra tıklayarak FIFO lot ve stopaj dökümünü görebilirsin. *Tahmini stopaj bilgi amaçlıdır.
        </div>
      )}
    </div>
  );
}
