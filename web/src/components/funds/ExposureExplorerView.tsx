import { useEffect, useState } from "react";
import { Globe, Layers, Loader2, Search, Sparkles, X } from "lucide-react";
import {
  api,
  type ExposureFacetsResponse,
  type FundByExposureItem,
} from "../../lib/api";
import { cn, formatPct, formatTLCompact, pnlColorClass } from "../../lib/format";
import { FundAvatar } from "../ui/FundAvatar";
import { RiskBar } from "../ui/RiskBar";
import { ScoreBadge } from "../ui/ScoreBadge";

interface ExposureExplorerViewProps {
  onSelectFund: (fundCode: string) => void;
}

const MIN_WEIGHTS = [1, 5, 15, 30] as const;

export function ExposureExplorerView({ onSelectFund }: ExposureExplorerViewProps) {
  const [facets, setFacets] = useState<ExposureFacetsResponse | null>(null);
  const [loadingFacets, setLoadingFacets] = useState(true);

  const [sector, setSector] = useState<string>("");
  const [country, setCountry] = useState<string>("");
  const [assetClass, setAssetClass] = useState<string>("");
  const [instrumentInput, setInstrumentInput] = useState<string>("");
  const [instrumentQuery, setInstrumentQuery] = useState<string>("");
  const [minWeight, setMinWeight] = useState<number>(5);

  const [items, setItems] = useState<FundByExposureItem[]>([]);
  const [total, setTotal] = useState<number>(0);
  const [parsedCount, setParsedCount] = useState<number>(0);
  const [loadingResults, setLoadingResults] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoadingFacets(true);
    api
      .getExposureFacets()
      .then((res) => {
        if (!alive) return;
        setFacets(res);
        setParsedCount(res.parsed_funds_count);
      })
      .catch(() => {})
      .finally(() => {
        if (alive) setLoadingFacets(false);
      });
    return () => {
      alive = false;
    };
  }, []);

  useEffect(() => {
    const id = window.setTimeout(() => {
      setInstrumentQuery(instrumentInput.trim());
    }, 220);
    return () => window.clearTimeout(id);
  }, [instrumentInput]);

  useEffect(() => {
    let alive = true;
    setLoadingResults(true);
    api
      .findFundsByExposure({
        sector: sector || undefined,
        country: country || undefined,
        asset_class: assetClass || undefined,
        instrument: instrumentQuery || undefined,
        min_weight_pct: minWeight,
        limit: 60,
      })
      .then((res) => {
        if (!alive) return;
        setItems(res.items);
        setTotal(res.total);
        setParsedCount(res.parsed_funds_count);
      })
      .catch(() => {
        if (alive) {
          setItems([]);
          setTotal(0);
        }
      })
      .finally(() => {
        if (alive) setLoadingResults(false);
      });
    return () => {
      alive = false;
    };
  }, [sector, country, assetClass, instrumentQuery, minWeight]);

  const hasFilter = Boolean(sector || country || assetClass || instrumentQuery);

  const clearAll = () => {
    setSector("");
    setCountry("");
    setAssetClass("");
    setInstrumentInput("");
    setInstrumentQuery("");
  };

  return (
    <div className="space-y-5">
      {/* Filter Card */}
      <div className="card p-5 space-y-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="flex items-center gap-2.5">
            <span className="w-9 h-9 rounded-xl bg-indigo-500/14 text-indigo-500 dark:text-indigo-300 flex items-center justify-center shrink-0">
              <Layers className="w-4 h-4" />
            </span>
            <div>
              <h2 className="text-sm font-semibold tracking-tight">
                Sektör, Ülke & İçerik Bazlı Fon Keşfi
              </h2>
              <p className="text-xs text-[var(--fg-muted)] mt-0.5">
                Ayrıştırılmış KAP portföy raporları üzerinde fon-içi-fon dolaylı ağırlıkları dahil arama
              </p>
            </div>
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] px-2.5 py-1 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)] tabular-nums">
              <strong className="text-[var(--fg)]">{parsedCount}</strong> fonun içeriği tarandı
            </span>
            {hasFilter && (
              <button
                type="button"
                onClick={clearAll}
                className="btn-ghost py-1 px-2.5 text-xs"
              >
                <X className="w-3.5 h-3.5" />
                Temizle
              </button>
            )}
          </div>
        </div>

        {/* Instrument Search + Minimum Weight */}
        <div className="flex flex-wrap items-center gap-3">
          <div className="relative flex-1 min-w-[230px]">
            <Search className="w-4 h-4 text-[var(--fg-subtle)] absolute left-3.5 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              type="text"
              value={instrumentInput}
              onChange={(e) => setInstrumentInput(e.target.value)}
              placeholder="Hisse, ETF, Eurobond veya ISIN ara (ör. NVDA, GE, ANT, THYAO)…"
              className="input pl-10 pr-8 text-xs w-full"
            />
            {instrumentInput && (
              <button
                type="button"
                onClick={() => {
                  setInstrumentInput("");
                  setInstrumentQuery("");
                }}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 text-[var(--fg-subtle)] hover:text-[var(--fg)] cursor-pointer"
              >
                <X className="w-3.5 h-3.5" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <span className="text-[11px] text-[var(--fg-muted)] whitespace-nowrap">
              En az ağırlık:
            </span>
            <div className="seg-group">
              {MIN_WEIGHTS.map((w) => (
                <button
                  key={w}
                  type="button"
                  onClick={() => setMinWeight(w)}
                  className={cn(
                    "seg-btn px-2.5 text-[11px] tabular-nums",
                    minWeight === w && "seg-btn-active"
                  )}
                >
                  ≥%{w}
                </button>
              ))}
            </div>
          </div>
        </div>

        {/* Facet Chips */}
        {loadingFacets ? (
          <div className="py-3 flex items-center gap-2 text-xs text-[var(--fg-muted)]">
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
            Sektör ve ülke etiketleri yükleniyor…
          </div>
        ) : (
          <div className="space-y-3 pt-1">
            {/* Sectors */}
            {(facets?.sectors.length ?? 0) > 0 && (
              <div className="space-y-1.5">
                <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                  Sektör & Tema
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {facets!.sectors.slice(0, 18).map((s) => {
                    const active = sector === s.label;
                    return (
                      <button
                        key={s.label}
                        type="button"
                        onClick={() => setSector(active ? "" : s.label)}
                        className={cn(
                          "px-2.5 py-1 rounded-full text-[11.5px] border transition-colors cursor-pointer inline-flex items-center gap-1.5",
                          active
                            ? "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)] font-semibold"
                            : "border-[var(--border)] bg-[var(--surface-subtle)]/50 text-[var(--fg-muted)] hover:text-[var(--fg)] hover:border-[var(--border-strong)]"
                        )}
                      >
                        <span>{s.label}</span>
                        <span className="text-[10px] opacity-70 tabular-nums">{s.fund_count}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            )}

            {/* Countries + Asset Classes */}
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-3 pt-1">
              {(facets?.countries.length ?? 0) > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)] flex items-center gap-1">
                    <Globe className="w-3 h-3" />
                    Ülke
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {facets!.countries.slice(0, 12).map((c) => {
                      const active = country === c.code;
                      return (
                        <button
                          key={c.code}
                          type="button"
                          onClick={() => setCountry(active ? "" : c.code)}
                          className={cn(
                            "px-2.5 py-1 rounded-full text-[11px] border transition-colors cursor-pointer inline-flex items-center gap-1.5",
                            active
                              ? "border-teal-500 bg-teal-500/14 text-teal-600 dark:text-teal-300 font-semibold"
                              : "border-[var(--border)] bg-[var(--surface-subtle)]/50 text-[var(--fg-muted)] hover:text-[var(--fg)]"
                          )}
                        >
                          <span>{c.label}</span>
                          <span className="text-[10px] opacity-70 tabular-nums">{c.fund_count}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}

              {(facets?.asset_classes.length ?? 0) > 0 && (
                <div className="space-y-1.5">
                  <div className="text-[10.5px] font-semibold uppercase tracking-wider text-[var(--fg-subtle)]">
                    Varlık Türü
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {facets!.asset_classes.slice(0, 12).map((ac) => {
                      const active = assetClass === ac.key;
                      return (
                        <button
                          key={ac.key}
                          type="button"
                          onClick={() => setAssetClass(active ? "" : ac.key)}
                          className={cn(
                            "px-2.5 py-1 rounded-full text-[11px] border transition-colors cursor-pointer inline-flex items-center gap-1.5",
                            active
                              ? "border-sky-500 bg-sky-500/14 text-sky-600 dark:text-sky-300 font-semibold"
                              : "border-[var(--border)] bg-[var(--surface-subtle)]/50 text-[var(--fg-muted)] hover:text-[var(--fg)]"
                          )}
                        >
                          <span>{ac.label}</span>
                          <span className="text-[10px] opacity-70 tabular-nums">{ac.fund_count}</span>
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          </div>
        )}
      </div>

      {/* Results Table */}
      <div className="card overflow-hidden">
        <div className="px-5 py-3.5 border-b border-[var(--border)] flex items-center justify-between gap-2">
          <div className="text-xs font-semibold text-[var(--fg)] tabular-nums">
            {loadingResults
              ? "Taranıyor…"
              : hasFilter
                ? `${total} eşleşen fon bulundu`
                : `Ayrıştırılmış Fonlar (${total})`}
          </div>
          <div className="text-[11px] text-[var(--fg-muted)]">
            Ağırlığa göre sıralı · Arka plan PDF taraması ilerledikçe kapsam otomatik büyür
          </div>
        </div>

        {loadingResults ? (
          <div className="py-12 flex items-center justify-center gap-2 text-xs text-[var(--fg-muted)]">
            <Loader2 className="w-4 h-4 animate-spin" />
            Fon içerikleri hesaplanıyor…
          </div>
        ) : items.length === 0 ? (
          <div className="py-12 px-6 text-center space-y-2">
            <p className="text-sm font-medium text-[var(--fg)]">
              Seçili kriterlere uyan fon bulunamadı
            </p>
            <p className="text-xs text-[var(--fg-muted)]">
              Minimum ağırlığı düşürmeyi veya farklı bir sektör / enstrüman seçmeyi deneyebilirsin.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs tabular-nums">
              <thead className="bg-[var(--surface-subtle)]/70 text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider">
                <tr>
                  <th className="text-left px-5 py-2.5 font-medium">Fon</th>
                  <th className="text-left px-3 py-2.5 font-medium">Yoğunlaşma</th>
                  <th className="text-left px-3 py-2.5 font-medium hidden md:table-cell">
                    Öne Çıkan Sektörler
                  </th>
                  <th className="text-right px-3 py-2.5 font-medium">1Y Getiri</th>
                  <th className="text-right px-3 py-2.5 font-medium hidden sm:table-cell">Büyüklük</th>
                  <th className="text-center px-3 py-2.5 font-medium hidden lg:table-cell">Risk</th>
                  <th className="text-right px-5 py-2.5 font-medium">Skor</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)]">
                {items.map((f) => (
                  <tr
                    key={f.fund_code}
                    onClick={() => onSelectFund(f.fund_code)}
                    className="hover:bg-[var(--surface-hover)]/75 cursor-pointer transition-colors"
                  >
                    <td className="px-5 py-3">
                      <div className="flex items-center gap-2.5 min-w-[200px] max-w-[300px]">
                        <FundAvatar code={f.fund_code} category={f.category} size="sm" />
                        <div className="min-w-0">
                          <div className="flex items-center gap-1.5">
                            <span className="font-mono font-bold text-[var(--fg)]">
                              {f.fund_code}
                            </span>
                            {f.has_lookthrough && (
                              <span
                                className="inline-flex items-center gap-0.5 text-[9.5px] px-1.5 py-0.2 rounded-full bg-teal-500/14 text-teal-600 dark:text-teal-300 font-semibold"
                                title={`${f.lookthrough_count} alt fonun içeriği dolaylı olarak dahil edildi`}
                              >
                                <Sparkles className="w-2.5 h-2.5" />
                                Dolaylı X-Ray
                              </span>
                            )}
                          </div>
                          <div className="text-[11px] text-[var(--fg-muted)] truncate">
                            {f.title}
                          </div>
                        </div>
                      </div>
                    </td>

                    <td className="px-3 py-3 min-w-[175px]">
                      <div className="space-y-1">
                        <div className="flex items-center justify-between gap-2">
                          <span className="font-mono font-bold text-[var(--accent)]">
                            {formatPct(f.exposure_pct, false)}
                          </span>
                          <span className="text-[10.5px] text-[var(--fg-muted)] truncate max-w-[130px]">
                            {f.match_summary}
                          </span>
                        </div>
                        <div className="h-1.5 w-full rounded-full bg-[var(--surface-subtle)] overflow-hidden">
                          <div
                            className="h-full rounded-full bg-[var(--accent)]"
                            style={{ width: `${Math.min(100, Math.max(3, f.exposure_pct))}%` }}
                          />
                        </div>
                      </div>
                    </td>

                    <td className="px-3 py-3 hidden md:table-cell">
                      <div className="flex flex-wrap gap-1 max-w-[260px]">
                        {f.top_sectors.map((ts) => (
                          <span
                            key={ts.label}
                            className="text-[10.5px] px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)]"
                          >
                            {ts.label} <span className="text-[var(--fg)] font-mono">%{ts.pct.toFixed(0)}</span>
                          </span>
                        ))}
                      </div>
                    </td>

                    <td className={cn("px-3 py-3 text-right font-semibold", pnlColorClass(f.ret_1y))}>
                      {f.ret_1y != null ? formatPct(f.ret_1y, true) : "—"}
                    </td>

                    <td className="px-3 py-3 text-right text-[var(--fg-muted)] hidden sm:table-cell">
                      {f.portfolio_size != null ? formatTLCompact(f.portfolio_size, false) : "—"}
                    </td>

                    <td className="px-3 py-3 hidden lg:table-cell">
                      <div className="flex justify-center">
                        <RiskBar value={f.risk_value} />
                      </div>
                    </td>

                    <td className="px-5 py-3 text-right">
                      <div className="flex justify-end">
                        <ScoreBadge score={f.score} />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
