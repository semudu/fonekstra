import { useEffect, useMemo, useRef, useState } from "react";
import { Clock, Layers, Search, Sparkles, Star, TrendingUp, X } from "lucide-react";
import {
  api,
  type CatalogFund,
  type FundByExposureItem,
  type InstrumentSearchItem,
  type ScreenerFund,
} from "../lib/api";
import { cn, formatPct, pnlColorClass } from "../lib/format";
import { FundAvatar } from "./ui/FundAvatar";

const RECENT_KEY = "fonekstra_recent_funds";

interface RecentFund {
  fund_code: string;
  title: string;
  category?: string;
  category_label?: string;
}

interface CommandPaletteProps {
  open: boolean;
  onClose: () => void;
  onSelectFund: (code: string) => void;
  onSelectInstrument?: (key: string) => void;
  watchlistCodes: Set<string>;
  onToggleWatchlist: (code: string) => void;
}

type UnifiedItem =
  | {
      kind: "fund";
      id: string;
      fund_code: string;
      title: string;
      fund_type?: string;
      category?: string;
      category_label?: string;
      ret_1y?: number | null;
      exact?: boolean;
      isRecent?: boolean;
    }
  | {
      kind: "instrument";
      id: string;
      inst: InstrumentSearchItem;
      exact?: boolean;
    }
  | {
      kind: "holder";
      id: string;
      holder: FundByExposureItem;
    };

interface ResultSection {
  key: string;
  title: string;
  icon?: "layers" | "holders" | "trending" | "recent";
  items: UnifiedItem[];
}

