import { useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronUp, Loader2, Search, X } from "lucide-react";
import { api, type CatalogFund, type Portfolio, type Position } from "../lib/api";
import { cn, formatDate, formatTL, formatUnits } from "../lib/format";

interface QuickTradeModalProps {
  open: boolean;
  portfolios: Portfolio[];
  positions?: Position[];
  defaultPortfolio: string | null;
  defaultFundCode?: string;
  defaultTxType?: "BUY" | "SELL";
  defaultUnits?: number | null;
  closePosition?: boolean;
  onClose: () => void;
  onSaved: () => Promise<void> | void;
}

/** Sleek direct Alış / Satış modal with instant fund search, FIFO tax preview, and automatic TEFAS price fill. */
export function QuickTradeModal({
  open,
  portfolios,
  positions = [],
  defaultPortfolio,
  defaultFundCode = "",
  defaultTxType = "BUY",
  defaultUnits = null,
  closePosition = false,
  onClose,
  onSaved,
}: QuickTradeModalProps) {
  const [pfName, setPfName] = useState(defaultPortfolio ?? portfolios[0]?.name ?? "Ana Portföy");
  const [fundCode, setFundCode] = useState(defaultFundCode);
  const [selectedFundTitle, setSelectedFundTitle] = useState("");
  const [suggestions, setSuggestions] = useState<CatalogFund[]>([]);
  const [showSuggestions, setShowSuggestions] = useState(false);

  const [txType, setTxType] = useState<"BUY" | "SELL">("BUY");
  const [txDate, setTxDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [entryMode, setEntryMode] = useState<"amount" | "units">("amount");
  const [amountInput, setAmountInput] = useState("");
  const [unitsInput, setUnitsInput] = useState("");
  const [price, setPrice] = useState("");
  const [priceHint, setPriceHint] = useState<string | null>(null);
  const [loadingPrice, setLoadingPrice] = useState(false);

  const [notes, setNotes] = useState("");
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [fee, setFee] = useState("0");
  const [taxOvr, setTaxOvr] = useState("");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (!open) return;
    setPfName(defaultPortfolio ?? portfolios[0]?.name ?? "Ana Portföy");
    const initCode = defaultFundCode ? defaultFundCode.toUpperCase() : "";
    setFundCode(initCode);
    const matchedPos = initCode
      ? positions.find((p) => p.fund_code.toUpperCase() === initCode)
      : undefined;
    setSelectedFundTitle(matchedPos?.title ?? "");
    setShowSuggestions(false);
    setTxType(defaultTxType);
    if (defaultUnits != null && defaultUnits > 0) {
      setEntryMode("units");
      setUnitsInput(String(Number(defaultUnits.toFixed(6))));
      setAmountInput("");
    } else {
      setEntryMode("amount");
      setUnitsInput("");
      setAmountInput("");
    }
    setNotes(closePosition ? "Pozisyon kapatma" : "");
    setErr(null);
  }, [open, defaultPortfolio, defaultFundCode, defaultTxType, defaultUnits, closePosition, portfolios, positions]);

  useEffect(() => {
    if (!open) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    document.addEventListener("keydown", onEsc);
    return () => document.removeEventListener("keydown", onEsc);
  }, [open, onClose]);

  useEffect(() => {
    if (!open) return;
    const q = fundCode.trim();
    const timer = window.setTimeout(() => {
      api
        .searchFunds(q, 8)
        .then((res) => setSuggestions(res.funds))
        .catch(() => setSuggestions([]));
    }, 140);
    return () => window.clearTimeout(timer);
  }, [fundCode, open]);

  useEffect(() => {
    if (!open) return;
    const code = fundCode.trim().toUpperCase();
    if (code.length < 3 || !txDate) {
      setPriceHint(null);
      return;
    }
    let alive = true;
    const timer = window.setTimeout(() => {
      setLoadingPrice(true);
      api
        .getFundPriceForDate(code, txDate, true)
        .then((res) => {
          if (!alive) return;
          if (res.price !== null && res.price > 0) {
            setPrice(res.price.toFixed(6));
            setPriceHint(
              `${formatDate(res.price_date)} TEFAS fiyatı otomatik dolduruldu (${res.source === "cache" ? "yerel" : "canlı"})`
            );
          } else {
            setPriceHint("Bu tarih için TEFAS fiyatı bulunamadı — elle girebilirsin.");
          }
        })
        .catch(() => {
          if (alive) setPriceHint(null);
        })
        .finally(() => {
          if (alive) setLoadingPrice(false);
        });
    }, 260);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [fundCode, txDate, open]);

  const numericPrice = Number(price);
  const numericAmount = Number(amountInput);
  const numericFee = Math.max(0, Number(fee || 0));
  const computedUnits =
    entryMode === "amount" && numericAmount > 0 && numericPrice > 0
      ? Math.floor(numericAmount / numericPrice)
      : Number(unitsInput || 0);
  const computedTotal = computedUnits > 0 && numericPrice > 0 ? computedUnits * numericPrice : 0;
  const remainderTl =
    entryMode === "amount" && numericAmount > 0 && computedTotal > 0
      ? Math.max(0, numericAmount - computedTotal)
      : 0;

  const activePosition = useMemo(() => {
    const code = fundCode.trim().toUpperCase();
    if (!code) return null;
    return positions.find((p) => p.fund_code.toUpperCase() === code) ?? null;
  }, [fundCode, positions]);

  // Exact FIFO stopaj & net proceeds estimate on SELL
  const sellPreview = useMemo(() => {
    if (txType !== "SELL" || computedUnits <= 0 || numericPrice <= 0) return null;
    const overrideRate = taxOvr !== "" && Number.isFinite(Number(taxOvr)) ? Number(taxOvr) : null;
    const lots = activePosition?.open_lots ?? [];

    let totalCost = 0;
    let totalGain = 0;
    let totalTax = 0;
    let taxCoveredUnits = 0;
    const usedRates = new Set<number>();

    if (lots.length > 0) {
      let rem = computedUnits;
      for (const lot of lots) {
        if (rem <= 1e-6) break;
        const lotUnits = Number(lot.units ?? lot.remaining_units ?? 0);
        if (lotUnits <= 1e-6) continue;
        const take = Math.min(rem, lotUnits);
        const unitCost = lot.cost_basis_tl / lotUnits;
        const cost = unitCost * take;
        const proceeds = take * numericPrice;
        const gain = proceeds - cost;
        const rate = overrideRate !== null ? overrideRate : Number(lot.tax_rate_pct ?? 0);
        usedRates.add(rate);
        totalCost += cost;
        totalGain += gain;
        if (gain > 0 && rate > 0) {
          totalTax += gain * (rate / 100);
        }
        taxCoveredUnits += take;
        rem -= take;
      }
    } else if (activePosition && activePosition.open_units > 1e-6) {
      const take = Math.min(computedUnits, activePosition.open_units);
      totalCost = take * activePosition.avg_cost_price;
      totalGain = take * numericPrice - totalCost;
      const inferredRate =
        overrideRate !== null
          ? overrideRate
          : activePosition.is_tax_exempt
            ? 0
            : activePosition.unrealized_gross_pnl_tl > 0
              ? (activePosition.estimated_tax_tl / activePosition.unrealized_gross_pnl_tl) * 100
              : 0;
      usedRates.add(Math.round(inferredRate * 10) / 10);
      if (totalGain > 0 && inferredRate > 0) {
        totalTax = totalGain * (inferredRate / 100);
      }
      taxCoveredUnits = take;
    }

    const netProceeds = Math.max(0, computedTotal - totalTax - numericFee);
    const isExempt =
      Boolean(activePosition?.is_tax_exempt) && (overrideRate === null || overrideRate === 0);
    const rateLabel =
      usedRates.size === 1
        ? `%${Array.from(usedRates)[0]}`
        : usedRates.size > 1
          ? "FIFO karma"
          : null;

    return {
      hasPositionData: taxCoveredUnits > 1e-6,
      totalCost,
      totalGain,
      totalTax,
      netProceeds,
      isExempt,
      rateLabel,
    };
  }, [txType, computedUnits, numericPrice, computedTotal, numericFee, taxOvr, activePosition]);

  if (!open) return null;

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErr(null);
    const code = fundCode.trim().toUpperCase();
    if (code.length < 2) {
      setErr("Lütfen geçerli bir fon kodu seçin.");
      return;
    }
    if (!numericPrice || numericPrice <= 0) {
      setErr("Geçerli bir birim fiyat girin.");
      return;
    }
    if (!computedUnits || computedUnits <= 0) {
      setErr(
        entryMode === "amount"
          ? "Girilen tutar en az 1 tam pay için yetersiz."
          : "Geçerli bir pay adedi girin."
      );
      return;
    }
    setSaving(true);
    try {
      await api.addTransaction({
        portfolio: pfName.trim() || "Ana Portföy",
        fund_code: code,
        tx_type: txType,
        tx_date: txDate,
        units: computedUnits,
        unit_price: numericPrice,
        fee_tl: Number(fee || 0),
        tax_rate_override: taxOvr === "" ? null : Number(taxOvr),
        notes: notes.trim(),
      });
      setFundCode("");
      setSelectedFundTitle("");
      setAmountInput("");
      setUnitsInput("");
      setPrice("");
      setPriceHint(null);
      setNotes("");
      setTaxOvr("");
      await onSaved();
      onClose();
    } catch (e2) {
      setErr(e2 instanceof Error ? e2.message : "İşlem kaydedilemedi");
    } finally {
      setSaving(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-xs p-4"
      onClick={onClose}
    >
      <div
        className="card w-full max-w-lg shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="px-5 py-4 border-b border-[var(--border)] flex items-center justify-between gap-2">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="text-base font-semibold tracking-tight">
                {closePosition ? "Pozisyonu Kapat" : "Yeni Fon İşlemi"}
              </h2>
              {closePosition && (
                <span className="text-[10.5px] px-2 py-0.5 rounded-full bg-rose-500/14 text-rose-600 dark:text-rose-300 font-medium">
                  Tam Kapanış
                </span>
              )}
            </div>
            <p className="text-[11.5px] text-[var(--fg-muted)] mt-0.5">
              {closePosition
                ? "Açık payların tamamı seçilen tarihin TEFAS fiyatıyla satış olarak kaydedilir"
                : "Seçilen tarihin TEFAS birim fiyatı otomatik doldurulur"}
            </p>
          </div>
          <button type="button" onClick={onClose} className="btn-ghost p-1.5" aria-label="Kapat">
            <X className="w-4 h-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="p-5 space-y-4">
          {/* Alış / Satış Segmented Control */}
          <div className="grid grid-cols-2 gap-2 p-1 rounded-xl bg-[var(--surface-subtle)] border border-[var(--border)]">
            <button
              type="button"
              onClick={() => setTxType("BUY")}
              className={cn(
                "py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer",
                txType === "BUY"
                  ? "bg-emerald-500 text-white shadow-sm"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              ▲ Alış
            </button>
            <button
              type="button"
              onClick={() => setTxType("SELL")}
              className={cn(
                "py-2 rounded-lg text-xs font-semibold transition-all cursor-pointer",
                txType === "SELL"
                  ? "bg-rose-500 text-white shadow-sm"
                  : "text-[var(--fg-muted)] hover:text-[var(--fg)]"
              )}
            >
              ▼ Satış
            </button>
          </div>

          {/* Fund Search + Portfolio */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div className="relative">
              <label className="block text-[11px] font-medium text-[var(--fg-muted)] mb-1">
                Fon Kodu
              </label>
              <div className="relative">
                <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                <input
                  className="input pl-8 font-mono uppercase text-xs"
                  placeholder="örn. AFT, TKM, YAY…"
                  value={fundCode}
                  autoFocus={!defaultFundCode}
                  onClick={() => {
                    if (!defaultFundCode || fundCode.trim().length < 3) setShowSuggestions(true);
                  }}
                  onBlur={() => window.setTimeout(() => setShowSuggestions(false), 180)}
                  onChange={(e) => {
                    setFundCode(e.target.value.toUpperCase());
                    setSelectedFundTitle("");
                    setShowSuggestions(true);
                  }}
                  required
                />
              </div>
              {selectedFundTitle && (
                <div className="text-[10.5px] text-[var(--fg-muted)] truncate mt-1">
                  {selectedFundTitle}
                </div>
              )}
              {showSuggestions && suggestions.length > 0 && (
                <div className="absolute left-0 right-0 mt-1 max-h-52 overflow-y-auto rounded-xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-xl z-30 divide-y divide-[var(--border)]">
                  {suggestions.map((f) => (
                    <button
                      key={f.fund_code}
                      type="button"
                      onMouseDown={(e) => e.preventDefault()}
                      onClick={() => {
                        setFundCode(f.fund_code);
                        setSelectedFundTitle(f.title);
                        setShowSuggestions(false);
                      }}
                      className="w-full px-3 py-2 text-left hover:bg-[var(--accent-soft)] flex items-center justify-between gap-2 text-xs cursor-pointer"
                    >
                      <div className="min-w-0">
                        <span className="font-mono font-bold text-[var(--fg)]">{f.fund_code}</span>
                        <span className="ml-2 text-[11px] text-[var(--fg-muted)] truncate">
                          {f.title}
                        </span>
                      </div>
                      {f.price != null && (
                        <span className="font-mono text-[10.5px] text-[var(--fg-subtle)] shrink-0">
                          {f.price.toFixed(4)} ₺
                        </span>
                      )}
                    </button>
                  ))}
                </div>
              )}
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[var(--fg-muted)] mb-1">
                Portföy
              </label>
              <select
                className="input text-xs"
                value={pfName}
                onChange={(e) => setPfName(e.target.value)}
              >
                {portfolios.length === 0 ? (
                  <option value="Ana Portföy">Ana Portföy</option>
                ) : (
                  portfolios.map((pf) => (
                    <option key={pf.id} value={pf.name}>
                      {pf.name}
                    </option>
                  ))
                )}
              </select>
            </div>
          </div>

          {/* Date + Unit Price */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] font-medium text-[var(--fg-muted)] mb-1">
                İşlem Tarihi
              </label>
              <input
                type="date"
                className="input text-xs"
                value={txDate}
                onChange={(e) => setTxDate(e.target.value)}
                required
              />
            </div>

            <div>
              <label className="block text-[11px] font-medium text-[var(--fg-muted)] mb-1 flex items-center justify-between">
                <span>Birim Fiyat (₺)</span>
                {loadingPrice && <Loader2 className="w-3 h-3 animate-spin text-[var(--accent)]" />}
              </label>
              <input
                type="number"
                step="any"
                min="0"
                className="input text-xs font-mono"
                placeholder="0.000000"
                value={price}
                onChange={(e) => setPrice(e.target.value)}
                required
              />
              {priceHint && (
                <div className="text-[10px] text-[var(--fg-subtle)] mt-1 leading-tight">
                  {priceHint}
                </div>
              )}
            </div>
          </div>

          {/* Amount vs Units Entry */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <label className="text-[11px] font-medium text-[var(--fg-muted)]">
                {entryMode === "amount" ? "İşlem Tutarı (₺)" : "Pay Adedi"}
              </label>
              <div className="seg-group">
                <button
                  type="button"
                  onClick={() => setEntryMode("amount")}
                  className={cn(
                    "seg-btn px-2 py-0.5 text-[10.5px]",
                    entryMode === "amount" && "seg-btn-active"
                  )}
                >
                  Tutar (₺)
                </button>
                <button
                  type="button"
                  onClick={() => setEntryMode("units")}
                  className={cn(
                    "seg-btn px-2 py-0.5 text-[10.5px]",
                    entryMode === "units" && "seg-btn-active"
                  )}
                >
                  Pay Adedi
                </button>
              </div>
            </div>

            {entryMode === "amount" ? (
              <input
                type="number"
                step="any"
                min="0"
                className="input text-sm font-mono"
                placeholder="örn. 50000"
                value={amountInput}
                onChange={(e) => setAmountInput(e.target.value)}
                required
              />
            ) : (
              <input
                type="number"
                step="any"
                min="0"
                className="input text-sm font-mono"
                placeholder="örn. 10000"
                value={unitsInput}
                onChange={(e) => setUnitsInput(e.target.value)}
                required
              />
            )}

            {computedUnits > 0 && computedTotal > 0 && (
              <div className="px-3.5 py-2.5 rounded-xl bg-[var(--surface-subtle)]/75 border border-[var(--border)] space-y-1.5 text-xs tabular-nums">
                {entryMode === "amount" && (
                  <div className="flex items-center justify-between">
                    <span className="text-[var(--fg-muted)]">Hesaplanan Pay Adedi</span>
                    <span className="font-mono font-semibold text-[var(--fg)]">
                      {formatUnits(computedUnits)} pay
                    </span>
                  </div>
                )}

                <div className="flex items-center justify-between">
                  <span className="text-[var(--fg-muted)]">
                    {txType === "SELL" ? "Brüt Satış Tutarı" : "İşlem Tutarı"}
                  </span>
                  <span
                    className={cn(
                      "font-mono font-semibold",
                      txType === "BUY" ? "text-[var(--accent)] font-bold" : "text-[var(--fg)]"
                    )}
                  >
                    {formatTL(computedTotal, false)}
                  </span>
                </div>

                {entryMode === "amount" && remainderTl >= 0.01 && (
                  <div className="flex items-center justify-between text-[11px]">
                    <span className="text-[var(--fg-subtle)]">Kalan Küsürat (Tam Pay Farkı)</span>
                    <span className="font-mono text-[var(--fg-muted)]">
                      {formatTL(remainderTl, false)}
                    </span>
                  </div>
                )}

                {txType === "SELL" && sellPreview && (
                  <>
                    {sellPreview.hasPositionData && (
                      <div className="flex items-center justify-between text-[11.5px]">
                        <span className="text-[var(--fg-muted)]">
                          Tahmini Stopaj
                          {sellPreview.rateLabel && (
                            <span className="ml-1 text-[10.5px] text-[var(--fg-subtle)]">
                              ({sellPreview.rateLabel})
                            </span>
                          )}
                        </span>
                        {sellPreview.isExempt ? (
                          <span className="font-medium text-emerald-600 dark:text-emerald-400">
                            Muaf (%0)
                          </span>
                        ) : sellPreview.totalTax > 0.005 ? (
                          <span className="font-mono font-medium text-[var(--warn)]">
                            −{formatTL(sellPreview.totalTax, false)}
                          </span>
                        ) : (
                          <span className="font-mono text-[var(--fg-muted)]">0,00 ₺</span>
                        )}
                      </div>
                    )}

                    {numericFee > 0 && (
                      <div className="flex items-center justify-between text-[11px]">
                        <span className="text-[var(--fg-subtle)]">Komisyon</span>
                        <span className="font-mono text-[var(--fg-muted)]">
                          −{formatTL(numericFee, false)}
                        </span>
                      </div>
                    )}

                    {(sellPreview.hasPositionData || numericFee > 0) && (
                      <div className="pt-1.5 mt-1 border-t border-[var(--border)] flex items-center justify-between">
                        <span className="font-medium text-[var(--fg)]">Net Ele Geçecek Tutar</span>
                        <span className="font-mono font-bold text-sm text-[var(--accent)]">
                          {formatTL(sellPreview.netProceeds, false)}
                        </span>
                      </div>
                    )}
                  </>
                )}
              </div>
            )}
          </div>

          {/* Optional Note */}
          <div>
            <label className="block text-[11px] font-medium text-[var(--fg-muted)] mb-1">
              Karar Notu (opsiyonel)
            </label>
            <input
              className="input text-xs"
              placeholder="örn. Kademeli alış, aylık birikim…"
              value={notes}
              onChange={(e) => setNotes(e.target.value)}
            />
          </div>

          {/* Collapsible Advanced (Fee / Tax override) */}
          <div>
            <button
              type="button"
              onClick={() => setShowAdvanced((s) => !s)}
              className="inline-flex items-center gap-1 text-[11px] text-[var(--fg-subtle)] hover:text-[var(--fg)] cursor-pointer"
            >
              {showAdvanced ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
              Gelişmiş (Komisyon / Özel Stopaj %)
            </button>
            {showAdvanced && (
              <div className="grid grid-cols-2 gap-3 mt-2">
                <div>
                  <label className="block text-[10.5px] text-[var(--fg-muted)] mb-1">
                    Komisyon (₺)
                  </label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className="input text-xs font-mono"
                    value={fee}
                    onChange={(e) => setFee(e.target.value)}
                  />
                </div>
                <div>
                  <label className="block text-[10.5px] text-[var(--fg-muted)] mb-1">
                    Özel Stopaj (%)
                  </label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    max="50"
                    className="input text-xs font-mono"
                    placeholder="Otomatik"
                    value={taxOvr}
                    onChange={(e) => setTaxOvr(e.target.value)}
                  />
                </div>
              </div>
            )}
          </div>

          {err && (
            <div className="px-3 py-2 rounded-xl bg-rose-500/10 border border-rose-500/20 text-xs text-[var(--negative)]">
              {err}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-2 border-t border-[var(--border)]">
            <button type="button" className="btn-ghost text-xs" onClick={onClose}>
              Vazgeç
            </button>
            <button type="submit" className="btn-primary text-xs" disabled={saving}>
              {saving
                ? "Kaydediliyor…"
                : closePosition
                  ? "Pozisyonu Kapat"
                  : txType === "BUY"
                    ? "Alışı Kaydet"
                    : "Satışı Kaydet"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
