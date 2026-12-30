import { useCallback, useEffect, useState } from "react";
import { Check, Plus, Search, Star, Trash2 } from "lucide-react";
import { api, type CatalogFund, type WatchlistResponse } from "../lib/api";
import { cn, formatAumShort, formatDate, formatPct, pnlColorClass } from "../lib/format";
import { FreshnessBadge } from "../components/ui/FreshnessBadge";
import { FundAvatar } from "../components/ui/FundAvatar";
import { RiskBar } from "../components/ui/RiskBar";
import { Sparkline } from "../components/ui/Sparkline";

interface WatchlistPageProps {
  onSelectFund: (code: string) => void;
  onWatchlistChanged: (codes: Set<string>) => void;
  compareCodes: string[];
  onToggleCompare: (code: string) => void;
  onGoScreener: () => void;
}

export function WatchlistPage({
  onSelectFund,
  onWatchlistChanged,
  compareCodes,
  onToggleCompare,
  onGoScreener,
}: WatchlistPageProps) {
  const [data, setData] = useState<WatchlistResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [hits, setHits] = useState<CatalogFund[]>([]);
  const [showHits, setShowHits] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const res = await api.getWatchlist();
      setData(res);
      onWatchlistChanged(new Set(res.items.map((x) => x.fund_code)));
    } finally {
      setLoading(false);
    }
  }, [onWatchlistChanged]);

  useEffect(() => {
    void load();
  }, [load]);

  useEffect(() => {
    const q = query.trim();
    if (!q) {
      setHits([]);
      return;
    }
    let alive = true;
    const t = window.setTimeout(() => {
      api
        .searchFunds(q, 8)
        .then((res) => {
          if (alive) setHits(res.funds);
        })
        .catch(() => {
          if (alive) setHits([]);
        });
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [query]);

  const handleAdd = async (code: string) => {
    await api.addWatchlist(code);
    setQuery("");
    setHits([]);
    setShowHits(false);
    await load();
  };

  const handleRemove = async (code: string) => {
    await api.removeWatchlist(code);
    await load();
  };

  const items = data?.items ?? [];
  const s = data?.summary ?? { gainers: 0, losers: 0, flat: 0, avg_ret_1d: 0 };
  const totalMovers = Math.max(1, s.gainers + s.losers + s.flat);
  const gainPct = (s.gainers / totalMovers) * 100;
  const losePct = (s.losers / totalMovers) * 100;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold tracking-tight">İzleme Listesi</h1>
          <p className="text-xs text-[var(--fg-muted)] mt-0.5">
            YAT, BES ve BYF fonlarını takip et · Son veri: {formatDate(data?.as_of_date)}
          </p>
        </div>

        {/* Inline add fund autocomplete */}
        <div className="relative w-full sm:w-[260px]">
          <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
          <input
            className="input pl-9 py-1.5 text-xs"
            placeholder="Fon kodu ekle…"
            value={query}
            onFocus={() => setShowHits(true)}
            onBlur={() => window.setTimeout(() => setShowHits(false), 180)}
            onChange={(e) => {
              setQuery(e.target.value);
              setShowHits(true);
            }}
          />
          {showHits && hits.length > 0 && (
            <div className="absolute left-0 right-0 mt-1 rounded-xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-xl z-20 max-h-60 overflow-y-auto p-1">
              {hits.map((h) => (
                <button
                  key={h.fund_code}
                  type="button"
                  onMouseDown={(e) => e.preventDefault()}
                  onClick={() => void handleAdd(h.fund_code)}
                  className="w-full text-left px-2.5 py-2 rounded-lg hover:bg-[var(--surface-subtle)] flex items-center justify-between gap-2 text-xs cursor-pointer"
                >
                  <div className="min-w-0">
                    <span className="font-mono font-semibold mr-1.5">{h.fund_code}</span>
                    {h.fund_type === "EMK" && (
                      <span className="mr-1 px-1 rounded bg-amber-500/15 text-amber-600 dark:text-amber-300 text-[9.5px] font-semibold">
                        BES
                      </span>
                    )}
                    <span className="text-[var(--fg-muted)] truncate">{h.title}</span>
                  </div>
                  <Plus className="w-3.5 h-3.5 text-[var(--accent)] shrink-0" />
                </button>
              ))}
            </div>
          )}
        </div>
      </div>

      {/* Calm Summary Bar */}
      {items.length > 0 && (
        <div className="card px-5 py-3.5 flex flex-wrap items-center justify-between gap-4 tabular-nums">
          <div className="flex flex-wrap items-center gap-5 text-xs">
            <div>
              <div className="text-[10.5px] text-[var(--fg-subtle)]">İzlenen</div>
              <div className="text-base font-semibold mt-0.5">{items.length} fon</div>
            </div>
            <div className="border-l border-[var(--border)] pl-5">
              <div className="text-[10.5px] text-[var(--fg-subtle)]">Günlük Ortalama</div>
              <div className={cn("text-base font-semibold mt-0.5", pnlColorClass(s.avg_ret_1d))}>
                {formatPct(s.avg_ret_1d)}
              </div>
            </div>
            <div className="border-l border-[var(--border)] pl-5 flex items-center gap-3">
              <span className="text-[var(--positive)] font-medium">{s.gainers} artı</span>
              <span className="text-[var(--negative)] font-medium">{s.losers} eksi</span>
              {s.flat > 0 && <span className="text-[var(--fg-subtle)]">{s.flat} sabit</span>}
            </div>
          </div>

          <div className="w-40 h-1.5 rounded-full overflow-hidden flex bg-[var(--surface-subtle)]">
            {gainPct > 0 && (
              <div
                className="h-full"
                style={{ width: `${gainPct}%`, backgroundColor: "var(--positive)", opacity: 0.8 }}
              />
            )}
            {losePct > 0 && (
              <div
                className="h-full ml-auto"
                style={{ width: `${losePct}%`, backgroundColor: "var(--negative)", opacity: 0.8 }}
              />
            )}
          </div>
        </div>
      )}

      {/* Table or Empty */}
      {loading && items.length === 0 ? (
        <div className="card p-12 text-center text-xs text-[var(--fg-muted)]">
          Takip listesi yükleniyor…
        </div>
      ) : items.length === 0 ? (
        <div className="card p-12 text-center space-y-3">
          <div className="w-11 h-11 rounded-2xl bg-amber-500/12 text-amber-500 mx-auto flex items-center justify-center">
            <Star className="w-5 h-5" />
          </div>
          <h2 className="text-base font-semibold">İzleme listen henüz boş</h2>
          <p className="text-xs text-[var(--fg-muted)] max-w-md mx-auto leading-relaxed">
            Fon Piyasası ekranında, <code>Ctrl+K</code> aramasında veya fon detay sayfasında yıldız
            simgesiyle YAT, BES ve BYF fonlarını ekleyebilirsin.
          </p>
          <div className="pt-1">
            <button type="button" onClick={onGoScreener} className="btn-primary">
              Fon Piyasasına Git
            </button>
          </div>
        </div>
      ) : (
        <div className="card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-[12.5px]">
              <thead className="bg-[var(--surface-subtle)] text-[var(--fg-muted)] text-[10.5px] uppercase tracking-wide">
                <tr>
                  <th className="text-left px-4 py-2.5 font-medium">Fon</th>
                  <th className="text-center px-2 py-2.5 font-medium">Son 1 yıl</th>
                  <th className="text-right px-3 py-2.5 font-medium">1 gün</th>
                  <th className="text-right px-3 py-2.5 font-medium">1 ay</th>
                  <th className="text-right px-3 py-2.5 font-medium">1 yıl</th>
                  <th className="text-right px-3 py-2.5 font-medium">Büyüklük</th>
                  <th className="text-right px-3 py-2.5 font-medium">Risk</th>
                  <th className="w-[72px]" />
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] tabular-nums">
                {items.map((f) => {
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
                            <div className="text-[12.5px] font-medium truncate max-w-[300px]">
                              {f.title}
                            </div>
                            <div className="flex items-center gap-1.5 text-[10.5px] text-[var(--fg-muted)] mt-0.5">
                              <span className="font-mono font-semibold text-[var(--fg)]">
                                {f.fund_code}
                              </span>
                              {f.fund_type === "EMK" && (
                                <span className="px-1 rounded bg-amber-500/15 text-amber-600 dark:text-amber-300 font-semibold text-[9.5px]">
                                  BES
                                </span>
                              )}
                              <span>{f.category_label}</span>
                              <FreshnessBadge
                                latestDate={f.latest_date}
                                marketDate={data?.as_of_date}
                              />
                            </div>
                          </div>
                        </div>
                      </td>
                      <td className="px-2 py-2 text-center">
                        <div className="inline-flex">
                          <Sparkline values={f.sparkline_1y} />
                        </div>
                      </td>
                      <td className={cn("px-3 py-2.5 text-right font-semibold", pnlColorClass(f.ret_1d))}>
                        {formatPct(f.ret_1d)}
                      </td>
                      <td className={cn("px-3 py-2.5 text-right font-medium", pnlColorClass(f.ret_1m))}>
                        {formatPct(f.ret_1m)}
                      </td>
                      <td className={cn("px-3 py-2.5 text-right font-semibold", pnlColorClass(f.ret_1y))}>
                        {formatPct(f.ret_1y)}
                      </td>
                      <td className="px-3 py-2.5 text-right font-medium whitespace-nowrap">
                        {formatAumShort(f.portfolio_size)}
                      </td>
                      <td className="px-3 py-2.5 text-right">
                        <div className="inline-flex justify-end">
                          <RiskBar value={f.risk_value} source={f.risk_source} compact />
                        </div>
                      </td>
                      <td
                        className="px-2.5 py-2.5 text-right whitespace-nowrap"
                        onClick={(e) => e.stopPropagation()}
                      >
                        <div className="inline-flex items-center gap-0.5">
                          <button
                            type="button"
                            onClick={() => onToggleCompare(f.fund_code)}
                            className={cn(
                              "p-1.5 rounded-lg cursor-pointer",
                              compared
                                ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                                : "text-[var(--fg-subtle)] hover:text-[var(--fg)]"
                            )}
                            title={compared ? "Karşılaştırmadan çıkar" : "Karşılaştırmaya ekle"}
                          >
                            {compared ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
                          </button>
                          <button
                            type="button"
                            onClick={() => void handleRemove(f.fund_code)}
                            className="p-1.5 rounded-lg text-[var(--fg-subtle)] hover:text-[var(--negative)] cursor-pointer"
                            title="Takip listesinden çıkar"
                          >
                            <Trash2 className="w-3.5 h-3.5" />
                          </button>
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  );
}
