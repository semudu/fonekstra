import { useEffect, useState } from "react";
import { Download, Plus, Trash2, Upload } from "lucide-react";
import {
  api,
  type CatalogFund,
  type CsvImportResult,
  type Portfolio,
  type Transaction,
} from "../lib/api";
import { cn, formatDate, formatTL, formatUnits } from "../lib/format";

interface TransactionsPageProps {
  portfolios: Portfolio[];
  selectedPortfolio: string | null;
  privacyMode: boolean;
  onDataChanged: () => void;
}

export function TransactionsPage({
  portfolios,
  selectedPortfolio,
  privacyMode,
  onDataChanged,
}: TransactionsPageProps) {
  const [txs, setTxs] = useState<Transaction[]>([]);
  const [filterCode, setFilterCode] = useState("");
  const [showAdd, setShowAdd] = useState(false);

  // Smart Add Form state
  const [pfName, setPfName] = useState(selectedPortfolio ?? portfolios[0]?.name ?? "Ana Portföy");
  const [fundCode, setFundCode] = useState("");
  const [fundSuggestions, setFundSuggestions] = useState<CatalogFund[]>([]);
  const [selectedFundTitle, setSelectedFundTitle] = useState("");
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [txType, setTxType] = useState<"BUY" | "SELL">("BUY");
  const [txDate, setTxDate] = useState(new Date().toISOString().slice(0, 10));
  const [entryMode, setEntryMode] = useState<"amount" | "units">("amount");
  const [amountInput, setAmountInput] = useState("");
  const [unitsInput, setUnitsInput] = useState("");
  const [price, setPrice] = useState("");
  const [priceHint, setPriceHint] = useState<string | null>(null);
  const [loadingPrice, setLoadingPrice] = useState(false);
  const [fee, setFee] = useState("0");
  const [taxOvr, setTaxOvr] = useState("");
  const [notes, setNotes] = useState("");
  const [formErr, setFormErr] = useState<string | null>(null);

  // CSV importer state
  const [csvText, setCsvText] = useState("");
  const [csvPreview, setCsvPreview] = useState<CsvImportResult | null>(null);
  const [csvBusy, setCsvBusy] = useState(false);
  const [csvMsg, setCsvMsg] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  const loadTxs = async () => {
    const res = await api.listTransactions(selectedPortfolio, filterCode.trim() || undefined);
    setTxs(res.transactions);
  };

  useEffect(() => {
    void loadTxs();
  }, [selectedPortfolio, filterCode]);

  useEffect(() => {
    if (selectedPortfolio) setPfName(selectedPortfolio);
  }, [selectedPortfolio]);

  // Instant catalog autocomplete inside modal
  useEffect(() => {
    if (!showAdd) return;
    const q = fundCode.trim();
    const timer = window.setTimeout(() => {
      api
        .searchFunds(q, 8)
        .then((res) => setFundSuggestions(res.funds))
        .catch(() => setFundSuggestions([]));
    }, 150);
    return () => window.clearTimeout(timer);
  }, [fundCode, showAdd]);

  // Auto-fill TEFAS unit price for chosen fund & date
  useEffect(() => {
    if (!showAdd) return;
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
              `${formatDate(res.price_date)} TEFAS fiyatı otomatik dolduruldu (${res.source === "cache" ? "önbellek" : "canlı"})`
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
    }, 300);
    return () => {
      alive = false;
      window.clearTimeout(timer);
    };
  }, [fundCode, txDate, showAdd]);

  const numericPrice = Number(price);
  const numericAmount = Number(amountInput);
  const computedUnits =
    entryMode === "amount" && numericAmount > 0 && numericPrice > 0
      ? Math.floor(numericAmount / numericPrice)
      : Number(unitsInput || 0);
  const computedExactTotal =
    computedUnits > 0 && numericPrice > 0 ? computedUnits * numericPrice : 0;

  const handleAdd = async (e: React.FormEvent) => {
    e.preventDefault();
    setFormErr(null);
    if (!numericPrice || numericPrice <= 0) {
      setFormErr("Geçerli bir birim fiyat girin.");
      return;
    }
    if (!computedUnits || computedUnits <= 0) {
      setFormErr(
        entryMode === "amount"
          ? "Girilen tutar 1 tam pay için yetersiz."
          : "Geçerli bir pay adedi girin."
      );
      return;
    }
    try {
      await api.addTransaction({
        portfolio: pfName.trim() || "Ana Portföy",
        fund_code: fundCode.trim().toUpperCase(),
        tx_type: txType,
        tx_date: txDate,
        units: computedUnits,
        unit_price: numericPrice,
        fee_tl: Number(fee || 0),
        tax_rate_override: taxOvr === "" ? null : Number(taxOvr),
        notes: notes.trim(),
      });
      setShowAdd(false);
      setFundCode("");
      setSelectedFundTitle("");
      setAmountInput("");
      setUnitsInput("");
      setPrice("");
      setPriceHint(null);
      setTaxOvr("");
      setNotes("");
      await loadTxs();
      onDataChanged();
    } catch (err) {
      setFormErr(err instanceof Error ? err.message : "İşlem eklenemedi");
    }
  };

  const handleDelete = async (id: number) => {
    if (!window.confirm("Bu işlemi silmek istediğine emin misin?")) return;
    await api.deleteTransaction(id);
    await loadTxs();
    onDataChanged();
  };

  const handleClearAll = async () => {
    const scope = selectedPortfolio ? `"${selectedPortfolio}" portföyündeki` : "tüm";
    if (!window.confirm(`${scope} işlemleri temizlemek istediğine emin misin? (Piyasa verileri korunur.)`)) {
      return;
    }
    const res = await api.clearTransactions(selectedPortfolio);
    setCsvMsg(`${res.deleted} işlem temizlendi. CSV'ni yeniden içe aktarabilirsin.`);
    await loadTxs();
    onDataChanged();
  };

  const runPreview = async (text: string) => {
    if (!text.trim()) return;
    setCsvBusy(true);
    setCsvMsg(null);
    try {
      const res = await api.importCsv({
        csv_text: text,
        default_portfolio: selectedPortfolio ?? portfolios[0]?.name ?? "Ana Portföy",
        dry_run: true,
        dedupe: true,
      });
      setCsvPreview(res);
    } catch (err) {
      setCsvMsg(err instanceof Error ? err.message : "CSV okunamadı");
    } finally {
      setCsvBusy(false);
    }
  };

  const commitCsv = async () => {
    setCsvBusy(true);
    setCsvMsg(null);
    try {
      const res = await api.importCsv({
        csv_text: csvText,
        default_portfolio: selectedPortfolio ?? portfolios[0]?.name ?? "Ana Portföy",
        dry_run: false,
        dedupe: true,
      });
      setCsvMsg(`${res.imported} işlem içe aktarıldı (${res.skipped_duplicates} tekrar atlandı).`);
      setCsvPreview(null);
      setCsvText("");
      await loadTxs();
      onDataChanged();
    } catch (err) {
      setCsvMsg(err instanceof Error ? err.message : "İçe aktarım başarısız");
    } finally {
      setCsvBusy(false);
    }
  };

  const onFilePick = async (file: File) => {
    const text = await file.text();
    setCsvText(text);
    await runPreview(text);
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">İşlemler & CSV</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            Otomatik TEFAS fiyatlı akıllı işlem ekleme ve başlıksız/TR/EN CSV desteği
          </p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          {txs.length > 0 && (
            <button
              type="button"
              onClick={() => void handleClearAll()}
              className="btn-ghost text-[var(--negative)]"
            >
              <Trash2 className="w-3.5 h-3.5" />
              İşlemleri Temizle
            </button>
          )}
          <a href={api.exportCsvUrl(selectedPortfolio)} className="btn-ghost">
            <Download className="w-3.5 h-3.5" />
            CSV Dışa Aktar
          </a>
          <button type="button" className="btn-primary" onClick={() => setShowAdd(true)}>
            <Plus className="w-3.5 h-3.5" />
            İşlem Ekle
          </button>
        </div>
      </div>

      {/* Drag & drop CSV zone */}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          const f = e.dataTransfer.files?.[0];
          if (f) void onFilePick(f);
        }}
        className={cn(
          "card p-5 border-dashed transition-colors space-y-3",
          dragging ? "border-[var(--accent)] bg-[var(--accent-soft)]/50" : ""
        )}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-sm font-medium">
            <Upload className="w-4 h-4 text-[var(--accent)]" />
            CSV İçe Aktar (Sürükle-Bırak veya Yapıştır)
          </div>
          <label className="btn-ghost py-1 text-xs cursor-pointer">
            Dosya Seç
            <input
              type="file"
              accept=".csv,text/csv"
              className="hidden"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void onFilePick(f);
              }}
            />
          </label>
        </div>
        <textarea
          className="input font-mono text-xs min-h-[76px]"
          placeholder={"2020-09-29,AFT,BUY,131318,0.076151\n2020-10-02,TKF,BUY,1216,4.934173"}
          value={csvText}
          onChange={(e) => setCsvText(e.target.value)}
        />
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={csvBusy || !csvText.trim()}
            onClick={() => void runPreview(csvText)}
            className="btn-ghost"
          >
            Önizle (Dry-Run)
          </button>
          {csvPreview && (
            <button
              type="button"
              disabled={csvBusy || csvPreview.imported === 0}
              onClick={() => void commitCsv()}
              className="btn-primary"
            >
              Onayla ve İçe Aktar ({csvPreview.imported})
            </button>
          )}
          {csvMsg && <span className="text-xs text-[var(--fg-muted)]">{csvMsg}</span>}
        </div>
        {csvPreview && (
          <div className="p-3 rounded-lg bg-[var(--surface-subtle)] text-xs space-y-2">
            <div>
              Toplam:{" "}
              <b>
                {csvPreview.total_rows ??
                  csvPreview.imported + csvPreview.skipped_duplicates + csvPreview.errors.length}
              </b>{" "}
              · İçe Aktarılacak: <b className="text-[var(--positive)]">{csvPreview.imported}</b> ·
              Tekrar: <b>{csvPreview.skipped_duplicates}</b> · Hata:{" "}
              <b className={csvPreview.errors.length ? "text-[var(--negative)]" : ""}>
                {csvPreview.errors.length}
              </b>
            </div>
            {csvPreview.errors.slice(0, 5).map((e, i) => (
              <div key={i} className="text-[var(--negative)]">
                {e}
              </div>
            ))}
            {(csvPreview.preview?.length ?? 0) > 0 && (
              <div className="overflow-x-auto border border-[var(--border)] rounded-lg bg-[var(--surface)]">
                <table className="w-full text-[11px] tabular-nums">
                  <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                    <tr>
                      <th className="text-left px-2.5 py-1.5 font-medium">Tarih</th>
                      <th className="text-left px-2.5 py-1.5 font-medium">Fon</th>
                      <th className="text-left px-2.5 py-1.5 font-medium">Tip</th>
                      <th className="text-right px-2.5 py-1.5 font-medium">Pay</th>
                      <th className="text-right px-2.5 py-1.5 font-medium">Fiyat</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-[var(--border)]">
                    {csvPreview.preview!.map((row, idx) => (
                      <tr key={idx}>
                        <td className="px-2.5 py-1.5">{formatDate(row.date)}</td>
                        <td className="px-2.5 py-1.5 font-semibold">{row.fund_code}</td>
                        <td className="px-2.5 py-1.5">{row.type}</td>
                        <td className="px-2.5 py-1.5 text-right">{formatUnits(row.units)}</td>
                        <td className="px-2.5 py-1.5 text-right">{row.price.toFixed(6)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>

      {/* Ledger */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">İşlem Defteri ({txs.length})</h2>
          <input
            className="input w-48 py-1"
            placeholder="Fon kodu filtrele…"
            value={filterCode}
            onChange={(e) => setFilterCode(e.target.value)}
          />
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[11px] uppercase tracking-wide">
              <tr>
                <th className="text-left px-5 py-2.5 font-medium">Tarih</th>
                <th className="text-left px-3 py-2.5 font-medium">Fon</th>
                <th className="text-left px-3 py-2.5 font-medium">Tip</th>
                <th className="text-right px-3 py-2.5 font-medium">Pay</th>
                <th className="text-right px-3 py-2.5 font-medium">Birim Fiyat</th>
                <th className="text-right px-3 py-2.5 font-medium">Tutar</th>
                <th className="text-left px-3 py-2.5 font-medium">Karar Notu</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {txs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-8 text-center text-xs text-[var(--fg-muted)]">
                    Kayıtlı işlem bulunmuyor.
                  </td>
                </tr>
              ) : (
                txs.map((tx) => (
                  <tr key={tx.id} className="hover:bg-[var(--surface-subtle)]/50">
                    <td className="px-5 py-2.5 whitespace-nowrap">{formatDate(tx.tx_date)}</td>
                    <td className="px-3 py-2.5">
                      <span className="font-semibold">{tx.fund_code}</span>
                      <span className="ml-1.5 text-[11px] text-[var(--fg-subtle)]">
                        {tx.portfolio_name}
                      </span>
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={cn(
                          "text-[11px] font-medium px-2 py-0.5 rounded-full",
                          tx.tx_type === "BUY"
                            ? "bg-emerald-500/10 text-[var(--positive)]"
                            : "bg-red-500/10 text-[var(--negative)]"
                        )}
                      >
                        {tx.tx_type === "BUY" ? "ALIŞ" : "SATIŞ"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right">{formatUnits(tx.units)}</td>
                    <td className="px-3 py-2.5 text-right text-[var(--fg-muted)]">
                      {tx.unit_price.toFixed(6)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-medium">
                      {formatTL(tx.amount_tl, privacyMode)}
                    </td>
                    <td className="px-3 py-2.5 text-xs text-[var(--fg-muted)] max-w-[200px] truncate">
                      {tx.notes || "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => void handleDelete(tx.id)}
                        className="text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                        aria-label="Sil"
                      >
                        <Trash2 className="w-3.5 h-3.5" />
                      </button>
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Smart Add Transaction Modal */}
      {showAdd && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4"
          onClick={() => setShowAdd(false)}
        >
          <div
            className="card w-full max-w-lg p-6 shadow-xl"
            onClick={(e) => e.stopPropagation()}
          >
            <h2 className="text-base font-semibold mb-4">Yeni İşlem Ekle</h2>
            <form onSubmit={handleAdd} className="space-y-3.5">
              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium mb-1">Portföy</label>
                  <input
                    className="input"
                    value={pfName}
                    onChange={(e) => setPfName(e.target.value)}
                    required
                  />
                </div>
                <div className="relative">
                  <label className="block text-xs font-medium mb-1">Fon Kodu / Ara</label>
                  <input
                    className="input uppercase"
                    value={fundCode}
                    onFocus={() => setShowSuggestions(true)}
                    onBlur={() => window.setTimeout(() => setShowSuggestions(false), 150)}
                    onChange={(e) => {
                      setFundCode(e.target.value.toUpperCase());
                      setSelectedFundTitle("");
                      setShowSuggestions(true);
                    }}
                    placeholder="örn. AFT"
                    required
                  />
                  {showSuggestions && fundSuggestions.length > 0 && (
                    <div className="absolute left-0 right-0 top-full mt-1 z-30 card shadow-xl max-h-56 overflow-y-auto divide-y divide-[var(--border)]">
                      {fundSuggestions.map((f) => (
                        <button
                          key={f.fund_code}
                          type="button"
                          className="w-full text-left px-3 py-2 hover:bg-[var(--surface-subtle)] text-xs cursor-pointer"
                          onMouseDown={() => {
                            setFundCode(f.fund_code);
                            setSelectedFundTitle(f.title);
                            setShowSuggestions(false);
                          }}
                        >
                          <div className="font-semibold">{f.fund_code}</div>
                          <div className="text-[11px] text-[var(--fg-muted)] truncate">
                            {f.title}
                          </div>
                        </button>
                      ))}
                    </div>
                  )}
                </div>
              </div>
              {selectedFundTitle && (
                <div className="text-[11px] text-[var(--fg-muted)] -mt-2 truncate">
                  {selectedFundTitle}
                </div>
              )}

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium mb-1">İşlem Tipi</label>
                  <select
                    className="input"
                    value={txType}
                    onChange={(e) => setTxType(e.target.value as "BUY" | "SELL")}
                  >
                    <option value="BUY">ALIŞ (BUY)</option>
                    <option value="SELL">SATIŞ (SELL)</option>
                  </select>
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Tarih</label>
                  <input
                    type="date"
                    className="input"
                    value={txDate}
                    onChange={(e) => setTxDate(e.target.value)}
                    required
                  />
                </div>
              </div>

              <div>
                <div className="flex items-center justify-between mb-1">
                  <label className="text-xs font-medium">Birim Fiyat (TL)</label>
                  {loadingPrice && (
                    <span className="text-[11px] text-[var(--accent)]">TEFAS aranıyor…</span>
                  )}
                </div>
                <input
                  type="number"
                  step="any"
                  min="0"
                  className="input tabular-nums"
                  value={price}
                  onChange={(e) => {
                    setPrice(e.target.value);
                    setPriceHint(null);
                  }}
                  placeholder="Otomatik dolar veya elle gir"
                  required
                />
                {priceHint && (
                  <div className="text-[11px] text-[var(--accent)] mt-1">{priceHint}</div>
                )}
              </div>

              {/* Amount (TL -> floor integer units) OR Units */}
              <div className="space-y-2 p-3 rounded-xl bg-[var(--surface-subtle)]">
                <div className="inline-flex rounded-lg border border-[var(--border)] bg-[var(--surface)] p-0.5 text-[11px] font-medium">
                  <button
                    type="button"
                    onClick={() => setEntryMode("amount")}
                    className={cn(
                      "px-2.5 py-1 rounded-md cursor-pointer",
                      entryMode === "amount"
                        ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                        : "text-[var(--fg-muted)]"
                    )}
                  >
                    Tutar (TL) ile
                  </button>
                  <button
                    type="button"
                    onClick={() => setEntryMode("units")}
                    className={cn(
                      "px-2.5 py-1 rounded-md cursor-pointer",
                      entryMode === "units"
                        ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                        : "text-[var(--fg-muted)]"
                    )}
                  >
                    Pay Adedi ile
                  </button>
                </div>

                {entryMode === "amount" ? (
                  <div>
                    <input
                      type="number"
                      step="any"
                      min="0"
                      className="input tabular-nums"
                      placeholder="örn. 50000"
                      value={amountInput}
                      onChange={(e) => setAmountInput(e.target.value)}
                      required
                    />
                    {numericAmount > 0 && numericPrice > 0 && (
                      <div className="text-[11px] text-[var(--fg-muted)] mt-1.5 tabular-nums">
                        Tam pay: <b className="text-[var(--fg)]">{computedUnits.toLocaleString("tr-TR")} adet</b>{" "}
                        · Kesin tutar: <b className="text-[var(--fg)]">{formatTL(computedExactTotal)}</b>
                      </div>
                    )}
                  </div>
                ) : (
                  <div>
                    <input
                      type="number"
                      step="any"
                      min="0"
                      className="input tabular-nums"
                      placeholder="örn. 1000"
                      value={unitsInput}
                      onChange={(e) => setUnitsInput(e.target.value)}
                      required
                    />
                    {computedExactTotal > 0 && (
                      <div className="text-[11px] text-[var(--fg-muted)] mt-1.5 tabular-nums">
                        Toplam tutar: <b className="text-[var(--fg)]">{formatTL(computedExactTotal)}</b>
                      </div>
                    )}
                  </div>
                )}
              </div>

              <div className="grid grid-cols-2 gap-3">
                <div>
                  <label className="block text-xs font-medium mb-1">Komisyon (TL)</label>
                  <input
                    type="number"
                    step="any"
                    min="0"
                    className="input tabular-nums"
                    value={fee}
                    onChange={(e) => setFee(e.target.value)}
                  />
                </div>
                <div>
                  <label className="block text-xs font-medium mb-1">Stopaj Override (%)</label>
                  <input
                    type="number"
                    step="0.5"
                    min="0"
                    max="100"
                    className="input tabular-nums"
                    placeholder="Otomatik"
                    value={taxOvr}
                    onChange={(e) => setTaxOvr(e.target.value)}
                  />
                </div>
              </div>

              <div>
                <label className="block text-xs font-medium mb-1">
                  Karar / Gerekçe Notu (opsiyonel)
                </label>
                <textarea
                  className="input min-h-[58px]"
                  placeholder="Neden aldım/sattım? (örn. teknoloji ağırlığını dengeleme)"
                  value={notes}
                  onChange={(e) => setNotes(e.target.value)}
                />
              </div>

              {formErr && <div className="text-xs text-[var(--negative)]">{formErr}</div>}
              <div className="flex justify-end gap-2 pt-2">
                <button type="button" className="btn-ghost" onClick={() => setShowAdd(false)}>
                  Vazgeç
                </button>
                <button type="submit" className="btn-primary">
                  Kaydet
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
}
