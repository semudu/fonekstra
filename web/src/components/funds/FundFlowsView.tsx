import { useEffect, useState } from "react";
import { ArrowDownRight, ArrowUpRight, Check, Plus, Star } from "lucide-react";
import { api, type FundFlowsResponse } from "../../lib/api";
import {
  cn,
  formatAumShort,
  formatPct,
  formatSignedFlowShort,
  pnlColorClass,
} from "../../lib/format";
import { FundAvatar } from "../ui/FundAvatar";
import { RiskBar } from "../ui/RiskBar";

interface FundFlowsViewProps {
  onSelectFund: (code: string) => void;
  watchlistCodes: Set<string>;
  onToggleWatchlist: (code: string) => void;
  compareCodes: string[];
  onToggleCompare: (code: string) => void;
}

export function FundFlowsView({
  onSelectFund,
  watchlistCodes,
  onToggleWatchlist,
  compareCodes,
  onToggleCompare,
}: FundFlowsViewProps) {
  const [days, setDays] = useState(30);
  const [fundType, setFundType] = useState("ALL");
  const [direction, setDirection] = useState<"inflow" | "outflow" | "all">("inflow");
  const [data, setData] = useState<FundFlowsResponse | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .getFundFlows(days, fundType === "ALL" ? undefined : fundType, direction, 40)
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
  }, [days, fundType, direction]);

  const s = data?.summary;
  const items = data?.items ?? [];

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-sm font-semibold">Nakit Akışı</h2>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Fiyat getirisinden arındırılmış gerçek net nakit giriş ve çıkış liderleri
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
            {(
              [
                [7, "7 gün"],
                [30, "30 gün"],
                [90, "90 gün"],
              ] as const
            ).map(([val, lbl]) => (
              <button
                key={val}
                type="button"
                onClick={() => setDays(val)}
                className={cn(
                  "px-2.5 py-1 rounded-full cursor-pointer",
                  days === val
                    ? "bg-[var(--fg)] text-[var(--bg)] font-semibold"
                    : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                )}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
            {(
              [
                ["ALL", "Hepsi"],
                ["YAT", "YAT"],
                ["EMK", "BES"],
                ["BYF", "BYF"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setFundType(k)}
                className={cn(
                  "px-2.5 py-1 rounded-full cursor-pointer",
                  fundType === k
                    ? "bg-[var(--surface)] text-[var(--fg)] shadow-xs font-semibold"
                    : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
                )}
              >
                {lbl}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* KPI Strip */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3 tabular-nums">
        <div className="card p-4">
          <div className="text-[11px] text-[var(--fg-muted)] flex items-center gap-1">
            <ArrowUpRight className="w-3.5 h-3.5 text-[var(--positive)]" />
            Toplam Giriş ({days}G)
          </div>
          <div className="text-lg font-bold text-[var(--positive)] mt-1">
            {s ? formatSignedFlowShort(s.total_inflow_tl) : "—"}
          </div>
        </div>
        <div className="card p-4">
          <div className="text-[11px] text-[var(--fg-muted)] flex items-center gap-1">
            <ArrowDownRight className="w-3.5 h-3.5 text-[var(--negative)]" />
            Toplam Çıkış ({days}G)
          </div>
          <div className="text-lg font-bold text-[var(--negative)] mt-1">
            {s ? formatSignedFlowShort(s.total_outflow_tl) : "—"}
          </div>
        </div>
        <div className="card p-4">
          <div className="text-[11px] text-[var(--fg-muted)]">Piyasa Net Akışı</div>
          <div className={cn("text-lg font-bold mt-1", pnlColorClass(s?.net_market_flow_tl))}>
            {s ? formatSignedFlowShort(s.net_market_flow_tl) : "—"}
          </div>
        </div>
        <div className="card p-4">
          <div className="text-[11px] text-[var(--fg-muted)]">Analiz Edilen Fon</div>
          <div className="text-lg font-bold mt-1">
            {s ? s.funds_analyzed.toLocaleString("tr-TR") : "—"}
          </div>
        </div>
      </div>

      {/* Direction toggle */}
      <div className="inline-flex rounded-full border border-[var(--border)] bg-[var(--surface-subtle)] p-0.5 text-xs font-medium">
        {(
          [
            ["inflow", "En çok para giren"],
            ["outflow", "En çok para çıkan"],
            ["all", "Mutlak akış"],
          ] as const
        ).map(([k, lbl]) => (
          <button
            key={k}
            type="button"
            onClick={() => setDirection(k)}
            className={cn(
              "px-3 py-1 rounded-full cursor-pointer",
              direction === k
                ? "bg-[var(--fg)] text-[var(--bg)] font-semibold"
                : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
            )}
          >
            {lbl}
          </button>
        ))}
      </div>

      {/* Table */}
      <div className="card overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-[12.5px]">
            <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[10.5px] uppercase tracking-wide">
              <tr>
                <th className="text-left px-4 py-2.5 font-medium">Fon</th>
                <th className="text-right px-3 py-2.5 font-medium">Net Akış</th>
                <th className="text-right px-3 py-2.5 font-medium">Akış %</th>
                <th className="text-right px-3 py-2.5 font-medium">Yatırımcı Δ</th>
                <th className="text-right px-3 py-2.5 font-medium">Güncel Büyüklük</th>
                <th className="text-right px-3 py-2.5 font-medium">1A Getiri</th>
                <th className="text-right px-3 py-2.5 font-medium">Risk</th>
                <th className="w-[68px]" />
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {loading ? (
                <tr>
                  <td colSpan={8} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Nakit akışları hesaplanıyor…
                  </td>
                </tr>
              ) : items.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Veri bulunamadı.
                  </td>
                </tr>
              ) : (
                items.map((f) => {
                  const starred = watchlistCodes.has(f.fund_code);
                  const compared = compareCodes.includes(f.fund_code);
                  return (
                    <tr
                      key={f.fund_code}
                      onClick={() => onSelectFund(f.fund_code)}
                      className="hover:bg-[var(--surface-subtle)]/70 transition-colors cursor-pointer"
                    >
                      <td className="px-4 py-2.5 min-w-[230px]">
                        <div className="flex items-center gap-2.5">
                          <FundAvatar code={f.fund_code} category={f.category} />
                          <div className="min-w-0">
                            <div className="text-[12.5px] font-medium truncate max-w-[260px]">
                              {f.title}
                            </div>
                            <div className="flex items-center gap-1.5 text-[10.5px] text-[var(--fg-muted)] mt-0.5">
                              <span className="font-mono font-semibold text-[var(--fg)]">
                                {f.fund_code}
                              </span>
                              <span>{f.category_label}</span>
                            </div>
                          </div>
                        </div>
                      </td>
                      <td
                        className={cn(
                          "px-3 py-2.5 text-right font-bold whitespace-nowrap",
                          pnlColorClass(f.net_flow_tl)
                        )}
                      >
                        {formatSignedFlowShort(f.net_flow_tl)}
                      </td>
                      <td className={cn("px-3 py-2.5 text-right font-medium", pnlColorClass(f.flow_pct))}>
                        {formatPct(f.flow_pct)}
                      </td>
                      <td
                        className={cn(
                          "px-3 py-2.5 text-right font-medium",
                          pnlColorClass(f.investor_delta)
                        )}
                      >
                        {f.investor_delta !== null
                          ? `${f.investor_delta > 0 ? "+" : ""}${f.investor_delta.toLocaleString("tr-TR")}`
                          : "—"}
                      </td>
                      <td className="px-3 py-2.5 text-right whitespace-nowrap">
                        {formatAumShort(f.aum_end_tl)}
                      </td>
                      <td className={cn("px-3 py-2.5 text-right font-medium", pnlColorClass(f.ret_1m))}>
                        {formatPct(f.ret_1m)}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex justify-end">
                          <RiskBar value={f.risk_value} compact />
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-2.5 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center gap-0.5">
                          <button
                            type="button"
                            onClick={() => onToggleWatchlist(f.fund_code)}
                            className={cn(
                              "p-1.5 rounded-lg cursor-pointer",
                              starred
                                ? "text-amber-400"
                                : "text-[var(--fg-subtle)] hover:text-[var(--fg)]"
                            )}
                          >
                            <Star className={cn("w-3.5 h-3.5", starred && "fill-amber-400")} />
                          </button>
                          <button
                            type="button"
                            onClick={() => onToggleCompare(f.fund_code)}
                            className={cn(
                              "p-1.5 rounded-lg cursor-pointer",
                              compared
                                ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                                : "text-[var(--fg-subtle)] hover:text-[var(--fg)]"
                            )}
                          >
                            {compared ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
