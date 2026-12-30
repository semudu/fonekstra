import { useEffect, useMemo, useState } from "react";
import { Download, Plus, Search, Trash2, Upload, X } from "lucide-react";
import { PortfolioScopeControls } from "../components/dashboard/PortfolioScopeControls";
import { QuickTradeModal } from "../components/QuickTradeModal";
import { FundAvatar } from "../components/ui/FundAvatar";
import { api, type CsvImportResult, type Portfolio, type Transaction } from "../lib/api";
import { cn, formatDate, formatTL, formatUnits } from "../lib/format";

interface TransactionsPageProps {
  portfolios: Portfolio[];
  selectedPortfolio: string | null;
  onSelectPortfolio: (name: string | null) => void;
  onCreatePortfolio: (name: string, description: string) => Promise<void>;
  privacyMode: boolean;
  onOpenFundDetail: (code: string) => void;
  onDataChanged: () => void;
}

export function TransactionsPage({
  portfolios,
  selectedPortfolio,
  onSelectPortfolio,
  onCreatePortfolio,
  privacyMode,
  onOpenFundDetail,
  onDataChanged,
}: TransactionsPageProps) {
  const [txs, setTxs] = useState<Transaction[]>([]);
  const [filterCode, setFilterCode] = useState("");
  const [typeFilter, setTypeFilter] = useState<"ALL" | "BUY" | "SELL">("ALL");
  const [showAdd, setShowAdd] = useState(false);
  const [showCsv, setShowCsv] = useState(false);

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

  const visibleTxs = useMemo(() => {
    if (typeFilter === "ALL") return txs;
    return txs.filter((t) => t.tx_type === typeFilter);
  }, [txs, typeFilter]);

  const stats = useMemo(() => {
    let buys = 0;
    let sells = 0;
    let buyTl = 0;
    let sellTl = 0;
    for (const t of txs) {
      if (t.tx_type === "BUY") {
        buys++;
        buyTl += t.amount_tl;
      } else {
        sells++;
        sellTl += t.amount_tl;
      }
    }
    return { buys, sells, buyTl, sellTl };
  }, [txs]);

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
    setCsvMsg(`${res.deleted} işlem temizlendi.`);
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
    setShowCsv(true);
    await runPreview(text);
  };

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div className="space-y-1">
          <h1 className="text-xl font-semibold tracking-tight">İşlem Defteri</h1>
          <p className="text-xs text-[var(--fg-muted)] tabular-nums">
            {txs.length} kayıt · {stats.buys} alış ({formatTL(stats.buyTl, privacyMode)}) ·{" "}
            {stats.sells} satış ({formatTL(stats.sellTl, privacyMode)})
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <PortfolioScopeControls
            portfolios={portfolios}
            selectedPortfolio={selectedPortfolio}
            onSelectPortfolio={onSelectPortfolio}
            onCreatePortfolio={onCreatePortfolio}
          />
          <button
            type="button"
            className={cn("btn-ghost py-1.5 text-xs", showCsv && "border-[var(--accent)] text-[var(--accent)]")}
            onClick={() => setShowCsv((v) => !v)}
          >
            <Upload className="w-3.5 h-3.5" />
            CSV İçe Aktar
          </button>
          <a href={api.exportCsvUrl(selectedPortfolio)} className="btn-ghost py-1.5 text-xs">
            <Download className="w-3.5 h-3.5" />
            Dışa Aktar
          </a>
          <button type="button" className="btn-primary py-1.5 text-xs" onClick={() => setShowAdd(true)}>
            <Plus className="w-3.5 h-3.5" />
            İşlem Ekle
          </button>
        </div>
      </div>

      {/* Collapsible CSV Import Panel */}
      {(showCsv || csvMsg) && (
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
            dragging && "border-[var(--accent)] bg-[var(--accent-soft)]/50"
          )}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold">
              <Upload className="w-4 h-4 text-[var(--accent)]" />
              CSV İçe Aktar (Sürükle-Bırak veya Yapıştır)
            </div>
            <div className="flex items-center gap-2">
              <label className="btn-ghost py-1 px-2.5 text-xs cursor-pointer">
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
              <button
                type="button"
                onClick={() => {
                  setShowCsv(false);
                  setCsvMsg(null);
                }}
                className="btn-ghost p-1"
                aria-label="Kapat"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>

          <textarea
            className="input font-mono text-xs min-h-[76px]"
            placeholder={"2026-01-15,AFT,ALIM,10000,0.845200\n2026-02-10,TKM,SATIS,5000,0.241000"}
            value={csvText}
            onChange={(e) => setCsvText(e.target.value)}
          />

          <div className="flex flex-wrap items-center gap-2">
            <button
              type="button"
              disabled={csvBusy || !csvText.trim()}
              onClick={() => void runPreview(csvText)}
              className="btn-ghost py-1.5 text-xs"
            >
              Önizle
            </button>
            {csvPreview && (
              <button
                type="button"
                disabled={csvBusy || csvPreview.imported === 0}
                onClick={() => void commitCsv()}
                className="btn-primary py-1.5 text-xs"
              >
                Onayla ve İçe Aktar ({csvPreview.imported})
              </button>
            )}
            {csvMsg && <span className="text-xs text-[var(--fg-muted)]">{csvMsg}</span>}
          </div>

          {csvPreview && (
            <div className="p-3 rounded-xl bg-[var(--surface-subtle)] text-xs space-y-2">
              <div className="tabular-nums">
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
                <div className="overflow-x-auto border border-[var(--border)] rounded-xl bg-[var(--surface)]">
                  <table className="w-full text-[11px] tabular-nums">
                    <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)]">
                      <tr>
                        <th className="text-left px-3 py-1.5 font-medium">Tarih</th>
                        <th className="text-left px-3 py-1.5 font-medium">Fon</th>
                        <th className="text-left px-3 py-1.5 font-medium">İşlem</th>
                        <th className="text-right px-3 py-1.5 font-medium">Pay</th>
                        <th className="text-right px-3 py-1.5 font-medium">Fiyat</th>
                      </tr>
                    </thead>
                    <tbody className="divide-y divide-[var(--border)]">
                      {csvPreview.preview!.map((row, idx) => (
                        <tr key={idx}>
                          <td className="px-3 py-1.5">{formatDate(row.date)}</td>
                          <td className="px-3 py-1.5 font-mono font-semibold">{row.fund_code}</td>
                          <td className="px-3 py-1.5">
                            {row.type === "BUY" ? "Alış" : "Satış"}
                          </td>
                          <td className="px-3 py-1.5 text-right">{formatUnits(row.units)}</td>
                          <td className="px-3 py-1.5 text-right">{row.price.toFixed(6)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}

      {/* Modern Ledger Card */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2.5 flex-wrap">
            <div className="seg-group">
              {(
                [
                  ["ALL", `Tümü (${txs.length})`],
                  ["BUY", `Alış (${stats.buys})`],
                  ["SELL", `Satış (${stats.sells})`],
                ] as const
              ).map(([k, lbl]) => (
                <button
                  key={k}
                  type="button"
                  onClick={() => setTypeFilter(k)}
                  className={cn(
                    "seg-btn px-2.5 py-0.5 text-[11px]",
                    typeFilter === k && "seg-btn-active"
                  )}
                >
                  {lbl}
                </button>
              ))}
            </div>
            {txs.length > 0 && (
              <button
                type="button"
                onClick={() => void handleClearAll()}
                className="text-[11px] text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer transition-colors"
              >
                Tümünü temizle
              </button>
            )}
          </div>

          <div className="relative w-52">
            <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              className="input pl-8 py-1.5 text-xs w-full"
              placeholder="Fon kodu ara…"
              value={filterCode}
              onChange={(e) => setFilterCode(e.target.value)}
            />
          </div>
        </div>

        <div className="overflow-x-auto">
          <table className="w-full text-xs">
            <thead className="bg-[var(--surface-subtle)]/70 text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-5 py-2.5 font-medium">Tarih</th>
                <th className="text-left px-3 py-2.5 font-medium">Fon</th>
                <th className="text-left px-3 py-2.5 font-medium">İşlem</th>
                <th className="text-right px-3 py-2.5 font-medium">Pay</th>
                <th className="text-right px-3 py-2.5 font-medium">Birim Fiyat</th>
                <th className="text-right px-3 py-2.5 font-medium">Tutar</th>
                <th className="text-left px-3 py-2.5 font-medium hidden md:table-cell">Not</th>
                <th className="px-4 py-2.5" />
              </tr>
            </thead>
            <tbody className="divide-y divide-[var(--border)] tabular-nums">
              {visibleTxs.length === 0 ? (
                <tr>
                  <td colSpan={8} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                    Kayıtlı işlem bulunmuyor.
                  </td>
                </tr>
              ) : (
                visibleTxs.map((tx) => (
                  <tr key={tx.id} className="hover:bg-[var(--surface-hover)]/65 transition-colors">
                    <td className="px-5 py-2.5 whitespace-nowrap text-[var(--fg-muted)]">
                      {formatDate(tx.tx_date)}
                    </td>
                    <td className="px-3 py-2.5">
                      <button
                        type="button"
                        onClick={() => onOpenFundDetail(tx.fund_code)}
                        className="inline-flex items-center gap-2 hover:text-[var(--accent)] cursor-pointer transition-colors"
                      >
                        <FundAvatar code={tx.fund_code} size="sm" />
                        <div className="text-left">
                          <div className="font-mono font-bold text-[var(--fg)]">{tx.fund_code}</div>
                          {tx.portfolio_name && (
                            <div className="text-[10px] text-[var(--fg-subtle)]">
                              {tx.portfolio_name}
                            </div>
                          )}
                        </div>
                      </button>
                    </td>
                    <td className="px-3 py-2.5">
                      <span
                        className={cn(
                          "inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-[10.5px] font-semibold",
                          tx.tx_type === "BUY"
                            ? "bg-emerald-500/14 text-[var(--positive)]"
                            : "bg-rose-500/14 text-[var(--negative)]"
                        )}
                      >
                        {tx.tx_type === "BUY" ? "▲ Alış" : "▼ Satış"}
                      </span>
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono">{formatUnits(tx.units)}</td>
                    <td className="px-3 py-2.5 text-right font-mono text-[var(--fg-muted)]">
                      {tx.unit_price.toFixed(6)}
                    </td>
                    <td className="px-3 py-2.5 text-right font-mono font-semibold text-[var(--fg)]">
                      {formatTL(tx.amount_tl, privacyMode)}
                    </td>
                    <td className="px-3 py-2.5 text-[11px] text-[var(--fg-muted)] max-w-[200px] truncate hidden md:table-cell">
                      {tx.notes || "—"}
                    </td>
                    <td className="px-4 py-2.5 text-right">
                      <button
                        type="button"
                        onClick={() => void handleDelete(tx.id)}
                        className="p-1.5 rounded-lg text-[var(--fg-subtle)] hover:text-[var(--negative)] hover:bg-rose-500/10 cursor-pointer transition-colors"
                        title="İşlemi sil"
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

      <QuickTradeModal
        open={showAdd}
        portfolios={portfolios}
        defaultPortfolio={selectedPortfolio}
        onClose={() => setShowAdd(false)}
        onSaved={async () => {
          await loadTxs();
          onDataChanged();
        }}
      />
    </div>
  );
}
