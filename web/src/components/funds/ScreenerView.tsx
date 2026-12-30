import { useEffect, useMemo, useState } from "react";
import {
  ArrowUpDown,
  Check,
  ChevronLeft,
  ChevronRight,
  Download,
  Plus,
  Search,
  SlidersHorizontal,
  Star,
  X,
} from "lucide-react";
import {
  api,
  type BenchmarkThresholds,
  type CategoryCount,
  type ScreenerFund,
  type ScreenerParams,
  type ScreenerSummary,
} from "../../lib/api";
import {
  cn,
  formatAumShort,
  formatDate,
  formatPct,
  pnlColorClass,
  STOPAJ_LABELS,
} from "../../lib/format";
import { FreshnessBadge } from "../ui/FreshnessBadge";
import { FundAvatar } from "../ui/FundAvatar";
import { RiskBar } from "../ui/RiskBar";
import { ScoreBadge } from "../ui/ScoreBadge";
import { Sparkline } from "../ui/Sparkline";
import {
  countActiveFilters,
  DEFAULT_SCREENER_FILTERS,
  FilterPanelContent,
  type ScreenerFilterState,
  type TriState,
} from "./FilterDrawer";

type ViewMode = "summary" | "returns" | "risk" | "beats";
type PeriodKey =
  | "ret_1d"
  | "ret_1w"
  | "ret_1m"
  | "ret_3m"
  | "ret_6m"
  | "ret_ytd"
  | "ret_1y"
  | "ret_3y"
  | "ret_5y";

const PERIODS: Array<{ key: PeriodKey; label: string }> = [
  { key: "ret_1d", label: "1G" },
  { key: "ret_1w", label: "1H" },
  { key: "ret_1m", label: "1A" },
  { key: "ret_3m", label: "3A" },
  { key: "ret_6m", label: "6A" },
  { key: "ret_ytd", label: "YBB" },
  { key: "ret_1y", label: "1Y" },
  { key: "ret_3y", label: "3Y" },
  { key: "ret_5y", label: "5Y" },
];

const PAGE_SIZE = 50;

function triToBool(v: TriState): boolean | undefined {
  if (v === "yes") return true;
  if (v === "no") return false;
  return undefined;
}

interface ScreenerViewProps {
  initialFounder?: string;
  onSelectFund: (code: string) => void;
  watchlistCodes: Set<string>;
  onToggleWatchlist: (code: string) => void;
  compareCodes: string[];
  onToggleCompare: (code: string) => void;
}

