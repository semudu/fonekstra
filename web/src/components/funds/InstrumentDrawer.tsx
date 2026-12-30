import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import {
  ArrowRight,
  Building2,
  CalendarClock,
  Globe2,
  Layers,
  Loader2,
  TrendingUp,
  X,
} from "lucide-react";
import { api, type InstrumentDetail } from "../../lib/api";
import { formatAssetClass } from "../../lib/assetLabels";
import { cn, formatDate, formatPct, formatTLCompact, pnlColorClass } from "../../lib/format";
import { EChart } from "../EChart";

interface InstrumentDrawerProps {
  instrumentKey: string | null;
  dark: boolean;
  onClose: () => void;
  onSelectFund: (fundCode: string) => void;
}

export function InstrumentDrawer({
  instrumentKey,
  dark,
  onClose,
  onSelectFund,
}: InstrumentDrawerProps) {
  const [data, setData] = useState<InstrumentDetail | null>(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!instrumentKey) {
      setData(null);
      return;
    }
    let alive = true;
    setLoading(true);
    setErr(null);
    api
      .getInstrumentDetail(instrumentKey, true)
      .then((res) => {
        if (alive) setData(res);
      })
      .catch((e) => {
        if (alive) setErr(e instanceof Error ? e.message : "Enstrüman bilgisi yüklenemedi");
      })
      .finally(() => {
        if (alive) setLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [instrumentKey]);

  useEffect(() => {
    if (!instrumentKey) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onEsc);
    return () => document.removeEventListener("keydown", onEsc);
  }, [instrumentKey, onClose]);

  const priceOption = useMemo<EChartsOption>(() => {
    const pts = data?.chart?.points ?? [];
    if (!pts.length) return {};
    const axisColor = dark ? "#8b94a0" : "#64748b";
    const up = pts[pts.length - 1].price >= pts[0].price;
    const lineColor = up ? (dark ? "#34d399" : "#059669") : dark ? "#fb7185" : "#dc2626";
    return {
      tooltip: {
        trigger: "axis",
        backgroundColor: dark ? "#0f1523" : "#ffffff",
        borderColor: dark ? "rgba(148,163,184,0.22)" : "rgba(15,23,42,0.1)",
        textStyle: { color: dark ? "#f1f5f9" : "#0f172a", fontSize: 12 },
        valueFormatter: (v) =>
          typeof v === "number" ? `${v.toFixed(2)} ${data?.chart?.currency ?? ""}`.trim() : "—",
      },
      grid: { left: 52, right: 16, top: 14, bottom: 28 },
      xAxis: {
        type: "category",
        data: pts.map((p) => p.date),
        boundaryGap: false,
        axisLabel: { fontSize: 10, color: axisColor },
      },
      yAxis: {
        type: "value",
        scale: true,
        axisLabel: { fontSize: 10, color: axisColor },
        splitLine: {
          lineStyle: { color: dark ? "rgba(255,255,255,0.05)" : "rgba(15,23,42,0.06)" },
        },
      },
      series: [
        {
          type: "line",
          showSymbol: false,
          smooth: 0.15,
          lineStyle: { width: 2, color: lineColor },
          itemStyle: { color: lineColor },
          areaStyle: {
            color: {
              type: "linear",
              x: 0,
              y: 0,
              x2: 0,
              y2: 1,
              colorStops: [
                { offset: 0, color: up ? "rgba(16,185,129,0.22)" : "rgba(244,63,94,0.22)" },
                { offset: 1, color: "rgba(0,0,0,0)" },
              ],
            },
          },
          data: pts.map((p) => p.price),
        },
      ],
    };
  }, [data, dark]);

  if (!instrumentKey) return null;

  const isBond = Boolean(
    data &&
      ["eurobond", "bond_gov", "bond_corp", "sukuk"].includes(
        String(data.asset_class || "").toLowerCase()
      )
  );

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/45 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl h-full bg-[var(--surface)] border-l border-[var(--border-strong)] shadow-2xl flex flex-col overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-5 py-4 border-b border-[var(--border)] flex items-start justify-between gap-3">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-mono text-sm font-bold px-2.5 py-0.5 rounded-lg bg-[var(--accent-soft)] text-[var(--accent)]">
                {data?.display_ticker ?? instrumentKey}
              </span>
              {data?.security_type && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] text-[var(--fg-muted)] font-medium">
                  {data.security_type}
                </span>
              )}
              {data?.sector_tr && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-indigo-500/12 text-indigo-600 dark:text-indigo-300 font-medium">
                  {data.sector_tr}
                </span>
              )}
            </div>
            <h2 className="font-display text-base font-bold tracking-tight text-[var(--fg)] leading-snug">
              {data?.name ?? "Enstrüman Detayı"}
            </h2>
            {data && (
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-[var(--fg-muted)]">
                {data.isin && <span className="font-mono">ISIN: {data.isin}</span>}
                {data.exchange && (
                  <span className="inline-flex items-center gap-1">
                    <Globe2 className="w-3 h-3" />
                    {data.exchange}
                  </span>
                )}
                {data.industry && <span>{data.industry}</span>}
                {!data.security_type && <span>{formatAssetClass(data.asset_class)}</span>}
              </div>
            )}
          </div>
          <button
            type="button"
            onClick={onClose}
            className="btn-ghost p-1.5 shrink-0"
            aria-label="Kapat"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {loading ? (
            <div className="py-16 flex flex-col items-center justify-center gap-2 text-xs text-[var(--fg-muted)]">
              <Loader2 className="w-5 h-5 animate-spin text-[var(--accent)]" />
              <span>Enstrüman bilgileri ve taşıyan fonlar yükleniyor…</span>
            </div>
          ) : err ? (
            <div className="p-4 rounded-xl border border-rose-500/25 bg-rose-500/8 text-xs text-[var(--negative)]">
              {err}
            </div>
          ) : data ? (
            <>
              {/* Direct link if this instrument is a domestic TEFAS fund */}
              {data.linked_fund_code && (
                <button
                  type="button"
                  onClick={() => {
                    onClose();
                    onSelectFund(data.linked_fund_code!);
                  }}
                  className="w-full p-3.5 rounded-xl border border-[var(--accent)]/35 bg-[var(--accent-soft)] hover:bg-[var(--accent)]/15 flex items-center justify-between gap-2 text-xs font-semibold text-[var(--accent)] cursor-pointer transition-colors"
                >
                  <span>Bu enstrüman bir TEFAS yatırım fonudur ({data.linked_fund_code}) — fon detay sayfasını aç</span>
                  <ArrowRight className="w-4 h-4 shrink-0" />
                </button>
              )}

              {/* Fixed-Income Bond / Eurobond / DİBS Specs */}
              {(isBond || data.maturity_date || data.coupon_pct != null || data.rate_type || data.ytm_pct != null) && (
                <div className="space-y-2.5">
                  <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 tabular-nums">
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/70 border border-[var(--border)]">
                      <div className="text-[10px] text-[var(--fg-subtle)]">
                        {data.rate_type === "TÜFE Endeksli (CPI)"
                          ? "Reel Kupon (TÜFE+)"
                          : data.rate_type === "Değişken (TLREF / Float)"
                            ? "Faiz Yapısı"
                            : "Kupon Oranı"}
                      </div>
                      <div className="text-sm font-bold mt-0.5 text-[var(--fg)]">
                        {data.coupon_pct != null
                          ? `%${data.coupon_pct}`
                          : data.rate_type === "Değişken (TLREF / Float)"
                            ? "Değişken"
                            : "—"}
                      </div>
                      {data.rate_type && (
                        <div className="text-[10px] text-[var(--fg-muted)] mt-0.5 truncate" title={data.rate_type}>
                          {data.rate_type}
                        </div>
                      )}
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/70 border border-[var(--border)]">
                      <div className="text-[10px] text-[var(--fg-subtle)] flex items-center gap-1">
                        <CalendarClock className="w-3 h-3" /> Vade Tarihi
                      </div>
                      <div className="text-xs font-bold mt-1 text-[var(--fg)]">
                        {data.maturity_date ? formatDate(data.maturity_date) : "—"}
                      </div>
                      {data.days_to_maturity != null && (
                        <div className="text-[10px] text-[var(--fg-muted)] mt-0.5">
                          {data.days_to_maturity > 365
                            ? `${(data.days_to_maturity / 365.25).toFixed(1)} yıl kaldı`
                            : data.days_to_maturity >= 0
                              ? `${data.days_to_maturity} gün kaldı`
                              : "Vadesi dolmuş"}
                        </div>
                      )}
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/70 border border-[var(--border)]">
                      <div className="text-[10px] text-[var(--fg-subtle)]">İç İskonto (YTM)</div>
                      <div className="text-sm font-bold mt-0.5 text-[var(--accent)]">
                        {data.ytm_pct != null ? `%${data.ytm_pct.toFixed(2).replace(".", ",")}` : "—"}
                      </div>
                      <div className="text-[10px] text-[var(--fg-subtle)] mt-0.5">
                        {data.ytm_pct != null ? "KAP raporu" : "—"}
                      </div>
                    </div>
                    <div className="p-3 rounded-xl bg-[var(--surface-subtle)]/70 border border-[var(--border)]">
                      <div className="text-[10px] text-[var(--fg-subtle)] flex items-center gap-1">
                        <Building2 className="w-3 h-3" /> Döviz
                      </div>
                      <div className="text-sm font-bold mt-0.5 text-[var(--fg)]">
                        {data.currency ?? "—"}
                      </div>
                    </div>
                  </div>
                </div>
              )}

              {/* Live 1Y Yahoo Price Chart (for equities, ETFs, ADRs, BIST, foreign mutual funds) */}
              {data.chart && data.chart.points.length > 1 && (
                <div className="rounded-2xl border border-[var(--border)] bg-[var(--surface-subtle)]/35 p-4 space-y-3">
                  <div className="flex flex-wrap items-center justify-between gap-2 tabular-nums">
                    <div className="flex items-center gap-2">
                      <TrendingUp className="w-4 h-4 text-[var(--accent)]" />
                      <div>
                        <div className="text-xs font-semibold">
                          Piyasa Fiyatı ({data.chart.yahoo_symbol})
                        </div>
                        <div className="text-[10.5px] text-[var(--fg-muted)]">
                          Son: {data.chart.latest_price.toFixed(2)} {data.chart.currency ?? ""} ·{" "}
                          {formatDate(data.chart.latest_date)}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-2 text-[11px]">
                      {(
                        [
                          ["1A", data.chart.ret_1m],
                          ["3A", data.chart.ret_3m],
                          ["1Y", data.chart.ret_1y],
                        ] as const
                      ).map(([lbl, v]) => (
                        <div
                          key={lbl}
                          className="px-2 py-1 rounded-lg bg-[var(--surface)] border border-[var(--border)] text-center"
                        >
                          <div className="text-[9.5px] text-[var(--fg-subtle)]">{lbl}</div>
                          <div className={cn("font-bold", pnlColorClass(v))}>{formatPct(v, true)}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                  <EChart option={priceOption} height={190} dark={dark} />
                </div>
              )}

              {/* Reverse Lookup: Funds Holding This Instrument */}
              <div className="space-y-2.5">
                <div className="flex items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <Layers className="w-4 h-4 text-[var(--accent)]" />
                    <h3 className="text-sm font-semibold tracking-tight">
                      Bu Enstrümanı Taşıyan Fonlar ({data.fund_count})
                    </h3>
                  </div>
                  <span className="text-[10.5px] text-[var(--fg-subtle)]">
                    Yerelde taranmış KAP raporları
                  </span>
                </div>

                {data.held_by_funds.length === 0 ? (
                  <div className="p-6 rounded-xl border border-[var(--border)] text-center text-xs text-[var(--fg-muted)]">
                    Şu an bu enstrümanı güncel raporunda taşıyan fon bulunamadı.
                  </div>
                ) : (
                  <div className="rounded-xl border border-[var(--border)] divide-y divide-[var(--border)] overflow-hidden">
                    {data.held_by_funds.map((f) => (
                      <button
                        key={f.fund_code}
                        type="button"
                        onClick={() => {
                          onClose();
                          onSelectFund(f.fund_code);
                        }}
                        className="w-full px-4 py-3 text-left hover:bg-[var(--surface-hover)]/75 transition-colors flex items-center justify-between gap-3 cursor-pointer tabular-nums"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-[var(--fg)]">
                              {f.fund_code}
                            </span>
                            {f.in_portfolio && (
                              <span className="text-[9.5px] font-semibold px-1.5 py-0.2 rounded-full bg-emerald-500/14 text-[var(--positive)]">
                                Portföyünde
                              </span>
                            )}
                            {f.is_new && (
                              <span className="text-[9.5px] font-semibold px-1.5 py-0.2 rounded-full bg-sky-500/14 text-sky-600 dark:text-sky-300">
                                Yeni
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-[var(--fg-muted)] truncate mt-0.5">
                            {f.title}
                          </div>
                          <div className="text-[10px] text-[var(--fg-subtle)] mt-0.5">
                            Rapor: {f.report_date.slice(0, 7)}
                            {f.portfolio_size ? ` · ${formatTLCompact(f.portfolio_size)}` : ""}
                          </div>
                        </div>

                        <div className="flex items-center gap-2 shrink-0">
                          {!f.is_new && f.delta_pct != null && Math.abs(f.delta_pct) >= 0.05 && (
                            <span
                              className={cn(
                                "text-[10.5px] font-semibold px-1.5 py-0.5 rounded-full",
                                f.delta_pct > 0
                                  ? "bg-emerald-500/12 text-[var(--positive)]"
                                  : "bg-rose-500/12 text-[var(--negative)]"
                              )}
                            >
                              {f.delta_pct > 0 ? "+" : ""}
                              {f.delta_pct.toFixed(2).replace(".", ",")}p
                            </span>
                          )}
                          <span className="font-mono text-sm font-bold text-[var(--fg)] w-14 text-right">
                            {formatPct(f.weight_pct, false)}
                          </span>
                        </div>
                      </button>
                    ))}
                  </div>
                )}
              </div>

              {/* Monthly Institutional Ownership Trend */}
              {data.ownership_trend.length >= 2 && (
                <div className="rounded-xl border border-[var(--border)] p-4 space-y-2">
                  <div className="text-xs font-semibold">Aylık Fon Sahipliği Özeti</div>
                  <div className="flex flex-wrap gap-1.5 tabular-nums">
                    {data.ownership_trend.slice(-6).map((pt) => (
                      <div
                        key={pt.month}
                        className="px-2.5 py-1.5 rounded-lg bg-[var(--surface-subtle)]/70 border border-[var(--border)] text-[11px]"
                      >
                        <div className="font-mono text-[10px] text-[var(--fg-subtle)]">{pt.month}</div>
                        <div className="font-semibold text-[var(--fg)]">
                          {pt.fund_count} fon · ort. %{pt.avg_weight_pct.toFixed(1)}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
