import { useEffect, useState } from "react";
import { Plus, Trash2, X } from "lucide-react";
import { api, type IpsResponse, type Portfolio, type TaxOverride } from "../lib/api";
import { cn, formatPct, formatTL } from "../lib/format";

interface PortfolioSettingsDrawerProps {
  open: boolean;
  portfolio: Portfolio | null;
  privacyMode: boolean;
  onClose: () => void;
  onUpdated: (newName?: string) => void;
}

const RULE_LABELS: Record<string, string> = {
  max_single_fund_pct: "Tek fon tavanı (%)",
  max_founder_pct: "Kurucu (PYŞ) tavanı (%)",
  max_single_stock_pct: "Tek hisse tavanı (%)",
  max_ter_pct: "Ağırlıklı TER tavanı (%)",
};

export function PortfolioSettingsDrawer({
  open,
  portfolio,
  privacyMode,
  onClose,
  onUpdated,
}: PortfolioSettingsDrawerProps) {
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [metaMsg, setMetaMsg] = useState<string | null>(null);
  const [savingMeta, setSavingMeta] = useState(false);

  const [ips, setIps] = useState<IpsResponse | null>(null);
  const [ruleType, setRuleType] = useState("max_single_fund_pct");
  const [targetKey, setTargetKey] = useState("");
  const [maxPct, setMaxPct] = useState("25");

  const [overrides, setOverrides] = useState<TaxOverride[]>([]);
  const [ovrFund, setOvrFund] = useState("");
  const [ovrRate, setOvrRate] = useState("");
  const [ovrReason, setOvrReason] = useState("");

  const loadPortfolioDetails = async (pf: Portfolio) => {
    const [ipsRes, taxRes] = await Promise.all([
      api.getIps(pf.name, false),
      api.getTax(pf.name),
    ]);
    setIps(ipsRes);
    setOverrides(taxRes.overrides.filter((o) => o.portfolio_id === pf.id));
  };

  useEffect(() => {
    if (!open || !portfolio) return;
    setName(portfolio.name);
    setDescription(portfolio.description ?? "");
    setMetaMsg(null);
    void loadPortfolioDetails(portfolio);
  }, [open, portfolio]);

  useEffect(() => {
    if (!open) return;
    const onEsc = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onEsc);
    return () => window.removeEventListener("keydown", onEsc);
  }, [open, onClose]);

  if (!open || !portfolio) return null;

  const saveMeta = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSavingMeta(true);
    setMetaMsg(null);
    try {
      const updated = await api.updatePortfolio(portfolio.id, {
        name: name.trim(),
        description: description.trim(),
      });
      setMetaMsg("Portföy bilgileri güncellendi.");
      onUpdated(updated.name);
    } catch (err) {
      setMetaMsg(err instanceof Error ? err.message : "Güncellenemedi");
    } finally {
      setSavingMeta(false);
    }
  };

  const addIps = async (e: React.FormEvent) => {
    e.preventDefault();
    await api.upsertIps({
      portfolio: portfolio.name,
      rule_type: ruleType,
      target_key: targetKey.trim(),
      max_pct: maxPct === "" ? null : Number(maxPct),
    });
    setTargetKey("");
    await loadPortfolioDetails(portfolio);
    onUpdated();
  };

  const addOverride = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ovrFund.trim() || ovrRate === "") return;
    await api.setTaxOverride({
      fund_code: ovrFund.trim().toUpperCase(),
      tax_rate_pct: Number(ovrRate),
      portfolio: portfolio.name,
      reason: ovrReason.trim(),
    });
    setOvrFund("");
    setOvrRate("");
    setOvrReason("");
    await loadPortfolioDetails(portfolio);
    onUpdated();
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/35" onClick={onClose}>
      <div
        className="w-full max-w-lg bg-[var(--surface)] h-full border-l border-[var(--border)] flex flex-col shadow-2xl"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between p-5 border-b border-[var(--border)]">
          <div>
            <h2 className="text-base font-semibold">{portfolio.name} — Portföy Ayarları</h2>
            <p className="text-xs text-[var(--fg-muted)] mt-0.5">
              Bu değişiklikler yalnızca seçili portföyü etkiler
            </p>
          </div>
          <button type="button" onClick={onClose} className="btn-ghost p-1.5" aria-label="Kapat">
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-6">
          {/* General Info */}
          <form onSubmit={saveMeta} className="space-y-3">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
              Genel Bilgiler
            </h3>
            <div>
              <label className="block text-xs font-medium mb-1">Portföy Adı</label>
              <input
                className="input"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
              />
            </div>
            <div>
              <label className="block text-xs font-medium mb-1">Açıklama</label>
              <input
                className="input"
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder="Yatırım amacı veya strateji notu"
              />
            </div>
            <div className="flex items-center gap-2">
              <button type="submit" disabled={savingMeta} className="btn-primary py-1.5 text-xs">
                {savingMeta ? "Kaydediliyor…" : "Bilgileri Kaydet"}
              </button>
              {metaMsg && <span className="text-xs text-[var(--fg-muted)]">{metaMsg}</span>}
            </div>
          </form>

          {/* Portfolio IPS Limits */}
          <div className="space-y-3 pt-4 border-t border-[var(--border)]">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
                Portföy Limitleri (IPS)
              </h3>
              {ips?.compliance && ips.rules.length > 0 && (
                <span
                  className={cn(
                    "text-[11px] font-medium px-2 py-0.5 rounded-full",
                    ips.compliance.all_compliant
                      ? "bg-emerald-500/10 text-[var(--positive)]"
                      : "bg-red-500/10 text-[var(--negative)]"
                  )}
                >
                  {ips.compliance.all_compliant
                    ? "Uygun"
                    : `${ips.compliance.breaches} limit ihlali`}
                </span>
              )}
            </div>

            <form onSubmit={addIps} className="grid grid-cols-12 gap-2 items-end">
              <div className="col-span-6">
                <select
                  className="input text-xs"
                  value={ruleType}
                  onChange={(e) => setRuleType(e.target.value)}
                >
                  {Object.entries(RULE_LABELS).map(([k, lbl]) => (
                    <option key={k} value={k}>
                      {lbl}
                    </option>
                  ))}
                </select>
              </div>
              <div className="col-span-3">
                <input
                  type="number"
                  step="0.5"
                  className="input text-xs tabular-nums"
                  placeholder="Maks %"
                  value={maxPct}
                  onChange={(e) => setMaxPct(e.target.value)}
                />
              </div>
              <div className="col-span-3">
                <button type="submit" className="btn-primary w-full justify-center py-1.5 text-xs">
                  <Plus className="w-3.5 h-3.5" />
                  Ekle
                </button>
              </div>
            </form>

            <div className="divide-y divide-[var(--border)] border border-[var(--border)] rounded-xl overflow-hidden">
              {(ips?.rules.length ?? 0) === 0 ? (
                <div className="p-4 text-xs text-center text-[var(--fg-muted)]">
                  Bu portföye özel limit tanımlı değil.
                </div>
              ) : (
                ips!.rules.map((r) => {
                  const chk = ips?.compliance?.checks?.find(
                    (c) =>
                      c.rule_id === r.id ||
                      (c.rule_type === r.rule_type && c.target_key === r.target_key)
                  );
                  const currentVal = chk?.current_pct ?? chk?.actual_pct ?? null;
                  return (
                    <div
                      key={r.id}
                      className="px-3.5 py-2.5 flex items-center justify-between gap-2 text-xs"
                    >
                      <div>
                        <div className="font-medium">
                          {RULE_LABELS[r.rule_type] ?? r.rule_type}
                        </div>
                        <div className="text-[11px] text-[var(--fg-muted)] tabular-nums">
                          Tavan: ≤ %{r.max_pct}
                          {currentVal !== null ? ` · Mevcut: %${currentVal.toFixed(2)}` : ""}
                          {chk?.rebalance_tl
                            ? ` · Dengele: ${formatTL(chk.rebalance_tl, privacyMode)}`
                            : ""}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        {chk && (
                          <span
                            className={cn(
                              "px-2 py-0.5 rounded-full text-[10px] font-medium",
                              chk.status === "ok"
                                ? "bg-emerald-500/10 text-[var(--positive)]"
                                : "bg-red-500/10 text-[var(--negative)]"
                            )}
                          >
                            {chk.status === "ok" ? "Uygun" : "İhlal"}
                          </span>
                        )}
                        <button
                          type="button"
                          onClick={() =>
                            void api
                              .deleteIps(r.id)
                              .then(() => loadPortfolioDetails(portfolio))
                              .then(() => onUpdated())
                          }
                          className="text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    </div>
                  );
                })
              )}
            </div>
          </div>

          {/* Portfolio-specific stopaj overrides */}
          <div className="space-y-3 pt-4 border-t border-[var(--border)]">
            <h3 className="text-xs font-semibold uppercase tracking-wider text-[var(--fg-muted)]">
              Bu Portföye Özel Stopaj Override&apos;ları
            </h3>
            <form onSubmit={addOverride} className="grid grid-cols-12 gap-2">
              <input
                className="input text-xs uppercase col-span-3"
                placeholder="Kod"
                value={ovrFund}
                onChange={(e) => setOvrFund(e.target.value)}
                required
              />
              <input
                type="number"
                step="0.5"
                min="0"
                max="100"
                className="input text-xs col-span-3"
                placeholder="%"
                value={ovrRate}
                onChange={(e) => setOvrRate(e.target.value)}
                required
              />
              <input
                className="input text-xs col-span-4"
                placeholder="Gerekçe"
                value={ovrReason}
                onChange={(e) => setOvrReason(e.target.value)}
              />
              <button type="submit" className="btn-ghost justify-center text-xs col-span-2 px-1">
                Kaydet
              </button>
            </form>
            {overrides.length > 0 && (
              <div className="divide-y divide-[var(--border)] border border-[var(--border)] rounded-xl overflow-hidden text-xs">
                {overrides.map((o) => (
                  <div key={o.fund_code} className="px-3.5 py-2 flex items-center justify-between">
                    <span>
                      <b>{o.fund_code}</b> — {formatPct(o.tax_rate_pct, false)}{" "}
                      <span className="text-[var(--fg-muted)]">{o.reason}</span>
                    </span>
                    <button
                      type="button"
                      onClick={() =>
                        void api
                          .setTaxOverride({
                            fund_code: o.fund_code,
                            tax_rate_pct: null,
                            portfolio: portfolio.name,
                          })
                          .then(() => loadPortfolioDetails(portfolio))
                          .then(() => onUpdated())
                      }
                      className="text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