/** Calm, uncluttered screener with single toolbar row + collapsible left filter rail. */
export function ScreenerView({
  initialFounder = "",
  onSelectFund,
  watchlistCodes,
  onToggleWatchlist,
  compareCodes,
  onToggleCompare,
}: ScreenerViewProps) {
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<ScreenerFilterState>(() => ({
    ...DEFAULT_SCREENER_FILTERS,
    founder: initialFounder,
    scope: initialFounder ? "ALL" : "YAT",
  }));
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [viewMode, setViewMode] = useState<ViewMode>("summary");
  const [period, setPeriod] = useState<PeriodKey>("ret_1y");
  const [sortBy, setSortBy] = useState<string>("person_count");
  const [sortDesc, setSortDesc] = useState(true);
  const [page, setPage] = useState(0);

  const [items, setItems] = useState<ScreenerFund[]>([]);
  const [total, setTotal] = useState(0);
  const [asOfDate, setAsOfDate] = useState<string | null>(null);
  const [founders, setFounders] = useState<string[]>([]);
  const [summary, setSummary] = useState<ScreenerSummary | null>(null);
  const [categories, setCategories] = useState<CategoryCount[]>([]);
  const [benchThr, setBenchThr] = useState<BenchmarkThresholds | undefined>(undefined);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (initialFounder) {
      setFilters((prev) => ({ ...prev, founder: initialFounder, scope: "ALL" }));
      setFiltersOpen(true);
    }
  }, [initialFounder]);

  const updateFilters = (patch: Partial<ScreenerFilterState>) => {
    setFilters((prev) => ({ ...prev, ...patch }));
    setPage(0);
  };

  const resetFilters = () => {
    setFilters(DEFAULT_SCREENER_FILTERS);
    setQuery("");
    setPage(0);
  };

  const apiParams = useMemo<ScreenerParams>(() => {
    return {
      q: query.trim() || undefined,
      scope: filters.scope,
      category: filters.category || undefined,
      founder: filters.founder || undefined,
      risk: filters.risks.length ? filters.risks.join(",") : undefined,
      min_aum: filters.minAum > 0 ? filters.minAum : undefined,
      max_aum: filters.maxAum > 0 ? filters.maxAum : undefined,
      min_investors: filters.minInvestors > 0 ? filters.minInvestors : undefined,
      min_age_years: filters.minAgeYears > 0 ? filters.minAgeYears : undefined,
      stopaj: filters.stopaj || undefined,
      tefas_status: filters.tefasStatus !== "all" ? filters.tefasStatus : undefined,
      participation: triToBool(filters.participation),
      free_fund: triToBool(filters.freeFund),
      foreign: triToBool(filters.foreign),
      index_fund: triToBool(filters.indexFund),
      today_only: filters.todayOnly || undefined,
      beat: filters.beats.length ? filters.beats.join(",") : undefined,
      sort_by: sortBy,
      sort_desc: sortDesc,
      limit: PAGE_SIZE,
      offset: page * PAGE_SIZE,
      include_sparkline: viewMode === "summary",
    };
  }, [query, filters, sortBy, sortDesc, page, viewMode]);

  useEffect(() => {
    let alive = true;
    const t = window.setTimeout(() => {
      setLoading(true);
      api
        .screenFunds(apiParams)
        .then((res) => {
          if (!alive) return;
          setItems(res.items);
          setTotal(res.total);
          setAsOfDate(res.as_of_date);
          if (res.founders.length) setFounders(res.founders);
          if (res.summary) setSummary(res.summary);
          if (res.category_counts) setCategories(res.category_counts);
          if (res.benchmark_thresholds) setBenchThr(res.benchmark_thresholds);
        })
        .catch(() => {
          if (alive) setItems([]);
        })
        .finally(() => {
          if (alive) setLoading(false);
        });
    }, 150);
    return () => {
      alive = false;
      window.clearTimeout(t);
    };
  }, [apiParams]);

  const toggleSort = (col: string) => {
    if (sortBy === col) setSortDesc((d) => !d);
    else {
      setSortBy(col);
      setSortDesc(true);
    }
    setPage(0);
  };

  const activeFilterCount = countActiveFilters(filters);
  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const periodLabel = PERIODS.find((p) => p.key === period)?.label ?? "1Y";

  const exportUrl = api.exportScreenerUrl({
    ...apiParams,
    limit: undefined,
    offset: undefined,
    include_sparkline: undefined,
  });

  const SortTh = ({ col, label, right = true }: { col: string; label: string; right?: boolean }) => (
    <th className={cn("px-2.5 py-2.5 font-medium whitespace-nowrap", right ? "text-right" : "text-left")}>
      <button
        type="button"
        onClick={() => toggleSort(col)}
        className={cn(
          "inline-flex items-center gap-1 cursor-pointer hover:text-[var(--fg)]",
          sortBy === col && "text-[var(--fg)] font-semibold"
        )}
      >
        {label}
        <ArrowUpDown className="w-2.5 h-2.5 opacity-70" />
      </button>
    </th>
  );

  const renderFundCell = (f: ScreenerFund) => (
    <td className="px-4 py-2.5 min-w-[225px]">
      <div className="flex items-center gap-2.5">
        <FundAvatar code={f.fund_code} category={f.category} size="md" />
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="font-mono font-semibold text-xs text-[var(--fg)]">{f.fund_code}</span>
            {f.fund_type === "EMK" && (
              <span className="text-[9.5px] px-1 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)] font-medium">
                BES
              </span>
            )}
            {f.fund_type === "BYF" && (
              <span className="text-[9.5px] px-1 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)] font-medium">
                BYF
              </span>
            )}
            <span className="text-[10.5px] text-[var(--fg-subtle)] truncate">
              {f.category_label ?? f.fund_type}
            </span>
          </div>
          <div className="text-[11.5px] text-[var(--fg-muted)] max-w-[260px] truncate mt-0.5">
            {f.title}
          </div>
        </div>
      </div>
    </td>
  );

  const renderActionsCell = (f: ScreenerFund) => {
    const starred = watchlistCodes.has(f.fund_code);
    const compared = compareCodes.includes(f.fund_code);
    return (
      <td className="px-2.5 py-2.5 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
        <div className="inline-flex items-center gap-0.5">
          <button
            type="button"
            onClick={() => onToggleWatchlist(f.fund_code)}
            className={cn(
              "p-1.5 rounded-md cursor-pointer transition-opacity",
              starred
                ? "text-amber-500 opacity-100"
                : "text-[var(--fg-subtle)] opacity-0 group-hover:opacity-100 hover:text-[var(--fg)]"
            )}
            title={starred ? "İzleme listesinden çıkar" : "İzleme listesine ekle"}
          >
            <Star className={cn("w-3.5 h-3.5", starred && "fill-amber-400")} />
          </button>
          <button
            type="button"
            onClick={() => onToggleCompare(f.fund_code)}
            className={cn(
              "p-1.5 rounded-md cursor-pointer transition-opacity",
              compared
                ? "bg-[var(--accent-soft)] text-[var(--accent)] opacity-100"
                : "text-[var(--fg-subtle)] opacity-0 group-hover:opacity-100 hover:text-[var(--fg)]"
            )}
            title={compared ? "Karşılaştırmadan çıkar" : "Karşılaştırmaya ekle (maks. 5)"}
          >
            {compared ? <Check className="w-3.5 h-3.5" /> : <Plus className="w-3.5 h-3.5" />}
          </button>
        </div>
      </td>
    );
  };

  const colCount = viewMode === "summary" ? 10 : viewMode === "returns" ? 11 : viewMode === "risk" ? 10 : 8;

  return (
    <div className="space-y-3.5">
      {/* Single Calm Toolbar */}
      <div className="flex flex-wrap items-center justify-between gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <div className="seg-group">
            {(
              [
                ["YAT", "YAT"],
                ["EMK", "BES"],
                ["BYF", "BYF"],
                ["ALL", "Tümü"],
                ["LIQUIDATED", "Pasif"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => updateFilters({ scope: k })}
                className={cn("seg-btn px-2.5", filters.scope === k && "seg-btn-active")}
              >
                {lbl}
              </button>
            ))}
          </div>

          <div className="relative w-52 sm:w-64">
            <Search className="w-3.5 h-3.5 text-[var(--fg-subtle)] absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
            <input
              className="input pl-9 py-1.5 text-xs"
              placeholder="Kod, ad veya kurucu…"
              value={query}
              onChange={(e) => {
                setQuery(e.target.value);
                setPage(0);
              }}
            />
          </div>

          <button
            type="button"
            onClick={() => setFiltersOpen((o) => !o)}
            className={cn(
              "btn-ghost py-1.5 px-3 text-xs",
              (filtersOpen || activeFilterCount > 0) &&
                "border-[var(--accent)] bg-[var(--accent-soft)] text-[var(--accent)]"
            )}
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            Filtreler
            {activeFilterCount > 0 && (
              <span className="text-[10px] font-semibold tabular-nums">({activeFilterCount})</span>
            )}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div className="seg-group">
            {(
              [
                ["summary", "Temel"],
                ["returns", "Dönemsel"],
                ["risk", "Risk & Gider"],
                ["beats", "Göreceli"],
              ] as const
            ).map(([k, lbl]) => (
              <button
                key={k}
                type="button"
                onClick={() => setViewMode(k)}
                className={cn("seg-btn px-2.5", viewMode === k && "seg-btn-active")}
              >
                {lbl}
              </button>
            ))}
          </div>

          {viewMode === "summary" && (
            <select
              className="input w-auto py-1 px-2 text-xs font-medium"
              value={period}
              onChange={(e) => {
                const next = e.target.value as PeriodKey;
                setPeriod(next);
                setSortBy(next);
                setSortDesc(true);
                setPage(0);
              }}
              aria-label="Getiri dönemi"
            >
              {PERIODS.map((p) => (
                <option key={p.key} value={p.key}>
                  {p.label} Getiri
                </option>
              ))}
            </select>
          )}

          <a href={exportUrl} className="btn-ghost py-1.5 px-2.5 text-xs" title="CSV indir">
            <Download className="w-3.5 h-3.5" />
            CSV
          </a>
        </div>
      </div>

      {/* Subtle summary metadata line + active filter tags */}
      <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[var(--fg-subtle)] tabular-nums">
        <span>
          <b className="text-[var(--fg-muted)] font-medium">{total.toLocaleString("tr-TR")}</b> sonuç
          {summary && (
            <>
              {" · "}
              {summary.total_active_funds.toLocaleString("tr-TR")} aktif, {summary.liquidated_funds} pasif
              {" · "}
              {formatAumShort(summary.total_aum_tl)}
              {" · "}
              {formatDate(asOfDate)}
            </>
          )}
        </span>

        {(activeFilterCount > 0 || query.trim()) && (
          <div className="flex flex-wrap items-center gap-1.5">
            {filters.category && (
              <button type="button" onClick={() => updateFilters({ category: "" })} className="chip chip-active py-0.5">
                {categories.find((c) => c.key === filters.category)?.label ?? filters.category}{" "}
                <X className="w-2.5 h-2.5" />
              </button>
            )}
            {filters.founder && (
              <button type="button" onClick={() => updateFilters({ founder: "" })} className="chip chip-active py-0.5">
                {filters.founder} <X className="w-2.5 h-2.5" />
              </button>
            )}
            {filters.stopaj && (
              <button type="button" onClick={() => updateFilters({ stopaj: "" })} className="chip chip-active py-0.5">
                Stopaj: {STOPAJ_LABELS[filters.stopaj] ?? filters.stopaj} <X className="w-2.5 h-2.5" />
              </button>
            )}
            {filters.beats.length > 0 && (
              <button type="button" onClick={() => updateFilters({ beats: [] })} className="chip chip-active py-0.5">
                Kıyas üstü ({filters.beats.length}) <X className="w-2.5 h-2.5" />
              </button>
            )}
            <button type="button" onClick={resetFilters} className="underline hover:text-[var(--fg)] cursor-pointer ml-1">
              Temizle
            </button>
          </div>
        )}
      </div>

      {/* Main Split Workspace: Optional Docked Left Filter Rail + Clean Data Table */}
      <div className="flex gap-4 items-start">
        {filtersOpen && (
          <aside className="hidden lg:block w-[256px] shrink-0 card overflow-hidden sticky top-18 max-h-[calc(100vh-96px)] overflow-y-auto">
            <FilterPanelContent
              filters={filters}
              categories={categories}
              founders={founders}
              benchmarkThresholds={benchThr}
              todayCount={summary?.scope_today_count}
              onChange={updateFilters}
              onReset={resetFilters}
              onClose={() => setFiltersOpen(false)}
            />
          </aside>
        )}

        <div className="flex-1 min-w-0 card overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-[12.5px]">
              <thead className="bg-[var(--surface-subtle)]/50 text-[var(--fg-subtle)] text-[10.5px] uppercase tracking-wider border-b border-[var(--border)]">
                <tr>
                  <th className="text-left px-4 py-2.5 font-medium">Fon</th>
                  {viewMode === "summary" && (
                    <>
                      <th className="text-center px-2 py-2.5 font-medium">1Y Trend</th>
                      <SortTh col="latest_price" label="Fiyat" />
                      <SortTh col="ret_1d" label="Günlük" />
                      <SortTh col={period} label={periodLabel} />
                      <SortTh col="risk_value" label="Risk" />
                      <SortTh col="portfolio_size" label="Büyüklük" />
                      <SortTh col="person_count" label="Yatırımcı" />
                      <SortTh col="score" label="Skor" />
                    </>
                  )}
                  {viewMode === "returns" &&
                    PERIODS.map((p) => <SortTh key={p.key} col={p.key} label={p.label} />)}
                  {viewMode === "risk" && (
                    <>
                      <SortTh col="risk_value" label="Risk" />
                      <SortTh col="volatility_1y" label="Vol." />
                      <SortTh col="max_drawdown_1y" label="Max DD" />
                      <SortTh col="sharpe_1y" label="Sharpe" />
                      <SortTh col="score" label="Skor" />
                      <SortTh col="management_fee_annual" label="Ücret" />
                      <th className="text-right px-2.5 py-2.5 font-medium">Stopaj*</th>
                      <SortTh col="age_years" label="Yaş" />
                    </>
                  )}
                  {viewMode === "beats" && (
                    <>
                      <SortTh col="ret_1y" label="1Y" />
                      <th className="text-right px-2.5 py-2.5 font-medium">vs TÜFE</th>
                      <th className="text-right px-2.5 py-2.5 font-medium">vs Altın</th>
                      <th className="text-right px-2.5 py-2.5 font-medium">vs USD</th>
                      <th className="text-right px-2.5 py-2.5 font-medium">vs BIST 100</th>
                      <th className="text-right px-2.5 py-2.5 font-medium">vs Kategori</th>
                    </>
                  )}
                  <th className="w-[62px]" />
                </tr>
              </thead>
              <tbody className="divide-y divide-[var(--border)] tabular-nums">
                {loading && items.length === 0 ? (
                  <tr>
                    <td colSpan={colCount} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                      Fon verileri yükleniyor…
                    </td>
                  </tr>
                ) : items.length === 0 ? (
                  <tr>
                    <td colSpan={colCount} className="px-5 py-12 text-center text-xs text-[var(--fg-muted)]">
                      Filtrelere uygun fon bulunamadı.
                    </td>
                  </tr>
                ) : (
                  items.map((f) => (
                    <tr
                      key={f.fund_code}
                      onClick={() => onSelectFund(f.fund_code)}
                      className="group hover:bg-[var(--surface-subtle)]/55 transition-colors cursor-pointer"
                    >
                      {renderFundCell(f)}

                      {viewMode === "summary" && (
                        <>
                          <td className="px-2 py-2 text-center">
                            <div className="inline-flex">
                              <Sparkline values={f.sparkline_1y} width={78} height={22} />
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right whitespace-nowrap text-[var(--fg-muted)]">
                            <span className="inline-flex items-center justify-end gap-1.5">
                              <span>{f.latest_price !== null ? `${f.latest_price.toFixed(4)} ₺` : "—"}</span>
                              <FreshnessBadge
                                latestDate={f.latest_date}
                                marketDate={asOfDate}
                                hasTodayPrice={f.has_today_price}
                                isLiquidated={f.is_liquidated}
                              />
                            </span>
                          </td>
                          <td className={cn("px-2.5 py-2.5 text-right font-medium", pnlColorClass(f.ret_1d))}>
                            {formatPct(f.ret_1d)}
                          </td>
                          <td className={cn("px-2.5 py-2.5 text-right font-semibold", pnlColorClass(f[period]))}>
                            {formatPct(f[period])}
                          </td>
                          <td className="px-2.5 py-2.5 text-right">
                            <div className="inline-flex justify-end">
                              <RiskBar value={f.risk_value} source={f.risk_source} compact />
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right whitespace-nowrap">
                            {formatAumShort(f.portfolio_size)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[var(--fg-muted)]">
                            {f.person_count !== null ? f.person_count.toLocaleString("tr-TR") : "—"}
                          </td>
                          <td className="px-2.5 py-2.5 text-right">
                            <ScoreBadge score={f.score} />
                          </td>
                        </>
                      )}

                      {viewMode === "returns" &&
                        PERIODS.map((p) => (
                          <td
                            key={p.key}
                            className={cn(
                              "px-2.5 py-2.5 text-right whitespace-nowrap",
                              p.key === "ret_1y" ? "font-semibold" : "font-medium",
                              pnlColorClass(f[p.key])
                            )}
                          >
                            {formatPct(f[p.key])}
                          </td>
                        ))}

                      {viewMode === "risk" && (
                        <>
                          <td className="px-2.5 py-2.5 text-right">
                            <div className="inline-flex justify-end">
                              <RiskBar value={f.risk_value} source={f.risk_source} compact />
                            </div>
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[var(--fg-muted)]">
                            {formatPct(f.volatility_1y, false)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[var(--negative)]">
                            {formatPct(f.max_drawdown_1y)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right font-medium">
                            {f.sharpe_1y !== null && f.sharpe_1y !== undefined
                              ? f.sharpe_1y.toFixed(2)
                              : "—"}
                          </td>
                          <td className="px-2.5 py-2.5 text-right">
                            <ScoreBadge score={f.score} />
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[var(--fg-muted)]">
                            {formatPct(f.management_fee_annual, false)}
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[11px] whitespace-nowrap">
                            {f.stopaj_bucket ? (
                              <span className="px-1.5 py-0.5 rounded bg-[var(--surface-subtle)] border border-[var(--border)] text-[var(--fg-muted)]">
                                {STOPAJ_LABELS[f.stopaj_bucket] ?? f.stopaj_bucket}
                              </span>
                            ) : (
                              "—"
                            )}
                          </td>
                          <td className="px-2.5 py-2.5 text-right text-[var(--fg-muted)] whitespace-nowrap">
                            {f.age_years !== null && f.age_years !== undefined
                              ? `${f.age_years.toFixed(1)} y`
                              : "—"}
                          </td>
                        </>
                      )}

                      {viewMode === "beats" && (
                        <>
                          <td className={cn("px-2.5 py-2.5 text-right font-semibold", pnlColorClass(f.ret_1y))}>
                            {formatPct(f.ret_1y)}
                          </td>
                          {(["CPI_TR", "GOLD_TRY", "USD_TRY", "BIST100", "CATEGORY"] as const).map((k) => {
                            const diff = f.beats?.[k];
                            return (
                              <td
                                key={k}
                                className={cn(
                                  "px-2.5 py-2.5 text-right font-medium whitespace-nowrap",
                                  pnlColorClass(diff)
                                )}
                              >
                                {diff !== null && diff !== undefined
                                  ? `${diff > 0 ? "+" : ""}${diff.toFixed(1)} pp`
                                  : "—"}
                              </td>
                            );
                          })}
                        </>
                      )}

                      {renderActionsCell(f)}
                    </tr>
                  ))
                )}
              </tbody>
            </table>
          </div>

          <div className="px-4 py-2.5 border-t border-[var(--border)] flex items-center justify-between text-[11.5px] text-[var(--fg-muted)]">
            <span className="tabular-nums">
              Sayfa {page + 1} / {totalPages}
              {viewMode === "risk" && (
                <span className="ml-2 text-[10.5px] text-[var(--fg-subtle)]">
                  *Tahmini stopaj bilgi amaçlıdır.
                </span>
              )}
            </span>
            <div className="flex items-center gap-1.5">
              <button
                type="button"
                disabled={page === 0}
                onClick={() => setPage((p) => Math.max(0, p - 1))}
                className="btn-ghost py-1 px-2 text-xs"
              >
                <ChevronLeft className="w-3.5 h-3.5" />
                Önceki
              </button>
              <button
                type="button"
                disabled={page + 1 >= totalPages}
                onClick={() => setPage((p) => p + 1)}
                className="btn-ghost py-1 px-2 text-xs"
              >
                Sonraki
                <ChevronRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        </div>
      </div>

      {/* Mobile slide-over drawer */}
      {filtersOpen && (
        <div
          className="lg:hidden fixed inset-0 z-50 flex justify-end bg-black/45"
          onClick={() => setFiltersOpen(false)}
        >
          <aside
            className="w-full max-w-[320px] h-full bg-[var(--surface)] border-l border-[var(--border)] overflow-y-auto shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <FilterPanelContent
              filters={filters}
              categories={categories}
              founders={founders}
              benchmarkThresholds={benchThr}
              todayCount={summary?.scope_today_count}
              onChange={updateFilters}
              onReset={resetFilters}
              onClose={() => setFiltersOpen(false)}
            />
          </aside>
        </div>
      )}
    </div>
  );
}