function readRecent(): RecentFund[] {
  try {
    const raw = localStorage.getItem(RECENT_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed.slice(0, 5) : [];
  } catch {
    return [];
  }
}

function saveRecent(item: RecentFund): void {
  try {
    const prev = readRecent().filter((x) => x.fund_code !== item.fund_code);
    localStorage.setItem(RECENT_KEY, JSON.stringify([item, ...prev].slice(0, 5)));
  } catch {
    // ignore storage errors
  }
}

export function CommandPalette({
  open,
  onClose,
  onSelectFund,
  onSelectInstrument,
  watchlistCodes,
  onToggleWatchlist,
}: CommandPaletteProps) {
  const [query, setQuery] = useState("");
  const [fundResults, setFundResults] = useState<CatalogFund[]>([]);
  const [instResults, setInstResults] = useState<InstrumentSearchItem[]>([]);
  const [holderResults, setHolderResults] = useState<FundByExposureItem[]>([]);
  const [popular, setPopular] = useState<ScreenerFund[]>([]);
  const [recent, setRecent] = useState<RecentFund[]>([]);
  const [activeIdx, setActiveIdx] = useState(0);
  const [loading, setLoading] = useState(false);
  const [holdersLoading, setHoldersLoading] = useState(false);
  const inputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setRecent(readRecent());
    setQuery("");
    setFundResults([]);
    setInstResults([]);
    setHolderResults([]);
    setActiveIdx(0);
    window.setTimeout(() => inputRef.current?.focus(), 20);
    if (popular.length === 0) {
      api
        .screenFunds({
          scope: "ALL",
          sort_by: "person_count",
          sort_desc: true,
          limit: 6,
          include_sparkline: false,
        })
        .then((res) => setPopular(res.items))
        .catch(() => {});
    }
  }, [open, popular.length]);

  useEffect(() => {
    if (!open) return;
    const q = query.trim();
    if (!q) {
      setFundResults([]);
      setInstResults([]);
      setHolderResults([]);
      setLoading(false);
      setHoldersLoading(false);
      return;
    }
    let alive = true;
    setLoading(true);
    setHoldersLoading(q.length >= 2);
    setHolderResults([]);
    const t = window.setTimeout(() => {
      // Fon içeriği araması uzun sürebilir; fon ve enstrüman sonuçlarını bekletmez.
      if (q.length >= 2) {
        api
          .findFundsByExposure({ instrument: q, min_weight_pct: 0.1, limit: 6 })
          .catch(() => ({ items: [] as FundByExposureItem[], total: 0, parsed_funds_count: 0 }))
          .then((hRes) => {
            if (!alive) return;
            setHolderResults(hRes.items);
            setHoldersLoading(false);
          });
      }
      Promise.all([
        api.searchFunds(q, 8).catch(() => ({ funds: [] as CatalogFund[], count: 0 })),
        onSelectInstrument
          ? api
              .searchInstruments({ q, limit: 6 })
              .catch(() => ({ items: [] as InstrumentSearchItem[], count: 0 }))
          : Promise.resolve({ items: [] as InstrumentSearchItem[], count: 0 }),
      ])
        .then(([fRes, iRes]) => {
          if (!alive) return;
          setFundResults(fRes.funds);
          setInstResults(iRes.items);
          setActiveIdx(0);
        })
        .finally(() => {
          if (alive) setLoading(false);
        });
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [open, query, onSelectInstrument]);

  const sections = useMemo<ResultSection[]>(() => {
    const q = query.trim();
    if (!q) {
      const out: ResultSection[] = [];
      if (recent.length > 0) {
        out.push({
          key: "recent",
          title: "Son Görüntülenenler",
          icon: "recent",
          items: recent.map((r) => ({
            kind: "fund",
            id: `recent-${r.fund_code}`,
            fund_code: r.fund_code,
            title: r.title,
            category: r.category,
            category_label: r.category_label,
            isRecent: true,
          })),
        });
      }
      if (popular.length > 0) {
        out.push({
          key: "popular",
          title: "Öne Çıkan Fonlar",
          icon: "trending",
          items: popular.map((p) => ({
            kind: "fund",
            id: `pop-${p.fund_code}`,
            fund_code: p.fund_code,
            title: p.title,
            fund_type: p.fund_type,
            category: p.category,
            category_label: p.category_label,
            ret_1y: p.ret_1y,
          })),
        });
      }
      return out;
    }

    const qUp = q.toUpperCase();
    const fundCodesSet = new Set(fundResults.map((f) => f.fund_code.toUpperCase()));

    // Filter out domestic fund duplicates from instrument list when the exact fund is already in fundResults
    const cleanInsts = instResults.filter(
      (i) => !(i.linked_fund_code && fundCodesSet.has(i.linked_fund_code.toUpperCase()))
    );

    const exactFund = fundResults.find((f) => f.fund_code.toUpperCase() === qUp);
    const exactInst = cleanInsts.find(
      (i) =>
        i.display_ticker.toUpperCase() === qUp ||
        (i.isin && i.isin.toUpperCase() === qUp) ||
        i.canonical_key.toUpperCase() === qUp
    );

    // Determine primary intent: exact fund match > exact instrument match > non-empty funds vs instruments
    const instrumentPrimary = Boolean(
      !exactFund &&
        (exactInst ||
          (cleanInsts.length > 0 &&
            (fundResults.length === 0 ||
              cleanInsts[0].name.toUpperCase().startsWith(qUp) ||
              cleanInsts[0].display_ticker.toUpperCase().startsWith(qUp))))
    );

    // Holders excluding the exact fund itself (e.g. searching PKT shows PKT first, then YHK holding PKT!)
    const filteredHolders = holderResults.filter(
      (h) => h.fund_code.toUpperCase() !== qUp
    );

    const fundItems: UnifiedItem[] = fundResults.map((f) => ({
      kind: "fund",
      id: `fund-${f.fund_code}`,
      fund_code: f.fund_code,
      title: f.title,
      fund_type: f.fund_type,
      exact: f.fund_code.toUpperCase() === qUp,
    }));

    const instItems: UnifiedItem[] = cleanInsts.map((inst) => ({
      kind: "instrument",
      id: `inst-${inst.canonical_key}`,
      inst,
      exact:
        inst.display_ticker.toUpperCase() === qUp ||
        (inst.isin != null && inst.isin.toUpperCase() === qUp),
    }));

    const holderItems: UnifiedItem[] = filteredHolders.map((h) => ({
      kind: "holder",
      id: `holder-${h.fund_code}`,
      holder: h,
    }));

    const out: ResultSection[] = [];
    if (instrumentPrimary) {
      if (instItems.length > 0 && onSelectInstrument) {
        out.push({ key: "insts", title: "Enstrümanlar", icon: "layers", items: instItems });
      }
      if (holderItems.length > 0) {
        out.push({
          key: "holders",
          title: `"${qUp}" Taşıyan Fonlar`,
          icon: "holders",
          items: holderItems,
        });
      }
      const holderCodes = new Set(filteredHolders.map((h) => h.fund_code.toUpperCase()));
      const extraFunds = fundItems.filter(
        (x) => x.kind === "fund" && !holderCodes.has(x.fund_code.toUpperCase())
      );
      if (extraFunds.length > 0) {
        out.push({ key: "funds", title: "Eşleşen Fonlar", items: extraFunds });
      }
    } else {
      if (fundItems.length > 0) {
        out.push({ key: "funds", title: "Fonlar", items: fundItems });
      }
      if (holderItems.length > 0) {
        out.push({
          key: "holders",
          title: exactFund ? `${exactFund.fund_code} Fonunu İçeren Fonlar` : `"${qUp}" İçeren Fonlar`,
          icon: "holders",
          items: holderItems,
        });
      }
      if (instItems.length > 0 && onSelectInstrument) {
        out.push({ key: "insts", title: "İlgili Enstrümanlar", icon: "layers", items: instItems });
      }
    }
    return out;
  }, [query, recent, popular, fundResults, instResults, holderResults, onSelectInstrument]);

  const flatItems = useMemo(() => sections.flatMap((s) => s.items), [sections]);

  const activateItem = (item: UnifiedItem) => {
    if (item.kind === "fund") {
      saveRecent({
        fund_code: item.fund_code,
        title: item.title,
        category: item.category,
        category_label: item.category_label,
      });
      onClose();
      onSelectFund(item.fund_code);
    } else if (item.kind === "holder") {
      saveRecent({
        fund_code: item.holder.fund_code,
        title: item.holder.title,
        category: item.holder.category,
        category_label: item.holder.category_label,
      });
      onClose();
      onSelectFund(item.holder.fund_code);
    } else if (item.kind === "instrument" && onSelectInstrument) {
      onClose();
      onSelectInstrument(item.inst.canonical_key);
    }
  };

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault();
        onClose();
      } else if (e.key === "ArrowDown") {
        e.preventDefault();
        setActiveIdx((i) => (flatItems.length ? (i + 1) % flatItems.length : 0));
      } else if (e.key === "ArrowUp") {
        e.preventDefault();
        setActiveIdx((i) => (flatItems.length ? (i - 1 + flatItems.length) % flatItems.length : 0));
      } else if (e.key === "Enter" && flatItems[activeIdx]) {
        e.preventDefault();
        activateItem(flatItems[activeIdx]);
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  });

  if (!open) return null;

  const isSearch = query.trim().length > 0;
  let runningIdx = 0;

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center bg-black/50 backdrop-blur-[2px] pt-[11vh] px-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl rounded-2xl border border-[var(--border-strong)] bg-[var(--surface-elevated)] shadow-2xl overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-center gap-2.5 px-4 py-3 border-b border-[var(--border)]">
          <Search className="w-4 h-4 text-[var(--fg-muted)] shrink-0" />
          <input
            ref={inputRef}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Fon, hisse, ETF, Eurobond veya ISIN ara… (örn. AFT, NVDA, GE, TRT270127T15)"
            className="flex-1 bg-transparent text-sm outline-none text-[var(--fg)] placeholder:text-[var(--fg-subtle)]"
          />
          <button
            type="button"
            onClick={onClose}
            className="text-[11px] px-2 py-0.5 rounded-md border border-[var(--border)] text-[var(--fg-muted)] hover:text-[var(--fg)] cursor-pointer inline-flex items-center gap-1"
          >
            <X className="w-3 h-3" />
            Kapat
          </button>
        </div>

        <div className="max-h-[60vh] overflow-y-auto p-2 space-y-2.5">
          {isSearch && !loading && holdersLoading && sections.length > 0 && (
            <div className="px-3 text-[10.5px] text-[var(--fg-subtle)]">İçeren fonlar aranıyor…</div>
          )}
          {isSearch && (loading || (holdersLoading && sections.length === 0)) ? (
            <div className="py-10 text-center text-xs text-[var(--fg-muted)]">Aranıyor…</div>
          ) : sections.length === 0 ? (
            <div className="py-10 text-center text-xs text-[var(--fg-muted)]">
              &ldquo;{query}&rdquo; ile eşleşen fon veya enstrüman bulunamadı.
            </div>
          ) : (
            sections.map((sec) => (
              <div key={sec.key} className="space-y-0.5">
                <div className="flex items-center justify-between px-3 py-1">
                  <span className="inline-flex items-center gap-1.5 text-[10.5px] font-semibold uppercase tracking-wide text-[var(--fg-subtle)]">
                    {sec.icon === "layers" && <Layers className="w-3 h-3 text-[var(--accent)]" />}
                    {sec.icon === "holders" && <Sparkles className="w-3 h-3 text-teal-500" />}
                    {sec.icon === "trending" && <TrendingUp className="w-3 h-3" />}
                    {sec.title}
                  </span>
                  {sec.key === "recent" && (
                    <button
                      type="button"
                      onClick={() => {
                        localStorage.removeItem(RECENT_KEY);
                        setRecent([]);
                      }}
                      className="text-[10.5px] text-[var(--fg-subtle)] hover:text-[var(--fg)] cursor-pointer"
                    >
                      Temizle
                    </button>
                  )}
                </div>

                {sec.items.map((item) => {
                  const idx = runningIdx++;
                  const active = idx === activeIdx;

                  if (item.kind === "instrument") {
                    const inst = item.inst;
                    return (
                      <div
                        key={item.id}
                        role="option"
                        aria-selected={active}
                        onMouseEnter={() => setActiveIdx(idx)}
                        onClick={() => activateItem(item)}
                        className={cn(
                          "flex items-center justify-between gap-3 px-3 py-2.5 rounded-xl cursor-pointer transition-colors",
                          active ? "bg-[var(--accent-soft)]" : "hover:bg-[var(--surface-subtle)]"
                        )}
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-mono text-xs font-bold text-[var(--accent)] shrink-0">
                              {inst.display_ticker}
                            </span>
                            <span className="text-[13px] font-medium truncate text-[var(--fg)]">
                              {inst.name}
                            </span>
                            {item.exact && (
                              <span className="text-[9.5px] px-1.5 py-0.2 rounded-full bg-[var(--accent)]/15 text-[var(--accent)] font-semibold shrink-0">
                                Tam eşleşme
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-2 text-[11px] text-[var(--fg-muted)] mt-0.5 truncate">
                            {inst.isin && <span className="font-mono">{inst.isin}</span>}
                            {inst.sector_tr && <span>· {inst.sector_tr}</span>}
                            {inst.security_type && <span>· {inst.security_type}</span>}
                          </div>
                        </div>
                        <span className="shrink-0 text-[11px] font-semibold px-2 py-0.5 rounded-full bg-[var(--surface-subtle)] text-[var(--fg)] tabular-nums">
                          {inst.fund_count} fonda
                        </span>
                      </div>
                    );
                  }

                  if (item.kind === "holder") {
                    const h = item.holder;
                    return (
                      <div
                        key={item.id}
                        role="option"
                        aria-selected={active}
                        onMouseEnter={() => setActiveIdx(idx)}
                        onClick={() => activateItem(item)}
                        className={cn(
                          "flex items-center justify-between gap-3 px-3 py-2 rounded-xl cursor-pointer transition-colors",
                          active ? "bg-[var(--accent-soft)]" : "hover:bg-[var(--surface-subtle)]"
                        )}
                      >
                        <div className="flex items-center gap-2.5 min-w-0">
                          <FundAvatar code={h.fund_code} category={h.category} size="sm" />
                          <div className="min-w-0">
                            <div className="flex items-center gap-1.5">
                              <span className="font-mono text-xs font-bold text-[var(--fg)]">
                                {h.fund_code}
                              </span>
                              <span className="text-xs text-[var(--fg-muted)] truncate">
                                {h.title}
                              </span>
                            </div>
                            <div className="text-[10.5px] text-[var(--fg-subtle)] truncate">
                              {h.match_summary}
                            </div>
                          </div>
                        </div>
                        <span className="shrink-0 font-mono text-xs font-bold px-2 py-0.5 rounded-full bg-teal-500/12 text-teal-600 dark:text-teal-300 tabular-nums">
                          %{h.exposure_pct.toFixed(1).replace(".", ",")}
                        </span>
                      </div>
                    );
                  }

                  // Regular fund row
                  const starred = watchlistCodes.has(item.fund_code);
                  return (
                    <div
                      key={item.id}
                      role="option"
                      aria-selected={active}
                      onMouseEnter={() => setActiveIdx(idx)}
                      onClick={() => activateItem(item)}
                      className={cn(
                        "flex items-center gap-3 px-3 py-2.5 rounded-xl cursor-pointer transition-colors",
                        active ? "bg-[var(--accent-soft)]" : "hover:bg-[var(--surface-subtle)]"
                      )}
                    >
                      {item.isRecent ? (
                        <div className="w-7 h-7 rounded-lg bg-[var(--surface-subtle)] text-[var(--fg-muted)] flex items-center justify-center shrink-0">
                          <Clock className="w-3.5 h-3.5" />
                        </div>
                      ) : (
                        <FundAvatar code={item.fund_code} category={item.category} size="sm" />
                      )}
                      <div className="min-w-0 flex-1">
                        <div className="flex items-center gap-2">
                          <span className="font-mono text-xs font-bold text-[var(--fg)] shrink-0">
                            {item.fund_code}
                          </span>
                          <span className="text-[13px] font-medium truncate text-[var(--fg)]">
                            {item.title}
                          </span>
                          {item.exact && (
                            <span className="text-[9.5px] px-1.5 py-0.2 rounded-full bg-[var(--accent)]/15 text-[var(--accent)] font-semibold shrink-0">
                              Tam eşleşme
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-1.5 text-[11px] text-[var(--fg-muted)] mt-0.5">
                          {item.fund_type === "EMK" && (
                            <span className="px-1.5 py-0 rounded bg-amber-500/15 text-amber-600 dark:text-amber-300 text-[9.5px] font-semibold">
                              BES
                            </span>
                          )}
                          {item.fund_type === "BYF" && (
                            <span className="px-1.5 py-0 rounded bg-sky-500/15 text-sky-600 dark:text-sky-300 text-[9.5px] font-semibold">
                              BYF
                            </span>
                          )}
                          {item.category_label && (
                            <span className="truncate">{item.category_label}</span>
                          )}
                        </div>
                      </div>
                      {item.ret_1y !== undefined && item.ret_1y !== null && (
                        <div className="text-right tabular-nums shrink-0">
                          <div className={cn("text-xs font-semibold", pnlColorClass(item.ret_1y))}>
                            {formatPct(item.ret_1y)}
                          </div>
                          <div className="text-[10px] text-[var(--fg-subtle)]">1 yıl</div>
                        </div>
                      )}
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          onToggleWatchlist(item.fund_code);
                        }}
                        className={cn(
                          "p-1.5 rounded-lg transition-colors cursor-pointer shrink-0",
                          starred
                            ? "text-amber-400 hover:bg-amber-500/10"
                            : "text-[var(--fg-subtle)] hover:text-[var(--fg)] hover:bg-[var(--surface-subtle)]"
                        )}
                        title={starred ? "Takip listesinden çıkar" : "Takip listesine ekle"}
                      >
                        <Star className={cn("w-3.5 h-3.5", starred && "fill-amber-400")} />
                      </button>
                    </div>
                  );
                })}
              </div>
            ))
          )}
        </div>

        <div className="px-4 py-2 border-t border-[var(--border)] bg-[var(--surface-subtle)]/60 flex items-center justify-between text-[10.5px] text-[var(--fg-subtle)]">
          <div className="flex items-center gap-3">
            <span>
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] font-mono">
                ↑↓
              </kbd>{" "}
              gez
            </span>
            <span>
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] font-mono">
                Enter
              </kbd>{" "}
              aç
            </span>
            <span>
              <kbd className="px-1.5 py-0.5 rounded bg-[var(--surface)] border border-[var(--border)] font-mono">
                Esc
              </kbd>{" "}
              kapat
            </span>
          </div>
          <span>Fon · Enstrüman · İçerik Arama</span>
        </div>
      </div>
    </div>
  );
}
