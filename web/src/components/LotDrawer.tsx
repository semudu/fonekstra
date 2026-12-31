import { useEffect, useState } from "react";
import { ArrowDownLeft, ArrowUpRight, ExternalLink, X, XCircle } from "lucide-react";
import { api, type Position } from "../lib/api";
import {
  cn,
  formatDate,
  formatHoldingDays,
  formatPct,
  formatTL,
  formatUnits,
  pnlColorClass,
  TAX_SOURCE_LABELS,
} from "../lib/format";
import { PositionChart } from "./funds/PositionChart";

interface LotDrawerProps {
  position: Position | null;
  selectedPortfolio: string | null;
  privacyMode: boolean;
  onClose: () => void;
  onTaxUpdated: () => void;
  onOpenFundDetail: (fundCode: string) => void;
  onQuickTrade?: (preset: {
    fundCode: string;
    txType: "BUY" | "SELL";
    units?: number;
    closePosition?: boolean;
  }) => void;
}

export function LotDrawer({
  position,
  selectedPortfolio,
  privacyMode,
  onClose,
  onTaxUpdated,
  onOpenFundDetail,
  onQuickTrade,
}: LotDrawerProps) {
  const [rateInput, setRateInput] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (!position) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [position, onClose]);

  if (!position) return null;

  const saveOverride = async (rate: number | null) => {
    setSaving(true);
    setMsg(null);
    try {
      await api.setTaxOverride({
        fund_code: position.fund_code,
        tax_rate_pct: rate,
        portfolio: selectedPortfolio,
        reason: reason.trim(),
      });
      setMsg(rate === null ? "Özel oran kaldırıldı." : `Stopaj %${rate} olarak güncellendi.`);
      setRateInput("");
      onTaxUpdated();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Hata oluştu");
    } finally {
      setSaving(false);
    }
  };

  const lots = position.open_lots ?? [];
  const realizedEvents = position.realized_events ?? [];
  const isClosed = position.open_units <= 1e-6;
  const avgHeldDays = position.realized_avg_holding_days ?? position.total_span_days;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-black/35 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        className="w-full max-w-2xl bg-[var(--surface)] h-full border-l border-[var(--border)] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between p-5 border-b border-[var(--border)]">
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-lg font-semibold">{position.fund_code}</span>
              {position.tax_class && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                  {position.tax_class}
                </span>
              )}
              {isClosed && avgHeldDays != null && (
                <span className="text-[11px] px-2 py-0.5 rounded-full bg-[var(--accent-soft)] text-[var(--accent)] font-medium">
                  Ort. Tutma: {formatHoldingDays(avgHeldDays)}
                </span>
              )}
            </div>
            <div className="text-xs text-[var(--fg-muted)] mt-0.5">
              {position.title ?? "FIFO Açık Lot Detayları"}
            </div>
            <button
              type="button"
              onClick={() => {
                onOpenFundDetail(position.fund_code);
                onClose();
              }}
              className="inline-flex items-center gap-1 text-[11px] text-[var(--accent)] hover:underline mt-1.5 cursor-pointer"
            >
              <ExternalLink className="w-3 h-3" />
              Fon detay sayfasını aç
            </button>
          </div>
          <button type="button" onClick={onClose} className="btn-ghost p-1.5" aria-label="Kapat">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5">
          {/* Quick Position Actions: Alış / Satış / Pozisyonu Kapat */}
          {onQuickTrade && (
            <div className="flex flex-wrap items-center gap-2">
              <button
                type="button"
                onClick={() =>
                  onQuickTrade({ fundCode: position.fund_code, txType: "BUY" })
                }
                className="flex-1 min-w-[115px] inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-emerald-500/12 text-emerald-700 dark:text-emerald-300 border border-emerald-500/25 hover:bg-emerald-500/20 transition-colors cursor-pointer"
              >
                <ArrowUpRight className="w-3.5 h-3.5" />
                Alış Ekle
              </button>
              {!isClosed && (
                <>
                  <button
                    type="button"
                    onClick={() =>
                      onQuickTrade({ fundCode: position.fund_code, txType: "SELL" })
                    }
                    className="flex-1 min-w-[115px] inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-rose-500/10 text-rose-600 dark:text-rose-300 border border-rose-500/25 hover:bg-rose-500/18 transition-colors cursor-pointer"
                  >
                    <ArrowDownLeft className="w-3.5 h-3.5" />
                    Satış Ekle
                  </button>
                  <button
                    type="button"
                    onClick={() =>
                      onQuickTrade({
                        fundCode: position.fund_code,
                        txType: "SELL",
                        units: position.open_units,
                        closePosition: true,
                      })
                    }
                    className="flex-1 min-w-[135px] inline-flex items-center justify-center gap-1.5 px-3 py-2 rounded-xl text-xs font-semibold bg-rose-600 text-white hover:bg-rose-700 transition-colors cursor-pointer shadow-sm"
                    title={`${formatUnits(position.open_units)} payın tamamını sat`}
                  >
                    <XCircle className="w-3.5 h-3.5" />
                    Pozisyonu Kapat
                  </button>
                </>
              )}
            </div>
          )}

          {/* Quick stats */}
          <div className="grid grid-cols-3 gap-3">
            <div className="p-3 rounded-xl bg-[var(--surface-subtle)]">
              <div className="text-[11px] text-[var(--fg-muted)]">Güncel Değer</div>
              <div className="text-sm font-semibold tabular-nums mt-0.5">
                {formatTL(position.market_value_tl, privacyMode)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-[var(--surface-subtle)]">
              <div className="text-[11px] text-[var(--fg-muted)]">Açık K/Z (Brüt)</div>
              <div
                className={cn(
                  "text-sm font-semibold tabular-nums mt-0.5",
                  pnlColorClass(position.unrealized_gross_pnl_tl)
                )}
              >
                {formatTL(position.unrealized_gross_pnl_tl, privacyMode)}
              </div>
            </div>
            <div className="p-3 rounded-xl bg-[var(--surface-subtle)]">
              <div className="text-[11px] text-[var(--fg-muted)]">Tahmini Stopaj</div>
              <div className="text-sm font-semibold tabular-nums mt-0.5 text-[var(--warn)]">
                {formatTL(position.estimated_tax_tl, privacyMode)}
              </div>
            </div>
          </div>

          {(position.realized_gross_pnl_tl !== 0 || position.realized_tax_tl !== 0) && (
            <div className="grid grid-cols-3 gap-3">
              <div className="p-3 rounded-xl border border-[var(--border)]">
                <div className="text-[11px] text-[var(--fg-muted)]">Gerçekleşen Brüt</div>
                <div
                  className={cn(
                    "text-sm font-semibold tabular-nums mt-0.5",
                    pnlColorClass(position.realized_gross_pnl_tl)
                  )}
                >
                  {formatTL(position.realized_gross_pnl_tl, privacyMode)}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-[var(--border)]">
                <div className="text-[11px] text-[var(--fg-muted)]">Ödenen Stopaj</div>
                <div className="text-sm font-semibold tabular-nums mt-0.5 text-[var(--warn)]">
                  {formatTL(position.realized_tax_tl, privacyMode)}
                </div>
              </div>
              <div className="p-3 rounded-xl border border-[var(--border)]">
                <div className="text-[11px] text-[var(--fg-muted)]">Gerçekleşen Net</div>
                <div
                  className={cn(
                    "text-sm font-semibold tabular-nums mt-0.5",
                    pnlColorClass(position.realized_net_pnl_tl)
                  )}
                >
                  {formatTL(position.realized_net_pnl_tl, privacyMode)}
                </div>
              </div>
            </div>
          )}

          <PositionChart
            fundCode={position.fund_code}
            selectedPortfolio={selectedPortfolio}
            privacyMode={privacyMode}
          />

          {/* Open FIFO lots */}
          <div>
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)] mb-2.5">
              Açık FIFO Lotları ({lots.length})
            </h3>
            {lots.length === 0 ? (
              <div className="text-xs text-[var(--fg-muted)] p-4 border border-[var(--border)] rounded-xl">
                Bu fon için açık lot bulunmuyor.
              </div>
            ) : (
              <div className="border border-[var(--border)] rounded-xl overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                    <tr>
                      <th className="text-left px-3 py-2 font-medium">Alış</th>
                      <th className="text-right px-3 py-2 font-medium">Pay</th>
                      <th className="text-right px-3 py-2 font-medium">Maliyet</th>
                      <th className="text-right px-3 py-2 font-medium">Stopaj</th>
                      <th className="text-right px-3 py-2 font-medium">Net K/Z</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)] tabular-nums">
                    {lots.map((lot, i) => (
                      <tr key={i}>
                        <td className="px-3 py-2 whitespace-nowrap">
                          <div>{formatDate(lot.buy_date)}</div>
                          {lot.holding_days !== undefined && (
                            <div className="text-[10px] text-[var(--fg-subtle)]">
                              {lot.holding_days} gün
                            </div>
                          )}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {formatUnits(lot.units ?? lot.remaining_units)}
                        </td>
                        <td className="px-3 py-2 text-right">
                          {formatTL(lot.cost_basis_tl, privacyMode)}
                        </td>
                        <td className="px-3 py-2 text-right whitespace-nowrap">
                          <div>{formatPct(lot.tax_rate_pct, false)}</div>
                          <div className="text-[10px] text-[var(--fg-subtle)]">
                            {TAX_SOURCE_LABELS[lot.tax_source] ?? lot.tax_source}
                          </div>
                        </td>
                        <td
                          className={cn(
                            "px-3 py-2 text-right font-medium",
                            pnlColorClass(lot.net_pnl_tl)
                          )}
                        >
                          {formatTL(lot.net_pnl_tl, privacyMode)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>

          {/* Realized sales (FIFO matches) */}
          {realizedEvents.length > 0 && (
            <div>
              <div className="flex items-center justify-between gap-2 mb-2.5">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
                  Gerçekleşen Satışlar ({realizedEvents.length})
                </h3>
                {avgHeldDays != null && (
                  <span className="text-[11px] text-[var(--fg-subtle)] tabular-nums">
                    Ağırlıklı ort.: {formatHoldingDays(avgHeldDays)}
                  </span>
                )}
              </div>
              <div className="border border-[var(--border)] rounded-xl overflow-x-auto">
                <table className="w-full text-xs">
                  <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                    <tr>
                      <th className="text-left px-3 py-2 font-medium">Alış → Satış</th>
                      <th className="text-right px-3 py-2 font-medium">Tutma Süresi</th>
                      <th className="text-right px-3 py-2 font-medium">Pay</th>
                      <th className="text-right px-3 py-2 font-medium">Stopaj</th>
                      <th className="text-right px-3 py-2 font-medium">Net K/Z</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)] tabular-nums">
                    {realizedEvents.map((ev, i) => (
                      <tr key={i}>
                        <td className="px-3 py-2 whitespace-nowrap">
                          <div>
                            {formatDate(ev.buy_date)} → {formatDate(ev.sell_date)}
                          </div>
                        </td>
                        <td className="px-3 py-2 text-right whitespace-nowrap text-[var(--fg-muted)]">
                          {formatHoldingDays(ev.holding_days)}
                        </td>
                        <td className="px-3 py-2 text-right">{formatUnits(ev.units)}</td>
                        <td className="px-3 py-2 text-right whitespace-nowrap">
                          <div className="text-[var(--warn)]">
                            {formatTL(ev.tax_tl, privacyMode)}
                          </div>
                          <div className="text-[10px] text-[var(--fg-subtle)]">
                            {formatPct(ev.tax_rate_pct, false)}
                          </div>
                        </td>
                        <td
                          className={cn(
                            "px-3 py-2 text-right font-medium",
                            pnlColorClass(ev.net_pnl_tl)
                          )}
                        >
                          {formatTL(ev.net_pnl_tl, privacyMode)}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Inline Tax Override */}
          <div className="p-4 rounded-xl border border-[var(--border)] space-y-3">
            <h3 className="text-xs font-semibold">Özel Stopaj Oranı Tanımla</h3>
            <p className="text-[11px] text-[var(--fg-muted)]">
              Otomatik CBK kuralından farklı bir oran uygulamak istersen buradan{" "}
              {selectedPortfolio ? `${selectedPortfolio} portföyü` : "tüm portföyler"} için{" "}
              <b>{position.fund_code}</b> özelinde override kaydedebilirsin.
            </p>
            <div className="grid grid-cols-3 gap-2">
              <input
                type="number"
                step="0.5"
                min="0"
                max="100"
                className="input"
                placeholder="Oran % (örn 0)"
                value={rateInput}
                onChange={(e) => setRateInput(e.target.value)}
              />
              <input
                className="input col-span-2"
                placeholder="Gerekçe (opsiyonel)"
                value={reason}
                onChange={(e) => setReason(e.target.value)}
              />
            </div>
            <div className="flex items-center gap-2">
              <button
                type="button"
                disabled={saving || rateInput === ""}
                onClick={() => saveOverride(Number(rateInput))}
                className="btn-primary"
              >
                Kaydet
              </button>
              <button
                type="button"
                disabled={saving}
                onClick={() => saveOverride(null)}
                className="btn-ghost"
              >
                Override Kaldır
              </button>
              {msg && <span className="text-xs text-[var(--fg-muted)]">{msg}</span>}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
