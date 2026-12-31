import { useEffect, useMemo, useState } from "react";
import type { EChartsOption } from "echarts";
import { api, type FundDetail } from "../../lib/api";
import { cn, formatDate } from "../../lib/format";
import { EChart } from "../EChart";
import {
  buildFundPriceOption,
  OverlayChips,
  PriceBreakNotice,
  useFundOverlays,
} from "./fundPriceChart";

interface PositionChartProps {
  fundCode: string;
  selectedPortfolio: string | null;
  privacyMode: boolean;
}

/** Fund performance since the first trade, with the user's buys and sells marked. */
export function PositionChart({ fundCode, selectedPortfolio, privacyMode }: PositionChartProps) {
  const [detail, setDetail] = useState<FundDetail | null>(null);
  const [failed, setFailed] = useState(false);
  const dark = document.documentElement.classList.contains("dark");

  useEffect(() => {
    let alive = true;
    setDetail(null);
    setFailed(false);
    api
      .getFundDetail(fundCode, false)
      .then((d) => {
        if (alive) setDetail(d);
      })
      .catch(() => {
        if (alive) setFailed(true);
      });
    return () => {
      alive = false;
    };
  }, [fundCode]);

  const [scope, setScope] = useState<"all" | "current">("all");

  const { history, transactions, hasEarlierRound, hidden } = useMemo(() => {
    const txs = (detail?.user_transactions ?? [])
      .filter((t) => !selectedPortfolio || t.portfolio_name === selectedPortfolio)
      .sort((a, b) => a.tx_date.localeCompare(b.tx_date));
    // Güncel pozisyon: elde pay kalmadıktan sonraki ilk alıştan itibaren.
    let held = 0;
    let roundStart = 0;
    txs.forEach((t, i) => {
      if (held <= 1e-6 && t.tx_type === "BUY") roundStart = i;
      held += t.tx_type === "BUY" ? t.units : -t.units;
    });
    const shown = scope === "current" ? txs.slice(roundStart) : txs;
    const all = detail?.history ?? [];
    if (!shown.length || !all.length) {
      return { history: [], transactions: shown, hasEarlierRound: roundStart > 0, hidden: 0 };
    }
    // Fiyat geçmişiyle eşleşen ilk işlemin biraz öncesinden başlanır.
    const oldest = new Date(all[0].date);
    oldest.setDate(oldest.getDate() - 4);
    const cut = oldest.toISOString().slice(0, 10);
    const matched = shown.find((t) => t.tx_date.slice(0, 10) >= cut);
    let start = 0;
    if (matched) {
      const first = matched.tx_date.slice(0, 10);
      let idx = all.findIndex((p) => p.date >= first);
      if (idx < 0) idx = all.length - 1;
      start = Math.max(0, idx - Math.max(10, Math.round((all.length - idx) * 0.08)));
    }
    return {
      history: all.slice(start),
      transactions: shown,
      hasEarlierRound: roundStart > 0,
      hidden: shown.filter((t) => t.tx_date.slice(0, 10) < cut).length,
    };
  }, [detail, selectedPortfolio, scope]);

  const { overlays, toggleOverlay, benchSeries } = useFundOverlays(history);

  const option = useMemo<EChartsOption>(
    () => ({
      ...buildFundPriceOption({
        history,
        transactions,
        overlays,
        benchSeries,
        fundCode,
        dark,
        privacyMode,
      }),
      grid: { left: 48, right: 18, top: 18, bottom: 56 },
    }),
    [history, transactions, overlays, benchSeries, fundCode, dark, privacyMode]
  );

  return (
    <div className="space-y-2.5">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
          Alım-Satım Grafiği
        </h3>
        {hasEarlierRound && (
          <div className="seg-group">
            {(
              [
                ["all", "Tüm işlemler"],
                ["current", "Güncel pozisyon"],
              ] as const
            ).map(([value, label]) => (
              <button
                key={value}
                type="button"
                onClick={() => setScope(value)}
                className={cn("seg-btn px-2 py-0.5 text-[11px]", scope === value && "seg-btn-active")}
              >
                {label}
              </button>
            ))}
          </div>
        )}
      </div>
      <OverlayChips overlays={overlays} onToggle={toggleOverlay} />
      <div className="border border-[var(--border)] rounded-xl p-2">
        {history.length > 1 ? (
          <EChart option={option} height={270} dark={dark} />
        ) : (
          <div className="h-[270px] flex items-center justify-center text-xs text-[var(--fg-muted)]">
            {failed
              ? "Grafik yüklenemedi."
              : detail
                ? "Grafik için yeterli fiyat veya işlem verisi yok."
                : "Yükleniyor…"}
          </div>
        )}
      </div>
      <PriceBreakNotice breaks={detail?.unverified_price_breaks} />
      {hidden > 0 && history.length > 0 && (
        <p className="text-[11px] text-[var(--fg-subtle)]">
          {hidden} işlem, fiyat geçmişinin başladığı {formatDate(detail!.history[0].date)} tarihinden eski
          olduğu için grafikte gösterilemiyor.
        </p>
      )}
    </div>
  );
}
